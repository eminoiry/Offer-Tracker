"""FastAPI routes for the monitoring dashboard."""

from __future__ import annotations

import asyncio
import json
import os
import signal
from typing import Annotated

from fastapi import APIRouter, Cookie, Form, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from config import Settings, get_settings
from core.db import (
    delete_all_pending_offers,
    delete_offer,
    get_offers_pending_review,
    mark_offer_unpublished_by_slug,
)
from core.monitor import LogLevel, event_bus
from core.site_publish import publish_offer_to_site
from core.site_kv import fetch_site_offers, remove_site_offers
from notifications import send_admin_notification
from web.auth import (
    SESSION_COOKIE,
    change_password,
    clear_login_failures,
    create_user,
    is_default_password,
    login_blocked,
    mark_password_as_changed,
    register_login_failure,
    set_default_password_flag,
    sign_session,
    user_exists,
    verify_session,
    verify_user,
)

router = APIRouter()
templates = Jinja2Templates(directory="web/templates")
# Versão do CSS/JS estático na URL: o navegador baixa de novo a cada mudança.
templates.env.globals["static_v"] = lambda name: int(os.path.getmtime(f"web/static/{name}"))


# ── Public routes (no auth) ──────────────────────────────────────────────────


@router.get("/health")
async def health_check() -> JSONResponse:
    """Liveness probe for Docker/orchestrators — no session required."""
    try:
        from sqlalchemy import text

        from core.db import _get_engine

        with _get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return JSONResponse({"status": "ok"}, status_code=200)
    except Exception:
        return JSONResponse({"status": "unavailable"}, status_code=503)


_PASSWD_CHANGE_EXEMPT = {"/login", "/logout", "/change-password"}


def _get_current_user(request: Request, session: str | None = None) -> str | None:
    if not session:
        session = request.cookies.get(SESSION_COOKIE)
    if not session:
        return None
    return verify_session(session)


def _must_change_password(request: Request, session: str | None = None) -> str | None:
    username = _get_current_user(request, session)
    if not username:
        return None
    if request.url.path in _PASSWD_CHANGE_EXEMPT:
        return None
    if is_default_password(username):
        return username
    return None


def _require_admin(request: Request, session: str | None = None) -> JSONResponse | None:
    """Return None if user is admin; otherwise return 403 JSONResponse."""
    username = _get_current_user(request, session)
    if not username:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    if _must_change_password(request, session):
        return JSONResponse({"error": "password_change_required"}, status_code=403)
    settings = get_settings()
    if not settings.webui_admin_usernames:
        event_bus.log(
            "WEBUI_ADMIN_USERNAMES vazio: acao admin bloqueada. "
            "Preencha a chave no .env.",
            level=LogLevel.WARNING,
            source="system",
        )
        return JSONResponse({"error": "forbidden: admin only"}, status_code=403)
    if username not in settings.webui_admin_usernames:
        event_bus.log(
            f"Non-admin user '{username}' attempted admin action",
            level=LogLevel.WARNING,
            source="system",
        )
        return JSONResponse({"error": "forbidden: admin only"}, status_code=403)
    return None


def _partial_unauthorized() -> Response:
    """Sessão ausente/expirada numa parcial HTMX: 401 + HX-Redirect (não encaixar o login na caixa)."""
    return Response(status_code=401, headers={"HX-Redirect": "/login"})


# ── Auth routes ──────────────────────────────────────────────────────────────


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, error: str | None = None, user: str | None = None) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"error": error, "user": user},
    )


