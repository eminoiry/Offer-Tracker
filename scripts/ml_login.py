"""Interactive CLI: open a visible browser for ML affiliate login and save the session.

Official workflow to refresh ml_session.json for the bot after captcha/login issues.
Uses installed Chrome/Edge when available (captcha usually fails on bundled Chromium).
Keeps a persistent profile in data/ml_browser_profile for cookies between runs.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playwright.async_api import async_playwright

from adapters.browser import _ANTIDETECT_ARGS, _USER_AGENT
from config import get_settings

START_URLS = {
    "home": "https://www.mercadolivre.com.br",
    "login": (
        "https://www.mercadolivre.com/jms/mlb/lgz/login"
        "?platform_id=ML&go=https://www.mercadolivre.com.br&loginType=login"
    ),
    "affiliates": "https://www.mercadolivre.com.br/afiliados/linkbuilder",
    "captcha": "https://www.mercadolivre.com.br/captcha/wall/logged",
}


def _resolve_start_url(url_arg: str) -> str:
    key = url_arg.strip().lower()
    if key in START_URLS:
        return START_URLS[key]
    if url_arg.startswith("http://") or url_arg.startswith("https://"):
        return url_arg
    raise SystemExit(
        f"URL inválida: {url_arg!r}. Use home|login|affiliates|captcha ou uma URL https://..."
    )


async def _launch_context(pw, profile_dir: Path):
    """Prefer real Chrome/Edge — ML captcha often blocks Playwright Chromium."""
    common: dict = {
        "user_data_dir": str(profile_dir),
        "headless": False,
        "args": list(_ANTIDETECT_ARGS),
        "ignore_default_args": ["--enable-automation"],
        "user_agent": _USER_AGENT,
        "locale": "pt-BR",
        "viewport": {"width": 1366, "height": 900},
    }
    for channel in ("chrome", "msedge", None):
        label = channel or "chromium"
        try:
            if channel:
                ctx = await pw.chromium.launch_persistent_context(
                    channel=channel,
                    **common,
                )
            else:
                ctx = await pw.chromium.launch_persistent_context(**common)
            print(f"Browser aberto: {label}")
            return ctx
        except Exception as exc:
            print(f"Falha ao abrir {label}: {exc}")
    raise RuntimeError("Não foi possível abrir Chrome, Edge nem Chromium.")


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Login manual ML + captcha; salva data/ml_session.json"
    )
    parser.add_argument(
        "--url",
        default="affiliates",
        help="Página inicial: home|login|affiliates|captcha ou URL completa",
    )
    args = parser.parse_args()
    start_url = _resolve_start_url(args.url)

    settings = get_settings()
    session_path = settings.mercadolivre_session_path
    session_path.parent.mkdir(parents=True, exist_ok=True)
    profile_dir = session_path.parent / "ml_browser_profile"

    print(f"Sessão será salva em: {session_path}")
    print(f"Perfil persistente: {profile_dir}")
    print()
    print("O captcha do ML costuma NÃO funcionar no Chromium do Playwright.")
    print("Este script tenta abrir seu Chrome ou Edge instalado.")
    print()
    print("Passos:")
    print("  1. Faça login se necessário")
    print("  2. Resolva o captcha na janela do browser")
    print("  3. Abra um produto ou o link builder de afiliados se o captcha aparecer de novo")
    print("  4. Quando a página do produto/afiliados carregar normalmente, volte aqui")
    print("  5. Pressione Enter para salvar a sessão")
    print()
    print(f"Abrindo: {start_url}\n")

    async with async_playwright() as pw:
        context = await _launch_context(pw, profile_dir)
        page = context.pages[0] if context.pages else await context.new_page()
        await page.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )

        await page.goto(start_url, wait_until="domcontentloaded", timeout=60_000)

        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _wait_for_enter)

        final_url = page.url
        final_title = await page.title()
        print(f"\nURL final: {final_url}")
        print(f"Título: {final_title}")
        final_lower = final_url.lower()
        if "captcha" in final_lower:
            print(
                "AVISO: ainda em página de captcha — a sessão salva pode não "
                "desbloquear o bot até resolver o desafio."
            )
        elif any(token in final_lower for token in ("login", "sign-in", "acesso")):
            print("AVISO: ainda em página de login — faça login antes de salvar.")
        else:
            print("Página parece OK para uso pelo bot (metadata HTTP).")

        await context.storage_state(path=str(session_path))

        try:
            os.chmod(session_path, 0o600)
        except OSError:
            pass

        print(f"\nSessão salva em {session_path}")
        print("Copie este arquivo ao TV box (data/) se o backend roda em Docker.")

        await context.close()


def _wait_for_enter() -> None:
    input("Pressione Enter quando login/captcha estiver OK e a página carregar...")


if __name__ == "__main__":
    asyncio.run(main())
