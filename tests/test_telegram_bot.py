"""Tests for TelegramDealsBot public URL selection and message handling."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import SecretStr

from bot.telegram_bot import TelegramDealsBot
from adapters.mercadolivre import SharedCartNotSupportedError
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


CART_URL = (
    "https://www.mercadolivre.com.br/gz/cart/v2/shared-cart?key=abc123"
)


@pytest.mark.asyncio
async def test_shared_cart_shows_unsupported_message(bot: TelegramDealsBot):
    bot.router.resolve_shared_cart = AsyncMock(
        side_effect=SharedCartNotSupportedError("not supported")
    )
    bot.router.resolve = AsyncMock()

    update = MagicMock()
    update.message.reply_chat_action = AsyncMock()
    update.message.reply_text = AsyncMock()

    result = await bot._process_url(update, CART_URL, publish=False)

    assert result is None
    bot.router.resolve.assert_not_awaited()
    bot.router.resolve_shared_cart.assert_awaited_once_with(CART_URL)
    assert update.message.reply_text.await_count == 1
    message = update.message.reply_text.await_args.args[0]
    assert "não pode ser processado automaticamente" in message
    assert "envie aqui um por um" in message


@pytest.mark.asyncio
async def test_shared_cart_empty_shows_specific_message(bot: TelegramDealsBot):
    bot.router.resolve_shared_cart = AsyncMock(return_value=[])

    update = MagicMock()
    update.message.reply_chat_action = AsyncMock()
    update.message.reply_text = AsyncMock()

    result = await bot._process_url(update, CART_URL, publish=False)

    assert result is None
    assert update.message.reply_text.await_count == 1
    assert "Carrinho vazio ou link expirado" in update.message.reply_text.await_args.args[0]


@pytest.mark.asyncio
async def test_cmd_post_shared_cart_shows_unsupported_message(bot: TelegramDealsBot):
    bot.router.resolve_shared_cart = AsyncMock(
        side_effect=SharedCartNotSupportedError("not supported")
    )

    update = MagicMock()
    update.effective_user.username = "admin_user"
    update.message.reply_chat_action = AsyncMock()
    update.message.reply_text = AsyncMock()

    context = MagicMock()
    context.args = [CART_URL]

    mock_app = MagicMock()
    bot.application = mock_app

    with patch.object(bot, "post_deal", AsyncMock()) as post_mock:
        await bot.cmd_post(update, context)

    post_mock.assert_not_awaited()
    assert update.message.reply_text.await_count == 1
    assert "não pode ser processado automaticamente" in update.message.reply_text.await_args.args[0]


@pytest.mark.asyncio
async def test_cmd_buscar_agora_admin_triggers_scheduler(bot: TelegramDealsBot):
    from core.scheduler import SchedulerRunResult

    update = MagicMock()
    update.effective_user.username = "admin_user"
    update.message.reply_chat_action = AsyncMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()

    mock_result = SchedulerRunResult(published=2, candidates_found=10)

    with patch(
        "bot.telegram_bot.run_scheduled_search",
        new=AsyncMock(return_value=mock_result),
    ) as search_mock:
        await bot.cmd_buscar_agora(update, context)

    search_mock.assert_awaited_once_with(bot.router)
    assert update.message.reply_text.await_count == 2
    assert "Novos na grade: 2" in update.message.reply_text.await_args.args[0]


@pytest.mark.asyncio
async def test_cmd_buscar_agora_denied_for_non_admin(bot: TelegramDealsBot):
    update = MagicMock()
    update.effective_user.username = "regular_user"
    update.message.reply_text = AsyncMock()
    context = MagicMock()

    with patch("bot.telegram_bot.run_scheduled_search", new=AsyncMock()) as search_mock:
        await bot.cmd_buscar_agora(update, context)

    search_mock.assert_not_awaited()
    assert "Acesso negado" in update.message.reply_text.await_args.args[0]


@pytest.mark.asyncio
async def test_cmd_help_user_vs_admin(bot: TelegramDealsBot):
    user_update = MagicMock()
    user_update.effective_user.username = "regular_user"
    user_update.message.reply_text = AsyncMock()

    admin_update = MagicMock()
    admin_update.effective_user.username = "admin_user"
    admin_update.message.reply_text = AsyncMock()

    context = MagicMock()

    await bot.cmd_help(user_update, context)
    await bot.cmd_help(admin_update, context)

    user_text = user_update.message.reply_text.await_args.args[0]
    admin_text = admin_update.message.reply_text.await_args.args[0]
    assert "/search" in user_text
    assert "/buscar_agora" not in user_text
    assert "/buscar_agora" in admin_text
    assert "/search_admin" in admin_text


@pytest.mark.asyncio
async def test_cmd_search_help_does_not_run_search(bot: TelegramDealsBot):
    update = MagicMock()
    update.effective_user.username = "user1"
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = ["--help"]

    with patch("bot.telegram_bot.run_bot_search", new=AsyncMock()) as search_mock:
        await bot.cmd_search(update, context)

    search_mock.assert_not_awaited()
    assert "/search <termo" in update.message.reply_text.await_args.args[0]


@pytest.mark.asyncio
async def test_cmd_search_help_admin_includes_search_admin(bot: TelegramDealsBot):
    update = MagicMock()
    update.effective_user.username = "admin_user"
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = ["--help"]

    await bot.cmd_search(update, context)

    assert "/search_admin --help" in update.message.reply_text.await_args.args[0]


@pytest.mark.asyncio
async def test_cmd_search_admin_help_denied_for_non_admin(bot: TelegramDealsBot):
    update = MagicMock()
    update.effective_user.username = "regular_user"
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = ["--help"]

    await bot.cmd_search_admin(update, context)

    assert "Acesso negado" in update.message.reply_text.await_args.args[0]


@pytest.mark.asyncio
async def test_cmd_search_admin_help_lists_flags(bot: TelegramDealsBot):
    update = MagicMock()
    update.effective_user.username = "admin_user"
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = ["--help"]

    with patch("bot.telegram_bot.run_bot_search", new=AsyncMock()) as search_mock:
        await bot.cmd_search_admin(update, context)

    search_mock.assert_not_awaited()
    text = update.message.reply_text.await_args.args[0]
    assert "--sem-afiliado" in text
    assert "--ordem=preco" in text


@pytest.mark.asyncio
async def test_cmd_search_empty_args_shows_usage(bot: TelegramDealsBot):
    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = []

    await bot.cmd_search(update, context)

    text = update.message.reply_text.await_args.args[0]
    assert "Uso: /search" in text
    assert "/search --help" in text


@pytest.mark.asyncio
async def test_cmd_search_sends_sequential_previews(bot: TelegramDealsBot):
    from core.bot_search import BotSearchResult, BotSearchRun

    deal = _make_deal(slug="search-offer")
    run = BotSearchRun(
        keyword="fone",
        results=[
            BotSearchResult(candidate={}, deal=deal, public_url="", score=1.0),
            BotSearchResult(candidate={}, deal=deal, public_url="", score=0.5),
        ],
    )

    update = MagicMock()
    update.effective_user.username = "user1"
    update.message.reply_chat_action = AsyncMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = ["fone bluetooth"]

    with patch("bot.telegram_bot.load_search_filters"), patch.object(
        bot, "_get_shopee_adapter", return_value=MagicMock()
    ), patch(
        "bot.telegram_bot.run_bot_search", new=AsyncMock(return_value=run)
    ):
        await bot.cmd_search(update, context)

    assert update.message.reply_text.await_count == 2
    for call in update.message.reply_text.await_args_list:
        assert call.kwargs.get("disable_web_page_preview") is False


@pytest.mark.asyncio
async def test_cmd_search_admin_denied_for_non_admin(bot: TelegramDealsBot):
    update = MagicMock()
    update.effective_user.username = "regular_user"
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = ["fone"]

    await bot.cmd_search_admin(update, context)

    assert "Acesso negado" in update.message.reply_text.await_args.args[0]


@pytest.mark.asyncio
async def test_cmd_search_admin_sem_afiliado_preview(bot: TelegramDealsBot):
    from core.bot_search import BotSearchResult, BotSearchRun

    candidate = {
        "productName": "Furadeira",
        "priceMin": "199.90",
        "productLink": "https://shopee.com.br/furadeira-i.1.9",
    }
    run = BotSearchRun(
        keyword="furadeira",
        results=[
            BotSearchResult(
                candidate=candidate,
                deal=None,
                public_url=candidate["productLink"],
                score=1.0,
            )
        ],
    )

    update = MagicMock()
    update.effective_user.username = "admin_user"
    update.message.reply_chat_action = AsyncMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.args = ["--sem-afiliado", "furadeira"]

    with patch("bot.telegram_bot.load_search_filters"), patch.object(
        bot, "_get_shopee_adapter", return_value=MagicMock()
    ), patch(
        "bot.telegram_bot.run_bot_search", new=AsyncMock(return_value=run)
    ) as search_mock:
        await bot.cmd_search_admin(update, context)

    search_mock.assert_awaited_once()
    admin_flags = search_mock.await_args.kwargs["admin_flags"]
    assert admin_flags.sem_afiliado is True
    text = update.message.reply_text.await_args.args[0]
    assert "Furadeira" in text
    assert candidate["productLink"] in text


@pytest.mark.asyncio
async def test_single_product_still_uses_resolve(bot: TelegramDealsBot):
    deal = _make_deal(site_synced=False, slug="single-product")
    bot.router.resolve = AsyncMock(return_value=deal)
    bot.router.resolve_shared_cart = AsyncMock()

    update = MagicMock()
    update.message.reply_chat_action = AsyncMock()
    update.message.reply_text = AsyncMock()

    await bot._process_url(update, "https://shopee.com.br/product/1", publish=False)

    bot.router.resolve.assert_awaited_once()
    bot.router.resolve_shared_cart.assert_not_awaited()