@router.post("/login")
async def login_submit(
    request: Request,
    response: Response,
    username: str = Form(...),
    password: str | None = Form(default=None),
) -> Response:
    settings = get_settings()

    # Step 1: username only (no password) — verify admin and check first login
    if not password:
        if not settings.webui_admin_usernames:
            event_bus.log(
                "WEBUI_ADMIN_USERNAMES vazio: nenhum admin configurado. "
                "Preencha a chave no .env para liberar o login.",
                level=LogLevel.WARNING,
                source="system",
            )
            return RedirectResponse(
                url="/login?error=Admin+n%C3%A3o+configurado+no+.env",
                status_code=303,
            )

        if username not in settings.webui_admin_usernames:
            return RedirectResponse(
                url="/login?error=Acesso+negado",
                status_code=303,
            )

        if user_exists(username):
            # Has password — show password field
            return RedirectResponse(
                url=f"/login?user={username}",
                status_code=303,
            )

        # First login for this admin — auto-generate password
        import secrets as _secrets

        generated = _secrets.token_urlsafe(16)
        create_user(username, generated, settings)

        set_default_password_flag(username, settings)

        print("=" * 60)
        print(f"  USUARIO ADMIN CRIADO: {username}")
        print(f"  SENHA:   {generated}")
        print()
        print("  ANOTE ESSA SENHA! Exibida apenas uma vez.")
        print("  Voce sera redirecionado para troca-la.")
        print("=" * 60)

        send_admin_notification(
            f"Nova senha admin gerada para '{username}':\n"
            f"`{generated}`\n\n"
            f"Anote e troque no primeiro login. Exibida apenas esta vez."
        )

        token = sign_session(username, settings)
        resp = RedirectResponse(url="/change-password", status_code=303)
        resp.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax")
        return resp

    # Step 2: username + password — verify credentials
    fail_key = f"{request.client.host if request.client else '?'}|{username}"
    if login_blocked(fail_key):
        event_bus.log(
            f"Login bloqueado por excesso de tentativas: user={username}",
            level=LogLevel.WARNING,
            source="system",
        )
        return RedirectResponse(
            url=f"/login?user={username}&error=Muitas+tentativas.+Tente+de+novo+em+10+minutos",
            status_code=303,
        )

    if verify_user(username, password, settings):
        clear_login_failures(fail_key)
        token = sign_session(username, settings)
        resp = RedirectResponse(url="/", status_code=303)
        resp.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax")
        return resp

    register_login_failure(fail_key)
    return RedirectResponse(
        url="/login?error=Usu%C3%A1rio+ou+senha+inv%C3%A1lidos",
        status_code=303,
    )


@router.get("/logout")
async def logout() -> RedirectResponse:
    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    return response


# ── Password change ──────────────────────────────────────────────────────────


@router.get("/change-password", response_class=HTMLResponse)
async def change_password_page(
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
    error: str | None = None,
    success: str | None = None,
):
    username = _get_current_user(request, session)
    if not username:
        return RedirectResponse(url="/login", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="change_password.html",
        context={"username": username, "error": error, "success": success},
    )


@router.post("/change-password")
async def change_password_submit(
    request: Request,
    response: Response,
    session: Annotated[str | None, Cookie()] = None,
    current_password: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
) -> RedirectResponse:
    username = _get_current_user(request, session)
    if not username:
        return RedirectResponse(url="/login", status_code=303)

    if not verify_user(username, current_password):
        return RedirectResponse(
            url="/change-password?error=Senha+atual+inv%C3%A1lida",
            status_code=303,
        )

    if len(new_password) < 8:
        return RedirectResponse(
            url="/change-password?error=Nova+senha+deve+ter+pelo+menos+8+caracteres",
            status_code=303,
        )

    if new_password != confirm_password:
        return RedirectResponse(
            url="/change-password?error=As+senhas+novas+n%C3%A3o+coincidem",
            status_code=303,
        )

    if current_password == new_password:
        return RedirectResponse(
            url="/change-password?error=A+nova+senha+deve+ser+diferente+da+atual",
            status_code=303,
        )

    change_password(username, new_password)

    event_bus.log(
        f"Password changed for user {username}",
        level=LogLevel.SUCCESS,
        source="system",
    )

    token = sign_session(username)
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax")
    return response


# ── Protected routes ─────────────────────────────────────────────────────────


@router.get("/")
async def dashboard(
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
):
    if not _get_current_user(request, session):
        return RedirectResponse(url="/login", status_code=303)
    if _must_change_password(request, session):
        return RedirectResponse(url="/change-password", status_code=303)
    settings = get_settings()
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "state": event_bus.state.to_dict(),
            "settings": _safe_settings(settings),
        },
    )


@router.get("/review", response_class=HTMLResponse)
async def review_page(
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
):
    if not _get_current_user(request, session):
        return RedirectResponse(url="/login", status_code=303)
    if _must_change_password(request, session):
        return RedirectResponse(url="/change-password", status_code=303)
    admin_check = _require_admin(request, session)
    if admin_check is not None:
        return admin_check

    settings = get_settings()
    return templates.TemplateResponse(
        request=request,
        name="review.html",
        context=_review_page_context(settings),
    )


