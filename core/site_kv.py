"""Read and remove offers from the public Cloudflare Pages KV via sync API."""

from __future__ import annotations

import logging

import httpx

from config import get_settings
from core.monitor import LogLevel, event_bus

logger = logging.getLogger(__name__)

SYNC_TIMEOUT_SECONDS = 10.0


def _api_urls() -> tuple[str, str]:
    """Return (list_url, remove_url) derived from SITE_SYNC_URL."""
    settings = get_settings()
    list_url = (settings.site_sync_url or "").strip()
    if not list_url:
        return "", ""
    base = list_url.rstrip("/")
    remove_url = f"{base}/remove"
    return list_url, remove_url


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _sync_configured() -> tuple[str, str, str] | None:
    settings = get_settings()
    list_url, remove_url = _api_urls()
    token = settings.site_sync_token.get_secret_value().strip()
    if not list_url or not remove_url or not token:
        event_bus.log(
            "Site KV skipped: SITE_SYNC_URL or SITE_SYNC_TOKEN not configured",
            level=LogLevel.WARNING,
            source="site_kv",
        )
        return None
    return list_url, remove_url, token


async def fetch_site_offers() -> list[dict] | None:
    """GET /api/offers from Cloudflare Pages. Returns None on failure."""
    cfg = _sync_configured()
    if cfg is None:
        return None
    list_url, _, token = cfg

    try:
        async with httpx.AsyncClient(timeout=SYNC_TIMEOUT_SECONDS) as client:
            response = await client.get(list_url, headers=_auth_headers(token))
    except httpx.TimeoutException:
        event_bus.log("Site KV list timed out", level=LogLevel.WARNING, source="site_kv")
        return None
    except httpx.HTTPError as exc:
        logger.warning("Site KV list HTTP error: %s", exc)
        event_bus.log("Site KV list network error", level=LogLevel.WARNING, source="site_kv")
        return None
    except Exception:
        logger.exception("Unexpected site KV list error")
        event_bus.log("Site KV list failed", level=LogLevel.WARNING, source="site_kv")
        return None

    if response.status_code != 200:
        event_bus.log(
            f"Site KV list failed: HTTP {response.status_code}",
            level=LogLevel.WARNING,
            source="site_kv",
        )
        return None

    try:
        data = response.json()
        offers = data.get("offers")
        if not isinstance(offers, list):
            return None
        return offers
    except Exception:
        logger.exception("Site KV list invalid JSON")
        return None


async def remove_site_offers(
    slugs: list[str],
    *,
    remove_from_homepage: bool,
    remove_lp: bool,
) -> dict | None:
    """POST /api/offers/remove. Returns response body dict or None on failure."""
    cfg = _sync_configured()
    if cfg is None:
        return None
    _, remove_url, token = cfg

    if not slugs:
        return None
    if not remove_from_homepage and not remove_lp:
        return None

    payload = {
        "slugs": slugs,
        "remove_from_homepage": remove_from_homepage,
        "remove_lp": remove_lp,
    }

    try:
        async with httpx.AsyncClient(timeout=SYNC_TIMEOUT_SECONDS) as client:
            response = await client.post(
                remove_url,
                json=payload,
                headers=_auth_headers(token),
            )
    except httpx.TimeoutException:
        event_bus.log("Site KV remove timed out", level=LogLevel.WARNING, source="site_kv")
        return None
    except httpx.HTTPError as exc:
        logger.warning("Site KV remove HTTP error: %s", exc)
        event_bus.log("Site KV remove network error", level=LogLevel.WARNING, source="site_kv")
        return None
    except Exception:
        logger.exception("Unexpected site KV remove error")
        event_bus.log("Site KV remove failed", level=LogLevel.WARNING, source="site_kv")
        return None

    if response.status_code != 200:
        event_bus.log(
            f"Site KV remove failed: HTTP {response.status_code}",
            level=LogLevel.WARNING,
            source="site_kv",
        )
        return None

    try:
        return response.json()
    except Exception:
        logger.exception("Site KV remove invalid JSON")
        return None
