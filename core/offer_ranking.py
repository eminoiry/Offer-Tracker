"""Ranking and filtering for scheduler Shopee search candidates."""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.monitor import LogLevel, event_bus

logger = logging.getLogger(__name__)

REJECT_BLOCKED_KEYWORD = "blocked_keyword"
REJECT_LOW_COMMISSION = "low_commission"
REJECT_LOW_DISCOUNT = "low_discount"
REJECT_LOW_SALES = "low_sales"
REJECT_LOW_RATING = "low_rating"
REJECT_PRICE_OUT_OF_RANGE = "price_out_of_range"
REJECT_INTERNATIONAL_SELLER = "international_seller"
REJECT_INTERNATIONAL_SHIPPING = "international_shipping"
REJECT_DIVERSITY_CLASS_LIMIT = "diversity_class_limit"

DEFAULT_INTERNATIONAL_MARKERS = [
    "shopee internacional",
    "envio internacional",
    "importado da china",
    "direct from china",
    "cross-border",
    "cross border",
    "overseas",
    "跨境",
    "entrega internacional",
    "enviado do exterior",
    "importação",
    "envio da china",
    "frete internacional",
    "importado",
    "da china",
    "hong kong",
    "exterior",
    "pronta entrega internacional",
    "frete internacional grátis",
    "envio internacional grátis",
    "direct import",
]

DEFAULT_INTERNATIONAL_LOCATION_MARKERS = [
    "overseas",
    "internacional",
    "china",
    "hong kong",
    "exterior",
    "importado",
]

DEFAULT_OUTROS_GROUP_ID = "outros"
DEFAULT_OUTROS_GROUP_MAX = 2


@dataclass(frozen=True)
class ShopeeSearchRules:
    min_commission_rate: float = 0.05
    min_discount_percent: float = 10.0
    min_sales: int = 100
    min_rating: float = 4.5
    max_price: float = 500.0
    is_key_seller: bool = True
    is_ams_offer: bool = False
    pages_per_keyword: int = 2
    limit_per_page: int = 50
    sort_type: int = 5


@dataclass(frozen=True)
class SearchRuleOverrides:
    """Optional thresholds for /search_admin (None = keep base rule)."""

    disable_all: bool = False
    min_commission_rate: float | None = None
    min_discount_percent: float | None = None
    min_sales: int | None = None
    min_rating: float | None = None
    max_price: float | None = None


def merge_search_rules(
    base: ShopeeSearchRules,
    overrides: SearchRuleOverrides | None,
) -> ShopeeSearchRules:
    """Apply admin overrides on top of search_filters.shopee rules."""
    if overrides is None:
        return base
    if overrides.disable_all:
        return ShopeeSearchRules(
            min_commission_rate=0.0,
            min_discount_percent=0.0,
            min_sales=0,
            min_rating=0.0,
            max_price=999_999.0,
            is_key_seller=base.is_key_seller,
            is_ams_offer=base.is_ams_offer,
            pages_per_keyword=base.pages_per_keyword,
            limit_per_page=base.limit_per_page,
            sort_type=base.sort_type,
        )
    return ShopeeSearchRules(
        min_commission_rate=(
            overrides.min_commission_rate
            if overrides.min_commission_rate is not None
            else base.min_commission_rate
        ),
        min_discount_percent=(
            overrides.min_discount_percent
            if overrides.min_discount_percent is not None
            else base.min_discount_percent
        ),
        min_sales=overrides.min_sales if overrides.min_sales is not None else base.min_sales,
        min_rating=overrides.min_rating if overrides.min_rating is not None else base.min_rating,
        max_price=overrides.max_price if overrides.max_price is not None else base.max_price,
        is_key_seller=base.is_key_seller,
        is_ams_offer=base.is_ams_offer,
        pages_per_keyword=base.pages_per_keyword,
        limit_per_page=base.limit_per_page,
        sort_type=base.sort_type,
    )


