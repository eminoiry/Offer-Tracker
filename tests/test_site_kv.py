"""Tests for core/site_kv.py."""

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from pydantic import SecretStr

from config import Settings
from core.site_kv import fetch_site_offers, remove_site_offers


def _sync_settings() -> Settings:
    return Settings(
        site_sync_url="https://example.pages.dev/api/offers",
        site_sync_token=SecretStr("test-sync-token"),
    )


def _mock_http_client(get_response=None, post_response=None, get_side_effect=None, post_side_effect=None):
    mock_client = AsyncMock()
    if get_side_effect is not None:
        mock_client.get = AsyncMock(side_effect=get_side_effect)
    else:
        mock_client.get = AsyncMock(return_value=get_response)
    if post_side_effect is not None:
        mock_client.post = AsyncMock(side_effect=post_side_effect)
    else:
        mock_client.post = AsyncMock(return_value=post_response)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)
    return mock_client


@pytest.mark.asyncio
async def test_fetch_site_offers_success():
    response = MagicMock(status_code=200)
    response.json = MagicMock(
        return_value={
            "offers": [
                {
                    "slug": "prod-a",
                    "title": "Prod A",
                    "on_homepage": True,
                    "has_lp": True,
                }
            ]
        }
    )
    mock_client = _mock_http_client(get_response=response)

    with (
        patch("core.site_kv.get_settings", return_value=_sync_settings()),
        patch("httpx.AsyncClient", return_value=mock_client),
    ):
        offers = await fetch_site_offers()

    assert offers is not None
    assert len(offers) == 1
    assert offers[0]["slug"] == "prod-a"
    mock_client.get.assert_awaited_once()
    call_kwargs = mock_client.get.await_args.kwargs
    assert call_kwargs["headers"]["Authorization"] == "Bearer test-sync-token"


@pytest.mark.asyncio
async def test_fetch_site_offers_timeout_returns_none():
    mock_client = _mock_http_client(get_side_effect=httpx.TimeoutException("timed out"))

    with (
        patch("core.site_kv.get_settings", return_value=_sync_settings()),
        patch("httpx.AsyncClient", return_value=mock_client),
    ):
        offers = await fetch_site_offers()

    assert offers is None


@pytest.mark.asyncio
async def test_remove_site_offers_success():
    response = MagicMock(status_code=200)
    response.json = MagicMock(
        return_value={
            "ok": True,
            "removed": {"homepage": ["prod-a"], "lp": []},
        }
    )
    mock_client = _mock_http_client(post_response=response)

    with (
        patch("core.site_kv.get_settings", return_value=_sync_settings()),
        patch("httpx.AsyncClient", return_value=mock_client),
    ):
        result = await remove_site_offers(
            ["prod-a"],
            remove_from_homepage=True,
            remove_lp=False,
        )

    assert result is not None
    assert result["ok"] is True
    call_kwargs = mock_client.post.await_args.kwargs
    assert call_kwargs["json"]["slugs"] == ["prod-a"]
    assert call_kwargs["json"]["remove_from_homepage"] is True
    assert call_kwargs["json"]["remove_lp"] is False
    post_url = mock_client.post.await_args.args[0]
    assert post_url.endswith("/remove")


@pytest.mark.asyncio
async def test_fetch_skipped_when_not_configured():
    settings = Settings(site_sync_url="", site_sync_token=SecretStr(""))

    with (
        patch("core.site_kv.get_settings", return_value=settings),
        patch("httpx.AsyncClient") as mock_client_cls,
    ):
        offers = await fetch_site_offers()

    assert offers is None
    mock_client_cls.assert_not_called()
