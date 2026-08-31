"""Tests for core/site_sync.py and router integration."""

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from pydantic import SecretStr

from config import Settings
from core.models import DealData, SourceType
from core.router import AffiliateRouter
from core.site_sync import sync_offer_to_site


def _sample_offer_dict() -> dict:
    return {
        "slug": "produto-teste-abc123",
        "marketplace": "shopee",
        "title": "Produto Teste",
        "price": 99.9,
        "original_price": 120.0,
        "discount_percent": 16.7,
        "image_url": "https://example.com/img.jpg",
        "affiliate_url": "https://example.com/affiliate",
        "source_url": "https://example.com/product",
        "source": "bot",
        "created_at": "2026-08-31T12:00:00Z",
    }


def _sync_settings() -> Settings:
    return Settings(
        site_sync_url="https://example.pages.dev/api/offers",
        site_sync_token=SecretStr("test-sync-token"),
    )


def _mock_http_client(response: MagicMock | None = None, post_side_effect=None):
    mock_client = AsyncMock()
    if post_side_effect is not None:
        mock_client.post = AsyncMock(side_effect=post_side_effect)
    else:
        mock_client.post = AsyncMock(return_value=response)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)
    return mock_client


@pytest.mark.asyncio
async def test_sync_success_returns_true():
    response = MagicMock(status_code=200)
    mock_client = _mock_http_client(response)

    with (
        patch("core.site_sync.get_settings", return_value=_sync_settings()),
        patch("httpx.AsyncClient", return_value=mock_client),
    ):
        result = await sync_offer_to_site(_sample_offer_dict())

    assert result is True
    mock_client.post.assert_awaited_once()
    call_kwargs = mock_client.post.await_args.kwargs
    assert call_kwargs["json"]["affiliate_url"] == "https://example.com/affiliate"
    assert call_kwargs["json"]["slug"] == "produto-teste-abc123"
    assert call_kwargs["headers"]["Authorization"] == "Bearer test-sync-token"


@pytest.mark.asyncio
async def test_sync_timeout_returns_false_without_raising():
    mock_client = _mock_http_client(post_side_effect=httpx.TimeoutException("timed out"))

    with (
        patch("core.site_sync.get_settings", return_value=_sync_settings()),
        patch("httpx.AsyncClient", return_value=mock_client),
    ):
        result = await sync_offer_to_site(_sample_offer_dict())

    assert result is False


@pytest.mark.asyncio
async def test_sync_401_returns_false():
    response = MagicMock(status_code=401)
    mock_client = _mock_http_client(response)

    with (
        patch("core.site_sync.get_settings", return_value=_sync_settings()),
        patch("httpx.AsyncClient", return_value=mock_client),
    ):
        result = await sync_offer_to_site(_sample_offer_dict())

    assert result is False


@pytest.mark.asyncio
async def test_sync_500_returns_false():
    response = MagicMock(status_code=500)
    mock_client = _mock_http_client(response)

    with (
        patch("core.site_sync.get_settings", return_value=_sync_settings()),
        patch("httpx.AsyncClient", return_value=mock_client),
    ):
        result = await sync_offer_to_site(_sample_offer_dict())

    assert result is False


@pytest.mark.asyncio
async def test_sync_skipped_when_not_configured():
    settings = Settings(site_sync_url="", site_sync_token=SecretStr(""))

    with (
        patch("core.site_sync.get_settings", return_value=settings),
        patch("httpx.AsyncClient") as mock_client_cls,
    ):
        result = await sync_offer_to_site(_sample_offer_dict())

    assert result is False
    mock_client_cls.assert_not_called()


@pytest.mark.asyncio
async def test_router_resolve_triggers_site_sync(tmp_path):
    """Resolved offer should call sync with persisted row payload."""
    import core.db as db_mod

    db_mod.DB_PATH = tmp_path / "router_sync.db"
    db_mod._engine = None
    db_mod._SessionLocal = None
    db_mod.init_db()

    deal = DealData(
        title="Router Sync Test",
        price=49.9,
        affiliate_url="https://example.com/affiliate",
        source_url="https://shopee.com.br/product/1",
        marketplace="shopee",
        source_type=SourceType.API,
    )
    mock_adapter = MagicMock()
    mock_adapter.name = "shopee"
    mock_adapter.can_handle = MagicMock(return_value=True)
    mock_adapter.resolve = AsyncMock(return_value=deal)

    router = AffiliateRouter([mock_adapter])
    sync_mock = AsyncMock(return_value=True)

    with (
        patch("core.router.resolve_redirect", AsyncMock(return_value="https://shopee.com.br/product/1")),
        patch("core.router.clean_affiliate_params", return_value="https://shopee.com.br/product/1"),
        patch("core.router.sync_offer_to_site", sync_mock),
    ):
        result = await router.resolve("https://shopee.com.br/product/1")

    assert result.site_synced is True
    sync_mock.assert_awaited_once()
    synced_offer = sync_mock.await_args.args[0]
    assert synced_offer["title"] == "Router Sync Test"
    assert synced_offer["affiliate_url"] == "https://example.com/affiliate"
    assert synced_offer["slug"]
    assert synced_offer["source"] == "bot"