@dataclass(frozen=True)
class DiversityGroup:
    id: str
    keywords: tuple[str, ...]
    max_offers: int


@dataclass(frozen=True)
class DomesticShippingConfig:
    enabled: bool = True
    prefer_v4_api: bool = False
    fallback_to_markers: bool = True


@dataclass(frozen=True)
class DiversityConfig:
    max_per_source_keyword: int
    groups: tuple[DiversityGroup, ...]
    keyword_to_group: dict[str, str] = field(default_factory=dict)
    group_max: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class SchedulerPublishConfig:
    min_new_offers: int = 10
    max_repeat_refreshes: int = 5


@dataclass(frozen=True)
class SearchFiltersConfig:
    keywords: list[str]
    shopee: ShopeeSearchRules
    blocked_keywords: list[str]
    international_markers: list[str]
    domestic_shipping: DomesticShippingConfig
    diversity: DiversityConfig
    max_offers_per_run: int = 15
    dedup_hours: int = 24
    scheduler_publish: SchedulerPublishConfig = field(
        default_factory=SchedulerPublishConfig
    )


def _parse_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _parse_int(value: Any, default: int = 0) -> int:
    if value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _keywords_from_diversity_groups(groups_raw: list[dict[str, Any]]) -> list[str]:
    """Flatten search terms from diversity.groups (single source of truth)."""
    seen: set[str] = set()
    ordered: list[str] = []
    for entry in groups_raw:
        if not isinstance(entry, dict):
            continue
        kw_list = entry.get("keywords") or []
        if not isinstance(kw_list, list):
            continue
        for kw in kw_list:
            term = str(kw).strip()
            if term and term not in seen:
                seen.add(term)
                ordered.append(term)
    return ordered


def _resolve_search_keywords(
    raw: dict[str, Any],
) -> list[str]:
    """Search terms from diversity.groups if present, else legacy root keywords."""
    diversity_raw = raw.get("diversity")
    groups_raw: list[dict[str, Any]] = []
    if isinstance(diversity_raw, dict):
        raw_groups = diversity_raw.get("groups") or []
        if isinstance(raw_groups, list):
            groups_raw = raw_groups

    from_groups = _keywords_from_diversity_groups(groups_raw)
    if from_groups:
        return from_groups

    keywords = raw.get("keywords")
    if isinstance(keywords, list):
        root = [str(k).strip() for k in keywords if str(k).strip()]
        if root:
            return root

    return []


def _parse_diversity(
    raw: dict[str, Any] | None,
    keywords: list[str],
    max_offers_per_run: int,
) -> DiversityConfig:
    max_per_keyword = 1
    groups_raw: list[dict[str, Any]] = []

    if isinstance(raw, dict):
        max_per_keyword = max(1, _parse_int(raw.get("max_per_source_keyword"), 1))
        groups_raw = raw.get("groups") or []
        if not isinstance(groups_raw, list):
            groups_raw = []

    if not groups_raw:
        return DiversityConfig(
            max_per_source_keyword=max_per_keyword,
            groups=(),
            keyword_to_group={kw: DEFAULT_OUTROS_GROUP_ID for kw in keywords},
            group_max={DEFAULT_OUTROS_GROUP_ID: max_offers_per_run},
        )

    groups: list[DiversityGroup] = []
    keyword_to_group: dict[str, str] = {}
    group_max: dict[str, int] = {}

    for entry in groups_raw:
        if not isinstance(entry, dict):
            continue
        group_id = str(entry.get("id") or "").strip()
        if not group_id:
            continue
        kw_list = entry.get("keywords") or []
        if not isinstance(kw_list, list):
            continue
        group_keywords = tuple(str(k).strip() for k in kw_list if str(k).strip())
        max_group = max(1, _parse_int(entry.get("max_offers"), 1))
        groups.append(
            DiversityGroup(id=group_id, keywords=group_keywords, max_offers=max_group)
        )
        group_max[group_id] = max_group
        for kw in group_keywords:
            keyword_to_group[kw] = group_id

    for kw in keywords:
        if kw not in keyword_to_group:
            keyword_to_group[kw] = DEFAULT_OUTROS_GROUP_ID
            group_max.setdefault(DEFAULT_OUTROS_GROUP_ID, DEFAULT_OUTROS_GROUP_MAX)

    return DiversityConfig(
        max_per_source_keyword=max_per_keyword,
        groups=tuple(groups),
        keyword_to_group=keyword_to_group,
        group_max=group_max,
    )


