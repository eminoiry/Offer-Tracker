"""Debug ML scraping: replay adapter HTTP + observe browser network/console.

Opens visible Chrome/Edge (like ml_login.py), compares httpx session behavior with
what the browser sees, and saves artifacts under data/ml_debug/<timestamp>/.

Usage:
  python scripts/ml_debug.py --url "https://www.mercadolivre.com.br/p/MLB..."
  python scripts/ml_debug.py --url "https://www.mercadolivre.com.br/gz/cart/v2/shared-cart?key=..."
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playwright.async_api import BrowserContext, Page, async_playwright

from adapters.browser import _ANTIDETECT_ARGS, _USER_AGENT
from adapters.mercadolivre import (
    HTTP_API_TIMEOUT,
    ML_BLOCKED_URL_PATTERNS,
    MercadoLivreAdapter,
)
from config import get_settings

INTERESTING_DOMAIN_FRAGMENTS = (
    "mercadolivre.com",
    "meli.la",
    "mlstatic.com",
)

BODY_SAVE_PATH_FRAGMENTS = (
    "gz/cart",
    "createlink",
    "affiliate-program",
)

URL_PRESETS = {
    "home": "https://www.mercadolivre.com.br",
    "login": (
        "https://www.mercadolivre.com/jms/mlb/lgz/login"
        "?platform_id=ML&go=https://www.mercadolivre.com.br&loginType=login"
    ),
    "affiliates": "https://www.mercadolivre.com.br/afiliados/linkbuilder",
    "captcha": "https://www.mercadolivre.com.br/captcha/wall/logged",
    "product": "https://www.mercadolivre.com.br/p/MLB14683167",
    "shared-cart": (
        "https://www.mercadolivre.com.br/gz/cart/v2/shared-cart"
        "?key=PASTE_REAL_KEY_HERE"
    ),
}


def is_interesting_url(url: str) -> bool:
    """True for ML-related URLs worth logging in network traces."""
    url_lower = url.lower()
    return any(fragment in url_lower for fragment in INTERESTING_DOMAIN_FRAGMENTS)


def should_save_response_body(url: str) -> bool:
    """Allowlisted paths where response body may be saved (--save-bodies)."""
    url_lower = url.lower()
    return any(fragment in url_lower for fragment in BODY_SAVE_PATH_FRAGMENTS)


def resolve_url(url_arg: str) -> str:
    key = url_arg.strip().lower()
    if key in URL_PRESETS:
        return URL_PRESETS[key]
    if url_arg.startswith("http://") or url_arg.startswith("https://"):
        return url_arg
    raise SystemExit(
        f"URL inválida: {url_arg!r}. Use preset ({'|'.join(URL_PRESETS)}) ou https://..."
    )


def default_output_dir() -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return Path("data/ml_debug") / stamp


async def _launch_context(
    pw,
    profile_dir: Path,
    *,
    use_session: bool,
    session_path: Path,
) -> tuple[Any, Any | None]:
    """Return (context, browser). browser is None when using a persistent profile."""
    context_kwargs: dict[str, Any] = {
        "user_agent": _USER_AGENT,
        "locale": "pt-BR",
        "viewport": {"width": 1366, "height": 900},
    }
    launch_kwargs: dict[str, Any] = {
        "headless": False,
        "args": list(_ANTIDETECT_ARGS),
        "ignore_default_args": ["--enable-automation"],
    }

    if use_session and session_path.exists():
        for channel in ("chrome", "msedge", None):
            label = channel or "chromium"
            try:
                kwargs = dict(launch_kwargs)
                if channel:
                    kwargs["channel"] = channel
                browser = await pw.chromium.launch(**kwargs)
                context = await browser.new_context(
                    storage_state=str(session_path),
                    **context_kwargs,
                )
                print(
                    f"Browser aberto: {label} "
                    f"(cookies de {session_path.name}, mesmo arquivo do replay HTTP)"
                )
                return context, browser
            except Exception as exc:
                print(f"Falha ao abrir {label} com storage_state: {exc}")

    profile_dir.mkdir(parents=True, exist_ok=True)
    persistent_kwargs: dict[str, Any] = {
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
                    **persistent_kwargs,
                )
            else:
                ctx = await pw.chromium.launch_persistent_context(**persistent_kwargs)
            print(f"Browser aberto: {label} (perfil persistente em {profile_dir})")
            return ctx, None
        except Exception as exc:
            print(f"Falha ao abrir {label} com perfil persistente: {exc}")

    raise RuntimeError("Não foi possível abrir Chrome, Edge nem Chromium.")


async def replay_http(adapter: MercadoLivreAdapter, url: str) -> dict[str, Any]:
    """Replay adapter HTTP flow and return a detailed summary dict."""
    settings = adapter.settings
    session_path = settings.mercadolivre_session_path
    clean_url = adapter._clean_ml_scrape_url(url)

    summary: dict[str, Any] = {
        "requested_url": url,
        "clean_url": clean_url,
        "session_path": str(session_path),
        "session_exists": session_path.exists(),
        "get": None,
        "metadata_via_adapter": None,
        "create_link": None,
        "blocked_url_patterns": list(ML_BLOCKED_URL_PATTERNS),
    }

    if not session_path.exists():
        summary["error"] = "no session file"
        return summary

    cookies = adapter._load_ml_session_cookies(session_path)
    summary["cookie_count"] = len(cookies)
    if not cookies:
        summary["error"] = "no mercadolivre.com.br cookies"
        return summary

    headers = {
        "User-Agent": _USER_AGENT,
        "Accept-Language": "pt-BR,pt;q=0.9",
        "Accept": "text/html,application/xhtml+xml",
    }

    get_info: dict[str, Any] = {"url": clean_url}
    try:
        async with httpx.AsyncClient(
            timeout=HTTP_API_TIMEOUT,
            follow_redirects=True,
        ) as client:
            response = await client.get(clean_url, cookies=cookies, headers=headers)
        get_info["status_code"] = response.status_code
        get_info["final_url"] = str(response.url)
        final_lower = str(response.url).lower()
        get_info["blocked_url_match"] = [
            p for p in ML_BLOCKED_URL_PATTERNS if p in final_lower
        ]
        parsed = adapter._parse_metadata_from_html(response.text)
        get_info["parsed_title"] = (parsed or {}).get("title")
        get_info["parsed_price"] = (parsed or {}).get("price")
        get_info["title_looks_blocked"] = adapter._looks_like_blocked_text(
            get_info.get("parsed_title")
        )
        get_info["html_length"] = len(response.text)
    except httpx.TimeoutException:
        get_info["error"] = "timeout"
    except httpx.HTTPError as exc:
        get_info["error"] = f"http_error: {exc}"
    except Exception as exc:
        get_info["error"] = f"unexpected: {exc}"

    summary["get"] = get_info

    metadata = await adapter._fetch_metadata(clean_url)
    summary["metadata_via_adapter"] = metadata

    if adapter._is_ml_product_path(clean_url):
        try:
            affiliate = await adapter._create_affiliate_link_via_api(clean_url)
            summary["create_link"] = {
                "ok": affiliate is not None,
                "affiliate_url": affiliate,
            }
        except Exception as exc:
            summary["create_link"] = {"ok": False, "error": str(exc)}
    else:
        summary["create_link"] = {"skipped": "not a product URL"}

    return summary


def print_http_summary(summary: dict[str, Any]) -> None:
    print("\n=== HTTP SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False, default=str))
    print("====================\n")


class DebugRecorder:
    """Collect browser events and optionally persist JSONL artifacts."""

    def __init__(
        self,
        out_dir: Path | None,
        *,
        verbose: bool = False,
        save_bodies: bool = False,
    ) -> None:
        self.out_dir = out_dir
        self.verbose = verbose
        self.save_bodies = save_bodies
        self.network_events: list[dict[str, Any]] = []
        self.console_events: list[dict[str, Any]] = []
        self.navigation_events: list[dict[str, Any]] = []

    def _write_jsonl(self, filename: str, event: dict[str, Any]) -> None:
        if not self.out_dir:
            return
        self.out_dir.mkdir(parents=True, exist_ok=True)
        with (self.out_dir / filename).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")

    def log_network(self, event: dict[str, Any]) -> None:
        self.network_events.append(event)
        self._write_jsonl("network.jsonl", event)
        kind = event.get("kind", "?")
        url = event.get("url", "")
        extra = ""
        if event.get("status") is not None:
            extra = f" status={event['status']}"
        if event.get("failure"):
            extra += f" failure={event['failure']}"
        print(f"[net:{kind}]{extra} {url[:120]}")

    def log_console(self, event: dict[str, Any]) -> None:
        level = event.get("type", "log")
        if not self.verbose and level not in ("warning", "error"):
            return
        self.console_events.append(event)
        self._write_jsonl("console.jsonl", event)
        text = (event.get("text") or "")[:200]
        print(f"[console:{level}] {text}")

    def log_navigation(self, event: dict[str, Any]) -> None:
        self.navigation_events.append(event)
        self._write_jsonl("navigation.jsonl", event)
        print(f"[nav] {event.get('url', '')[:120]}")

    def attach(self, page: Page, context: BrowserContext) -> None:
        async def on_request(request) -> None:
            if not is_interesting_url(request.url):
                return
            self.log_network(
                {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "kind": "request",
                    "method": request.method,
                    "url": request.url,
                    "resource_type": request.resource_type,
                }
            )

        async def on_response(response) -> None:
            if not is_interesting_url(response.url):
                return
            event: dict[str, Any] = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "kind": "response",
                "status": response.status,
                "url": response.url,
            }
            url_lower = response.url.lower()
            if response.status >= 400 or any(
                p in url_lower for p in ML_BLOCKED_URL_PATTERNS
            ):
                event["highlight"] = True
            if self.save_bodies and should_save_response_body(response.url):
                try:
                    body = await response.text()
                    event["body_preview"] = body[:4000]
                except Exception as exc:
                    event["body_error"] = str(exc)
            self.log_network(event)

        async def on_request_failed(request) -> None:
            if not is_interesting_url(request.url):
                return
            failure = request.failure
            self.log_network(
                {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "kind": "request_failed",
                    "method": request.method,
                    "url": request.url,
                    "failure": failure,
                }
            )

        def on_console(msg) -> None:
            self.log_console(
                {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "type": msg.type,
                    "text": msg.text,
                }
            )

        def on_framenavigated(frame) -> None:
            if frame != page.main_frame:
                return
            self.log_navigation(
                {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "url": frame.url,
                }
            )

        def on_page(new_page: Page) -> None:
            self.log_navigation(
                {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "kind": "new_page",
                    "url": new_page.url,
                }
            )
            self.attach(new_page, context)

        page.on("request", on_request)
        page.on("response", on_response)
        page.on("requestfailed", on_request_failed)
        page.on("console", on_console)
        page.on("framenavigated", on_framenavigated)
        context.on("page", on_page)


async def browser_summary(adapter: MercadoLivreAdapter, page: Page) -> dict[str, Any]:
    blocked = await adapter._is_access_blocked_page(page)
    login = await adapter._is_on_login_page(page)
    title = await page.title()
    return {
        "url": page.url,
        "title": title,
        "blocked": blocked,
        "login_page": login,
    }


def print_browser_summary(summary: dict[str, Any]) -> None:
    print("\n=== BROWSER SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False, default=str))
    print("=======================\n")


async def save_artifacts(
    out_dir: Path,
    *,
    http_summary: dict[str, Any] | None,
    browser_summary_data: dict[str, Any],
    page: Page,
    meta: dict[str, Any],
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    if http_summary is not None:
        (out_dir / "http_summary.json").write_text(
            json.dumps(http_summary, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
    (out_dir / "browser_summary.json").write_text(
        json.dumps(browser_summary_data, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    (out_dir / "meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    (out_dir / "page.html").write_text(await page.content(), encoding="utf-8")
    await page.screenshot(path=str(out_dir / "screenshot.png"), full_page=True)
    print(f"Artefatos salvos em: {out_dir.resolve()}")


def session_not_saved_message(browser_summary: dict[str, Any]) -> str:
    """Hint when ml_debug exits without --save-session."""
    if browser_summary.get("login_page"):
        return (
            "Cookies NÃO foram salvos. Ainda na página de login — "
            "use python scripts/ml_login.py para atualizar a sessão do bot."
        )
    if browser_summary.get("blocked"):
        return (
            "Cookies NÃO foram salvos. Ainda em captcha/bloqueio — "
            "resolva no browser e rode com --save-session ou use ml_login.py."
        )
    return (
        "Cookies NÃO foram salvos — o bot continua com ml_session.json antigo. "
        "Rode com --save-session ou python scripts/ml_login.py"
    )


async def _save_browser_session(context, session_path: Path) -> None:
    session_path.parent.mkdir(parents=True, exist_ok=True)
    await context.storage_state(path=str(session_path))
    try:
        os.chmod(session_path, 0o600)
    except OSError:
        pass
    print(f"\nSessão salva em {session_path.resolve()}")
    print("Reinicie o bot (main.py / Docker) para carregar os cookies novos.")
    print("Copie este arquivo ao TV box (data/) se o backend roda em Docker.")


def _wait_for_enter() -> None:
    input(
        "Navegue manualmente (resolva captcha, abra modal do cart). "
        "Enter para snapshot final e encerrar..."
    )


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Debug ML: replay HTTP do adapter + observar browser"
    )
    parser.add_argument(
        "--url",
        required=True,
        help="URL completa ou preset: product|shared-cart|affiliates|captcha|home|login",
    )
    parser.add_argument(
        "--http",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Replay HTTP do adapter antes do browser (default: on)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Pasta de saída (default: data/ml_debug/<timestamp>/)",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Não gravar arquivos (só stdout)",
    )
    parser.add_argument(
        "--no-session",
        action="store_true",
        help="Não carregar ml_session.json no browser",
    )
    parser.add_argument(
        "--save-bodies",
        action="store_true",
        help="Gravar corpo de responses allowlisted (gz/cart, createLink)",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Logar console log/info além de warn/error",
    )
    parser.add_argument(
        "--save-session",
        action="store_true",
        help="Gravar cookies em ml_session.json ao encerrar (atualiza o bot)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=60_000,
        help="Timeout page.goto em ms (default: 60000)",
    )
    args = parser.parse_args()

    target_url = resolve_url(args.url)
    if "PASTE_REAL_KEY_HERE" in target_url:
        raise SystemExit(
            "Preset shared-cart precisa de key real. "
            "Passe a URL completa: --url 'https://...shared-cart?key=...'"
        )

    settings = get_settings()
    session_path = settings.mercadolivre_session_path
    profile_dir = session_path.parent / "ml_browser_profile"
    out_dir = None if args.no_save else (args.out or default_output_dir())

    adapter = MercadoLivreAdapter(settings)
    http_summary: dict[str, Any] | None = None

    if args.http:
        http_summary = await replay_http(adapter, target_url)
        print_http_summary(http_summary)
        if out_dir:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "http_summary.json").write_text(
                json.dumps(http_summary, indent=2, ensure_ascii=False, default=str),
                encoding="utf-8",
            )

    meta = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "target_url": target_url,
        "user_agent": _USER_AGENT,
        "session_path": str(session_path),
        "session_exists": session_path.exists(),
        "host": urlparse(target_url).netloc,
    }

    print(f"Abrindo browser em: {target_url}")
    print(f"Sessão HTTP: {session_path} ({'existe' if session_path.exists() else 'ausente'})")
    print(f"Perfil: {profile_dir}")
    if out_dir:
        print(f"Saída: {out_dir.resolve()}")
    print()

    async with async_playwright() as pw:
        context, browser = await _launch_context(
            pw,
            profile_dir,
            use_session=not args.no_session,
            session_path=session_path,
        )
        meta["browser_mode"] = (
            "storage_state"
            if not args.no_session and session_path.exists()
            else "persistent_profile"
        )
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
            )

            recorder = DebugRecorder(
                out_dir,
                verbose=args.verbose,
                save_bodies=args.save_bodies,
            )
            recorder.attach(page, context)

            await page.goto(
                target_url,
                wait_until="domcontentloaded",
                timeout=args.timeout,
            )

            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, _wait_for_enter)

            browser_data = await browser_summary(adapter, page)
            print_browser_summary(browser_data)

            if args.save_session:
                await _save_browser_session(context, session_path)
            else:
                print(f"\n{session_not_saved_message(browser_data)}")

            if out_dir:
                await save_artifacts(
                    out_dir,
                    http_summary=http_summary,
                    browser_summary_data=browser_data,
                    page=page,
                    meta=meta,
                )
        finally:
            await context.close()
            if browser is not None:
                await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
