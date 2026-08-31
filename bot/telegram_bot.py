"""Telegram bot engine — commands and deal posting."""

from __future__ import annotations

import re

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from config import Settings
from core.models import DealData
from core.monitor import LogLevel, event_bus
from core.router import AffiliateRouter
from notifications import notify_admins


class TelegramDealsBot:
    URL_PATTERN = re.compile(r"https?://[^\s]+")

    def __init__(self, settings: Settings, router: AffiliateRouter) -> None:
        self.settings = settings
        self.router = router
        self.application: Application | None = None

    def _is_admin(self, update: Update) -> bool:
        username = update.effective_user.username if update.effective_user else None
        if not username:
            return False
        return username in self.settings.telegram_admin_usernames

    def _deal_public_url(self, deal: DealData) -> str:
        """Site LP when sync succeeded; affiliate URL as fallback."""
        if deal.site_synced and deal.slug:
            base = (self.settings.site_base_url or "").strip().rstrip("/")
            if base:
                return f"{base}/oferta/{deal.slug}"
        return deal.affiliate_url

    async def _notify_sync_failure_if_needed(self, deal: DealData) -> None:
        if deal.site_synced or not deal.slug:
            return
        if not self.application:
            return
        message = (
            "⚠️ Falha na sincronização com o site para esta oferta.\n"
            f"slug: {deal.slug}\n"
            f"título: {deal.title}\n"
            f"afiliado: {deal.affiliate_url}\n"
            f"origem: {deal.source_url}"
        )
        await notify_admins(message)

    def build_application(self) -> Application:
        token = self.settings.telegram_bot_token.get_secret_value()
        if not token:
            raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")

        app = Application.builder().token(token).build()
        app.add_handler(CommandHandler("start", self.cmd_start))
        app.add_handler(CommandHandler("status", self.cmd_status))
        app.add_handler(CommandHandler("post", self.cmd_post))
        app.add_handler(
            MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_message)
        )
        self.application = app
        return app

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if self._is_admin(update):
            await update.message.reply_text(
                "Offer Tracker Bot (Admin)\n\n"
                "Envie um link de produto ou use:\n"
                "/post <url> — publica oferta no canal\n"
                "/status — status do monitoramento"
            )
        else:
            await update.message.reply_text(
                "Offer Tracker Bot\n\n"
                "Envie um link de produto Shopee ou Mercado Livre."
            )

    async def cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_admin(update):
            await update.message.reply_text("Acesso negado.")
            return

        state = event_bus.state.to_dict()
        text = (
            f"Telegram: {'OK' if state['telegram_connected'] else 'OFF'}\n"
            f"Scraping jobs: {state['active_scraping_jobs']}\n"
            f"Sucessos: {state['success_count']}\n"
            f"Falhas: {state['failure_count']}"
        )
        await update.message.reply_text(text)

    async def cmd_post(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_admin(update):
            await update.message.reply_text("Acesso negado.")
            return
        if not context.args:
            await update.message.reply_text("Uso: /post <url>")
            return
        await self._process_url(update, context.args[0])

    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message or not update.message.text:
            return
        match = self.URL_PATTERN.search(update.message.text)
        if match:
            await self._process_url(update, match.group(0), publish=True)

    async def _process_url(
        self, update: Update, url: str, *, publish: bool = True
    ) -> DealData | None:
        await update.message.reply_chat_action("typing")
        try:
            deal = await self.router.resolve(url)
            public_url = self._deal_public_url(deal)
            if publish and self.settings.telegram_deals_channel_id:
                await self.post_deal(deal, public_url=public_url)
                await self._notify_sync_failure_if_needed(deal)
            await update.message.reply_text(
                self._format_deal_preview(deal, public_url),
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=False,
            )
            return deal
        except Exception as exc:
            event_bus.log(str(exc), level=LogLevel.ERROR, source="telegram")
            await update.message.reply_text(
                "Link inválido. Envie um link do <b>Shopee</b> ou <b>Mercado Livre</b>.",
                parse_mode=ParseMode.HTML,
            )
            return None

    async def post_deal(self, deal: DealData, public_url: str | None = None) -> None:
        if not self.application:
            raise RuntimeError("Telegram application not started")

        channel = self.settings.telegram_deals_channel_id
        buy_url = public_url or self._deal_public_url(deal)
        caption = self._format_deal_caption(deal)
        keyboard = InlineKeyboardMarkup(
            [[InlineKeyboardButton("Comprar com desconto", url=buy_url)]]
        )

        if deal.image_url:
            await self.application.bot.send_photo(
                chat_id=channel,
                photo=deal.image_url,
                caption=caption,
                parse_mode=ParseMode.HTML,
                reply_markup=keyboard,
            )
        else:
            await self.application.bot.send_message(
                chat_id=channel,
                text=caption,
                parse_mode=ParseMode.HTML,
                reply_markup=keyboard,
                disable_web_page_preview=False,
            )

        event_bus.log(f"Deal posted: {deal.title[:50]}", level=LogLevel.SUCCESS, source="telegram")

    @staticmethod
    def _format_deal_caption(deal: DealData) -> str:
        marketplace_name = "Shopee" if deal.marketplace == "shopee" else "Mercado Livre"
        lines = [f"<b>{deal.title}</b>", ""]
        if deal.original_price and deal.original_price > deal.price:
            lines.append(f"<s>R$ {deal.original_price:,.2f}</s>")
        lines.append(f"💰 <b>R$ {deal.price:,.2f}</b>")
        if deal.discount_percent:
            lines.append(f"🔥 {deal.discount_percent:.0f}% OFF")
        lines.append(f"\n<i>{marketplace_name}</i>")
        return "\n".join(lines)

    @staticmethod
    def _format_deal_preview(deal: DealData, public_url: str) -> str:
        marketplace_name = "Shopee" if deal.marketplace == "shopee" else "Mercado Livre"
        discount = f" ({deal.discount_percent:.0f}% off)" if deal.discount_percent else ""
        link_label = "Ver oferta" if deal.site_synced else "Link afiliado"
        return (
            f"✅ <b>{deal.title}</b>\n"
            f"R$ {deal.price:,.2f}{discount}\n"
            f"Fonte: {marketplace_name}\n"
            f"<a href='{public_url}'>{link_label}</a>"
        )
