"""Mercado Livre scraper adapter — Playwright + authenticated meli.la link generation."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from html import unescape
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse, urljoin

import httpx

from adapters.base import BaseMarketplaceAdapter
from adapters.browser import _USER_AGENT, ml_browser_page
from adapters.url_resolver import clean_affiliate_params
from config import Settings
from core.models import DealData, SourceType
from core.monitor import LogLevel, event_bus

logger = logging.getLogger(__name__)

SESSION_EXPIRY_NOTIFICATION_COOLDOWN = timedelta(minutes=30)
ML_PRODUCT_PATH_RE = re.compile(r"/(?:p|up)/MLB", re.IGNORECASE)
ML_SHARED_CART_PATH_RE = re.compile(r"/gz/cart/.*shared-cart", re.IGNORECASE)
ML_MLB_ID_IN_PATH_RE = re.compile(r"/(?:p|up)/(MLB[^/?#]+)", re.IGNORECASE)
ML_MLB_ID_RE = re.compile(r"MLB\d+", re.IGNORECASE)
ML_CART_QUERY_PARAMS = frozenset(
    {"sid", "pdp_filters", "wid", "tracking_id", "reco_id", "source", "reco_backend"}
)
ML_CREATE_LINK_URL = (
    "https://www.mercadolivre.com.br/affiliate-program/api/v2/affiliates/createLink"
)
HTTP_API_TIMEOUT = 10.0
ML_BLOCKED_URL_PATTERNS = (
    "captcha",
    "account-verification",
    "abuse-captcha",
    "captcha/wall",
)
ML_BLOCKED_TEXT_PATTERNS = (
    "por segurança",
    "complete esta etapa",
    "para continuar, acesse",
    "negative_traffic",
)

_ml_scrape_semaphore: asyncio.Semaphore | None = None
_ml_scrape_semaphore_limit: int | None = None


class SharedCartNotSupportedError(RuntimeError):
    """Raised when automatic shared-cart extraction is disabled."""


def _get_ml_scrape_semaphore(settings: Settings) -> asyncio.Semaphore:
    """Shared semaphore limiting concurrent ML Playwright scrapes."""
    global _ml_scrape_semaphore, _ml_scrape_semaphore_limit
    limit = max(1, settings.max_concurrent_ml_scrapes)
    if _ml_scrape_semaphore is None or _ml_scrape_semaphore_limit != limit:
        _ml_scrape_semaphore = asyncio.Semaphore(limit)
        _ml_scrape_semaphore_limit = limit
    return _ml_scrape_semaphore


class MercadoLivreAdapter(BaseMarketplaceAdapter):
    name = "mercadolivre"
    domains = (
        "mercadolivre.com.br",
        "produto.mercadolivre.com.br",
        "click1.mercadolivre.com.br",
        "meli.la",
    )

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def can_handle(self, url: str) -> bool:
        return self._domain_matches(url)

    async def get_deal_info(self, url: str) -> DealData:
        async with _get_ml_scrape_semaphore(self.settings):
            return await self._get_deal_info_unlocked(url)

    async def get_deals_from_shared_cart(self, url: str) -> list[DealData]:
        """Shared-cart automation is disabled — items live in a JS modal, not static HTML."""
        clean_cart_url = self._clean_ml_scrape_url(url)
        if not self._is_shared_cart_url(clean_cart_url):
            raise ValueError(f"Not a Mercado Livre shared cart URL: {clean_cart_url}")

        event_bus.log(
            "ML shared cart: automatic extraction disabled (modal-only UI)",
            level=LogLevel.WARNING,
            source="mercadolivre",
        )
        raise SharedCartNotSupportedError(
            "Mercado Livre shared-cart cannot be processed automatically"
        )

    async def _fetch_shared_cart_product_urls_http(self, cart_url: str) -> list[str]:
        """GET shared-cart page and return normalized product URLs."""
        session_path = self.settings.mercadolivre_session_path
        if not session_path.exists():
            event_bus.log(
                "ML shared cart HTTP skipped: no session file",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return []

        cookies = self._load_ml_session_cookies(session_path)
        if not cookies:
            event_bus.log(
                "ML shared cart HTTP skipped: no mercadolivre.com.br cookies",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return []

        headers = {
            "User-Agent": _USER_AGENT,
            "Accept-Language": "pt-BR,pt;q=0.9",
            "Accept": "text/html,application/xhtml+xml",
        }

        try:
            async with httpx.AsyncClient(
                timeout=HTTP_API_TIMEOUT,
                follow_redirects=True,
            ) as client:
                response = await client.get(cart_url, cookies=cookies, headers=headers)
        except httpx.TimeoutException:
            event_bus.log(
                "ML shared cart HTTP timed out",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return []
        except httpx.HTTPError as exc:
            logger.warning("ML shared cart HTTP error for url=%s: %s", cart_url, exc)
            event_bus.log(
                "ML shared cart HTTP network error",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return []
        except Exception:
            logger.exception("ML shared cart HTTP unexpected error for url=%s", cart_url)
            event_bus.log(
                "ML shared cart HTTP failed",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return []

        if response.status_code != 200:
            event_bus.log(
                f"ML shared cart HTTP {response.status_code}",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return []

        return self._extract_all_product_urls_from_html(response.text, str(response.url))

    async def _fetch_shared_cart_product_urls_playwright(self, cart_url: str) -> list[str]:
        """Open shared-cart in Playwright and collect product links from the DOM."""
        if not self.settings.mercadolivre_session_path.exists():
            event_bus.log(
                "ML shared cart Playwright skipped: no session file",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return []

        product_urls: list[str] = []
        seen_keys: set[str] = set()

        async with ml_browser_page(self.settings) as (page, _ctx, _session_ok):
            await page.goto(
                cart_url,
                timeout=self.settings.scraper_timeout_ms,
                wait_until="domcontentloaded",
            )
            await page.wait_for_timeout(3000)

            if await self._is_access_blocked_page(page):
                event_bus.log(
                    "ML shared cart Playwright landed on blocked page",
                    level=LogLevel.WARNING,
                    source="mercadolivre",
                )
                return []

            for selector in ('a[href*="/p/MLB"]', 'a[href*="/up/MLB"]'):
                locator = page.locator(selector)
                count = await locator.count()
                for index in range(count):
                    href = await locator.nth(index).get_attribute("href")
                    if not href:
                        continue
                    resolved = urljoin(page.url, unescape(href.strip()))
                    if not self._is_ml_product_path(resolved):
                        continue
                    normalized = self._normalize_ml_product_url(resolved)
                    dedupe_key = self._product_dedupe_key(normalized)
                    if dedupe_key is None or dedupe_key in seen_keys:
                        continue
                    seen_keys.add(dedupe_key)
                    product_urls.append(normalized)

        if product_urls:
            event_bus.log(
                f"ML shared cart: {len(product_urls)} product(s) extracted via Playwright",
                source="mercadolivre",
            )
        else:
            event_bus.log(
                "ML shared cart Playwright found no product links",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )

        return product_urls

    async def _get_deal_info_unlocked(self, url: str) -> DealData:
        event_bus.state.active_scraping_jobs += 1
        has_session = self.settings.mercadolivre_session_path.exists()

        clean_url = self._clean_ml_scrape_url(url)
        canonical_url = (
            await self._resolve_canonical_product_url_via_http(clean_url) or clean_url
        )
        if self._is_ml_product_path(canonical_url):
            canonical_url = self._normalize_ml_product_url(canonical_url)

        event_bus.log(
            f"Scraping ML: {clean_url} (session={'active' if has_session else 'none'})",
            source="mercadolivre",
        )

        try:
            http_metadata = await self._fetch_metadata(canonical_url)
            metadata_from_http = (
                http_metadata is not None and self._is_ml_product_path(canonical_url)
            )

            title: str | None = None
            price: float | None = None
            original_price: float | None = None
            image_url: str | None = None

            if http_metadata and self._is_ml_product_path(canonical_url):
                title = http_metadata.get("title")
                price = http_metadata.get("price")
                original_price = http_metadata.get("original_price")
                image_url = http_metadata.get("image_url")

                affiliate_url = await self._create_affiliate_link_via_api(canonical_url)
                if affiliate_url:
                    event_bus.state.ml_session_active = True
                    event_bus.state.ml_pending_manual_review = 0
                    deal = self._build_deal(
                        title=title,
                        price=price,
                        original_price=original_price,
                        image_url=image_url,
                        affiliate_url=affiliate_url,
                        source_url=url,
                        source_type=SourceType.SCRAPER,
                    )
                    event_bus.state.success_count += 1
                    event_bus.log(
                        f"ML scrape OK (HTTP fast path): {deal.title[:60]}",
                        level=LogLevel.SUCCESS,
                        source="mercadolivre",
                    )
                    return deal

            if not metadata_from_http and self._is_ml_product_path(canonical_url):
                affiliate_url = await self._create_affiliate_link_via_api(
                    canonical_url
                )
                if affiliate_url:
                    return self._return_create_link_only_deal(
                        affiliate_url=affiliate_url,
                        canonical_url=canonical_url,
                        source_url=url,
                    )

            async with ml_browser_page(self.settings) as (page, _ctx, session_ok):
                if not metadata_from_http:
                    await page.goto(
                        canonical_url,
                        timeout=self.settings.scraper_timeout_ms,
                        wait_until="domcontentloaded",
                    )
                    await page.wait_for_timeout(3000)

                    if await self._is_access_blocked_page(page):
                        await self._raise_if_blocked_page(page, canonical_url)

                    await self._follow_affiliate_redirect(page)

                    canonical_url = self._canonical_from_page_url(page.url, canonical_url)
                    title = await self._first_text(
                        page,
                        ["h1.ui-pdp-title", "h1", "meta[property='og:title']"],
                    )
                    price = await self._extract_price(page)
                    original_price = await self._extract_original_price(page)
                    image_url = await self._first_attr(
                        page, "meta[property='og:image']", "content"
                    ) or await self._first_attr(page, "figure img", "src")
                else:
                    await page.goto(
                        canonical_url,
                        timeout=self.settings.scraper_timeout_ms,
                        wait_until="domcontentloaded",
                    )
                    await page.wait_for_timeout(3000)

                    if await self._is_access_blocked_page(page):
                        await self._raise_if_blocked_page(page, canonical_url)

                    await self._follow_affiliate_redirect(page)

                    canonical_url = self._canonical_from_page_url(page.url, canonical_url)
                    if not price or price == 0.0:
                        title = await self._first_text(
                            page,
                            ["h1.ui-pdp-title", "h1", "meta[property='og:title']"],
                        ) or title
                        price = await self._extract_price(page) or price
                        original_price = (
                            await self._extract_original_price(page) or original_price
                        )
                        image_url = (
                            await self._first_attr(
                                page, "meta[property='og:image']", "content"
                            )
                            or await self._first_attr(page, "figure img", "src")
                            or image_url
                        )

                if self._looks_like_blocked_text(title):
                    await self._raise_if_blocked_page(page, canonical_url)

                affiliate_url = await self._create_affiliate_link_via_api(canonical_url)
                affiliate_via_meli_la = False

                if not affiliate_url:
                    affiliate_url = await self._extract_meli_la_via_api(page)
                    affiliate_via_meli_la = affiliate_url is not None

                if affiliate_url:
                    source_type = SourceType.SCRAPER
                    event_bus.state.ml_session_active = True
                    event_bus.state.ml_pending_manual_review = 0
                    if affiliate_via_meli_la:
                        event_bus.log(
                            f"Extracted meli.la link for: {title[:50] if title else url}",
                            level=LogLevel.SUCCESS,
                            source="mercadolivre",
                        )
                else:
                    affiliate_url = await self._fallback_affiliate_url(url)
                    source_type = SourceType.SCRAPER_NEEDS_AUTH
                    event_bus.log(
                        "meli.la link not available — using fallback template",
                        level=LogLevel.WARNING,
                        source="mercadolivre",
                    )
                    if session_ok:
                        event_bus.state.ml_session_active = True
                    else:
                        event_bus.state.ml_session_active = False
                        event_bus.state.ml_pending_manual_review += 1

                deal = self._build_deal(
                    title=title,
                    price=price,
                    original_price=original_price,
                    image_url=image_url,
                    affiliate_url=affiliate_url,
                    source_url=url,
                    source_type=source_type,
                )

                event_bus.state.success_count += 1
                event_bus.log(
                    f"ML scrape OK: {deal.title[:60]}",
                    level=LogLevel.SUCCESS,
                    source="mercadolivre",
                )
                return deal

        except Exception as exc:
            event_bus.state.failure_count += 1
            event_bus.log(
                f"ML scrape failed: {exc}",
                level=LogLevel.ERROR,
                source="mercadolivre",
            )
            raise
        finally:
            event_bus.state.active_scraping_jobs = max(
                0, event_bus.state.active_scraping_jobs - 1
            )

    def _build_deal(
        self,
        *,
        title: str | None,
        price: float | None,
        original_price: float | None,
        image_url: str | None,
        affiliate_url: str,
        source_url: str,
        source_type: SourceType,
    ) -> DealData:
        return DealData(
            title=title or "Produto Mercado Livre",
            price=price or 0.0,
            original_price=original_price,
            image_url=image_url,
            affiliate_url=affiliate_url,
            source_url=source_url,
            marketplace=self.name,
            source_type=source_type,
        )

    def _degraded_review_title(self, product_url: str) -> str:
        match = ML_MLB_ID_IN_PATH_RE.search(product_url)
        if match:
            return f"Produto {match.group(1)} (revisar título/preço)"
        return "Produto Mercado Livre (revisar título/preço)"

    def _return_create_link_only_deal(
        self,
        *,
        affiliate_url: str,
        canonical_url: str,
        source_url: str,
    ) -> DealData:
        """Metadata/captcha blocked HTML scrape but createLink still works."""
        title = self._degraded_review_title(canonical_url)
        event_bus.state.ml_session_active = True
        event_bus.state.ml_pending_manual_review += 1
        event_bus.state.success_count += 1
        event_bus.log(
            f"ML createLink-only (metadata blocked): {title}",
            level=LogLevel.WARNING,
            source="mercadolivre",
        )
        self._notify_metadata_blocked_create_link_only(canonical_url, affiliate_url)
        return self._build_deal(
            title=title,
            price=0.0,
            original_price=None,
            image_url=None,
            affiliate_url=affiliate_url,
            source_url=source_url,
            source_type=SourceType.SCRAPER_MANUAL_REVIEW,
        )

    def _notify_metadata_blocked_create_link_only(
        self, product_url: str, affiliate_url: str
    ) -> None:
        now = datetime.now(timezone.utc)
        last_warning = event_bus.state.ml_metadata_blocked_warning_at
        if last_warning and (now - last_warning) < SESSION_EXPIRY_NOTIFICATION_COOLDOWN:
            event_bus.log(
                "ML metadata-blocked notification suppressed (cooldown active)",
                level=LogLevel.INFO,
                source="mercadolivre",
            )
            return

        event_bus.state.ml_metadata_blocked_warning_at = now
        event_bus.log(
            "Notifying admins about ML offer needing manual review",
            level=LogLevel.WARNING,
            source="mercadolivre",
        )
        try:
            import notifications

            notifications.send_admin_notification(
                "⚠️ Oferta ML incompleta (metadata bloqueada por captcha)\n\n"
                "O link afiliado foi gerado via createLink, mas título/preço "
                "não puderam ser extraídos.\n"
                "Revise a oferta no dashboard antes de publicar na grade.\n\n"
                f"Produto: {product_url}\n"
                f"Afiliado: {affiliate_url}"
            )
        except Exception as exc:
            event_bus.log(
                f"Failed to send ML manual-review notification: {exc}",
                level=LogLevel.ERROR,
                source="mercadolivre",
            )

    async def _fetch_metadata(self, url: str) -> dict | None:
        """Fetch product metadata via session HTTP (GET product page + parse og/meta)."""
        clean_url = self._clean_ml_scrape_url(url)
        session_path = self.settings.mercadolivre_session_path
        if not session_path.exists():
            event_bus.log(
                "ML metadata skipped: no session file",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None

        cookies = self._load_ml_session_cookies(session_path)
        if not cookies:
            event_bus.log(
                "ML metadata skipped: no mercadolivre.com.br cookies in session file",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None

        headers = {
            "User-Agent": _USER_AGENT,
            "Accept-Language": "pt-BR,pt;q=0.9",
            "Accept": "text/html,application/xhtml+xml",
        }

        try:
            async with httpx.AsyncClient(
                timeout=HTTP_API_TIMEOUT,
                follow_redirects=True,
            ) as client:
                response = await client.get(clean_url, cookies=cookies, headers=headers)
        except httpx.TimeoutException:
            event_bus.log(
                "ML metadata session HTTP timed out",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None
        except httpx.HTTPError as exc:
            logger.warning("ML metadata session HTTP error for url=%s: %s", clean_url, exc)
            event_bus.log(
                "ML metadata session HTTP network error",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None
        except Exception:
            logger.exception("ML metadata session HTTP unexpected error for url=%s", clean_url)
            event_bus.log(
                "ML metadata session HTTP failed",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None

        if response.status_code != 200:
            event_bus.log(
                f"ML metadata session HTTP {response.status_code}",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None

        final_url = str(response.url).lower()
        if any(pattern in final_url for pattern in ML_BLOCKED_URL_PATTERNS):
            event_bus.log(
                "ML metadata session HTTP landed on blocked page",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None

        metadata = self._parse_metadata_from_html(response.text)
        if not metadata:
            return None

        if self._looks_like_blocked_text(metadata.get("title")):
            return None

        event_bus.log(
            f"ML metadata via session HTTP: {metadata.get('title')}",
            source="mercadolivre",
        )
        return metadata

    @staticmethod
    def _parse_metadata_from_html(html: str) -> dict | None:
        def meta_content(prop: str) -> str | None:
            for pattern in (
                rf'property="{prop}"\s+content="([^"]+)"',
                rf'content="([^"]+)"\s+property="{prop}"',
                rf'itemprop="{prop}"\s+content="([^"]+)"',
                rf'content="([^"]+)"\s+itemprop="{prop}"',
            ):
                match = re.search(pattern, html, re.IGNORECASE)
                if match:
                    return match.group(1).strip()
            return None

        raw_title = meta_content("og:title") or meta_content("title")
        if not raw_title:
            return None

        title = raw_title
        price: float | None = None
        if " - R$" in raw_title:
            title, price_part = raw_title.rsplit(" - R$", 1)
            title = title.strip()
            price = MercadoLivreAdapter._parse_price(price_part.strip())

        price_raw = meta_content("product:price:amount") or meta_content("price")
        if price_raw:
            parsed = MercadoLivreAdapter._parse_price(price_raw)
            if parsed is not None:
                price = parsed

        if price is None:
            match = re.search(r'"price"\s*:\s*(\d+(?:\.\d+)?)', html)
            if match:
                try:
                    price = float(match.group(1))
                except ValueError:
                    price = None

        original_price: float | None = None
        match_orig = re.search(r'"original_price"\s*:\s*(\d+(?:\.\d+)?)', html)
        if match_orig:
            try:
                original_price = float(match_orig.group(1))
            except ValueError:
                original_price = None

        image_url = meta_content("og:image")

        return {
            "title": title,
            "price": price or 0.0,
            "original_price": original_price,
            "image_url": image_url,
            "available": True,
        }

    async def _create_affiliate_link_via_api(self, url: str) -> str | None:
        session_path = self.settings.mercadolivre_session_path
        if not session_path.exists():
            return None

        tag = self.settings.mercadolivre_affiliate_tag.strip()
        if not tag:
            logger.debug("ML createLink skipped: mercadolivre_affiliate_tag not configured")
            return None

        cookies = self._load_ml_session_cookies(session_path)
        if not cookies:
            event_bus.log(
                "ML createLink skipped: no mercadolivre.com.br cookies in session file",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None

        payload = {
            "urls": [url],
            "tag": tag,
        }
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": _USER_AGENT,
            "Referer": "https://www.mercadolivre.com.br/afiliados/linkbuilder",
            "Origin": "https://www.mercadolivre.com.br",
        }
        csrf = cookies.get("_csrf")
        if csrf:
            headers["x-csrf-token"] = csrf

        try:
            async with httpx.AsyncClient(timeout=HTTP_API_TIMEOUT) as client:
                response = await client.post(
                    ML_CREATE_LINK_URL,
                    json=payload,
                    cookies=cookies,
                    headers=headers,
                )
        except httpx.TimeoutException:
            logger.warning("ML createLink API timed out for url=%s", url)
            event_bus.log(
                "ML createLink API timed out",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None
        except httpx.HTTPError as exc:
            logger.warning("ML createLink API HTTP error for url=%s: %s", url, exc)
            event_bus.log(
                "ML createLink API network error",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None
        except Exception:
            logger.exception("ML createLink API unexpected error for url=%s", url)
            event_bus.log(
                "ML createLink API failed",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None

        if response.status_code in (401, 403):
            event_bus.log(
                f"ML createLink API auth failed: HTTP {response.status_code}",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            self._handle_expired_session(url)
            return None

        if response.status_code != 200:
            event_bus.log(
                f"ML createLink API HTTP {response.status_code}",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None

        try:
            data = response.json()
        except Exception as exc:
            logger.warning("ML createLink API invalid JSON: %s", exc)
            event_bus.log(
                "ML createLink API invalid JSON",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None

        affiliate_url = self._parse_create_link_response(data)
        if affiliate_url:
            event_bus.log(
                f"ML affiliate via createLink: {affiliate_url}",
                source="mercadolivre",
            )
            return affiliate_url

        event_bus.log(
            "ML createLink API response missing affiliate URL "
            f"(urls={data.get('urls')!r}, total_success={data.get('total_success')!r}, "
            f"total_error={data.get('total_error')!r}, status={data.get('status')!r})",
            level=LogLevel.WARNING,
            source="mercadolivre",
        )
        return None

    @staticmethod
    def _clean_ml_scrape_url(url: str) -> str:
        cleaned = clean_affiliate_params(url)
        parsed = urlparse(cleaned)
        if parsed.fragment:
            cleaned = urlunparse(parsed._replace(fragment=""))
        return cleaned

    @staticmethod
    def _is_ml_product_path(url: str) -> bool:
        return bool(ML_PRODUCT_PATH_RE.search(urlparse(url).path))

    @staticmethod
    def _canonical_from_page_url(page_url: str, fallback: str) -> str:
        """Prefer product /p/ or /up/ URL from browser navigation over social landing."""
        cleaned = MercadoLivreAdapter._clean_ml_scrape_url(page_url)
        if MercadoLivreAdapter._is_ml_product_path(cleaned):
            return cleaned
        return fallback

    @staticmethod
    def _is_shared_cart_url(url: str) -> bool:
        """True for Mercado Livre shared shopping cart links."""
        path = urlparse(url).path
        return bool(ML_SHARED_CART_PATH_RE.search(path))

    @staticmethod
    def _product_dedupe_key(url: str) -> str | None:
        """Stable MLB identifier for deduplicating product URLs from cart HTML."""
        parsed = urlparse(url)
        path_match = ML_MLB_ID_IN_PATH_RE.search(parsed.path)
        if path_match:
            return path_match.group(1).upper()

        params = parse_qs(parsed.query, keep_blank_values=True)
        for key in ("item_id", "wid"):
            values = params.get(key)
            if not values:
                continue
            match = ML_MLB_ID_RE.search(unescape(values[0]))
            if match:
                return match.group(0).upper()

        match = ML_MLB_ID_RE.search(parsed.path)
        return match.group(0).upper() if match else None

    @staticmethod
    def _normalize_ml_product_url(url: str) -> str:
        """Strip cart-context query params so metadata/createLink use a clean product URL."""
        cleaned = MercadoLivreAdapter._clean_ml_scrape_url(url)
        if not MercadoLivreAdapter._is_ml_product_path(cleaned):
            return cleaned

        parsed = urlparse(cleaned)
        params = parse_qs(parsed.query, keep_blank_values=True)
        filtered = {
            key: values
            for key, values in params.items()
            if key.lower() not in ML_CART_QUERY_PARAMS
        }
        new_query = urlencode(filtered, doseq=True) if filtered else ""
        return urlunparse(parsed._replace(query=new_query, fragment=""))

    @staticmethod
    def _extract_all_product_urls_from_html(html: str, base_url: str) -> list[str]:
        """Parse all product /p/MLB and /up/MLB URLs from cart or landing page HTML."""
        seen_keys: set[str] = set()
        results: list[str] = []

        def add_url(raw_href: str) -> None:
            resolved = urljoin(base_url, unescape(raw_href.strip()))
            if not MercadoLivreAdapter._is_ml_product_path(resolved):
                return
            normalized = MercadoLivreAdapter._normalize_ml_product_url(resolved)
            dedupe_key = MercadoLivreAdapter._product_dedupe_key(normalized)
            if dedupe_key is None or dedupe_key in seen_keys:
                return
            seen_keys.add(dedupe_key)
            results.append(normalized)

        goto_patterns = (
            r'<a[^>]+href="([^"]+)"[^>]*>\s*Ir para o produto',
            r'<a[^>]+href="([^"]+)"[^>]*>\s*Ir para produto',
            r'href="([^"]+)"[^>]*>\s*Ir para o produto',
            r'href="([^"]+)"[^>]*>\s*Ir para produto',
        )
        for pattern in goto_patterns:
            for match in re.finditer(pattern, html, re.IGNORECASE):
                add_url(match.group(1))

        for match in re.finditer(
            r'href="([^"]*/(?:p|up)/MLB[^"]*)"', html, re.IGNORECASE
        ):
            add_url(match.group(1))

        canonical_patterns = (
            r'<link[^>]+rel="canonical"[^>]+href="([^"]+)"',
            r'<link[^>]+href="([^"]+)"[^>]+rel="canonical"',
        )
        for pattern in canonical_patterns:
            for match in re.finditer(pattern, html, re.IGNORECASE):
                add_url(match.group(1))

        for match in re.finditer(
            r'"(?:item_id|id)"\s*:\s*"(MLB\d+)"', html, re.IGNORECASE
        ):
            item_id = match.group(1).upper()
            if item_id in seen_keys:
                continue
            add_url(f"https://www.mercadolivre.com.br/p/{item_id}")

        return results

    @staticmethod
    def _extract_product_url_from_html(html: str, base_url: str) -> str | None:
        """Parse product /p/MLB or /up/MLB URL from affiliate landing or social page HTML."""
        urls = MercadoLivreAdapter._extract_all_product_urls_from_html(html, base_url)
        return urls[0] if urls else None

    async def _resolve_canonical_product_url_via_http(self, url: str) -> str | None:
        """Resolve /p/MLB product URL from social or affiliate landing pages via HTTP."""
        clean_url = self._clean_ml_scrape_url(url)
        if self._is_shared_cart_url(clean_url):
            event_bus.log(
                "ML canonical URL resolve skipped: shared cart URL",
                source="mercadolivre",
            )
            return None
        if self._is_ml_product_path(clean_url):
            return clean_url

        session_path = self.settings.mercadolivre_session_path
        if not session_path.exists():
            event_bus.log(
                "ML canonical URL resolve skipped: no session file",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None

        cookies = self._load_ml_session_cookies(session_path)
        if not cookies:
            event_bus.log(
                "ML canonical URL resolve skipped: no mercadolivre.com.br cookies",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None

        headers = {
            "User-Agent": _USER_AGENT,
            "Accept-Language": "pt-BR,pt;q=0.9",
            "Accept": "text/html,application/xhtml+xml",
        }

        current_url = clean_url
        for hop in range(3):
            try:
                async with httpx.AsyncClient(
                    timeout=HTTP_API_TIMEOUT,
                    follow_redirects=True,
                ) as client:
                    response = await client.get(
                        current_url, cookies=cookies, headers=headers
                    )
            except httpx.TimeoutException:
                event_bus.log(
                    "ML canonical URL resolve timed out",
                    level=LogLevel.WARNING,
                    source="mercadolivre",
                )
                return None
            except httpx.HTTPError as exc:
                logger.warning(
                    "ML canonical URL resolve HTTP error for url=%s: %s", current_url, exc
                )
                event_bus.log(
                    "ML canonical URL resolve network error",
                    level=LogLevel.WARNING,
                    source="mercadolivre",
                )
                return None
            except Exception:
                logger.exception(
                    "ML canonical URL resolve unexpected error for url=%s", current_url
                )
                event_bus.log(
                    "ML canonical URL resolve failed",
                    level=LogLevel.WARNING,
                    source="mercadolivre",
                )
                return None

            if response.status_code != 200:
                event_bus.log(
                    f"ML canonical URL resolve HTTP {response.status_code}",
                    level=LogLevel.WARNING,
                    source="mercadolivre",
                )
                return None

            final_url = self._clean_ml_scrape_url(str(response.url))
            if self._is_ml_product_path(final_url):
                event_bus.log(
                    f"ML canonical URL via HTTP: {final_url}",
                    source="mercadolivre",
                )
                return final_url

            extracted = self._extract_product_url_from_html(response.text, final_url)
            if extracted:
                extracted_clean = self._clean_ml_scrape_url(extracted)
                if self._is_ml_product_path(extracted_clean):
                    event_bus.log(
                        f"ML canonical URL via HTTP: {extracted_clean}",
                        source="mercadolivre",
                    )
                    return extracted_clean
                if hop < 2 and extracted_clean != current_url:
                    event_bus.log(
                        f"ML canonical URL hop {hop + 1}: following {extracted_clean[:80]}",
                        source="mercadolivre",
                    )
                    current_url = extracted_clean
                    continue

            event_bus.log(
                "ML canonical URL not found in landing page HTML",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None

        event_bus.log(
            "ML canonical URL resolve exceeded hop limit",
            level=LogLevel.WARNING,
            source="mercadolivre",
        )
        return None

    @staticmethod
    def _looks_like_blocked_text(text: str | None) -> bool:
        if not text:
            return False
        text_lower = text.lower()
        return any(pattern in text_lower for pattern in ML_BLOCKED_TEXT_PATTERNS)

    @staticmethod
    def _parse_create_link_response(data: dict) -> str | None:
        short_url = data.get("short_url")
        if isinstance(short_url, str) and short_url.strip():
            return short_url.strip()

        links = data.get("links")
        if isinstance(links, list) and links:
            first = links[0]
            if isinstance(first, dict):
                link_short = first.get("short_url")
                if isinstance(link_short, str) and link_short.strip():
                    return link_short.strip()
                link_url = first.get("url")
                if isinstance(link_url, str) and link_url.strip():
                    return link_url.strip()

        urls = data.get("urls")
        if isinstance(urls, list) and urls:
            first = urls[0]
            if isinstance(first, dict):
                url_short = first.get("short_url")
                if isinstance(url_short, str) and url_short.strip():
                    return url_short.strip()
                url_long = first.get("long_url")
                if isinstance(url_long, str) and url_long.strip():
                    return url_long.strip()
        return None

    @staticmethod
    def _load_ml_session_cookies(session_path) -> dict[str, str]:
        try:
            raw = json.loads(session_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Failed to read ML session file %s: %s", session_path, exc)
            return {}

        cookies_list = raw.get("cookies") if isinstance(raw, dict) else None
        if not isinstance(cookies_list, list):
            return {}

        cookies: dict[str, str] = {}
        for entry in cookies_list:
            if not isinstance(entry, dict):
                continue
            domain = entry.get("domain", "")
            name = entry.get("name")
            value = entry.get("value")
            if not name or value is None:
                continue
            if "mercadolivre.com.br" in str(domain):
                cookies[str(name)] = str(value)
        return cookies

    async def resolve(self, url: str) -> DealData:
        """get_deal_info already sets affiliate_url — skip generate_affiliate_link."""
        return await self.get_deal_info(url)

    async def generate_affiliate_link(self, url: str) -> str:
        return await self._fallback_affiliate_url(url)

    async def close(self) -> None:
        pass

    # ── session expiry / captcha detection ─────────────────────────────

    async def _is_access_blocked_page(self, page) -> bool:
        """Detect login, captcha, or ML security challenge pages."""
        if await self._is_on_login_page(page):
            return True

        url_lower = page.url.lower()
        for pattern in ML_BLOCKED_URL_PATTERNS:
            if pattern in url_lower:
                return True

        title = await page.title()
        if self._looks_like_blocked_text(title):
            return True

        heading = await self._first_text(
            page,
            ["h1", "h1.ui-pdp-title", "meta[property='og:title']"],
        )
        return self._looks_like_blocked_text(heading)

    async def _raise_if_blocked_page(self, page, attempted_url: str) -> None:
        if await self._is_on_login_page(page):
            self._handle_expired_session(attempted_url)
            raise RuntimeError(
                "ML session expired — login page detected instead of product"
            )
        self._handle_captcha_block(attempted_url)
        raise RuntimeError(
            "ML captcha/security block — product page not accessible"
        )

    def _handle_captcha_block(self, attempted_url: str) -> None:
        event_bus.state.ml_session_active = False
        event_bus.log(
            f"ML captcha/security block — cannot scrape {attempted_url}",
            level=LogLevel.ERROR,
            source="mercadolivre",
        )

    async def _is_on_login_page(self, page) -> bool:
        """Detect if the browser landed on an ML login page instead of a product page."""
        url = page.url
        login_patterns = [
            "login",
            "sign-in",
            "signin",
            "acesso",
            "identificacao",
            "cadastro",
        ]
        url_lower = url.lower()
        for pattern in login_patterns:
            if pattern in url_lower:
                return True

        # Also check if the page has a login form (fallback)
        login_form = page.locator('form[action*="login"], form[action*="sign-in"]')
        if await login_form.count():
            return True

        # Check if page title suggests login
        title = await page.title()
        title_lower = title.lower()
        for pattern in ["login", "entrar", "acesso", "identificação"]:
            if pattern in title_lower:
                return True

        return False

    def _handle_expired_session(self, attempted_url: str) -> None:
        """Log session expiry and notify admins with cooldown."""
        event_bus.state.ml_session_active = False
        event_bus.state.ml_pending_manual_review += 1

        event_bus.log(
            f"ML session expired — cannot scrape {attempted_url}",
            level=LogLevel.ERROR,
            source="mercadolivre",
        )

        now = datetime.now(timezone.utc)
        last_warning = event_bus.state.ml_session_expires_warning_at
        if last_warning and (now - last_warning) < SESSION_EXPIRY_NOTIFICATION_COOLDOWN:
            event_bus.log(
                "ML session expiry notification suppressed (cooldown active)",
                level=LogLevel.INFO,
                source="mercadolivre",
            )
            return

        event_bus.state.ml_session_expires_warning_at = now
        event_bus.log(
            "Notifying admins about expired ML session",
            level=LogLevel.WARNING,
            source="mercadolivre",
        )

        try:
            import notifications

            notifications.send_admin_notification(
                "⚠️ Sessão do Mercado Livre expirada!\n\n"
                "O scraper não consegue extrair links de afiliado.\n"
                "Execute `python scripts/ml_login.py` e envie com "
                "`python scripts/push_ml_session.py` (homelab)."
            )
        except Exception as exc:
            event_bus.log(
                f"Failed to send ML session expiry notification: {exc}",
                level=LogLevel.ERROR,
                source="mercadolivre",
            )

    # ── meli.la extraction via API interception ──────────────────────────

    async def _extract_meli_la_via_api(self, page) -> str | None:
        """Click the affiliate share button and capture the meli.la URL
        from the /affiliate-program/api/v2/stripe/user/links API response."""
        try:
            share_btn = page.locator("button.generate_link_button").first
            if not await share_btn.count():
                share_btn = page.locator('button:has-text("Compartilhar")').first
            if not await share_btn.count():
                event_bus.log(
                    "Share button not found — skipping meli.la extraction",
                    level=LogLevel.WARNING,
                    source="mercadolivre",
                )
                return None

            # Set up API response capture BEFORE clicking
            captured: asyncio.Future[str | None] = asyncio.get_running_loop().create_future()

            async def on_response(response):
                if captured.done():
                    return
                if "affiliate-program/api/v2/stripe/user/links" not in response.url:
                    return
                try:
                    body = await response.text()
                    data = json.loads(body)
                    short_url = data.get("short_url")
                    if short_url and "meli.la" in short_url:
                        if not captured.done():
                            captured.set_result(short_url)
                    else:
                        if not captured.done():
                            captured.set_result(None)
                except Exception as exc:
                    event_bus.log(
                        f"Failed to parse meli.la API response: {exc}",
                        level=LogLevel.WARNING,
                        source="mercadolivre",
                    )
                    if not captured.done():
                        captured.set_result(None)

            page.on("response", on_response)

            event_bus.log("Clicking share button...", source="mercadolivre")
            await share_btn.click()

            # Wait for API response (up to 10s)
            try:
                result = await asyncio.wait_for(captured, timeout=10)
            except asyncio.TimeoutError:
                event_bus.log(
                    "API response for meli.la not received within 10s",
                    level=LogLevel.WARNING,
                    source="mercadolivre",
                )
                result = None

            if result:
                event_bus.log(
                    f"meli.la captured from API: {result}",
                    source="mercadolivre",
                )
            else:
                event_bus.log(
                    "meli.la not found in API response",
                    level=LogLevel.WARNING,
                    source="mercadolivre",
                )

            return result

        except Exception as exc:
            event_bus.log(
                f"meli.la extraction failed: {exc}",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
            return None

    # ── affiliate redirect page ─────────────────────────────────────────

    async def _find_first_locator(self, page, selectors: list[str]):
        """Return the first locator that matches at least one element on the page."""
        for selector in selectors:
            locator = page.locator(selector).first
            if await locator.count():
                return locator
        return None

    async def _follow_affiliate_redirect(self, page) -> None:
        """If we landed on an affiliate intermediate page, click 'Ir para produto'.
        If we landed on a seller profile (/social/), navigate to first product."""
        try:
            redirect_selectors = [
                'a:has-text("Ir para o produto")',
                'a:has-text("Ir para produto")',
                'button:has-text("Ir para o produto")',
                'button:has-text("Ir para produto")',
            ]
            redirect_btn = await self._find_first_locator(page, redirect_selectors)
            if redirect_btn is not None:
                event_bus.log(
                    "Found affiliate redirect page — clicking 'Ir para produto'",
                    source="mercadolivre",
                )
                await redirect_btn.click()
                await page.wait_for_timeout(3000)
            else:
                # Check if URL contains /social/ which means seller profile, not product
                current_url = page.url
                if "/social/" in current_url:
                    event_bus.log(
                        f"Landed on seller profile page, navigating to first product: {current_url}",
                        level=LogLevel.WARNING,
                        source="mercadolivre",
                    )
                    await self._navigate_to_first_product(page)
        except Exception as exc:
            event_bus.log(
                f"Affiliate redirect handling failed: {exc}",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )

    async def _navigate_to_first_product(self, page) -> None:
        """On a seller profile page, find and click the first product link."""
        try:
            # Look for product links with /p/MLB or /up/MLB pattern
            product_link = page.locator('a[href*="/p/MLB"], a[href*="/up/MLB"]').first
            if await product_link.count():
                href = await product_link.get_attribute("href") or ""
                event_bus.log(
                    f"Found product link on seller profile: {href[:80]}",
                    source="mercadolivre",
                )
                await product_link.click()
                await page.wait_for_timeout(3000)
                return

            # Fallback: look for any MLB product link
            product_link = page.locator('a[href*="MLB"]').first
            if await product_link.count():
                href = await product_link.get_attribute("href") or ""
                event_bus.log(
                    f"Found MLB link on seller profile: {href[:80]}",
                    source="mercadolivre",
                )
                await product_link.click()
                await page.wait_for_timeout(3000)
                return

            event_bus.log(
                "No product links found on seller profile page",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )
        except Exception as exc:
            event_bus.log(
                f"Failed to navigate to product from seller profile: {exc}",
                level=LogLevel.WARNING,
                source="mercadolivre",
            )

    # ── fallback ────────────────────────────────────────────────────────

    async def _fallback_affiliate_url(self, url: str) -> str:
        template = self.settings.mercadolivre_affiliate_template
        if "{url}" in template:
            return template.format(url=url)

        tag = self.settings.mercadolivre_affiliate_tag
        if not tag:
            return url

        parsed = urlparse(url)
        params = parse_qs(parsed.query, keep_blank_values=True)
        params[self.settings.mercadolivre_affiliate_param] = [tag]
        new_query = urlencode(params, doseq=True)
        return urlunparse(parsed._replace(query=new_query))

    # ── DOM helpers ─────────────────────────────────────────────────────

    async def _first_text(self, page, selectors: list[str]) -> str | None:
        for selector in selectors:
            if selector.startswith("meta"):
                value = await self._first_attr(page, selector, "content")
                if value:
                    return value.strip()
            locator = page.locator(selector).first
            if await locator.count():
                text = (await locator.inner_text()).strip()
                if text:
                    return text
        return None

    async def _first_attr(self, page, selector: str, attr: str) -> str | None:
        locator = page.locator(selector).first
        if await locator.count():
            return await locator.get_attribute(attr)
        return None

    async def _extract_price(self, page) -> float | None:
        selectors = [
            "meta[itemprop='price']",
            ".ui-pdp-price__second-line .andes-money-amount__fraction",
            ".ui-pdp-price .andes-money-amount__fraction",
            "meta[property='product:price:amount']",
        ]
        for selector in selectors:
            if selector.startswith("meta"):
                raw = await self._first_attr(page, selector, "content")
            else:
                raw = await self._first_text(page, [selector])
            if raw:
                parsed = self._parse_price(raw)
                if parsed is not None:
                    return parsed
        return None

    async def _extract_original_price(self, page) -> float | None:
        selectors = [
            ".ui-pdp-price__original-value .andes-money-amount__fraction",
            "s .andes-money-amount__fraction",
            ".andes-money-amount--previous .andes-money-amount__fraction",
        ]
        for selector in selectors:
            raw = await self._first_text(page, [selector])
            if raw:
                return self._parse_price(raw)
        return None

    @staticmethod
    def _parse_price(raw: str) -> float | None:
        cleaned = re.sub(r"[^\d,.]", "", raw)
        if not cleaned:
            return None
        if "," in cleaned:
            cleaned = cleaned.replace(".", "").replace(",", ".")
        try:
            return float(cleaned)
        except ValueError:
            return None
