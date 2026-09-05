"""Tests for AffiliateRouter."""

import pytest

from adapters.mercadolivre import MercadoLivreAdapter
from adapters.shopee import ShopeeAdapter
from config import Settings
from core.router import AffiliateRouter


@pytest.fixture
def settings():
    return Settings()


@pytest.fixture
def router(settings):
    adapters = [ShopeeAdapter(settings), MercadoLivreAdapter(settings)]
    return AffiliateRouter(adapters)


class TestFindAdapter:
    def test_shopee_url(self, router):
        adapter = router.find_adapter("https://shopee.com.br/product/123/456")
        assert isinstance(adapter, ShopeeAdapter)

    def test_shopee_short_url(self, router):
        adapter = router.find_adapter("https://shope.ee/abc123")
        assert isinstance(adapter, ShopeeAdapter)

    def test_shopee_br_short_url(self, router):
        adapter = router.find_adapter("https://br.shp.ee/abc123")
        assert isinstance(adapter, ShopeeAdapter)

    def test_shopee_s_short_url(self, router):
        adapter = router.find_adapter("https://s.shopee.com.br/abc123")
        assert isinstance(adapter, ShopeeAdapter)

    def test_ml_url(self, router):
        adapter = router.find_adapter("https://www.mercadolivre.com.br/produto/p/MLB123")
        assert isinstance(adapter, MercadoLivreAdapter)

    def test_ml_subdomain_url(self, router):
        adapter = router.find_adapter("https://produto.mercadolivre.com.br/MLB-123")
        assert isinstance(adapter, MercadoLivreAdapter)

    def test_invalid_url(self, router):
        adapter = router.find_adapter("https://amazon.com.br/produto/123")
        assert adapter is None

    def test_random_url(self, router):
        adapter = router.find_adapter("https://google.com")
        assert adapter is None


class TestResolveSharedCart:
    @pytest.mark.asyncio
    async def test_persists_and_syncs_each_deal(self, router):
        from unittest.mock import AsyncMock, patch

        from core.models import DealData, SourceType

        cart_url = (
            "https://www.mercadolivre.com.br/gz/cart/v2/shared-cart?key=abc123"
        )
        deals = [
            DealData(
                title="Produto A",
                price=10.0,
                affiliate_url="https://meli.la/a",
                source_url="https://www.mercadolivre.com.br/p/MLB111",
                marketplace="mercadolivre",
                source_type=SourceType.SCRAPER,
            ),
            DealData(
                title="Produto B",
                price=20.0,
                affiliate_url="https://meli.la/b",
                source_url="https://www.mercadolivre.com.br/p/MLB222",
                marketplace="mercadolivre",
                source_type=SourceType.SCRAPER,
            ),
        ]

        ml_adapter = router.find_adapter(cart_url)
        assert isinstance(ml_adapter, MercadoLivreAdapter)

        with (
            patch.object(
                ml_adapter,
                "get_deals_from_shared_cart",
                new_callable=AsyncMock,
                return_value=deals,
            ),
            patch("core.router.insert_offer", side_effect=[1, 2]) as mock_insert,
            patch(
                "core.router.get_offer_by_id",
                side_effect=[
                    {"slug": "produto-a-aaa", "published_to_site": False},
                    {"slug": "produto-b-bbb", "published_to_site": False},
                ],
            ),
            patch(
                "core.router.sync_offer_lp_to_site",
                new_callable=AsyncMock,
                return_value=True,
            ) as mock_sync,
        ):
            result = await router.resolve_shared_cart(cart_url, source="bot")

        assert len(result) == 2
        assert mock_insert.call_count == 2
        mock_insert.assert_any_call(deals[0], source="bot")
        mock_insert.assert_any_call(deals[1], source="bot")
        assert mock_sync.await_count == 2
        assert result[0].slug == "produto-a-aaa"
        assert result[1].slug == "produto-b-bbb"
        assert result[0].site_synced is True
        assert result[1].site_synced is True

    @pytest.mark.asyncio
    async def test_rejects_non_cart_url(self, router):
        with pytest.raises(ValueError, match="Not a shared cart URL"):
            await router.resolve_shared_cart(
                "https://www.mercadolivre.com.br/produto/p/MLB123"
            )
