"""Tests for TelegramDealsBot public URL selection and message handling."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import SecretStr

from bot.telegram_bot import TelegramDealsBot
from config import Settings
from core.models import DealData, SourceType


def _make_deal(
    *,
    site_synced: bool = False,
    slug: str | None = "produto-teste-abc123",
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
    def test_uses_site_lp_when_slug_present(self, bot: TelegramDealsBot):
        deal = _make_deal(site_synced=False, slug="fone-bluetooth")
        assert bot._deal_public_url(deal) == "https://example.pages.dev/oferta/fone-bluetooth"

    def test_uses_site_lp_when_synced(self, bot: TelegramDealsBot):
        deal = _make_deal(site_synced=True, slug="fone-bluetooth")
        assert bot._deal_public_url(deal) == "https://example.pages.dev/oferta/fone-bluetooth"

    def test_fallback_affiliate_when_no_slug(self, bot: TelegramDealsBot):
        deal = _make_deal(site_synced=False, slug=None)
        assert bot._deal_public_url(deal) == "https://affiliate.example.com/deal"

    def test_fallback_affiliate_when_no_base_url(self, settings: Settings):
        settings.site_base_url = ""
        bot = TelegramDealsBot(settings, MagicMock())
        deal = _make_deal(site_synced=True)
        assert bot._deal_public_url(deal) == "https://affiliate.example.com/deal"


class TestFormatDealPreview:
    def test_preview_contains_site_url_and_review_note(self, bot: TelegramDealsBot):
        deal = _make_deal(site_synced=False, slug="fone-bluetooth")
        public_url = bot._deal_public_url(deal)
        text = bot._format_deal_preview(deal, public_url)
        assert "https://example.pages.dev/oferta/fone-bluetooth" in text
        assert "Ver oferta no site" in text
        assert "já funciona" in text
        assert "página principal" in text
        assert "revisão do administrador" in text

    def test_preview_contains_affiliate_when_no_site_url(self, bot: TelegramDealsBot):
        deal = _make_deal(site_synced=False, slug=None)
        public_url = bot._deal_public_url(deal)
        text = bot._format_deal_preview(deal, public_url)
        assert "https://affiliate.example.com/deal" in text
        assert "Link afiliado" in text
        assert "revisão" not in text.lower()


@pytest.mark.asyncio
async def test_post_deal_uses_site_url_in_button_when_slug_present(bot: TelegramDealsBot):
    deal = _make_deal(site_synced=False, slug="fone-bluetooth")
    public_url = "https://example.pages.dev/oferta/fone-bluetooth"

    mock_app = MagicMock()
    mock_app.bot.send_message = AsyncMock()
    bot.application = mock_app

    await bot.post_deal(deal, public_url=public_url)

    keyboard = mock_app.bot.send_message.await_args.kwargs["reply_markup"]
    button_url = keyboard.inline_keyboard[0][0].url
    assert button_url == public_url


@pytest.mark.asyncio
async def test_post_deal_uses_affiliate_fallback_in_button_when_no_slug(bot: TelegramDealsBot):
    deal = _make_deal(site_synced=False, slug=None)
    public_url = deal.affiliate_url

    mock_app = MagicMock()
    mock_app.bot.send_message = AsyncMock()
    bot.application = mock_app

    await bot.post_deal(deal, public_url=public_url)

    keyboard = mock_app.bot.send_message.await_args.kwargs["reply_markup"]
    button_url = keyboard.inline_keyboard[0][0].url
    assert button_url == "https://affiliate.example.com/deal"


@pytest.mark.asyncio
async def test_handle_message_does_not_post_to_channel(bot: TelegramDealsBot):
    deal = _make_deal(site_synced=False, slug="user-offer")
    bot.router.resolve = AsyncMock(return_value=deal)

    update = MagicMock()
    update.effective_user.username = "regular_user"
    update.message.text = "https://shopee.com.br/product/1"
    update.message.reply_chat_action = AsyncMock()
    update.message.reply_text = AsyncMock()

    mock_app = MagicMock()
    bot.application = mock_app

    with patch.object(bot, "post_deal", AsyncMock()) as post_mock:
        await bot.handle_message(update, MagicMock())

    post_mock.assert_not_awaited()
    preview = update.message.reply_text.await_args.args[0]
    assert "https://example.pages.dev/oferta/user-offer" in preview
    assert "já funciona" in preview
    assert "página principal" in preview


@pytest.mark.asyncio
async def test_cmd_post_admin_posts_to_channel(bot: TelegramDealsBot):
    deal = _make_deal(site_synced=False, slug="admin-post")
    bot.router.resolve = AsyncMock(return_value=deal)

    update = MagicMock()
    update.effective_user.username = "admin_user"
    update.message.reply_chat_action = AsyncMock()
    update.message.reply_text = AsyncMock()

    context = MagicMock()
    context.args = ["https://shopee.com.br/product/1"]

    mock_app = MagicMock()
    bot.application = mock_app

    with patch.object(bot, "post_deal", AsyncMock()) as post_mock:
        await bot.cmd_post(update, context)

    post_mock.assert_awaited_once()
    public_url = post_mock.await_args.kwargs["public_url"]
    assert public_url == "https://example.pages.dev/oferta/admin-post"


@pytest.mark.asyncio
async def test_process_url_private_reply_uses_site_url_without_sync(bot: TelegramDealsBot):
    deal = _make_deal(site_synced=False, slug="ok-sync")
    bot.router.resolve = AsyncMock(return_value=deal)

    update = MagicMock()
    update.message.reply_chat_action = AsyncMock()
    update.message.reply_text = AsyncMock()

    mock_app = MagicMock()
    bot.application = mock_app

    await bot._process_url(update, "https://shopee.com.br/product/1", publish=False)

    preview = update.message.reply_text.await_args.args[0]
    assert "https://example.pages.dev/oferta/ok-sync" in preview
    assert "Ver oferta no site" in preview
