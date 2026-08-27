"""Interactive CLI: open a visible browser for ML affiliate login and save the session."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playwright.async_api import async_playwright

from config import get_settings


async def main() -> None:
    settings = get_settings()
    session_path = settings.mercadolivre_session_path
    session_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"Session will be saved to: {session_path}")
    print("A browser window will open. Log in to your Mercado Livre affiliate account.")
    print("After logging in, press Enter in this terminal to save the session.\n")

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=False,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ],
            ignore_default_args=["--enable-automation"],
        )
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
        )
        page = await context.new_page()
        await page.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )

        await page.goto("https://www.mercadolivre.com.br")

        input("Press Enter after you have logged in...")

        await context.storage_state(path=str(session_path))

        # Restrict file permissions to owner-only (600). No-op on Windows.
        try:
            os.chmod(session_path, 0o600)
        except OSError:
            pass  # Windows or unsupported filesystem

        print(f"\nSession saved to {session_path}")

        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
