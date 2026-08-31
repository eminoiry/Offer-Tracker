"""Mercado Livre scraper adapter — Playwright + authenticated meli.la link generation."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from adapters.base import BaseMarketplaceAdapter
from adapters.browser import ml_browser_page
from adapters.url_resolver import clean_affiliate_params
from config import Settings
from core.models import DealData, SourceType
from core.monitor import LogLevel, event_bus

SESSION_EXPIRY_NOTIFICATION_COOLDOWN = timedelta(minutes=30)

_ml_scrape_semaphore: asyncio.Semaphore | None = None
_ml_scrape_semaphore_limit: int | None = None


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

    async def _get_deal_info_unlocked(self, url: str) -> DealData:
        event_bus.state.active_scraping_jobs += 1
        has_session = self.settings.mercadolivre_session_path.exists()

        # Clean affiliate params before scraping
        clean_url = clean_affiliate_params(url)

        event_bus.log(
            f"Scraping ML: {clean_url} (session={'active' if has_session else 'none'})",
            source="mercadolivre",
        )

        try:
            async with ml_browser_page(self.settings) as (page, _ctx, session_ok):
                await page.goto(
                    clean_url,
                    timeout=self.settings.scraper_timeout_ms,
                    wait_until="domcontentloaded",
                )
                await page.wait_for_timeout(3000)

                # Detect expired session — landed on login page instead of product
                if await self._is_on_login_page(page):
                    self._handle_expired_session(clean_url)
                    raise RuntimeError(
                        "ML session expired — login page detected instead of product"
                    )

                # If we landed on an affiliate intermediate page, click "Ir para produto"
                await self._follow_affiliate_redirect(page)

                title = await self._first_text(
                    page,
                    ["h1.ui-pdp-title", "h1", "meta[property='og:title']"],
                )
                price = await self._extract_price(page)
                original_price = await self._extract_original_price(page)
                image_url = await self._first_attr(
                    page, "meta[property='og:image']", "content"
                ) or await self._first_attr(page, "figure img", "src")

                affiliate_url = await self._extract_meli_la_via_api(page)
                source_type = SourceType.SCRAPER

                if affiliate_url:
                    event_bus.state.ml_session_active = True
                    event_bus.state.ml_pending_manual_review = 0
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

                deal = DealData(
                    title=title or "Produto Mercado Livre",
                    price=price or 0.0,
                    original_price=original_price,
                    image_url=image_url,
                    affiliate_url=affiliate_url,
                    source_url=url,
                    marketplace=self.name,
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

    async def resolve(self, url: str) -> DealData:
        """get_deal_info already sets affiliate_url — skip generate_affiliate_link."""
        return await self.get_deal_info(url)

    async def generate_affiliate_link(self, url: str) -> str:
        return await self._fallback_affiliate_url(url)

    async def close(self) -> None:
        pass

    # ── session expiry detection ───────────────────────────────────────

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
                "Execute `python scripts/ml_login.py` para reautenticar."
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
            # Look for product links with /p/MLB pattern (catalog products)
            product_link = page.locator('a[href*="/p/MLB"]').first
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