def load_search_filters(path: Path) -> SearchFiltersConfig:
    """Load and validate search_filters JSON. Raises ValueError on invalid config."""
    if not path.exists():
        msg = f"Search filters file not found: {path}"
        logger.error(msg)
        event_bus.log(msg, level=LogLevel.ERROR, source="offer_ranking")
        raise ValueError(msg)

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        msg = f"Invalid JSON in search filters: {path} ({exc})"
        logger.exception(msg)
        event_bus.log(msg, level=LogLevel.ERROR, source="offer_ranking")
        raise ValueError(msg) from exc

    if not isinstance(raw, dict):
        msg = "Search filters root must be a JSON object"
        logger.error(msg)
        event_bus.log(msg, level=LogLevel.ERROR, source="offer_ranking")
        raise ValueError(msg)

    shopee_raw = raw.get("shopee")
    if not isinstance(shopee_raw, dict):
        msg = "search_filters.shopee must be an object"
        logger.error(msg)
        event_bus.log(msg, level=LogLevel.ERROR, source="offer_ranking")
        raise ValueError(msg)

    blocked = raw.get("blocked_keywords", [])
    if not isinstance(blocked, list):
        msg = "search_filters.blocked_keywords must be a list"
        logger.error(msg)
        event_bus.log(msg, level=LogLevel.ERROR, source="offer_ranking")
        raise ValueError(msg)

    intl_raw = raw.get("international_markers", DEFAULT_INTERNATIONAL_MARKERS)
    if not isinstance(intl_raw, list):
        msg = "search_filters.international_markers must be a list"
        logger.error(msg)
        event_bus.log(msg, level=LogLevel.ERROR, source="offer_ranking")
        raise ValueError(msg)

    rules = ShopeeSearchRules(
        min_commission_rate=_parse_float(shopee_raw.get("min_commission_rate"), 0.05),
        min_discount_percent=_parse_float(shopee_raw.get("min_discount_percent"), 10.0),
        min_sales=_parse_int(shopee_raw.get("min_sales"), 100),
        min_rating=_parse_float(shopee_raw.get("min_rating"), 4.5),
        max_price=_parse_float(shopee_raw.get("max_price"), 500.0),
        is_key_seller=bool(shopee_raw.get("is_key_seller", True)),
        is_ams_offer=bool(shopee_raw.get("is_ams_offer", False)),
        pages_per_keyword=max(1, _parse_int(shopee_raw.get("pages_per_keyword"), 2)),
        limit_per_page=max(1, _parse_int(shopee_raw.get("limit_per_page"), 50)),
        sort_type=_parse_int(shopee_raw.get("sort_type"), 5),
    )

    max_offers = _parse_int(raw.get("max_offers_per_run"), 15)
    dedup_hours = _parse_int(raw.get("dedup_hours"), 24)
    keyword_list = _resolve_search_keywords(raw)
    if not keyword_list:
        msg = (
            "search terms required: set diversity.groups[].keywords "
            "or legacy root keywords[]"
        )
        logger.error(msg)
        event_bus.log(msg, level=LogLevel.ERROR, source="offer_ranking")
        raise ValueError(msg)
    diversity = _parse_diversity(
        raw.get("diversity") if isinstance(raw.get("diversity"), dict) else None,
        keyword_list,
        max(1, max_offers),
    )

    domestic_raw = raw.get("domestic_shipping")
    if isinstance(domestic_raw, dict):
        domestic_shipping = DomesticShippingConfig(
            enabled=bool(domestic_raw.get("enabled", True)),
            prefer_v4_api=bool(domestic_raw.get("prefer_v4_api", False)),
            fallback_to_markers=bool(domestic_raw.get("fallback_to_markers", True)),
        )
    else:
        domestic_shipping = DomesticShippingConfig()

    sched_raw = raw.get("scheduler_publish")
    if isinstance(sched_raw, dict):
        min_new = max(0, _parse_int(sched_raw.get("min_new_offers"), 10))
        max_repeat = max(0, _parse_int(sched_raw.get("max_repeat_refreshes"), 5))
        scheduler_publish = SchedulerPublishConfig(
            min_new_offers=min_new,
            max_repeat_refreshes=max_repeat,
        )
    else:
        scheduler_publish = SchedulerPublishConfig()

    return SearchFiltersConfig(
        keywords=keyword_list,
        shopee=rules,
        blocked_keywords=[str(k).strip() for k in blocked if str(k).strip()],
        international_markers=[str(m).strip() for m in intl_raw if str(m).strip()],
        domestic_shipping=domestic_shipping,
        diversity=diversity,
        max_offers_per_run=max(1, max_offers),
        dedup_hours=max(1, dedup_hours),
        scheduler_publish=scheduler_publish,
    )


