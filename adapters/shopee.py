"""Shopee Open API adapter."""

from __future__ import annotations

import hashlib
import re
import time
from urllib.parse import urlparse

import httpx

from adapters.base import BaseMarketplaceAdapter
from adapters.url_resolver import extract_shopee_item_id
from config import Settings
from core.models import DealData, SourceType
from core.monitor import LogLevel, event_bus


class ShopeeAdapter(BaseMarketplaceAdapter):
    name = "shopee"
    domains = ("shopee.com.br", "shope.ee", "br.shp.ee", "s.shopee.com.br")

    API_BASE = "https://open-api.affiliate.shopee.com.br/graphql"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def can_handle(self, url: str) -> bool:
        return self._domain_matches(url)

    _PRODUCT_QUERY = """
    query ProductOffer($itemId: Int64!) {
      productOfferV2(itemId: $itemId) {
        nodes {
          itemId
          productName
          priceMin
          priceMax
          imageUrl
          productLink
          offerLink
          commissionRate
          sales
          ratingStar
          shopId
          shopName
        }
      }
    }
    """

    _SHORT_LINK_MUTATION = """
    mutation GenerateShortLink($originUrl: String!) {
      generateShortLink(input: {originUrl: $originUrl}) {
        shortLink
      }
    }
    """

    async def get_deal_info(self, url: str) -> DealData:
        event_bus.log(f"Fetching Shopee deal: {url}", source="shopee")

        if not self._credentials_configured():
            event_bus.log(
                "Shopee API credentials missing",
                level=LogLevel.WARNING,
                source="shopee",
            )
            return self._fallback_deal(url)

        item_id = self._extract_item_id(url)
        payload = {"query": self._PRODUCT_QUERY, "variables": {"itemId": item_id}}
        headers = self._auth_headers(payload)

        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(self.API_BASE, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()

        nodes = data.get("data", {}).get("productOfferV2", {}).get("nodes") or []
        offer = nodes[0] if nodes else {}

        price_str = offer.get("priceMin") or offer.get("priceMax") or "0"
        try:
            price = float(price_str)
        except (ValueError, TypeError):
            price = 0.0

        product_link = offer.get("productLink") or url
        affiliate_url = offer.get("offerLink") or await self._generate_short_link(product_link)

        return DealData(
            title=offer.get("productName") or "Produto Shopee",
            price=price,
            image_url=offer.get("imageUrl"),
            affiliate_url=affiliate_url,
            source_url=url,
            marketplace=self.name,
            source_type=SourceType.API,
        )

    async def resolve(self, url: str) -> DealData:
        return await self.get_deal_info(url)

    async def generate_affiliate_link(self, url: str) -> str:
        if not self._credentials_configured():
            return url
        deal = await self.get_deal_info(url)
        return deal.affiliate_url

    async def _generate_short_link(self, origin_url: str) -> str:
        payload = {
            "query": self._SHORT_LINK_MUTATION,
            "variables": {"originUrl": origin_url},
        }
        headers = self._auth_headers(payload)

        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(self.API_BASE, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()

        short_link = (
            data.get("data", {}).get("generateShortLink", {}).get("shortLink")
        )
        return short_link or origin_url

    def _credentials_configured(self) -> bool:
        return bool(
            self.settings.shopee_app_id
            and self.settings.shopee_app_secret.get_secret_value()
        )

    def _auth_headers(self, payload: dict) -> dict[str, str]:
        timestamp = str(int(time.time()))
        body = httpx.Request("POST", self.API_BASE, json=payload).content.decode()
        secret = self.settings.shopee_app_secret.get_secret_value()
        sign_payload = f"{self.settings.shopee_app_id}{timestamp}{body}{secret}"
        signature = hashlib.sha256(sign_payload.encode()).hexdigest()
        return {
            "Content-Type": "application/json",
            "Authorization": (
                f"SHA256 Credential={self.settings.shopee_app_id}, "
                f"Signature={signature}, Timestamp={timestamp}"
            ),
        }

    def _extract_item_id(self, url: str) -> str:
        item_id = extract_shopee_item_id(url)
        if item_id:
            return item_id
        raise ValueError(f"Cannot extract Shopee item ID from URL: {url}")

    def _fallback_deal(self, url: str) -> DealData:
        host = urlparse(url).netloc
        return DealData(
            title=f"Oferta Shopee ({host})",
            price=0.0,
            affiliate_url=url,
            source_url=url,
            marketplace=self.name,
            source_type=SourceType.SCRAPER_NEEDS_AUTH,
            available=True,
        )
