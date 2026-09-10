"""Publish offers from SQLite to the public site (KV) after admin or scheduler approval."""

from __future__ import annotations

import logging

from adapters.url_resolver import extract_shopee_item_id
from core.db import (
    get_offer_by_id,
    list_published_slugs_by_shopee_item,
    mark_offer_published,
    touch_offer_published_at,
)
from core.monitor import LogLevel, event_bus
from core.site_kv import remove_site_offers
from core.site_sync import sync_offer_to_site

logger = logging.getLogger(__name__)


async def publish_offer_to_site(offer_id: int) -> bool:
    """Sync offer to Cloudflare KV and mark published in SQLite.

    Idempotent: if already published_to_site, returns True without HTTP.
    """
    offer_row = get_offer_by_id(offer_id)
    if offer_row is None:
        event_bus.log(
            f"Publish skipped: offer id={offer_id} not found",
            level=LogLevel.WARNING,
            source="site_publish",
        )
        return False

    if offer_row.get("published_to_site"):
        event_bus.log(
            f"Offer already published: id={offer_id} slug={offer_row['slug']}",
            source="site_publish",
        )
        return True

    synced = await sync_offer_to_site(offer_row, list_on_homepage=True)
    if not synced:
        event_bus.log(
            f"Failed to publish offer to grade id={offer_id} slug={offer_row['slug']}",
            level=LogLevel.WARNING,
            source="site_publish",
        )
        return False

    if not mark_offer_published(offer_id):
        logger.warning(
            "Site sync succeeded but mark_offer_published failed: id=%s", offer_id
        )
        event_bus.log(
            f"Site sync OK but DB mark failed for id={offer_id}",
            level=LogLevel.WARNING,
            source="site_publish",
        )
        return False

    event_bus.log(
        f"Offer published to site grade: {offer_row['slug']}",
        source="site_publish",
    )
    return True


async def refresh_offer_on_site(offer_id: int) -> bool:
    """Re-sync an already-published offer to KV and bump it to the top of the grade."""
    offer_row = get_offer_by_id(offer_id)
    if offer_row is None:
        event_bus.log(
            f"Refresh skipped: offer id={offer_id} not found",
            level=LogLevel.WARNING,
            source="site_publish",
        )
        return False

    if not offer_row.get("published_to_site"):
        event_bus.log(
            f"Refresh skipped: offer id={offer_id} not published yet",
            level=LogLevel.WARNING,
            source="site_publish",
        )
        return False

    canonical_slug = offer_row["slug"]
    source_url = offer_row.get("source_url") or ""
    item_id = extract_shopee_item_id(source_url)
    if item_id:
        stale_slugs = [
            slug
            for slug in list_published_slugs_by_shopee_item(item_id)
            if slug != canonical_slug
        ]
        if stale_slugs:
            removed = await remove_site_offers(
                stale_slugs,
                remove_from_homepage=True,
                remove_lp=True,
            )
            if removed is None:
                event_bus.log(
                    f"Failed to remove stale slugs for item_id={item_id}: {stale_slugs}",
                    level=LogLevel.WARNING,
                    source="site_publish",
                )
                return False
            event_bus.log(
                f"Removed stale slugs for item_id={item_id}: {stale_slugs}",
                source="site_publish",
            )

    synced = await sync_offer_to_site(offer_row, list_on_homepage=True)
    if not synced:
        event_bus.log(
            f"Failed to refresh offer on grade id={offer_id} slug={offer_row['slug']}",
            level=LogLevel.WARNING,
            source="site_publish",
        )
        return False

    if not touch_offer_published_at(offer_id):
        logger.warning("Site sync OK but touch published_at failed: id=%s", offer_id)
        event_bus.log(
            f"Site refresh OK but published_at bump failed for id={offer_id}",
            level=LogLevel.WARNING,
            source="site_publish",
        )
        return False

    event_bus.log(
        f"Offer refreshed on site grade: {offer_row['slug']}",
        source="site_publish",
    )
    return True
