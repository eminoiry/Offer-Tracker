"""Tests for Shopee adapter utility methods."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from adapters.shopee import ShopeeAdapter
from config import Settings
from pydantic import SecretStr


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


@pytest.fixture
def credentialed_adapter():
    return ShopeeAdapter(
        Settings(
            shopee_app_id="test-app-id",
            shopee_app_secret=SecretStr("test-secret"),
        )
    )


class TestDiscountFields:
    def test_with_discount(self):
        original, discount = ShopeeAdapter._discount_fields(99.90, 24)
        assert original == pytest.approx(131.45, abs=0.01)
        assert discount == 24.0

    def test_without_discount(self):
        original, discount = ShopeeAdapter._discount_fields(99.90, 0)
        assert original is None
        assert discount is None

    def test_invalid_rate(self):
        original, discount = ShopeeAdapter._discount_fields(99.90, None)
        assert original is None
        assert discount is None


class TestGetDealInfo:
    @pytest.mark.asyncio
    async def test_populates_original_price_from_discount_rate(self, credentialed_adapter):
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {
            "data": {
                "productOfferV2": {
                    "nodes": [
                        {
                            "productName": "Fone Bluetooth",
                            "priceMin": "99.90",
                            "priceDiscountRate": 24,
                            "imageUrl": "https://example.com/img.jpg",
                            "productLink": "https://shopee.com.br/fone-i.1.111",
                            "offerLink": "https://shope.ee/abc",
                        }
                    ]
                }
            }
        }

        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        url = "https://shopee.com.br/fone-i.1.111"
        with patch("adapters.shopee.httpx.AsyncClient", return_value=mock_client):
            deal = await credentialed_adapter.get_deal_info(url)

        assert deal.price == 99.90
        assert deal.original_price == pytest.approx(131.45, abs=0.01)
        assert deal.discount_percent == 24.0

    @pytest.mark.asyncio
    async def test_no_original_price_when_discount_zero(self, credentialed_adapter):
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {
            "data": {
                "productOfferV2": {
                    "nodes": [
                        {
                            "productName": "Cabo USB",
                            "priceMin": "19.90",
                            "priceDiscountRate": 0,
                            "productLink": "https://shopee.com.br/cabo-i.2.222",
                            "offerLink": "https://shope.ee/def",
                        }
                    ]
                }
            }
        }

        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        url = "https://shopee.com.br/cabo-i.2.222"
        with patch("adapters.shopee.httpx.AsyncClient", return_value=mock_client):
            deal = await credentialed_adapter.get_deal_info(url)

        assert deal.price == 19.90
        assert deal.original_price is None
        assert deal.discount_percent is None


class TestSearchOffers:
    @pytest.mark.asyncio
    async def test_search_returns_nodes(self, credentialed_adapter):
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {
            "data": {
                "productOfferV2": {
                    "nodes": [
                        {
                            "itemId": "111",
                            "productName": "Fone Bluetooth",
                            "commissionRate": "0.08",
                            "priceMin": "99.90",
                            "productLink": "https://shopee.com.br/fone-i.1.111",
                            "offerLink": "https://shope.ee/abc",
                        }
                    ],
                    "pageInfo": {"hasNextPage": False},
                }
            }
        }

        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        with patch("adapters.shopee.httpx.AsyncClient", return_value=mock_client):
            results = await credentialed_adapter.search_offers(
                "fone bluetooth",
                pages=1,
                limit_per_page=10,
            )

        assert len(results) == 1
        assert results[0]["productName"] == "Fone Bluetooth"
        assert results[0]["itemId"] == "111"

    @pytest.mark.asyncio
    async def test_rate_limit_stops_pagination(self, credentialed_adapter):
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {
            "errors": [{"message": "Rate limit exceeded", "extensions": {"code": "10030"}}]
        }

        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        with patch("adapters.shopee.httpx.AsyncClient", return_value=mock_client):
            results = await credentialed_adapter.search_offers(
                "creatina",
                pages=3,
            )

        assert results == []
        assert mock_client.post.await_count == 1

    @pytest.mark.asyncio
    async def test_missing_credentials_returns_empty(self):
        adapter = ShopeeAdapter(
            Settings(shopee_app_id="", shopee_app_secret=SecretStr(""))
        )
        results = await adapter.search_offers("fone")
        assert results == []

    @pytest.mark.asyncio
    async def test_empty_keyword_raises(self, credentialed_adapter):
        with pytest.raises(ValueError, match="keyword"):
            await credentialed_adapter.search_offers("   ")


class TestDomesticFlags:
    @pytest.mark.asyncio
    async def test_fetch_domestic_flags_from_pdp(self, credentialed_adapter):
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {
            "data": {
                "item": {
                    "cb_option": 0,
                    "shop_location": "São Paulo",
                }
            }
        }

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        with patch("adapters.shopee.httpx.AsyncClient", return_value=mock_client):
            flags = await credentialed_adapter.fetch_domestic_flags("10", "20")

        assert flags is not None
        assert flags.cb_option == 0
        assert flags.shop_location == "São Paulo"
        assert flags.source == "v4_pdp"

    @pytest.mark.asyncio
    async def test_fetch_domestic_flags_cb_one(self, credentialed_adapter):
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {
            "data": {
                "cb_option": 1,
                "shop_location": "Overseas",
            }
        }

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        with patch("adapters.shopee.httpx.AsyncClient", return_value=mock_client):
            flags = await credentialed_adapter.fetch_domestic_flags("10", "20")

        assert flags is not None
        assert flags.cb_option == 1
        assert flags.source == "v4_pdp"

    @pytest.mark.asyncio
    async def test_enrich_candidates_domestic_attaches_fields(self, credentialed_adapter):
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {
            "data": {"item": {"cb_option": 0, "shop_location": "Paraná"}}
        }

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        candidates = [
            {
                "shopId": "5",
                "itemId": "9",
                "productLink": "https://shopee.com.br/p-i.5.9",
                "productName": "Fone",
            }
        ]

        with (
            patch("adapters.shopee.httpx.AsyncClient", return_value=mock_client),
            patch("adapters.shopee.asyncio.sleep", new=AsyncMock()),
        ):
            enriched = await credentialed_adapter.enrich_candidates_domestic(
                candidates,
                delay_sec=0,
            )

        assert enriched[0]["cb_option"] == 0
        assert enriched[0]["shop_location"] == "Paraná"
