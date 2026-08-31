"""Tests for TelegramDealsBot public URL selection and sync failure handling."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import SecretStr

from bot.telegram_bot import TelegramDealsBot
from config import Settings
from core.models import DealData, SourceType


def _make_deal(
    *,
    site_synced: bool = True,
    slug: str = "produto-teste-abc123",
    affiliate_url: str = "https://affiliate.example.com/deal",
) -> DealData:
    return DealData(
        title="Produto Teste",
        price=99.9,
        affiliate_url=affiliate_url,
        source_url="https://shopee.com.br/product/1",
        marketplace="shopee",
        source_type=SourceType.API,
        site_synced=site_synced,
        slug=slug,
    )


@pytest.fixture
def settings() -> Settings:
    return Settings(
        site_base_url="https://example.pages.dev",
        telegram_deals_channel_id="@canal_teste",
        telegram_admin_usernames=["admin_user"],
    )


@pytest.fixture
def bot(settings: Settings) -> TelegramDealsBot:
    router = MagicMock()
    return TelegramDealsBot(settings, router)


class TestDealPublicUrl:
    def test_uses_site_lp_when_synced(self, bot: TelegramDealsBot):
        deal = _make_deal(site_synced=True, slug="fone-bluetooth")
        assert bot._deal_public_url(deal) == "https://example.pages.dev/oferta/fone-bluetooth"

    def test_fallback_affiliate_when_sync_failed(self, bot: TelegramDealsBot):
        deal = _make_deal(site_synced=False)
        assert bot._deal_public_url(deal) == "https://affiliate.example.com/deal"

    def test_fallback_affiliate_when_no_base_url(self, settings: Settings):
        settings.site_base_url = ""
        bot = TelegramDealsBot(settings, MagicMock())
        deal = _make_deal(site_synced=True)
        assert bot._deal_public_url(deal) == "https://affiliate.example.com/deal"


class TestFormatDealPreview:
    def test_preview_contains_site_url_when_synced(self, bot: TelegramDealsBot):
        deal = _make_deal(site_synced=True, slug="fone-bluetooth")
        public_url = bot._deal_public_url(deal)
        text = bot._format_deal_preview(deal, public_url)
        assert "https://example.pages.dev/oferta/fone-bluetooth" in text
        assert "Ver oferta" in text

    def test_preview_contains_affiliate_when_sync_failed(self, bot: TelegramDealsBot):
        deal = _make_deal(site_synced=False)
        public_url = bot._deal_public_url(deal)
        text = bot._format_deal_preview(deal, public_url)
        assert "https://affiliate.example.com/deal" in text
        assert "Link afiliado" in text


@pytest.mark.asyncio
async def test_post_deal_uses_site_url_in_button_when_synced(bot: TelegramDealsBot):
    deal = _make_deal(site_synced=True, slug="fone-bluetooth")
    public_url = "https://example.pages.dev/oferta/fone-bluetooth"

    mock_app = MagicMock()
    mock_app.bot.send_message = AsyncMock()
    bot.application = mock_app

    await bot.post_deal(deal, public_url=public_url)

    keyboard = mock_app.bot.send_message.await_args.kwargs["reply_markup"]
    button_url = keyboard.inline_keyboard[0][0].url
    assert button_url == public_url


@pytest.mark.asyncio
async def test_post_deal_uses_affiliate_fallback_in_button_when_sync_failed(bot: TelegramDealsBot):
    deal = _make_deal(site_synced=False)
    public_url = deal.affiliate_url

    mock_app = MagicMock()
    mock_app.bot.send_message = AsyncMock()
    bot.application = mock_app

    await bot.post_deal(deal, public_url=public_url)

    keyboard = mock_app.bot.send_message.await_args.kwargs["reply_markup"]
    button_url = keyboard.inline_keyboard[0][0].url
    assert button_url == "https://affiliate.example.com/deal"


@pytest.mark.asyncio
async def test_process_url_notifies_admin_on_sync_failure(bot: TelegramDealsBot):
    deal = _make_deal(site_synced=False, slug="falha-sync")
    bot.router.resolve = AsyncMock(return_value=deal)

    update = MagicMock()
    update.message.reply_chat_action = AsyncMock()
    update.message.reply_text = AsyncMock()

    mock_app = MagicMock()
    mock_app.bot.send_message = AsyncMock()
    bot.application = mock_app

    with patch("bot.telegram_bot.notify_admins", AsyncMock()) as notify_mock:
        await bot._process_url(update, "https://shopee.com.br/product/1", publish=True)

    notify_mock.assert_awaited_once()
    admin_message = notify_mock.await_args.args[0]
    assert "falha-sync" in admin_message.lower() or "slug: falha-sync" in admin_message
    assert "https://affiliate.example.com/deal" in admin_message

    preview = update.message.reply_text.await_args.args[0]
    assert "https://affiliate.example.com/deal" in preview


@pytest.mark.asyncio
async def test_process_url_uses_site_url_in_preview_when_synced(bot: TelegramDealsBot):
    deal = _make_deal(site_synced=True, slug="ok-sync")
    bot.router.resolve = AsyncMock(return_value=deal)

    update = MagicMock()
    update.message.reply_chat_action = AsyncMock()
    update.message.reply_text = AsyncMock()

    mock_app = MagicMock()
    mock_app.bot.send_message = AsyncMock()
    bot.application = mock_app

    with patch("bot.telegram_bot.notify_admins", AsyncMock()) as notify_mock:
        await bot._process_url(update, "https://shopee.com.br/product/1", publish=True)

    notify_mock.assert_not_awaited()
    preview = update.message.reply_text.await_args.args[0]
    assert "https://example.pages.dev/oferta/ok-sync" in preview
