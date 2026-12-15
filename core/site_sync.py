"""Sync offers from SQLite to the public Cloudflare Pages site (POST /api/offers)."""

from __future__ import annotations

import logging

import httpx

from config import get_settings
from core.monitor import LogLevel, event_bus
from core.site_kv import site_write_lock

logger = logging.getLogger(__name__)

SYNC_TIMEOUT_SECONDS = 5.0


def _build_payload(offer: dict) -> dict:
    payload = {
        "slug": offer["slug"],
        "marketplace": offer["marketplace"],
        "title": offer["title"],
        "price": offer["price"],
        "image_url": offer.get("image_url") or "",
        "affiliate_url": offer["affiliate_url"],
        "source": offer["source"],
        "created_at": offer["created_at"],
    }
    if offer.get("original_price") is not None:
        payload["original_price"] = offer["original_price"]
    if offer.get("discount_percent") is not None:
        payload["discount_percent"] = offer["discount_percent"]
    if offer.get("source_url"):
        payload["source_url"] = offer["source_url"]
    return payload


async def sync_offer_to_site(offer: dict, *, list_on_homepage: bool = False) -> bool:
    """POST offer payload to Cloudflare Pages. Best-effort; never raises to caller.

    Always writes the individual LP (offer:slug). Updates offers:recent only when
    list_on_homepage is True.
    """
    settings = get_settings()
    url = (settings.site_sync_url or "").strip()
    token = settings.site_sync_token.get_secret_value().strip()

    if not url or not token:
        event_bus.log(
            "Site sync skipped: SITE_SYNC_URL or SITE_SYNC_TOKEN not configured",
            level=LogLevel.WARNING,
            source="site_sync",
        )
        return False

    payload = _build_payload(offer)
    payload["list_on_homepage"] = list_on_homepage

    try:
        async with site_write_lock, httpx.AsyncClient(timeout=SYNC_TIMEOUT_SECONDS) as client:
            response = await client.post(
                url,
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.TimeoutException:
        event_bus.log(
            f"Site sync timed out for slug={payload['slug']}",
            level=LogLevel.WARNING,
            source="site_sync",
        )
        return False
    except httpx.HTTPError as exc:
        logger.warning("Site sync HTTP error for slug=%s: %s", payload["slug"], exc)
        event_bus.log(
            f"Site sync network error for slug={payload['slug']}",
            level=LogLevel.WARNING,
            source="site_sync",
        )
        return False
    except Exception:
        logger.exception("Unexpected site sync error for slug=%s", payload["slug"])
        event_bus.log(
            f"Site sync failed for slug={payload['slug']}",
            level=LogLevel.WARNING,
            source="site_sync",
        )
        return False

    if response.status_code == 200:
        where = "LP + grade" if list_on_homepage else "LP only"
        event_bus.log(
            f"Offer synced to site ({where}): {payload['slug']}",
            source="site_sync",
        )
        return True

    # Sem isto a falha aparecia só como "failed to sync" (token errado? campo recusado?).
    logger.warning(
        "Site sync rejected slug=%s: HTTP %s %s",
        payload["slug"],
        response.status_code,
        response.text[:200],
    )
    event_bus.log(
        f"Site sync rejected for slug={payload['slug']}: HTTP {response.status_code}",
        level=LogLevel.WARNING,
        source="site_sync",
    )
    return False


async def sync_offer_lp_to_site(offer: dict) -> bool:
    """Sync individual LP to KV without listing on the homepage grid."""
    return await sync_offer_to_site(offer, list_on_homepage=False)
