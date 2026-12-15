"""Read and remove offers from the public Cloudflare Pages KV via sync API."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Literal

import httpx

from config import get_settings
from core.monitor import LogLevel, event_bus

logger = logging.getLogger(__name__)

SYNC_TIMEOUT_SECONDS = 10.0
KV_LIST_RETRY_BACKOFF_SECONDS = 2.0

# Um POST por vez ao site (publicar e remover): o site faz "ler lista, mexer, gravar"
# no KV sem transação, então dois POSTs juntos podem apagar a oferta um do outro.
site_write_lock = asyncio.Lock()

SiteKvError = Literal["config", "timeout", "network", "http", "unauthorized", "invalid"]


@dataclass(frozen=True)
class SiteKvListResult:
    offers: list[dict]
    error: SiteKvError | None = None
    http_status: int | None = None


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


def _list_timeout_seconds() -> float:
    return get_settings().site_kv_timeout_seconds


async def _fetch_site_offers_once(list_url: str, token: str) -> SiteKvListResult:
    timeout = _list_timeout_seconds()
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(list_url, headers=_auth_headers(token))
    except httpx.TimeoutException:
        return SiteKvListResult(offers=[], error="timeout")
    except httpx.HTTPError as exc:
        logger.warning("Site KV list HTTP error: %s", exc)
        return SiteKvListResult(offers=[], error="network")
    except Exception:
        logger.exception("Unexpected site KV list error")
        return SiteKvListResult(offers=[], error="invalid")

    if response.status_code in (401, 403):
        return SiteKvListResult(
            offers=[],
            error="unauthorized",
            http_status=response.status_code,
        )

    if response.status_code != 200:
        return SiteKvListResult(
            offers=[],
            error="http",
            http_status=response.status_code,
        )

    try:
        data = response.json()
        offers = data.get("offers")
        if not isinstance(offers, list):
            return SiteKvListResult(offers=[], error="invalid")
        return SiteKvListResult(offers=offers)
    except Exception:
        logger.exception("Site KV list invalid JSON")
        return SiteKvListResult(offers=[], error="invalid")


async def fetch_site_offers() -> SiteKvListResult:
    """GET /api/offers from Cloudflare Pages."""
    cfg = _sync_configured()
    if cfg is None:
        return SiteKvListResult(offers=[], error="config")
    list_url, _, token = cfg

    result = await _fetch_site_offers_once(list_url, token)
    if result.error != "timeout":
        if result.error is not None:
            _log_list_failure(result)
        return result

    event_bus.log("Site KV list timed out", level=LogLevel.WARNING, source="site_kv")
    await asyncio.sleep(KV_LIST_RETRY_BACKOFF_SECONDS)

    retry = await _fetch_site_offers_once(list_url, token)
    if retry.error == "timeout":
        event_bus.log("Site KV list timed out", level=LogLevel.WARNING, source="site_kv")
    elif retry.error is not None:
        _log_list_failure(retry)
    return retry


def _log_list_failure(result: SiteKvListResult) -> None:
    if result.error == "network":
        event_bus.log("Site KV list network error", level=LogLevel.WARNING, source="site_kv")
    elif result.error == "unauthorized":
        event_bus.log(
            f"Site KV list unauthorized: HTTP {result.http_status}",
            level=LogLevel.WARNING,
            source="site_kv",
        )
    elif result.error == "http":
        event_bus.log(
            f"Site KV list failed: HTTP {result.http_status}",
            level=LogLevel.WARNING,
            source="site_kv",
        )
    else:
        event_bus.log("Site KV list failed", level=LogLevel.WARNING, source="site_kv")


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
        async with site_write_lock, httpx.AsyncClient(timeout=SYNC_TIMEOUT_SECONDS) as client:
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
