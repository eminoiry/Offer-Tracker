"""Scheduled Shopee offer discovery — search, rank, persist and publish to grade."""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from adapters.shopee import ShopeeAdapter
from config import Settings, get_settings
from core.db import get_offer_by_slug, offer_exists_recent
from core.monitor import LogLevel, event_bus
from core.offer_ranking import (
    load_search_filters,
    select_diverse,
    select_winners_per_keyword,
)
from core.router import AffiliateRouter
from core.site_publish import publish_offer_to_site

logger = logging.getLogger(__name__)


@dataclass
class SchedulerRunResult:
    keywords_searched: list[str] = field(default_factory=list)
    candidates_found: int = 0
    rejected_counts: dict[str, int] = field(default_factory=dict)
    duplicates_skipped: int = 0
    published: int = 0
    publish_failed: int = 0
    errors: list[str] = field(default_factory=list)

    def summary_text(self) -> str:
        rejected_total = sum(self.rejected_counts.values())
        lines = [
            "Busca automática Shopee concluída.",
            f"Keywords: {len(self.keywords_searched)}",
            f"Candidatos brutos: {self.candidates_found}",
            f"Descartados: {rejected_total}",
            f"Duplicatas (24h): {self.duplicates_skipped}",
            f"Publicados na grade: {self.published}",
        ]
        if self.publish_failed:
            lines.append(f"Falhas ao publicar: {self.publish_failed}")
        if self.errors:
            lines.append(f"Erros: {len(self.errors)}")
        return "\n".join(lines)


def _get_shopee_adapter(router: AffiliateRouter) -> ShopeeAdapter:
    for adapter in router.adapters:
        if isinstance(adapter, ShopeeAdapter):
            return adapter
    raise RuntimeError("Shopee adapter is not configured")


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
    accepted, diversity_rejected = select_diverse(
        winners,
        config.diversity,
        config.max_offers_per_run,
    )

    all_rejected = filter_rejected + diversity_rejected
    result.rejected_counts = dict(Counter(reason for _c, reason in all_rejected))

    for reason, count in result.rejected_counts.items():
        event_bus.log(
            f"Scheduler discarded {count} candidate(s): {reason}",
            source="scheduler",
        )

    for candidate, _score, source_keyword in accepted:
        product_link = str(candidate.get("productLink") or "").strip()
        item_id = str(candidate.get("itemId") or "").strip() or None
        title = str(candidate.get("productName") or "produto")[:60]

        if not product_link:
            result.errors.append(f"Missing productLink for {title}")
            event_bus.log(
                f"Scheduler skip: no productLink for {title}",
                level=LogLevel.WARNING,
                source="scheduler",
            )
            continue

        if offer_exists_recent(
            product_link,
            item_id=item_id,
            hours=config.dedup_hours,
        ):
            result.duplicates_skipped += 1
            event_bus.log(
                f"Scheduler duplicate skipped: {title} (keyword={source_keyword})",
                source="scheduler",
            )
            continue

        try:
            deal = await router.resolve(product_link, source="scheduler")
        except Exception as exc:
            msg = f"Resolve failed for {title}: {exc}"
            logger.exception(msg)
            result.errors.append(msg)
            event_bus.log(msg, level=LogLevel.ERROR, source="scheduler")
            continue

        if not deal.slug:
            result.publish_failed += 1
            result.errors.append(f"No slug after persist for {title}")
            event_bus.log(
                f"Scheduler publish skipped (no slug): {title}",
                level=LogLevel.WARNING,
                source="scheduler",
            )
            continue

        offer_row = get_offer_by_slug(deal.slug)
        if offer_row is None:
            result.publish_failed += 1
            result.errors.append(f"Offer row missing for slug={deal.slug}")
            event_bus.log(
                f"Scheduler publish skipped (row missing): slug={deal.slug}",
                level=LogLevel.WARNING,
                source="scheduler",
            )
            continue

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

    event_bus.log(
        (
            f"Scheduler run complete: keywords={len(result.keywords_searched)} "
            f"candidates={result.candidates_found} published={result.published} "
            f"duplicates={result.duplicates_skipped} rejected={sum(result.rejected_counts.values())}"
        ),
        level=LogLevel.SUCCESS if result.published else LogLevel.WARNING,
        source="scheduler",
    )
    return result
