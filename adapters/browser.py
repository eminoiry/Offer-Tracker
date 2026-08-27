"""Shared Playwright browser instance for scraper adapters."""

from __future__ import annotations

import itertools
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from playwright.async_api import Browser, BrowserContext, Page, Playwright, async_playwright

from config import Settings

_browser: Browser | None = None
_playwright: Playwright | None = None
_proxy_cycle: itertools.cycle | None = None

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)

_ANTIDETECT_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-sandbox",
]


def _next_proxy(settings: Settings) -> str | None:
    """Return the next proxy URL from the configured list (round-robin), or None."""
    proxies = settings.proxy_list
    if not proxies:
        return None
    global _proxy_cycle
    if _proxy_cycle is None or _proxy_cycle.seq != len(proxies):
        _proxy_cycle = itertools.cycle(proxies)
    return next(_proxy_cycle)


async def get_browser(settings: Settings) -> Browser:
    global _browser, _playwright
    if _browser is None:
        _playwright = await async_playwright().start()
        _browser = await _playwright.chromium.launch(
            headless=settings.playwright_headless,
            args=_ANTIDETECT_ARGS,
            ignore_default_args=["--enable-automation"],
        )
    return _browser


@asynccontextmanager
async def ml_browser_page(
    settings: Settings,
    *,
    storage_state: Path | None = None,
) -> AsyncIterator[tuple[Page, BrowserContext | None, bool]]:
    """Yield a Playwright page, optionally backed by a saved ML session and proxy."""
    browser = await get_browser(settings)
    session_path = storage_state or settings.mercadolivre_session_path
    has_session = session_path.exists()

    proxy_url = _next_proxy(settings)
    context_kwargs: dict = {"user_agent": _USER_AGENT}
    if has_session:
        context_kwargs["storage_state"] = str(session_path)
    if proxy_url:
        context_kwargs["proxy"] = {"server": proxy_url}

    context = await browser.new_context(**context_kwargs)
    page = await context.new_page()

    await page.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    )

    try:
        yield page, context, has_session
    finally:
        await page.close()
        await context.close()


async def close_browser() -> None:
    global _browser, _playwright
    if _browser:
        await _browser.close()
        _browser = None
    if _playwright:
        await _playwright.stop()
        _playwright = None