def get_product_name(candidate: dict[str, Any]) -> str:
    return str(candidate.get("productName") or "")


def is_blocked_by_content(product_name: str, blocked_keywords: list[str]) -> bool:
    if not product_name or not blocked_keywords:
        return False
    name_lower = product_name.lower()
    return any(keyword.lower() in name_lower for keyword in blocked_keywords if keyword)


def _has_international_text_markers(
    candidate: dict[str, Any],
    international_markers: list[str],
) -> bool:
    combined = " ".join(
        [
            get_product_name(candidate),
            str(candidate.get("shopName") or ""),
        ]
    ).lower()
    return any(
        marker.lower() in combined
        for marker in international_markers
        if marker
    )


def _is_international_shop_location(shop_location: str) -> bool:
    location_lower = shop_location.lower()
    return any(
        marker in location_lower
        for marker in DEFAULT_INTERNATIONAL_LOCATION_MARKERS
    )


def get_international_reject_reason(
    candidate: dict[str, Any],
    international_markers: list[str],
    *,
    domestic_shipping_enabled: bool = True,
    fallback_to_markers: bool = True,
) -> str | None:
    """Return reject reason if offer is not domestic, else None."""
    link = str(candidate.get("productLink") or "").lower()
    if "shopee.com.br" not in link:
        return REJECT_INTERNATIONAL_SELLER

    if domestic_shipping_enabled:
        cb_option = candidate.get("cb_option")
        if cb_option is not None:
            try:
                if int(cb_option) == 1:
                    return REJECT_INTERNATIONAL_SHIPPING
                if int(cb_option) == 0:
                    return None
            except (TypeError, ValueError):
                pass

        shop_location = str(candidate.get("shop_location") or "").strip()
        if shop_location:
            if _is_international_shop_location(shop_location):
                return REJECT_INTERNATIONAL_SHIPPING
            return None

    if fallback_to_markers and international_markers:
        if _has_international_text_markers(candidate, international_markers):
            return REJECT_INTERNATIONAL_SELLER

    return None


def is_brazilian_local_offer(
    candidate: dict[str, Any],
    international_markers: list[str],
    *,
    domestic_shipping_enabled: bool = True,
    fallback_to_markers: bool = True,
) -> bool:
    """True when candidate passes domestic shipping checks."""
    return (
        get_international_reject_reason(
            candidate,
            international_markers,
            domestic_shipping_enabled=domestic_shipping_enabled,
            fallback_to_markers=fallback_to_markers,
        )
        is None
    )


def get_candidate_price(candidate: dict[str, Any]) -> float:
    for key in ("priceMin", "priceMax"):
        price = _parse_float(candidate.get(key), default=-1.0)
        if price > 0:
            return price
    return 0.0


