"""Scheduler candidate classification and new/repeat slot selection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.db import find_published_offer_by_shopee_item, offer_exists_recent
from core.offer_ranking import (
    SchedulerPublishConfig,
    SearchFiltersConfig,
    select_diverse,
)


@dataclass(frozen=True)
class SchedulerSelection:
    new_slots: list[tuple[dict[str, Any], float, str]]
    repeat_slots: list[tuple[dict[str, Any], float, str, dict[str, Any]]]
    duplicates_skipped: int
    new_pool_size: int = 0
    repeat_pool_size: int = 0


def _classify_winners(
    winners: list[tuple[dict[str, Any], float, str]],
    config: SearchFiltersConfig,
) -> tuple[
    list[tuple[dict[str, Any], float, str]],
    list[tuple[dict[str, Any], float, str, dict[str, Any]]],
    int,
]:
    """Split all keyword winners into new, repeat and skip pools."""
    new_pool: list[tuple[dict[str, Any], float, str]] = []
    repeat_pool: list[tuple[dict[str, Any], float, str, dict[str, Any]]] = []
    skipped = 0

    for candidate, score, keyword in winners:
        item_id = str(candidate.get("itemId") or "").strip() or None
        product_link = str(candidate.get("productLink") or "").strip()

        existing = (
            find_published_offer_by_shopee_item(item_id) if item_id else None
        )
        if existing is not None:
            repeat_pool.append((candidate, score, keyword, existing))
            continue

        if offer_exists_recent(
            product_link,
            item_id=item_id,
            hours=config.dedup_hours,
        ):
            skipped += 1
            continue

        new_pool.append((candidate, score, keyword))

    return new_pool, repeat_pool, skipped


def partition_and_select(
    winners: list[tuple[dict[str, Any], float, str]],
    config: SearchFiltersConfig,
    publish: SchedulerPublishConfig,
) -> SchedulerSelection:
    """Classify all winners, then fill new/repeat quotas (not capped before classify)."""
    new_pool, repeat_pool, skipped = _classify_winners(winners, config)

    selected_new, _diversity_rejected = select_diverse(
        new_pool,
        config.diversity,
        publish.min_new_offers,
    )

    repeat_pool.sort(key=lambda item: item[1], reverse=True)
    selected_repeat = repeat_pool[: publish.max_repeat_refreshes]

    max_total = config.max_offers_per_run
    while len(selected_new) + len(selected_repeat) > max_total:
        if selected_repeat:
            selected_repeat.pop()
        elif selected_new:
            selected_new.pop()
        else:
            break

    return SchedulerSelection(
        new_slots=selected_new,
        repeat_slots=selected_repeat,
        duplicates_skipped=skipped,
        new_pool_size=len(new_pool),
        repeat_pool_size=len(repeat_pool),
    )
