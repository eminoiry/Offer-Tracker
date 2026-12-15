"""Tests for core/site_sync.py and router integration."""

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from pydantic import SecretStr

from config import Settings
from core.models import DealData, SourceType
from core.router import AffiliateRouter
from core.site_sync import sync_offer_lp_to_site, sync_offer_to_site
from core.site_publish import publish_offer_to_site, refresh_offer_on_site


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
        "published_to_site": False,
        "published_at": None,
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
    assert call_kwargs["json"]["list_on_homepage"] is False
    assert call_kwargs["headers"]["Authorization"] == "Bearer test-sync-token"


@pytest.mark.asyncio
async def test_sync_lp_wrapper_sends_list_on_homepage_false():
    response = MagicMock(status_code=200)
    mock_client = _mock_http_client(response)

    with (
        patch("core.site_sync.get_settings", return_value=_sync_settings()),
        patch("httpx.AsyncClient", return_value=mock_client),
    ):
        result = await sync_offer_lp_to_site(_sample_offer_dict())

    assert result is True
    call_kwargs = mock_client.post.await_args.kwargs
    assert call_kwargs["json"]["list_on_homepage"] is False


@pytest.mark.asyncio
async def test_sync_with_list_on_homepage_true():
    response = MagicMock(status_code=200)
    mock_client = _mock_http_client(response)

    with (
        patch("core.site_sync.get_settings", return_value=_sync_settings()),
        patch("httpx.AsyncClient", return_value=mock_client),
    ):
        result = await sync_offer_to_site(_sample_offer_dict(), list_on_homepage=True)

    assert result is True
    call_kwargs = mock_client.post.await_args.kwargs
    assert call_kwargs["json"]["list_on_homepage"] is True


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
async def test_router_resolve_syncs_lp_only(tmp_path):
    """resolve() persists locally and syncs LP without listing on homepage."""
    import core.db as db_mod

    db_mod.DB_PATH = tmp_path / "router_lp_sync.db"
    db_mod._engine = None
    db_mod._SessionLocal = None
    db_mod.init_db()

    deal = DealData(
        title="Router LP Sync Test",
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
    lp_sync_mock = AsyncMock(return_value=True)

    with (
        patch("core.router.resolve_redirect", AsyncMock(return_value="https://shopee.com.br/product/1")),
        patch("core.router.clean_affiliate_params", return_value="https://shopee.com.br/product/1"),
        patch("core.router.sync_offer_lp_to_site", lp_sync_mock),
    ):
        result = await router.resolve("https://shopee.com.br/product/1", source="bot")

    assert result.site_synced is True
    assert result.published_to_site is False
    assert result.slug
    lp_sync_mock.assert_awaited_once()
    synced_offer = lp_sync_mock.await_args.args[0]
    assert synced_offer["slug"] == result.slug

    row = db_mod.get_offer_by_id(1)
    assert row is not None
    assert row["source"] == "bot"
    assert row["published_to_site"] is False


@pytest.mark.asyncio
async def test_publish_offer_to_site_success_marks_published(tmp_path):
    import core.db as db_mod
    from core.models import DealData, SourceType

    db_mod.DB_PATH = tmp_path / "publish_ok.db"
    db_mod._engine = None
    db_mod._SessionLocal = None
    db_mod.init_db()

    deal = DealData(
        title="Publish Test",
        price=10.0,
        affiliate_url="https://example.com/affiliate",
        source_url="https://shopee.com.br/p",
        marketplace="shopee",
        source_type=SourceType.API,
    )
    row_id = db_mod.insert_offer(deal, source="bot")
    assert row_id is not None

    response = MagicMock(status_code=200)
    mock_client = _mock_http_client(response)

    with (
        patch("core.site_sync.get_settings", return_value=_sync_settings()),
        patch("httpx.AsyncClient", return_value=mock_client),
    ):
        ok = await publish_offer_to_site(row_id)

    assert ok is True
    row = db_mod.get_offer_by_id(row_id)
    assert row is not None
    assert row["published_to_site"] is True
    assert row["published_at"] is not None
    call_kwargs = mock_client.post.await_args.kwargs
    assert call_kwargs["json"]["list_on_homepage"] is True


@pytest.mark.asyncio
async def test_publish_offer_to_site_failure_does_not_mark(tmp_path):
    import core.db as db_mod
    from core.models import DealData, SourceType

    db_mod.DB_PATH = tmp_path / "publish_fail.db"
    db_mod._engine = None
    db_mod._SessionLocal = None
    db_mod.init_db()

    deal = DealData(
        title="Publish Fail",
        price=10.0,
        affiliate_url="https://example.com/affiliate",
        source_url="https://shopee.com.br/p",
        marketplace="shopee",
        source_type=SourceType.API,
    )
    row_id = db_mod.insert_offer(deal, source="bot")
    assert row_id is not None

    response = MagicMock(status_code=500)
    mock_client = _mock_http_client(response)

    with (
        patch("core.site_sync.get_settings", return_value=_sync_settings()),
        patch("httpx.AsyncClient", return_value=mock_client),
    ):
        ok = await publish_offer_to_site(row_id)

    assert ok is False
    row = db_mod.get_offer_by_id(row_id)
    assert row is not None
    assert row["published_to_site"] is False
    assert row["published_at"] is None


@pytest.mark.asyncio
async def test_refresh_offer_on_site_removes_stale_slugs(tmp_path):
    import core.db as db_mod
    from core.models import DealData, SourceType

    db_mod.DB_PATH = tmp_path / "refresh_stale.db"
    db_mod._engine = None
    db_mod._SessionLocal = None
    db_mod.init_db()

    item_id = "23297600134"
    shop_id = "1107644568"
    old_deal = DealData(
        title="Old Listing",
        price=10.0,
        affiliate_url="https://example.com/old",
        source_url=f"https://shopee.com.br/product/{shop_id}/{item_id}",
        marketplace="shopee",
        source_type=SourceType.API,
    )
    new_deal = DealData(
        title="Canonical Listing",
        price=12.0,
        affiliate_url="https://example.com/new",
        source_url=f"https://shopee.com.br/product/{shop_id}/{item_id}",
        marketplace="shopee",
        source_type=SourceType.API,
    )
    old_id = db_mod.insert_offer(old_deal, source="scheduler")
    new_id = db_mod.insert_offer(new_deal, source="scheduler")
    db_mod.mark_offer_published(old_id)
    db_mod.mark_offer_published(new_id)
    old_row = db_mod.get_offer_by_id(old_id)
    new_row = db_mod.get_offer_by_id(new_id)

    response = MagicMock(status_code=200)
    mock_client = _mock_http_client(response)

    with (
        patch("core.site_sync.get_settings", return_value=_sync_settings()),
        patch("httpx.AsyncClient", return_value=mock_client),
        patch(
            "core.site_publish.remove_site_offers",
            new=AsyncMock(return_value={"ok": True}),
        ) as remove_mock,
    ):
        ok = await refresh_offer_on_site(new_id)

    assert ok is True
    remove_mock.assert_awaited_once_with(
        [old_row["slug"]],
        remove_from_homepage=True,
        remove_lp=True,
    )


@pytest.mark.asyncio
async def test_refresh_offer_on_site_syncs_when_already_published(tmp_path):
    import core.db as db_mod
    from core.models import DealData, SourceType

    db_mod.DB_PATH = tmp_path / "refresh_ok.db"
    db_mod._engine = None
    db_mod._SessionLocal = None
    db_mod.init_db()

    deal = DealData(
        title="Refresh Test",
        price=10.0,
        affiliate_url="https://example.com/affiliate",
        source_url="https://shopee.com.br/p",
        marketplace="shopee",
        source_type=SourceType.API,
    )
    row_id = db_mod.insert_offer(deal, source="bot")
    assert row_id is not None
    db_mod.mark_offer_published(row_id)
    before = db_mod.get_offer_by_id(row_id)["published_at"]

    response = MagicMock(status_code=200)
    mock_client = _mock_http_client(response)

    with (
        patch("core.site_sync.get_settings", return_value=_sync_settings()),
        patch("httpx.AsyncClient", return_value=mock_client),
    ):
        ok = await refresh_offer_on_site(row_id)

    assert ok is True
    mock_client.post.assert_awaited_once()
    call_kwargs = mock_client.post.await_args.kwargs
    assert call_kwargs["json"]["list_on_homepage"] is True
    after = db_mod.get_offer_by_id(row_id)["published_at"]
    assert after >= before


@pytest.mark.asyncio
async def test_publish_offer_to_site_idempotent_skips_http(tmp_path):
    import core.db as db_mod
    from core.models import DealData, SourceType

    db_mod.DB_PATH = tmp_path / "publish_idempotent.db"
    db_mod._engine = None
    db_mod._SessionLocal = None
    db_mod.init_db()

    deal = DealData(
        title="Already Published",
        price=10.0,
        affiliate_url="https://example.com/affiliate",
        source_url="https://shopee.com.br/p",
        marketplace="shopee",
        source_type=SourceType.API,
    )
    row_id = db_mod.insert_offer(deal, source="bot")
    assert row_id is not None
    db_mod.mark_offer_published(row_id)

    with patch("httpx.AsyncClient") as mock_client_cls:
        ok = await publish_offer_to_site(row_id)

    assert ok is True
    mock_client_cls.assert_not_called()


@pytest.mark.asyncio
async def test_sync_rejected_logs_status_and_returns_false():
    response = MagicMock(status_code=401, text="Unauthorized")
    mock_client = _mock_http_client(response)

    with (
        patch("core.site_sync.get_settings", return_value=_sync_settings()),
        patch("httpx.AsyncClient", return_value=mock_client),
        patch("core.site_sync.event_bus") as bus,
    ):
        assert await sync_offer_to_site(_sample_offer_dict()) is False

    assert "HTTP 401" in bus.log.call_args.args[0]


@pytest.mark.asyncio
async def test_sync_posts_one_at_a_time():
    import asyncio

    running = 0
    peak = 0

    async def slow_post(*args, **kwargs):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.02)
        running -= 1
        return MagicMock(status_code=200)

    mock_client = _mock_http_client(post_side_effect=slow_post)
    with (
        patch("core.site_sync.get_settings", return_value=_sync_settings()),
        patch("httpx.AsyncClient", return_value=mock_client),
    ):
        await asyncio.gather(
            sync_offer_to_site(_sample_offer_dict()),
            sync_offer_to_site(_sample_offer_dict()),
        )

    assert peak == 1