def score_deal(
    candidate: dict[str, Any],
    rules: ShopeeSearchRules,
    blocked_keywords: list[str],
    international_markers: list[str] | None = None,
    *,
    domestic_shipping_enabled: bool = True,
    fallback_to_markers: bool = True,
    apply_blocked_keywords: bool = True,
) -> tuple[float | None, str | None]:
    """Return (score, reject_reason). score is None when the candidate is rejected."""
    product_name = get_product_name(candidate)
    if apply_blocked_keywords and is_blocked_by_content(product_name, blocked_keywords):
        return None, REJECT_BLOCKED_KEYWORD

    markers = international_markers if international_markers is not None else []
    intl_reason = get_international_reject_reason(
        candidate,
        markers,
        domestic_shipping_enabled=domestic_shipping_enabled,
        fallback_to_markers=fallback_to_markers,
    )
    if intl_reason:
        return None, intl_reason

    commission = _parse_float(candidate.get("commissionRate"))
    if commission < rules.min_commission_rate:
        return None, REJECT_LOW_COMMISSION

    discount = _parse_int(candidate.get("priceDiscountRate"))
    if discount < rules.min_discount_percent:
        return None, REJECT_LOW_DISCOUNT

    sales = _parse_int(candidate.get("sales"))
    if sales < rules.min_sales:
        return None, REJECT_LOW_SALES

    rating = _parse_float(candidate.get("ratingStar"))
    if rating < rules.min_rating:
        return None, REJECT_LOW_RATING

    price = get_candidate_price(candidate)
    if price <= 0 or price > rules.max_price:
        return None, REJECT_PRICE_OUT_OF_RANGE

    score = (
        commission * 100.0
        + discount * 0.5
        + math.log1p(sales) * 2.0
        + rating * 5.0
    )
    return score, None


def rank_candidates(
    candidates: list[dict[str, Any]],
    rules: ShopeeSearchRules,
    blocked_keywords: list[str],
    max_n: int,
    international_markers: list[str] | None = None,
    *,
    domestic_shipping_enabled: bool = True,
    fallback_to_markers: bool = True,
    apply_blocked_keywords: bool = True,
) -> tuple[list[tuple[dict[str, Any], float]], list[tuple[dict[str, Any], str]]]:
    """Return (accepted ranked by score desc, rejected with reason)."""
    accepted: list[tuple[dict[str, Any], float]] = []
    rejected: list[tuple[dict[str, Any], str]] = []

    for candidate in candidates:
        score, reason = score_deal(
            candidate,
            rules,
            blocked_keywords,
            international_markers,
            domestic_shipping_enabled=domestic_shipping_enabled,
            fallback_to_markers=fallback_to_markers,
            apply_blocked_keywords=apply_blocked_keywords,
        )
        if score is None:
            rejected.append((candidate, reason or "unknown"))
        else:
            accepted.append((candidate, score))

    accepted.sort(key=lambda item: item[1], reverse=True)
    return accepted[:max_n], rejected


def select_top(
    candidates: list[dict[str, Any]],
    rules: ShopeeSearchRules,
    blocked_keywords: list[str],
    max_n: int,
    international_markers: list[str] | None = None,
    *,
    domestic_shipping_enabled: bool = True,
    fallback_to_markers: bool = True,
    apply_blocked_keywords: bool = True,
) -> list[dict[str, Any]]:
    ranked, _ = rank_candidates(
        candidates,
        rules,
        blocked_keywords,
        max_n,
        international_markers,
        domestic_shipping_enabled=domestic_shipping_enabled,
        fallback_to_markers=fallback_to_markers,
        apply_blocked_keywords=apply_blocked_keywords,
    )
    return [candidate for candidate, _score in ranked]