@router.get("/partials/review", response_class=HTMLResponse)
async def partial_review(
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
):
    if not _get_current_user(request, session):
        return _partial_unauthorized()
    if _must_change_password(request, session):
        return RedirectResponse(url="/change-password", status_code=303)
    admin_check = _require_admin(request, session)
    if admin_check is not None:
        return admin_check

    settings = get_settings()
    return templates.TemplateResponse(
        request=request,
        name="partials/review_list.html",
        context=_review_page_context(settings),
    )


@router.post("/api/offers/{offer_id}/publish")
async def api_publish_offer(
    offer_id: int,
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
) -> JSONResponse:
    admin_check = _require_admin(request, session)
    if admin_check is not None:
        return admin_check

    from core.db import get_offer_by_id

    row_before = get_offer_by_id(offer_id)
    if row_before is None:
        event_bus.log(
            f"Publish failed: offer id={offer_id} not found",
            level=LogLevel.WARNING,
            source="webui",
        )
        return JSONResponse(
            {"ok": False, "published": False, "error": "offer not found"},
            status_code=404,
        )

    published = await publish_offer_to_site(offer_id)
    row = get_offer_by_id(offer_id)
    slug = row["slug"] if row else row_before["slug"]

    if not published:
        event_bus.log(
            f"WebUI publish failed for id={offer_id} slug={slug}",
            level=LogLevel.WARNING,
            source="webui",
        )
        return JSONResponse(
            {
                "ok": False,
                "published": False,
                "slug": slug,
                "error": "failed to sync offer to site",
            },
            status_code=500,
        )

    event_bus.log(
        f"WebUI published offer id={offer_id} slug={slug}",
        level=LogLevel.SUCCESS,
        source="webui",
    )
    return JSONResponse({"ok": True, "published": True, "slug": slug})


@router.post("/api/offers/{offer_id}/delete")
async def api_delete_offer(
    offer_id: int,
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
) -> JSONResponse:
    admin_check = _require_admin(request, session)
    if admin_check is not None:
        return admin_check

    from core.db import get_offer_by_id

    row = get_offer_by_id(offer_id)
    if row is None:
        event_bus.log(
            f"Delete failed: offer id={offer_id} not found",
            level=LogLevel.WARNING,
            source="webui",
        )
        return JSONResponse(
            {"ok": False, "deleted": False, "error": "offer not found"},
            status_code=404,
        )

    slug = row["slug"]
    if not delete_offer(offer_id):
        event_bus.log(
            f"WebUI delete failed for id={offer_id} slug={slug}",
            level=LogLevel.WARNING,
            source="webui",
        )
        return JSONResponse(
            {"ok": False, "deleted": False, "slug": slug, "error": "delete failed"},
            status_code=500,
        )

    event_bus.log(
        f"WebUI deleted offer id={offer_id} slug={slug}",
        level=LogLevel.SUCCESS,
        source="webui",
    )
    return JSONResponse({"ok": True, "deleted": True, "slug": slug})


@router.post("/api/offers/delete-all-pending")
async def api_delete_all_pending(
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
) -> JSONResponse:
    admin_check = _require_admin(request, session)
    if admin_check is not None:
        return admin_check

    result = delete_all_pending_offers()
    deleted_count = result["deleted_count"]
    slugs = result["slugs"]

    event_bus.log(
        f"WebUI deleted all pending offers: count={deleted_count}",
        level=LogLevel.SUCCESS,
        source="webui",
    )
    return JSONResponse({"ok": True, "deleted_count": deleted_count, "slugs": slugs})


@router.get("/site-offers", response_class=HTMLResponse)
async def site_offers_page(
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
):
    if not _get_current_user(request, session):
        return RedirectResponse(url="/login", status_code=303)
    if _must_change_password(request, session):
        return RedirectResponse(url="/change-password", status_code=303)
    admin_check = _require_admin(request, session)
    if admin_check is not None:
        return admin_check

    settings = get_settings()
    return templates.TemplateResponse(
        request=request,
        name="site_offers.html",
        context=_site_offers_shell_context(settings),
    )


