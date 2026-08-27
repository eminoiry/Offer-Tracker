"""Tests for Shopee adapter utility methods."""

import pytest

from adapters.shopee import ShopeeAdapter
from config import Settings


@pytest.fixture
def adapter():
    return ShopeeAdapter(Settings())


class TestExtractItemId:
    def test_standard_url(self, adapter):
        url = "https://shopee.com.br/Product-Name-i.12345.67890"
        assert adapter._extract_item_id(url) == "67890"

    def test_item_id_param(self, adapter):
        url = "https://shopee.com.br/product?itemid=99999"
        assert adapter._extract_item_id(url) == "99999"

    def test_short_url_format(self, adapter):
        url = "https://shope.ee/abc123"
        with pytest.raises(ValueError, match="Cannot extract"):
            adapter._extract_item_id(url)

    def test_invalid_url(self, adapter):
        url = "https://example.com/no-id-here"
        with pytest.raises(ValueError, match="Cannot extract"):
            adapter._extract_item_id(url)


class TestDomainMatching:
    def test_shopee_com_br(self, adapter):
        assert adapter.can_handle("https://shopee.com.br/product/123/456")

    def test_shopee_ee(self, adapter):
        assert adapter.can_handle("https://shope.ee/abc123")

    def test_mercadolivre_not_shopee(self, adapter):
        assert not adapter.can_handle("https://www.mercadolivre.com.br/produto")

    def test_amazon_not_shopee(self, adapter):
        assert not adapter.can_handle("https://www.amazon.com.br/produto")
