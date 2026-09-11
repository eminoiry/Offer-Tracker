"""FastAPI application entrypoint with Telegram bot lifecycle."""

from __future__ import annotations

import asyncio
import contextlib
from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI

from adapters import build_adapters
from adapters.browser import close_browser
from bot.telegram_bot import TelegramDealsBot
from config import get_settings
import notifications
from core.db import check_schema_compatibility, init_db
from core.monitor import LogLevel, event_bus
from core.router import AffiliateRouter
from core.scheduler import run_scheduled_search
from web.auth import rotate_secret_key
from web.routes import router as web_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()

    init_db()
    check_schema_compatibility()
    event_bus.log("Database initialized", source="system")

    # Invalidate all existing sessions on startup
    rotate_secret_key(settings)

    adapters = build_adapters(settings)
    router = AffiliateRouter(adapters)
    app.state.router = router
    app.state.adapters = adapters

    scheduler = AsyncIOScheduler(timezone="America/Sao_Paulo")

    async def _scheduled_search_job() -> None:
        try:
            await run_scheduled_search(router)
        except Exception as exc:
            event_bus.log(
                f"Scheduled search job failed: {exc}",
                level=LogLevel.ERROR,
                source="scheduler",
            )

    scheduler.add_job(
        _scheduled_search_job,
        CronTrigger(hour="8,11,14,17,20", minute=0),
        id="shopee_scheduled_search",
        replace_existing=True,
    )
    scheduler.start()
    app.state.scheduler = scheduler
    event_bus.log(
        "Scheduler registered: Shopee search at 8h, 11h, 14h, 17h, 20h (America/Sao_Paulo)",
        source="scheduler",
    )

    bot_task: asyncio.Task | None = None
    token = settings.telegram_bot_token.get_secret_value()

    if token:
        bot = TelegramDealsBot(settings, router)
        application = bot.build_application()
        await application.initialize()
        await application.start()
        if application.updater:
            await application.updater.start_polling(drop_pending_updates=True)
        app.state.telegram_bot = bot
        notifications.init(application, settings.telegram_admin_usernames)
        event_bus.state.telegram_connected = True
        event_bus.log("Telegram bot started", level=LogLevel.SUCCESS, source="telegram")

        async def _run_bot() -> None:
            while True:
                await asyncio.sleep(3600)

        bot_task = asyncio.create_task(_run_bot())
    else:
        event_bus.log(
            "TELEGRAM_BOT_TOKEN not set — bot disabled",
            level=LogLevel.WARNING,
            source="telegram",
        )

    event_bus.log("Offer Tracker started", source="system")
    yield

    if hasattr(app.state, "scheduler"):
        app.state.scheduler.shutdown(wait=False)

    event_bus.state.telegram_connected = False
    if bot_task:
        bot_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await bot_task

    if hasattr(app.state, "telegram_bot") and app.state.telegram_bot.application:
        tg_app = app.state.telegram_bot.application
        if tg_app.updater:
            await tg_app.updater.stop()
        await tg_app.stop()
        await tg_app.shutdown()

    for adapter in app.state.adapters:
        if hasattr(adapter, "close"):
            await adapter.close()

    await close_browser()

    event_bus.log("Offer Tracker stopped", source="system")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.include_router(web_router)
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )
