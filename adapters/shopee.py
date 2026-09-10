"""Shopee Open API adapter."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

from adapters.base import BaseMarketplaceAdapter
from adapters.url_resolver import extract_shopee_item_id
from config import Settings
from core.models import DealData, SourceType
from core.monitor import LogLevel, event_bus

logger = logging.getLogger(__name__)

SHOPEE_V4_BASE = "https://shopee.com.br/api/v4"
V4_REQUEST_DELAY_SEC = 0.1


@dataclass(frozen=True)
class DomesticFlags:
    """Shipping origin from Shopee public v4 product APIs."""

    cb_option: int | None  # 0=nacional, 1=cross-border
    shop_location: str | None
    source: str  # "v4_pdp" | "v4_item"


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
          priceDiscountRate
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

    _SEARCH_QUERY = """
    query ProductOfferSearch(
      $keyword: String!,
      $sortType: Int,
      $page: Int,
      $limit: Int,
      $isKeySeller: Boolean,
      $isAMSOffer: Boolean
    ) {
      productOfferV2(
        keyword: $keyword,
        sortType: $sortType,
        page: $page,
        limit: $limit,
        isKeySeller: $isKeySeller,
        isAMSOffer: $isAMSOffer
      ) {
        nodes {
          itemId
          productName
          priceMin
          priceMax
          imageUrl
          productLink
          offerLink
          commissionRate
          sellerCommissionRate
          priceDiscountRate
          sales
          ratingStar
          shopId
          shopName
        }
        pageInfo {
          page
          limit
          hasNextPage
        }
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

        original_price, discount_percent = self._discount_fields(
            price, offer.get("priceDiscountRate")
        )

        product_link = offer.get("productLink") or url
        affiliate_url = offer.get("offerLink") or await self._generate_short_link(product_link)

        return DealData(
            title=offer.get("productName") or "Produto Shopee",
            price=price,
            original_price=original_price,
            discount_percent=discount_percent,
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

    async def search_offers(
        self,
        keyword: str,
        *,
        sort_type: int = 5,
        pages: int = 1,
        limit_per_page: int = 50,
        is_key_seller: bool | None = None,
        is_ams_offer: bool | None = None,
    ) -> list[dict]:
        """Search product offers by keyword via productOfferV2."""
        keyword = keyword.strip()
        if not keyword:
            raise ValueError("search keyword cannot be empty")

        if not self._credentials_configured():
            event_bus.log(
                "Shopee API credentials missing — search_offers skipped",
                level=LogLevel.WARNING,
                source="shopee",
            )
            return []

        collected: list[dict] = []
        pages = max(1, pages)
        limit_per_page = max(1, limit_per_page)

        async with httpx.AsyncClient(timeout=20) as client:
            for page in range(1, pages + 1):
                variables: dict = {
                    "keyword": keyword,
                    "sortType": sort_type,
                    "page": page,
                    "limit": limit_per_page,
                }
                if is_key_seller is not None:
                    variables["isKeySeller"] = is_key_seller
                if is_ams_offer is not None:
                    variables["isAMSOffer"] = is_ams_offer

                payload = {"query": self._SEARCH_QUERY, "variables": variables}
                headers = self._auth_headers(payload)

                try:
                    response = await client.post(
                        self.API_BASE, json=payload, headers=headers
                    )
                    response.raise_for_status()
                    data = response.json()
                except httpx.HTTPError as exc:
                    event_bus.log(
                        f"Shopee search HTTP error for keyword={keyword!r}: {exc}",
                        level=LogLevel.ERROR,
                        source="shopee",
                    )
                    break

                if self._response_has_rate_limit(data):
                    event_bus.log(
                        f"Shopee rate limit (10030) on keyword={keyword!r} page={page}",
                        level=LogLevel.WARNING,
                        source="shopee",
                    )
                    await asyncio.sleep(2)
                    break

                nodes = (
                    data.get("data", {})
                    .get("productOfferV2", {})
                    .get("nodes")
                    or []
                )
                collected.extend(nodes)

                page_info = (
                    data.get("data", {}).get("productOfferV2", {}).get("pageInfo") or {}
                )
                if not page_info.get("hasNextPage"):
                    break

        event_bus.log(
            f"Shopee search keyword={keyword!r}: {len(collected)} candidates",
            source="shopee",
        )
        return collected

    async def fetch_domestic_flags(
        self,
        shop_id: str | int,
        item_id: str | int,
        *,
        product_link: str | None = None,
    ) -> DomesticFlags | None:
        """Fetch cb_option and shop_location from Shopee public v4 APIs."""
        shop = str(shop_id).strip()
        item = str(item_id).strip()
        if not shop or not item:
            logger.warning("fetch_domestic_flags: missing shop_id or item_id")
            return None

        referer = product_link or f"https://shopee.com.br/product-i.{shop}.{item}"
        headers = self._v4_headers(referer)

        async with httpx.AsyncClient(timeout=10) as client:
            for source, url in self._v4_endpoints(shop, item):
                try:
                    response = await client.get(url, headers=headers)
                    response.raise_for_status()
                    payload = response.json()
                except httpx.HTTPError as exc:
                    logger.warning(
                        "Shopee v4 %s failed shop=%s item=%s: %s",
                        source,
                        shop,
                        item,
                        exc,
                    )
                    event_bus.log(
                        f"Shopee v4 {source} HTTP error shop={shop} item={item}: {exc}",
                        level=LogLevel.WARNING,
                        source="shopee",
                    )
                    continue
                except ValueError as exc:
                    logger.warning(
                        "Shopee v4 %s invalid JSON shop=%s item=%s: %s",
                        source,
                        shop,
                        item,
                        exc,
                    )
                    continue

                cb_option, shop_location = self._parse_v4_domestic_fields(payload)
                if cb_option is not None or shop_location:
                    return DomesticFlags(
                        cb_option=cb_option,
                        shop_location=shop_location,
                        source=source,
                    )

        logger.warning(
            "fetch_domestic_flags: no cb_option/shop_location shop=%s item=%s",
            shop,
            item,
        )
        event_bus.log(
            f"Shopee v4: no domestic flags for shop={shop} item={item}",
            level=LogLevel.WARNING,
            source="shopee",
        )
        return None

    async def enrich_candidates_domestic(
        self,
        candidates: list[dict[str, Any]],
        *,
        delay_sec: float = V4_REQUEST_DELAY_SEC,
    ) -> list[dict[str, Any]]:
        """Attach cb_option and shop_location to each candidate via v4 APIs."""
        enriched: list[dict[str, Any]] = []
        for candidate in candidates:
            merged = dict(candidate)
            shop_id = str(candidate.get("shopId") or "").strip()
            item_id = str(candidate.get("itemId") or "").strip()
            if shop_id and item_id:
                flags = await self.fetch_domestic_flags(
                    shop_id,
                    item_id,
                    product_link=str(candidate.get("productLink") or "") or None,
                )
                if flags is not None:
                    if flags.cb_option is not None:
                        merged["cb_option"] = flags.cb_option
                    if flags.shop_location:
                        merged["shop_location"] = flags.shop_location
            enriched.append(merged)
            if delay_sec > 0:
                await asyncio.sleep(delay_sec)
        return enriched

    @staticmethod
    def _v4_headers(referer: str) -> dict[str, str]:
        return {
            "Accept": "application/json",
            "Referer": referer,
            "X-API-SOURCE": "pc",
            "X-Requested-With": "XMLHttpRequest",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        }

    @staticmethod
    def _v4_endpoints(shop_id: str, item_id: str) -> list[tuple[str, str]]:
        return [
            (
                "v4_pdp",
                f"{SHOPEE_V4_BASE}/pdp/get_pc?item_id={item_id}&shop_id={shop_id}",
            ),
            (
                "v4_item",
                f"{SHOPEE_V4_BASE}/item/get?itemid={item_id}&shopid={shop_id}",
            ),
        ]

    @staticmethod
    def _parse_v4_domestic_fields(payload: dict[str, Any]) -> tuple[int | None, str | None]:
        """Extract cb_option and shop_location from nested v4 JSON."""
        data = payload.get("data")
        if not isinstance(data, dict):
            return None, None

        item = data.get("item") if isinstance(data.get("item"), dict) else data
        if not isinstance(item, dict):
            return None, None

        cb_raw = item.get("cb_option")
        cb_option: int | None = None
        if cb_raw is not None:
            try:
                cb_option = int(cb_raw)
            except (TypeError, ValueError):
                cb_option = None

        shop_location = item.get("shop_location")
        if shop_location is not None:
            shop_location = str(shop_location).strip() or None
        else:
            shop_location = None

        return cb_option, shop_location

    @staticmethod
    def _response_has_rate_limit(data: dict) -> bool:
        for error in data.get("errors") or []:
            message = str(error.get("message", ""))
            code = str(error.get("extensions", {}).get("code", ""))
            if "10030" in message or "10030" in code or "rate limit" in message.lower():
                return True
        return False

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

    @staticmethod
    def _discount_fields(
        price: float, discount_rate_raw: Any
    ) -> tuple[float | None, float | None]:
        """Derive original_price and discount_percent from Shopee priceDiscountRate."""
        try:
            rate = int(float(discount_rate_raw))
        except (TypeError, ValueError):
            return None, None
        if rate <= 0 or rate >= 100 or price <= 0:
            return None, None
        original_price = round(price / (1 - rate / 100), 2)
        return original_price, float(rate)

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
