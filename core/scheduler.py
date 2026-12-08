"""Scheduled Shopee offer discovery — search, rank, persist and publish to grade."""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import notifications
from adapters.shopee import ShopeeAdapter
from config import Settings, get_settings
from core.db import get_offer_by_slug, update_offer_prices
from core.monitor import LogLevel, event_bus
from core.offer_ranking import load_search_filters, select_winners_per_keyword
from core.router import AffiliateRouter
from core.scheduler_selection import partition_and_select
from core.site_publish import publish_offer_to_site, refresh_offer_on_site

logger = logging.getLogger(__name__)


@dataclass
class SchedulerRunResult:
    keywords_searched: list[str] = field(default_factory=list)
    candidates_found: int = 0
    rejected_counts: dict[str, int] = field(default_factory=dict)
    duplicates_skipped: int = 0
    published: int = 0
    refreshed: int = 0
    new_pool_size: int = 0
    repeat_pool_size: int = 0
    publish_failed: int = 0
    errors: list[str] = field(default_factory=list)

    def summary_text(self) -> str:
        rejected_total = sum(self.rejected_counts.values())
        lines = [
            "Busca automática Shopee concluída.",
            f"Keywords: {len(self.keywords_searched)}",
            f"Candidatos brutos: {self.candidates_found}",
            f"Descartados: {rejected_total}",
            f"Pool novos/repeats: {self.new_pool_size}/{self.repeat_pool_size}",
            f"Duplicatas pendentes (24h): {self.duplicates_skipped}",
            f"Novos na grade: {self.published}",
            f"Atualizados na grade: {self.refreshed}",
        ]
        if self.publish_failed:
            lines.append(f"Falhas ao publicar: {self.publish_failed}")
        if self.errors:
            lines.append(f"Erros: {len(self.errors)}")
        return "\n".join(lines)


def short_summary_text(result: SchedulerRunResult, label: str) -> str:
    """One-line Telegram notice for cron runs (Task 16)."""
    text = (
        f"Rodada {label}: {result.published} novas, "
        f"{result.refreshed} atualizadas na grade"
    )
    if result.publish_failed:
        text += f" ({result.publish_failed} falhas ao publicar)"
    if result.errors:
        text += f" ({len(result.errors)} erros)"
    return text


def _get_shopee_adapter(router: AffiliateRouter) -> ShopeeAdapter:
    for adapter in router.adapters:
        if isinstance(adapter, ShopeeAdapter):
            return adapter
    raise RuntimeError("Shopee adapter is not configured")


async def _publish_new_candidate(
    router: AffiliateRouter,
    candidate: dict,
    source_keyword: str,
    result: SchedulerRunResult,
) -> None:
    product_link = str(candidate.get("productLink") or "").strip()
    title = str(candidate.get("productName") or "produto")[:60]

    try:
        deal = await router.resolve(product_link, source="scheduler")
    except Exception as exc:
        msg = f"Resolve failed for {title}: {exc}"
        logger.exception(msg)
        result.errors.append(msg)
        event_bus.log(msg, level=LogLevel.ERROR, source="scheduler")
        return

    if not deal.slug:
        result.publish_failed += 1
        result.errors.append(f"No slug after persist for {title}")
        event_bus.log(
            f"Scheduler publish skipped (no slug): {title}",
            level=LogLevel.WARNING,
            source="scheduler",
        )
        return

    offer_row = get_offer_by_slug(deal.slug)
    if offer_row is None:
        result.publish_failed += 1
        result.errors.append(f"Offer row missing for slug={deal.slug}")
        event_bus.log(
            f"Scheduler publish skipped (row missing): slug={deal.slug}",
            level=LogLevel.WARNING,
            source="scheduler",
        )
        return

    published = await publish_offer_to_site(offer_row["id"])
    if published:
        result.published += 1
        event_bus.log(
            f"Scheduler published: {deal.title[:50]} (slug={deal.slug}, keyword={source_keyword})",
            level=LogLevel.SUCCESS,
            source="scheduler",
        )
    else:
        result.publish_failed += 1
        result.errors.append(f"publish_offer_to_site failed for slug={deal.slug}")


async def _refresh_repeat_candidate(
    shopee: ShopeeAdapter,
    candidate: dict,
    existing: dict,
    source_keyword: str,
    result: SchedulerRunResult,
) -> None:
    product_link = str(candidate.get("productLink") or "").strip()
    title = str(candidate.get("productName") or "produto")[:60]
    offer_id = existing["id"]

    try:
        deal = await shopee.get_deal_info(product_link)
    except Exception as exc:
        msg = f"Refresh fetch failed for {title}: {exc}"
        logger.exception(msg)
        result.errors.append(msg)
        event_bus.log(msg, level=LogLevel.ERROR, source="scheduler")
        return

    updated = update_offer_prices(
        offer_id,
        price=deal.price,
        original_price=deal.original_price,
        discount_percent=deal.discount_percent,
        title=deal.title,
        image_url=deal.image_url,
    )
    if not updated:
        result.publish_failed += 1
        result.errors.append(f"update_offer_prices failed for id={offer_id}")
        event_bus.log(
            f"Scheduler refresh skipped (DB update failed): {title}",
            level=LogLevel.WARNING,
            source="scheduler",
        )
        return

    refreshed = await refresh_offer_on_site(offer_id)
    if refreshed:
        result.refreshed += 1
        event_bus.log(
            f"Scheduler refreshed: {deal.title[:50]} (slug={existing['slug']}, keyword={source_keyword})",
            level=LogLevel.SUCCESS,
            source="scheduler",
        )
    else:
        result.publish_failed += 1
        result.errors.append(f"refresh_offer_on_site failed for slug={existing['slug']}")


