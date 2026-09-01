"""Publish offers from SQLite to the public site (KV) after admin or scheduler approval."""

from __future__ import annotations

import logging

from core.db import get_offer_by_id, mark_offer_published
from core.monitor import LogLevel, event_bus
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
