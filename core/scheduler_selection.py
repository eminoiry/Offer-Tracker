"""Scheduler candidate classification and new/repeat slot selection."""

from __future__ import annotations

from collections import defaultdict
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


def _candidate_identity(candidate: dict[str, Any]) -> str:
    item_id = str(candidate.get("itemId") or "").strip()
    if item_id:
        return f"id:{item_id}"
    link = str(candidate.get("productLink") or "").strip()
    if link:
        return f"link:{link}"
    return f"obj:{id(candidate)}"


def _classify_winners(
    winners: list[tuple[dict[str, Any], float, str]],
    config: SearchFiltersConfig,
) -> tuple[
    list[tuple[dict[str, Any], float, str]],
    list[tuple[dict[str, Any], float, str, dict[str, Any]]],
    int,
]:
    """Split keyword winners into new/repeat pools with top-K fallback per keyword."""
    by_keyword: dict[str, list[tuple[dict[str, Any], float, str]]] = defaultdict(list)
    for candidate, score, keyword in winners:
        by_keyword[keyword].append((candidate, score, keyword))

    new_pool: list[tuple[dict[str, Any], float, str]] = []
    repeat_pool: list[tuple[dict[str, Any], float, str, dict[str, Any]]] = []
    skipped = 0

    for entries in by_keyword.values():
        sorted_entries = sorted(entries, key=lambda item: item[1], reverse=True)
        repeat_added = False
        new_added = False

        for candidate, score, keyword in sorted_entries:
            if repeat_added and new_added:
                break

            item_id = str(candidate.get("itemId") or "").strip() or None
            product_link = str(candidate.get("productLink") or "").strip()

            existing = (
                find_published_offer_by_shopee_item(item_id) if item_id else None
            )
            if existing is not None:
                if not repeat_added:
                    repeat_pool.append((candidate, score, keyword, existing))
                    repeat_added = True
                continue

            if offer_exists_recent(
                product_link,
                item_id=item_id,
                hours=config.dedup_hours,
            ):
                skipped += 1
                continue

            if not new_added:
                new_pool.append((candidate, score, keyword))
                new_added = True

    return new_pool, repeat_pool, skipped


def _map_repeat_selection(
    selected: list[tuple[dict[str, Any], float, str]],
    repeat_pool: list[tuple[dict[str, Any], float, str, dict[str, Any]]],
) -> list[tuple[dict[str, Any], float, str, dict[str, Any]]]:
    existing_by_identity = {
        _candidate_identity(candidate): existing
        for candidate, _score, _keyword, existing in repeat_pool
    }
    mapped: list[tuple[dict[str, Any], float, str, dict[str, Any]]] = []
    for candidate, score, keyword in selected:
        identity = _candidate_identity(candidate)
        existing = existing_by_identity.get(identity)
        if existing is None:
            continue
        mapped.append((candidate, score, keyword, existing))
    return mapped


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

    repeat_for_diverse = [
        (candidate, score, keyword)
        for candidate, score, keyword, _existing in repeat_pool
    ]
    selected_repeat_3, _repeat_rejected = select_diverse(
        repeat_for_diverse,
        config.diversity,
        publish.max_repeat_refreshes,
    )
    selected_repeat = _map_repeat_selection(selected_repeat_3, repeat_pool)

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