async def run_scheduled_search(
    router: AffiliateRouter,
    *,
    settings: Settings | None = None,
    filters_path: Path | None = None,
) -> SchedulerRunResult:
    """Run Shopee keyword search, rank candidates, persist and publish to site grade."""
    settings = settings or get_settings()
    path = filters_path or settings.search_filters_path
    result = SchedulerRunResult()

    try:
        config = load_search_filters(path)
    except ValueError as exc:
        msg = str(exc)
        result.errors.append(msg)
        event_bus.log(msg, level=LogLevel.ERROR, source="scheduler")
        return result

    shopee = _get_shopee_adapter(router)
    rules = config.shopee
    candidates_by_keyword: dict[str, list[dict]] = {}

    for keyword in config.keywords:
        result.keywords_searched.append(keyword)
        try:
            batch = await shopee.search_offers(
                keyword,
                sort_type=rules.sort_type,
                pages=rules.pages_per_keyword,
                limit_per_page=rules.limit_per_page,
                is_key_seller=rules.is_key_seller,
                is_ams_offer=rules.is_ams_offer,
            )
            candidates_by_keyword[keyword] = batch
        except Exception as exc:
            msg = f"Search failed for keyword={keyword!r}: {exc}"
            logger.exception(msg)
            result.errors.append(msg)
            event_bus.log(msg, level=LogLevel.ERROR, source="scheduler")

    result.candidates_found = sum(len(batch) for batch in candidates_by_keyword.values())

    domestic = config.domestic_shipping
    if domestic.enabled and not domestic.prefer_v4_api:
        event_bus.log(
            "Scheduler domestic filter: heuristic-only (prefer_v4_api disabled)",
            source="scheduler",
        )
    if domestic.enabled and domestic.prefer_v4_api:
        enriched: dict[str, list[dict]] = {}
        for keyword, batch in candidates_by_keyword.items():
            enriched[keyword] = await shopee.enrich_candidates_domestic(batch)
        candidates_by_keyword = enriched

    winners, filter_rejected = select_winners_per_keyword(
        candidates_by_keyword,
        rules,
        config.blocked_keywords,
        config.international_markers,
        config.diversity.max_per_source_keyword,
        domestic_shipping_enabled=domestic.enabled,
        fallback_to_markers=domestic.fallback_to_markers,
    )
    selection = partition_and_select(
        winners,
        config,
        config.scheduler_publish,
    )
    result.duplicates_skipped = selection.duplicates_skipped
    result.new_pool_size = selection.new_pool_size
    result.repeat_pool_size = selection.repeat_pool_size

    all_rejected = filter_rejected
    result.rejected_counts = dict(Counter(reason for _c, reason in all_rejected))

    for reason, count in result.rejected_counts.items():
        event_bus.log(
            f"Scheduler discarded {count} candidate(s): {reason}",
            source="scheduler",
        )

    for candidate, _score, source_keyword in selection.new_slots:
        if not str(candidate.get("productLink") or "").strip():
            title = str(candidate.get("productName") or "produto")[:60]
            result.errors.append(f"Missing productLink for {title}")
            event_bus.log(
                f"Scheduler skip: no productLink for {title}",
                level=LogLevel.WARNING,
                source="scheduler",
            )
            continue
        await _publish_new_candidate(router, candidate, source_keyword, result)

    for candidate, _score, source_keyword, existing in selection.repeat_slots:
        if not str(candidate.get("productLink") or "").strip():
            title = str(candidate.get("productName") or "produto")[:60]
            result.errors.append(f"Missing productLink for {title}")
            event_bus.log(
                f"Scheduler skip: no productLink for {title}",
                level=LogLevel.WARNING,
                source="scheduler",
            )
            continue
        await _refresh_repeat_candidate(
            shopee, candidate, existing, source_keyword, result
        )

    event_bus.log(
        (
            f"Scheduler run complete: keywords={len(result.keywords_searched)} "
            f"candidates={result.candidates_found} published={result.published} "
            f"refreshed={result.refreshed} duplicates={result.duplicates_skipped} "
            f"rejected={sum(result.rejected_counts.values())}"
        ),
        level=LogLevel.SUCCESS
        if (result.published or result.refreshed)
        else LogLevel.WARNING,
        source="scheduler",
    )
    return result


async def run_scheduled_search_with_notice(router: AffiliateRouter) -> None:
    """Cron entrypoint: run the search and send a one-line notice to admins (Task 16)."""
    label = datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%Hh")
    try:
        result = await run_scheduled_search(router)
    except Exception as exc:
        event_bus.log(
            f"Scheduled search job failed: {exc}",
            level=LogLevel.ERROR,
            source="scheduler",
        )
        await notifications.notify_admins(f"Rodada {label} FALHOU: {exc}")
        return
    await notifications.notify_admins(short_summary_text(result, label))