@router.get("/partials/site-offers", response_class=HTMLResponse)
async def partial_site_offers(
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
):
    if not _get_current_user(request, session):
        return _partial_unauthorized()
    if _must_change_password(request, session):
        return RedirectResponse(url="/change-password", status_code=303)
    admin_check = _require_admin(request, session)
    if admin_check is not None:
        return admin_check

    settings = get_settings()
    return templates.TemplateResponse(
        request=request,
        name="partials/site_offers_list.html",
        context=await _site_offers_list_context(settings),
    )


@router.post("/api/site-offers/remove")
async def api_site_offers_remove(
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
    slugs: Annotated[list[str], Form()] = [],
    remove_from_homepage: bool = Form(False),
    remove_lp: bool = Form(False),
) -> JSONResponse:
    admin_check = _require_admin(request, session)
    if admin_check is not None:
        return admin_check

    normalized_slugs = [s.strip() for s in slugs if s and s.strip()]
    if not normalized_slugs:
        return JSONResponse(
            {"ok": False, "error": "no slugs selected"},
            status_code=400,
        )
    if not remove_from_homepage and not remove_lp:
        return JSONResponse(
            {"ok": False, "error": "select at least one removal action"},
            status_code=400,
        )

    result = await remove_site_offers(
        normalized_slugs,
        remove_from_homepage=remove_from_homepage,
        remove_lp=remove_lp,
    )
    if result is None:
        event_bus.log(
            "WebUI site KV remove failed (HTTP or config)",
            level=LogLevel.WARNING,
            source="webui",
        )
        return JSONResponse(
            {"ok": False, "error": "failed to remove from site KV"},
            status_code=500,
        )

    if remove_from_homepage:
        for slug in normalized_slugs:
            mark_offer_unpublished_by_slug(slug)

    removed = result.get("removed", {})
    event_bus.log(
        f"WebUI site KV remove: homepage={removed.get('homepage', [])} lp={removed.get('lp', [])}",
        level=LogLevel.SUCCESS,
        source="webui",
    )
    return JSONResponse({"ok": True, "removed": removed})


@router.get("/api/status")
async def api_status(
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
) -> dict:
    if not _get_current_user(request, session):
        return {"error": "unauthorized"}
    if _must_change_password(request, session):
        return {"error": "password_change_required"}
    return event_bus.state.to_dict()


@router.get("/api/logs")
async def api_logs(
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
    limit: int = 50,
) -> list[dict]:
    if not _get_current_user(request, session):
        return []
    if _must_change_password(request, session):
        return []
    logs = list(event_bus.state.logs)[:limit]
    return [
        {
            "timestamp": e.timestamp.isoformat(),
            "level": e.level.value,
            "source": e.source,
            "message": e.message,
            "formatted": e.formatted,
        }
        for e in logs
    ]


@router.get("/partials/logs", response_class=HTMLResponse)
async def partial_logs(
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
    limit: int = 30,
) -> HTMLResponse:
    if not _get_current_user(request, session):
        return _partial_unauthorized()
    if _must_change_password(request, session):
        return RedirectResponse(url="/change-password", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="partials/logs.html",
        context={"logs": list(event_bus.state.logs)[:limit]},
    )


@router.get("/partials/status", response_class=HTMLResponse)
async def partial_status(
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
) -> HTMLResponse:
    if not _get_current_user(request, session):
        return _partial_unauthorized()
    if _must_change_password(request, session):
        return RedirectResponse(url="/change-password", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="partials/status.html",
        context={"state": event_bus.state.to_dict()},
    )


@router.websocket("/ws/logs")
async def ws_logs(websocket: WebSocket) -> None:
    token = websocket.cookies.get(SESSION_COOKIE)
    if not token or not verify_session(token):
        await websocket.close(code=4001)
        return

    username = verify_session(token)
    if username and is_default_password(username):
        await websocket.close(code=4001)
        return

    settings = get_settings()
    if not settings.webui_admin_usernames:
        event_bus.log(
            "WEBUI_ADMIN_USERNAMES vazio: WebSocket de logs bloqueado. "
            "Preencha a chave no .env.",
            level=LogLevel.WARNING,
            source="system",
        )
        await websocket.close(code=1008)
        return
    if username not in settings.webui_admin_usernames:
        event_bus.log(
            f"Non-admin user '{username}' attempted WebSocket logs access",
            level=LogLevel.WARNING,
            source="system",
        )
        await websocket.close(code=1008)
        return

    await websocket.accept()
    queue = event_bus.subscribe()
    try:
        for event in list(event_bus.state.logs)[:20]:
            await websocket.send_text(
                json.dumps({"formatted": event.formatted, "level": event.level.value})
            )
        while True:
            event = await queue.get()
            await websocket.send_text(
                json.dumps({"formatted": event.formatted, "level": event.level.value})
            )
    except WebSocketDisconnect:
        pass
    finally:
        event_bus.unsubscribe(queue)


