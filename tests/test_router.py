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
