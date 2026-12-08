"""Bot /search and /search_admin — Shopee discovery, rank, persist LP."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Literal

from adapters.shopee import ShopeeAdapter
from core.models import DealData
from core.monitor import LogLevel, event_bus
from core.offer_ranking import (
    SearchFiltersConfig,
    SearchRuleOverrides,
    get_candidate_price,
    merge_search_rules,
    rank_candidates,
)
from core.router import AffiliateRouter

logger = logging.getLogger(__name__)

BOT_SEARCH_MAX_RESULTS = 5
SHOPEE_SORT_COMMISSION_DESC = 5
SHOPEE_SORT_PRICE_ASC = 4

_KEYWORD_STOPWORDS = frozenset(
    {
        "a",
        "o",
        "e",
        "de",
        "da",
        "do",
        "das",
        "dos",
        "com",
        "para",
        "em",
        "no",
        "na",
        "nos",
        "nas",
        "um",
        "uma",
        "uns",
        "umas",
        "kit",
        "jogo",
    }
)

_BOOLEAN_FLAGS = frozenset({"sem-afiliado", "sem-filtros", "help", "h"})
_VALUE_FLAGS = frozenset(
    {"min-vendas", "min-nota", "max-preco", "min-desconto", "ordem"}
)
_ALL_KNOWN_FLAGS = _BOOLEAN_FLAGS | _VALUE_FLAGS
# Telegram autocorrect often turns "--" into an em dash (U+2014).
_FLAG_PREFIXES = ("—", "--", "-")


@dataclass(frozen=True)
class AdminSearchFlags:
    sem_afiliado: bool = False
    sem_filtros: bool = False
    min_vendas: int | None = None
    min_nota: float | None = None
    max_preco: float | None = None
    min_desconto: float | None = None
    ordem: Literal["score", "preco"] = "score"


@dataclass
class BotSearchResult:
    candidate: dict[str, Any]
    deal: DealData | None
    public_url: str
    score: float | None = None


@dataclass
class BotSearchRun:
    keyword: str
    results: list[BotSearchResult] = field(default_factory=list)
    rejected_count: int = 0
    errors: list[str] = field(default_factory=list)


def strip_flag_prefix(token: str) -> str | None:
    """Strip a leading flag prefix (-, --, or em dash). Returns None if absent."""
    for prefix in _FLAG_PREFIXES:
        if token.startswith(prefix):
            remainder = token[len(prefix) :]
            return remainder if remainder else None
    return None


def _normalize_flag_name(raw: str) -> str:
    return raw.strip().lower().replace("_", "-")


def _split_flag_token(arg: str) -> tuple[str | None, str | None]:
    """Return (flag_name, inline_value) if arg is a known flag token, else (None, None)."""
    token = arg.strip()
    if not token:
        return None, None

    remainder = strip_flag_prefix(token)
    if remainder is None:
        return None, None

    if "=" in remainder:
        left, right = remainder.split("=", 1)
        name = _normalize_flag_name(left)
        if name in _ALL_KNOWN_FLAGS:
            return name, right.strip()
        return None, None

    name = _normalize_flag_name(remainder)
    if name in _ALL_KNOWN_FLAGS:
        return name, None
    return None, None


def _apply_parsed_flag(
    flags: AdminSearchFlags,
    name: str,
    value: str | None,
) -> AdminSearchFlags:
    if name in ("help", "h"):
        return flags
    if name == "sem-afiliado":
        return _replace_flags(flags, sem_afiliado=True)
    if name == "sem-filtros":
        return _replace_flags(flags, sem_filtros=True)
    if name == "min-vendas" and value is not None:
        return _replace_flags(flags, min_vendas=int(value))
    if name == "min-nota" and value is not None:
        return _replace_flags(flags, min_nota=float(value))
    if name == "max-preco" and value is not None:
        return _replace_flags(flags, max_preco=float(value))
    if name == "min-desconto" and value is not None:
        return _replace_flags(flags, min_desconto=float(value))
    if name == "ordem" and value in ("preco", "score"):
        return _replace_flags(flags, ordem=value)
    return flags


def parse_admin_flags(args: list[str]) -> tuple[AdminSearchFlags, list[str]]:
    """Split Telegram args into flags and remaining search terms.

    Accepts ``--flag``, ``-flag``, ``—flag`` (em dash from Telegram autocorrect),
    ``--flag=value``, and value flags with a separate next token (``--min-vendas 0``).
    A leading dash (or em dash) is required — bare flag names are search terms.
    """
    flags = AdminSearchFlags()
    terms: list[str] = []
    i = 0
    n = len(args)

    while i < n:
        arg = args[i]
        name, inline_value = _split_flag_token(arg)

        if name is None:
            terms.append(arg)
            i += 1
            continue

        value = inline_value
        if value is None and name in _VALUE_FLAGS and i + 1 < n:
            next_name, _next_inline = _split_flag_token(args[i + 1])
            if next_name is None:
                value = args[i + 1].strip()
                i += 2
            else:
                i += 1
        else:
            i += 1

        flags = _apply_parsed_flag(flags, name, value)

    return flags, terms


def _replace_flags(flags: AdminSearchFlags, **kwargs: Any) -> AdminSearchFlags:
    data = {
        "sem_afiliado": flags.sem_afiliado,
        "sem_filtros": flags.sem_filtros,
        "min_vendas": flags.min_vendas,
        "min_nota": flags.min_nota,
        "max_preco": flags.max_preco,
        "min_desconto": flags.min_desconto,
        "ordem": flags.ordem,
    }
    data.update(kwargs)
    return AdminSearchFlags(**data)


def flags_to_rule_overrides(flags: AdminSearchFlags) -> SearchRuleOverrides:
    if flags.sem_filtros:
        return SearchRuleOverrides(disable_all=True)
    return SearchRuleOverrides(
        min_sales=flags.min_vendas,
        min_rating=flags.min_nota,
        max_price=flags.max_preco,
        min_discount_percent=flags.min_desconto,
    )


def derive_keyword_from_product_name(name: str, max_words: int = 5) -> str:
    """First significant words from a product title for similar-item search."""
    tokens = re.findall(r"[a-zA-Z0-9À-ÿ]+", name.lower())
    picked: list[str] = []
    for token in tokens:
        if token in _KEYWORD_STOPWORDS or len(token) < 2:
            continue
        picked.append(token)
        if len(picked) >= max_words:
            break
    return " ".join(picked) if picked else name.strip()[:80]


async def resolve_search_keyword(shopee: ShopeeAdapter, query: str) -> str:
    """Map user input (term or Shopee URL) to a search keyword."""
    text = query.strip()
    if not text:
        raise ValueError("empty search query")
    if shopee.can_handle(text):
        deal = await shopee.get_deal_info(text)
        derived = derive_keyword_from_product_name(deal.title)
        return derived or text
    return text


def _sort_ranked_by_price(
    ranked: list[tuple[dict[str, Any], float]],
) -> list[tuple[dict[str, Any], float]]:
    return sorted(ranked, key=lambda item: get_candidate_price(item[0]))


async def search_and_rank(
    shopee: ShopeeAdapter,
    keyword: str,
    config: SearchFiltersConfig,
    *,
    rule_overrides: SearchRuleOverrides | None = None,
    ordem: Literal["score", "preco"] = "score",
    max_results: int = BOT_SEARCH_MAX_RESULTS,
) -> tuple[list[tuple[dict[str, Any], float]], int]:
    """Fetch candidates, rank, return top N and rejected count."""
    rules = merge_search_rules(config.shopee, rule_overrides)
    sort_type = SHOPEE_SORT_PRICE_ASC if ordem == "preco" else SHOPEE_SORT_COMMISSION_DESC
    is_key_seller = None if (rule_overrides and rule_overrides.disable_all) else rules.is_key_seller
    is_ams_offer = None if (rule_overrides and rule_overrides.disable_all) else rules.is_ams_offer

    candidates = await shopee.search_offers(
        keyword,
        sort_type=sort_type,
        pages=1,
        limit_per_page=rules.limit_per_page,
        is_key_seller=is_key_seller,
        is_ams_offer=is_ams_offer,
    )

    ranked, rejected = rank_candidates(
        candidates,
        rules,
        config.blocked_keywords,
        max_n=max(len(candidates), max_results),
        international_markers=config.international_markers,
        domestic_shipping_enabled=config.domestic_shipping.enabled,
        fallback_to_markers=config.domestic_shipping.fallback_to_markers,
        apply_blocked_keywords=False,
    )

    if ordem == "preco":
        ranked = _sort_ranked_by_price(ranked)

    return ranked[:max_results], len(rejected)


async def persist_ranked_results(
    router: AffiliateRouter,
    ranked: list[tuple[dict[str, Any], float]],
    *,
    skip_affiliate: bool,
) -> list[BotSearchResult]:
    """Resolve top candidates to site LPs, or return raw Shopee links."""
    results: list[BotSearchResult] = []

    for candidate, score in ranked:
        product_link = str(candidate.get("productLink") or "").strip()
        if skip_affiliate:
            if not product_link:
                logger.warning("bot_search: candidate missing productLink, skipped")
                continue
            results.append(
                BotSearchResult(
                    candidate=candidate,
                    deal=None,
                    public_url=product_link,
                    score=score,
                )
            )
            continue

        if not product_link:
            logger.warning("bot_search: candidate missing productLink, skipped")
            event_bus.log(
                "bot_search: missing productLink on ranked candidate",
                level=LogLevel.WARNING,
                source="bot_search",
            )
            continue

        try:
            deal = await router.resolve(product_link, source="search")
        except Exception as exc:
            title = str(candidate.get("productName") or "produto")[:60]
            msg = f"bot_search resolve failed for {title}: {exc}"
            logger.exception(msg)
            event_bus.log(msg, level=LogLevel.ERROR, source="bot_search")
            continue

        results.append(
            BotSearchResult(
                candidate=candidate,
                deal=deal,
                public_url="",
                score=score,
            )
        )

    return results


async def run_bot_search(
    shopee: ShopeeAdapter,
    router: AffiliateRouter,
    query: str,
    config: SearchFiltersConfig,
    *,
    admin_flags: AdminSearchFlags | None = None,
    max_results: int = BOT_SEARCH_MAX_RESULTS,
) -> BotSearchRun:
    """Full pipeline: keyword → search → rank → persist (optional)."""
    flags = admin_flags or AdminSearchFlags()
    run = BotSearchRun(keyword="")

    try:
        keyword = await resolve_search_keyword(shopee, query)
    except Exception as exc:
        msg = f"bot_search keyword resolution failed: {exc}"
        logger.exception(msg)
        event_bus.log(msg, level=LogLevel.ERROR, source="bot_search")
        run.errors.append(msg)
        return run

    run.keyword = keyword
    overrides = flags_to_rule_overrides(flags)

    try:
        ranked, rejected_count = await search_and_rank(
            shopee,
            keyword,
            config,
            rule_overrides=overrides,
            ordem=flags.ordem,
            max_results=max_results,
        )
    except Exception as exc:
        msg = f"bot_search search/rank failed for keyword={keyword!r}: {exc}"
        logger.exception(msg)
        event_bus.log(msg, level=LogLevel.ERROR, source="bot_search")
        run.errors.append(msg)
        return run

    run.rejected_count = rejected_count
    run.results = await persist_ranked_results(
        router,
        ranked,
        skip_affiliate=flags.sem_afiliado,
    )
    return run