@router.post("/api/shutdown")
async def api_shutdown(
    request: Request,
    session: Annotated[str | None, Cookie()] = None,
) -> dict:
    admin_check = _require_admin(request, session)
    if admin_check is not None:
        return admin_check

    event_bus.log("Shutdown requested via WebUI", level=LogLevel.WARNING, source="system")

    async def _deferred_exit() -> None:
        await asyncio.sleep(1)
        os.kill(os.getpid(), signal.SIGTERM)

    asyncio.create_task(_deferred_exit())
    return {"status": "shutting_down"}


# ── Helpers ──────────────────────────────────────────────────────────────────


def _review_page_context(settings: Settings) -> dict:
    offers = get_offers_pending_review()
    safe = _safe_settings(settings)
    return {
        "offers": offers,
        "pending_count": len(offers),
        "settings": safe,
        "site_base_url": safe["site_base_url"],
    }


def _site_offers_shell_context(settings: Settings) -> dict:
    safe = _safe_settings(settings)
    return {
        "offers": [],
        "offer_count": 0,
        "kv_error": None,
        "loading": True,
        "settings": safe,
        "site_base_url": safe["site_base_url"],
    }


def _kv_list_error_message(error: str, settings: Settings) -> str:
    timeout = settings.site_kv_timeout_seconds
    if error == "timeout":
        return (
            f"Consulta ao KV demorou mais que {timeout:g}s. "
            "Tente atualizar a página; se persistir, limpe duplicatas no KV."
        )
    if error == "config":
        return (
            "Não foi possível consultar o KV do site. "
            "Verifique SITE_SYNC_URL e SITE_SYNC_TOKEN no .env "
            "(e deploy do site com GET /api/offers)."
        )
    if error == "unauthorized":
        return (
            "Token de sync rejeitado pelo site (401/403). "
            "Confira SITE_SYNC_TOKEN no .env e SYNC_API_TOKEN no Cloudflare Pages."
        )
    if error == "network":
        return (
            "Erro de rede ao consultar o KV do site. "
            "Verifique conectividade com o Cloudflare Pages."
        )
    return (
        "Não foi possível consultar o KV do site. "
        "Verifique SITE_SYNC_URL, SITE_SYNC_TOKEN e o deploy do site."
    )


async def _site_offers_list_context(settings: Settings) -> dict:
    safe = _safe_settings(settings)
    result = await fetch_site_offers()
    kv_error = None
    offers = result.offers
    if result.error is not None:
        kv_error = _kv_list_error_message(result.error, settings)
        offers = []
    return {
        "offers": offers,
        "offer_count": len(offers),
        "kv_error": kv_error,
        "loading": False,
        "settings": safe,
        "site_base_url": safe["site_base_url"],
    }


def _safe_settings(settings: Settings) -> dict:
    """Expose config keys for the dashboard (never secrets)."""
    ml_affiliate = bool(
        settings.mercadolivre_affiliate_tag
        or settings.mercadolivre_affiliate_template != "{url}"
    )
    try:
        import importlib.util

        playwright_available = importlib.util.find_spec("playwright") is not None
    except (ImportError, ValueError):
        playwright_available = False

    pending_offers = get_offers_pending_review(limit=200)

    return {
        "telegram_configured": bool(settings.telegram_bot_token.get_secret_value()),
        "shopee_configured": bool(
            settings.shopee_app_id and settings.shopee_app_secret.get_secret_value()
        ),
        "mercadolivre_scraper_ready": playwright_available,
        "mercadolivre_affiliate_configured": ml_affiliate,
        "mercadolivre_session_active": bool(settings.mercadolivre_session_path.exists()),
        "proxy_count": len(settings.proxy_list),
        "deals_channel": settings.telegram_deals_channel_id or "\u2014",
        "site_base_url": (settings.site_base_url or "").strip().rstrip("/"),
        "pending_review_count": len(pending_offers),
    }