def select_winners_per_keyword(
    candidates_by_keyword: dict[str, list[dict[str, Any]]],
    rules: ShopeeSearchRules,
    blocked_keywords: list[str],
    international_markers: list[str],
    max_per_keyword: int,
    *,
    domestic_shipping_enabled: bool = True,
    fallback_to_markers: bool = True,
    apply_blocked_keywords: bool = True,
) -> tuple[list[tuple[dict[str, Any], float, str]], list[tuple[dict[str, Any], str]]]:
    """Best N candidates per search keyword after filters."""
    winners: list[tuple[dict[str, Any], float, str]] = []
    rejected: list[tuple[dict[str, Any], str]] = []

    for keyword, candidates in candidates_by_keyword.items():
        accepted, keyword_rejected = rank_candidates(
            candidates,
            rules,
            blocked_keywords,
            max_n=max_per_keyword,
            international_markers=international_markers,
            domestic_shipping_enabled=domestic_shipping_enabled,
            fallback_to_markers=fallback_to_markers,
            apply_blocked_keywords=apply_blocked_keywords,
        )
        rejected.extend(keyword_rejected)
        for candidate, score in accepted:
            winners.append((candidate, score, keyword))

    return winners, rejected


def _diversity_group_limit(diversity: DiversityConfig, group_id: str) -> int:
    return diversity.group_max.get(
        group_id,
        diversity.group_max.get(DEFAULT_OUTROS_GROUP_ID, DEFAULT_OUTROS_GROUP_MAX),
    )


def _candidate_selection_key(candidate: dict[str, Any]) -> str:
    item_id = str(candidate.get("itemId") or "").strip()
    if item_id:
        return f"id:{item_id}"
    link = str(candidate.get("productLink") or "").strip()
    if link:
        return f"link:{link}"
    return f"obj:{id(candidate)}"


def select_diverse(
    winners: list[tuple[dict[str, Any], float, str]],
    diversity: DiversityConfig,
    max_offers: int,
) -> tuple[list[tuple[dict[str, Any], float, str]], list[tuple[dict[str, Any], str]]]:
    """Round-robin one pick per group, then greedy by score with per-group caps."""
    if max_offers <= 0 or not winners:
        return [], []

    selected: list[tuple[dict[str, Any], float, str]] = []
    rejected: list[tuple[dict[str, Any], str]] = []
    group_counts: dict[str, int] = {}
    selected_keys: set[str] = set()

    by_group: dict[str, list[tuple[dict[str, Any], float, str]]] = {}
    for candidate, score, keyword in winners:
        group_id = diversity.keyword_to_group.get(keyword, DEFAULT_OUTROS_GROUP_ID)
        by_group.setdefault(group_id, []).append((candidate, score, keyword))

    groups_ordered = sorted(
        by_group.keys(),
        key=lambda group_id: max(item[1] for item in by_group[group_id]),
        reverse=True,
    )
    for group_id in groups_ordered:
        if len(selected) >= max_offers:
            break
        if group_counts.get(group_id, 0) >= _diversity_group_limit(diversity, group_id):
            continue
        best = max(by_group[group_id], key=lambda item: item[1])
        key = _candidate_selection_key(best[0])
        if key in selected_keys:
            continue
        selected.append(best)
        selected_keys.add(key)
        group_counts[group_id] = group_counts.get(group_id, 0) + 1

    sorted_winners = sorted(winners, key=lambda item: item[1], reverse=True)
    for candidate, score, keyword in sorted_winners:
        if len(selected) >= max_offers:
            break

        key = _candidate_selection_key(candidate)
        if key in selected_keys:
            continue

        group_id = diversity.keyword_to_group.get(keyword, DEFAULT_OUTROS_GROUP_ID)
        group_limit = _diversity_group_limit(diversity, group_id)
        if group_counts.get(group_id, 0) >= group_limit:
            rejected.append((candidate, REJECT_DIVERSITY_CLASS_LIMIT))
            continue

        selected.append((candidate, score, keyword))
        selected_keys.add(key)
        group_counts[group_id] = group_counts.get(group_id, 0) + 1

    return selected, rejected
