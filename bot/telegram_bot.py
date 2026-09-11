"""Telegram bot engine — commands and deal posting."""

from __future__ import annotations

import re

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from adapters.mercadolivre import MercadoLivreAdapter, SharedCartNotSupportedError
from adapters.shopee import ShopeeAdapter
from bot.help_texts import (
    args_are_only_help_meta,
    args_contain_help,
    general_help,
    search_admin_help,
    search_admin_usage_short,
    search_help,
    search_usage_short,
    start_message,
)
from config import Settings
from core.bot_search import (
    AdminSearchFlags,
    BotSearchResult,
    parse_admin_flags,
    run_bot_search,
)
from core.models import DealData
from core.monitor import LogLevel, event_bus
from core.offer_ranking import get_candidate_price, load_search_filters
from core.router import AffiliateRouter
from core.scheduler import run_scheduled_search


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
        """Site LP URL when slug exists; affiliate URL as fallback."""
        if deal.slug:
            base = (self.settings.site_base_url or "").strip().rstrip("/")
            if base:
                return f"{base}/oferta/{deal.slug}"
        return deal.affiliate_url

    def build_application(self) -> Application:
        token = self.settings.telegram_bot_token.get_secret_value()
        if not token:
            raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")

        app = Application.builder().token(token).build()
        app.add_handler(CommandHandler("start", self.cmd_start))
        app.add_handler(CommandHandler("help", self.cmd_help))
        app.add_handler(CommandHandler("status", self.cmd_status))
        app.add_handler(CommandHandler("post", self.cmd_post))
        app.add_handler(CommandHandler("buscar_agora", self.cmd_buscar_agora))
        app.add_handler(CommandHandler("search", self.cmd_search))
        app.add_handler(CommandHandler("search_admin", self.cmd_search_admin))
        app.add_handler(
            MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_message)
        )
        self.application = app
        return app

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.message.reply_text(start_message(self._is_admin(update)))

    async def cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.message.reply_text(general_help(self._is_admin(update)))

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

    def _get_shopee_adapter(self) -> ShopeeAdapter:
        for adapter in self.router.adapters:
            if isinstance(adapter, ShopeeAdapter):
                return adapter
        raise RuntimeError("Shopee adapter is not configured")

    async def cmd_search(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        args = list(context.args or [])
        if args_contain_help(args):
            await update.message.reply_text(search_help(self._is_admin(update)))
            return
        if not args:
            await update.message.reply_text(search_usage_short())
            return
        query = " ".join(args).strip()
        if query.lower() in ("--help", "-h", "help"):
            await update.message.reply_text(search_help(self._is_admin(update)))
            return
        await self._run_search_command(update, query)

    async def cmd_search_admin(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        if not self._is_admin(update):
            await update.message.reply_text("Acesso negado.")
            return
        args = list(context.args or [])
        if args_contain_help(args) or args_are_only_help_meta(args):
            await update.message.reply_text(search_admin_help())
            return
        if not args:
            await update.message.reply_text(search_admin_usage_short())
            return
        flags, terms = parse_admin_flags(args)
        if not terms:
            if args_contain_help(args) or args_are_only_help_meta(args):
                await update.message.reply_text(search_admin_help())
                return
            await update.message.reply_text("Informe um termo ou link após as flags.")
            return
        query = " ".join(terms).strip()
        if query.lower() in ("--help", "-h", "help"):
            await update.message.reply_text(search_admin_help())
            return
        await self._run_search_command(update, query, admin_flags=flags)

    async def _run_search_command(
        self,
        update: Update,
        query: str,
        *,
        admin_flags: AdminSearchFlags | None = None,
    ) -> None:
        await update.message.reply_chat_action("typing")
        try:
            config = load_search_filters(self.settings.search_filters_path)
            shopee = self._get_shopee_adapter()
            run = await run_bot_search(
                shopee,
                self.router,
                query,
                config,
                admin_flags=admin_flags,
            )
        except Exception as exc:
            event_bus.log(
                f"/search failed: {exc}",
                level=LogLevel.ERROR,
                source="telegram",
            )
            await update.message.reply_text(
                "Falha ao buscar ofertas. Verifique os logs do dashboard."
            )
            return

        if run.errors:
            await update.message.reply_text(
                "Não foi possível completar a busca. Tente novamente em instantes."
            )
            return

        if not run.results:
            await update.message.reply_text(
                f"Nenhuma oferta encontrada para “{run.keyword}” com os filtros atuais."
            )
            return

        username = update.effective_user.username if update.effective_user else "?"
        event_bus.log(
            f"Search by @{username}: keyword={run.keyword!r} "
            f"results={len(run.results)} rejected={run.rejected_count}",
            source="telegram",
        )

        for item in run.results:
            await update.message.reply_chat_action("typing")
            await self._send_search_result_dm(update, item)

    async def _send_search_result_dm(
        self, update: Update, item: BotSearchResult
    ) -> None:
        if item.deal is not None:
            public_url = self._deal_public_url(item.deal)
            text = self._format_deal_preview(item.deal, public_url)
        else:
            public_url = item.public_url
            text = self._format_candidate_preview(item.candidate, public_url)

        await update.message.reply_text(
            text,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=False,
        )

    async def cmd_buscar_agora(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        if not self._is_admin(update):
            await update.message.reply_text("Acesso negado.")
            return

        await update.message.reply_chat_action("typing")
        await update.message.reply_text("Iniciando busca automática Shopee...")
        try:
            result = await run_scheduled_search(self.router)
            await update.message.reply_text(result.summary_text())
        except Exception as exc:
            event_bus.log(
                f"/buscar_agora failed: {exc}",
                level=LogLevel.ERROR,
                source="telegram",
            )
            await update.message.reply_text(
                "Falha ao executar a busca automática. Verifique os logs do dashboard."
            )

    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message or not update.message.text:
            return
        match = self.URL_PATTERN.search(update.message.text)
        if match:
            await self._process_url(update, match.group(0), publish=False)

    @staticmethod
    def _is_shared_cart_url(url: str) -> bool:
        return MercadoLivreAdapter._is_shared_cart_url(url)

    async def _process_url(
        self, update: Update, url: str, *, publish: bool = True
    ) -> DealData | None:
        await update.message.reply_chat_action("typing")
        if self._is_shared_cart_url(url):
            return await self._process_shared_cart_url(update, url, publish=publish)
        try:
            deal = await self.router.resolve(url)
            public_url = self._deal_public_url(deal)
            if publish and self.settings.telegram_deals_channel_id:
                await self.post_deal(deal, public_url=public_url)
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

    _SHARED_CART_UNSUPPORTED_MESSAGE = (
        "Carrinho compartilhado do <b>Mercado Livre</b> não pode ser processado "
        "automaticamente.\n"
        "Abra o link no navegador, copie o link de cada produto e envie aqui um por um."
    )

    async def _process_shared_cart_url(
        self, update: Update, url: str, *, publish: bool = True
    ) -> DealData | None:
        try:
            deals = await self.router.resolve_shared_cart(url)
        except SharedCartNotSupportedError:
            await update.message.reply_text(
                self._SHARED_CART_UNSUPPORTED_MESSAGE,
                parse_mode=ParseMode.HTML,
            )
            return None
        except Exception as exc:
            event_bus.log(str(exc), level=LogLevel.ERROR, source="telegram")
            await update.message.reply_text(
                "Carrinho vazio ou link expirado.",
                parse_mode=ParseMode.HTML,
            )
            return None

        if not deals:
            await update.message.reply_text(
                "Carrinho vazio ou link expirado.",
                parse_mode=ParseMode.HTML,
            )
            return None

        if len(deals) > 1:
            await update.message.reply_text(
                f"Carrinho com {len(deals)} produtos — processando...",
            )

        last_deal: DealData | None = None
        for deal in deals:
            public_url = self._deal_public_url(deal)
            if publish and self.settings.telegram_deals_channel_id:
                await self.post_deal(deal, public_url=public_url)
            await update.message.reply_text(
                self._format_deal_preview(deal, public_url),
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=False,
            )
            last_deal = deal

        return last_deal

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
    def _format_candidate_preview(candidate: dict, public_url: str) -> str:
        title = str(candidate.get("productName") or "Produto Shopee")
        price = get_candidate_price(candidate)
        discount_raw = candidate.get("priceDiscountRate")
        discount = ""
        try:
            if discount_raw is not None and float(discount_raw) > 0:
                discount = f" ({float(discount_raw):.0f}% off)"
        except (TypeError, ValueError):
            pass
        return (
            f"✅ <b>{title}</b>\n"
            f"R$ {price:,.2f}{discount}\n"
            f"Fonte: Shopee\n"
            f"<a href='{public_url}'>Ver produto na Shopee</a>"
        )

    @staticmethod
    def _format_deal_preview(deal: DealData, public_url: str) -> str:
        marketplace_name = "Shopee" if deal.marketplace == "shopee" else "Mercado Livre"
        discount = f" ({deal.discount_percent:.0f}% off)" if deal.discount_percent else ""
        uses_site_url = public_url != deal.affiliate_url
        if deal.needs_manual_review:
            link_label = "Ver oferta no site" if uses_site_url else "Link afiliado"
            review_note = (
                "\n<i>⚠️ Título/preço precisam de revisão manual no dashboard.</i>"
            )
        elif uses_site_url:
            link_label = "Ver oferta no site"
            review_note = (
                "\n<i>O link da oferta já funciona.</i>"
                "\n<i>Só aparece na página principal após revisão do administrador.</i>"
            )
        else:
            link_label = "Link afiliado"
            review_note = ""
        return (
            f"✅ <b>{deal.title}</b>\n"
            f"R$ {deal.price:,.2f}{discount}\n"
            f"Fonte: {marketplace_name}\n"
            f"<a href='{public_url}'>{link_label}</a>"
            f"{review_note}"
        )
