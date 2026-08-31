"""Tests for Mercado Livre adapter — offline, mocked Playwright, no network."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from adapters.mercadolivre import MercadoLivreAdapter
from config import Settings
from core.models import SourceType

FIXTURES_DIR = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------------------
# Helpers — lightweight Playwright mock objects
# ---------------------------------------------------------------------------

class _MockLocator:
    """Simulates a Playwright Locator with .count(), .inner_text(), .get_attribute()."""

    def __init__(self, text: str | None = None, attrs: dict[str, str] | None = None,
                 count: int = 1) -> None:
        self._text = text
        self._attrs = attrs or {}
        self._count = count

    @property
    def first(self) -> _MockLocator:
        return self

    async def count(self) -> int:
        return self._count

    async def inner_text(self) -> str:
        return self._text or ""

    async def get_attribute(self, name: str) -> str | None:
        return self._attrs.get(name)

    async def click(self) -> None:
        pass


class _ClickTrackingLocator(_MockLocator):
    """Mock locator that records whether click() was invoked."""

    def __init__(self, count: int = 1) -> None:
        super().__init__(count=count)
        self.clicked = False

    async def click(self) -> None:
        self.clicked = True


class _MockPage:
    """Simulates a Playwright Page backed by a selector→value map."""

    def __init__(self, url: str = "https://www.mercadolivre.com.br/produto/p/MLB123",
                 title: str = "Produto - Mercado Livre",
                 locators: dict[str, _MockLocator] | None = None) -> None:
        self.url = url
        self._title = title
        self._locators: dict[str, _MockLocator] = locators or {}
        self._event_handlers: dict[str, list] = {}

    async def goto(self, url: str, **kwargs) -> None:
        self.url = url

    async def wait_for_timeout(self, ms: int) -> None:
        pass

    async def title(self) -> str:
        return self._title

    def locator(self, selector: str) -> _MockLocator:
        return self._locators.get(selector, _MockLocator(count=0))

    def on(self, event: str, handler) -> None:
        self._event_handlers.setdefault(event, []).append(handler)

    async def add_init_script(self, script: str) -> None:
        pass


def _product_page_locators() -> dict[str, _MockLocator]:
    """Return locator map that mimics the fixture ML product page."""
    return {
        "h1.ui-pdp-title": _MockLocator(text="Escova Secadora Space Shine Mondial Lilás 1300w Es-21 - Lilás"),
        "h1": _MockLocator(text="Escova Secadora Space Shine Mondial Lilás 1300w Es-21 - Lilás"),
        "meta[property='og:title']": _MockLocator(
            attrs={"content": "Escova Secadora Space Shine Mondial Lilás 1300w Es-21 - Lilás"}
        ),
        "meta[itemprop='price']": _MockLocator(attrs={"content": "189.99"}),
        "meta[property='product:price:amount']": _MockLocator(attrs={"content": "189.99"}),
        ".ui-pdp-price__second-line .andes-money-amount__fraction": _MockLocator(text="189"),
        ".ui-pdp-price .andes-money-amount__fraction": _MockLocator(text="189"),
        ".ui-pdp-price__original-value .andes-money-amount__fraction": _MockLocator(text="249"),
        "s .andes-money-amount__fraction": _MockLocator(text="249"),
        ".andes-money-amount--previous .andes-money-amount__fraction": _MockLocator(text="249"),
        "meta[property='og:image']": _MockLocator(
            attrs={"content": "https://http2.mlstatic.com/D_NQ_NP_2X_123456-MLA5000000000_000000-F.webp"}
        ),
        "figure img": _MockLocator(
            attrs={"src": "https://http2.mlstatic.com/D_NQ_NP_2X_123456-MLA5000000000_000000-F.webp"}
        ),
        "button.generate_link_button": _MockLocator(count=0),
        'button:has-text("Compartilhar")': _MockLocator(count=0),
        'a:has-text("Ir para o produto")': _MockLocator(count=0),
        'a:has-text("Ir para produto")': _MockLocator(count=0),
        'button:has-text("Ir para o produto")': _MockLocator(count=0),
        'button:has-text("Ir para produto")': _MockLocator(count=0),
        'a[href*="/p/MLB"]': _MockLocator(count=0),
        'a[href*="MLB"]': _MockLocator(count=0),
        'form[action*="login"], form[action*="sign-in"]': _MockLocator(count=0),
    }


def _login_page_locators() -> dict[str, _MockLocator]:
    """Return locator map that mimics a ML login page."""
    return {
        "h1.ui-pdp-title": _MockLocator(count=0),
        "h1": _MockLocator(count=0),
        "meta[property='og:title']": _MockLocator(count=0),
        "meta[itemprop='price']": _MockLocator(count=0),
        "meta[property='product:price:amount']": _MockLocator(count=0),
        ".ui-pdp-price__second-line .andes-money-amount__fraction": _MockLocator(count=0),
        ".ui-pdp-price .andes-money-amount__fraction": _MockLocator(count=0),
        ".ui-pdp-price__original-value .andes-money-amount__fraction": _MockLocator(count=0),
        "s .andes-money-amount__fraction": _MockLocator(count=0),
        ".andes-money-amount--previous .andes-money-amount__fraction": _MockLocator(count=0),
        "meta[property='og:image']": _MockLocator(count=0),
        "figure img": _MockLocator(count=0),
        "button.generate_link_button": _MockLocator(count=0),
        'button:has-text("Compartilhar")': _MockLocator(count=0),
        'a:has-text("Ir para o produto")': _MockLocator(count=0),
        'a:has-text("Ir para produto")': _MockLocator(count=0),
        'button:has-text("Ir para o produto")': _MockLocator(count=0),
        'button:has-text("Ir para produto")': _MockLocator(count=0),
        'a[href*="/p/MLB"]': _MockLocator(count=0),
        'a[href*="MLB"]': _MockLocator(count=0),
        'form[action*="login"], form[action*="sign-in"]': _MockLocator(count=1),
    }


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def adapter():
    return MercadoLivreAdapter(Settings())


@pytest.fixture
def product_page():
    return _MockPage(
        url="https://www.mercadolivre.com.br/escova-secadora/p/MLB44964696",
        title="Escova Secadora Space Shine Mondial - Mercado Livre",
        locators=_product_page_locators(),
    )


@pytest.fixture
def login_page():
    return _MockPage(
        url="https://www.mercadolivre.com.br/jms/mlb/lgz/login?go=https%3A%2F%2Fwww.mercadolivre.com.br",
        title="Login ou Cadastro - Mercado Livre",
        locators=_login_page_locators(),
    )


# ===========================================================================
# 1. can_handle() — domain recognition
# ===========================================================================

class TestCanHandle:
    def test_mercadolivre_com_br(self, adapter):
        assert adapter.can_handle("https://www.mercadolivre.com.br/produto/p/MLB123")

    def test_produto_subdomain(self, adapter):
        assert adapter.can_handle("https://produto.mercadolivre.com.br/MLB-123")

    def test_click1_subdomain(self, adapter):
        assert adapter.can_handle("https://click1.mercadolivre.com.br/abc")

    def test_meli_la_domain(self, adapter):
        assert adapter.can_handle("https://meli.la/abc123")

    def test_shopee_not_ml(self, adapter):
        assert not adapter.can_handle("https://shopee.com.br/product/123/456")

    def test_amazon_not_ml(self, adapter):
        assert not adapter.can_handle("https://www.amazon.com.br/produto")

    def test_google_not_ml(self, adapter):
        assert not adapter.can_handle("https://google.com")

    def test_mercadolivre_without_www(self, adapter):
        assert adapter.can_handle("https://mercadolivre.com.br/produto")


# ===========================================================================
# 2. _parse_price() — Brazilian comma decimal, edge cases
# ===========================================================================

class TestParsePrice:
    def test_simple_integer(self, adapter):
        assert adapter._parse_price("189") == 189.0

    def test_comma_decimal(self, adapter):
        assert adapter._parse_price("189,99") == 189.99

    def test_brazilian_format_with_thousands(self, adapter):
        assert adapter._parse_price("1.234,56") == 1234.56

    def test_dot_decimal(self, adapter):
        assert adapter._parse_price("189.99") == 189.99

    def test_price_with_currency_symbol(self, adapter):
        assert adapter._parse_price("R$ 189,99") == 189.99

    def test_price_with_currency_and_thousands(self, adapter):
        assert adapter._parse_price("R$ 1.234,56") == 1234.56

    def test_empty_string(self, adapter):
        assert adapter._parse_price("") is None

    def test_non_numeric(self, adapter):
        assert adapter._parse_price("abc") is None

    def test_zero(self, adapter):
        assert adapter._parse_price("0") == 0.0

    def test_zero_comma(self, adapter):
        assert adapter._parse_price("0,00") == 0.0

    def test_large_price(self, adapter):
        assert adapter._parse_price("9.999,99") == 9999.99

    def test_small_decimal(self, adapter):
        assert adapter._parse_price("0,50") == 0.5

    def test_whitespace_only(self, adapter):
        assert adapter._parse_price("   ") is None


# ===========================================================================
# 3. DOM extraction — adapter methods against mocked Playwright page
# ===========================================================================

class TestExtractData:
    @pytest.mark.asyncio
    async def test_first_text_returns_h1(self, adapter, product_page):
        result = await adapter._first_text(product_page, ["h1.ui-pdp-title", "h1"])
        assert result == "Escova Secadora Space Shine Mondial Lilás 1300w Es-21 - Lilás"

    @pytest.mark.asyncio
    async def test_first_text_skips_empty_locators(self, adapter):
        page = _MockPage(locators={
            "h1.ui-pdp-title": _MockLocator(count=0),
            "h1": _MockLocator(text="Fallback Title"),
        })
        result = await adapter._first_text(page, ["h1.ui-pdp-title", "h1"])
        assert result == "Fallback Title"

    @pytest.mark.asyncio
    async def test_first_text_returns_none_when_nothing_matches(self, adapter):
        page = _MockPage(locators={
            "h1.ui-pdp-title": _MockLocator(count=0),
            "h1": _MockLocator(count=0),
        })
        result = await adapter._first_text(page, ["h1.ui-pdp-title", "h1"])
        assert result is None

    @pytest.mark.asyncio
    async def test_first_attr_returns_meta_content(self, adapter, product_page):
        result = await adapter._first_attr(product_page, "meta[property='og:image']", "content")
        assert result == "https://http2.mlstatic.com/D_NQ_NP_2X_123456-MLA5000000000_000000-F.webp"

    @pytest.mark.asyncio
    async def test_first_attr_returns_none_for_missing(self, adapter):
        page = _MockPage(locators={
            "meta[property='og:missing']": _MockLocator(count=0),
        })
        result = await adapter._first_attr(page, "meta[property='og:missing']", "content")
        assert result is None

    @pytest.mark.asyncio
    async def test_extract_price_from_meta(self, adapter, product_page):
        price = await adapter._extract_price(product_page)
        assert price == 189.99

    @pytest.mark.asyncio
    async def test_extract_price_fallback_to_fraction(self, adapter):
        page = _MockPage(locators={
            "meta[itemprop='price']": _MockLocator(count=0),
            "meta[property='product:price:amount']": _MockLocator(count=0),
            ".ui-pdp-price__second-line .andes-money-amount__fraction": _MockLocator(text="189"),
            ".ui-pdp-price .andes-money-amount__fraction": _MockLocator(text="189"),
        })
        price = await adapter._extract_price(page)
        assert price == 189.0

    @pytest.mark.asyncio
    async def test_extract_price_returns_none_when_nothing(self, adapter):
        page = _MockPage(locators={
            "meta[itemprop='price']": _MockLocator(count=0),
            "meta[property='product:price:amount']": _MockLocator(count=0),
            ".ui-pdp-price__second-line .andes-money-amount__fraction": _MockLocator(count=0),
            ".ui-pdp-price .andes-money-amount__fraction": _MockLocator(count=0),
        })
        price = await adapter._extract_price(page)
        assert price is None

    @pytest.mark.asyncio
    async def test_extract_original_price(self, adapter, product_page):
        price = await adapter._extract_original_price(product_page)
        assert price == 249.0

    @pytest.mark.asyncio
    async def test_extract_original_price_none_when_not_present(self, adapter):
        page = _MockPage(locators={
            ".ui-pdp-price__original-value .andes-money-amount__fraction": _MockLocator(count=0),
            "s .andes-money-amount__fraction": _MockLocator(count=0),
            ".andes-money-amount--previous .andes-money-amount__fraction": _MockLocator(count=0),
        })
        price = await adapter._extract_original_price(page)
        assert price is None


# ===========================================================================
# 4. Session expiry detection — _is_on_login_page()
# ===========================================================================

class TestSessionExpiryDetection:
    @pytest.mark.asyncio
    async def test_detects_login_url(self, adapter, login_page):
        assert await adapter._is_on_login_page(login_page) is True

    @pytest.mark.asyncio
    async def test_detects_sign_in_url(self, adapter):
        page = _MockPage(
            url="https://www.mercadolivre.com.br/sign-in",
            title="Sign In",
            locators=_login_page_locators(),
        )
        assert await adapter._is_on_login_page(page) is True

    @pytest.mark.asyncio
    async def test_detects_acesso_url(self, adapter):
        page = _MockPage(
            url="https://www.mercadolivre.com.br/acesso",
            title="Acesso",
            locators=_login_page_locators(),
        )
        assert await adapter._is_on_login_page(page) is True

    @pytest.mark.asyncio
    async def test_detects_login_form(self, adapter):
        page = _MockPage(
            url="https://www.mercadolivre.com.br/redirect",
            title="Redirecionando...",
            locators={
                'form[action*="login"], form[action*="sign-in"]': _MockLocator(count=1),
            },
        )
        assert await adapter._is_on_login_page(page) is True

    @pytest.mark.asyncio
    async def test_detects_login_title(self, adapter):
        page = _MockPage(
            url="https://www.mercadolivre.com.br/other-page",
            title="Fazer Login - Mercado Livre",
            locators={
                'form[action*="login"], form[action*="sign-in"]': _MockLocator(count=0),
            },
        )
        assert await adapter._is_on_login_page(page) is True

    @pytest.mark.asyncio
    async def test_not_login_on_product_page(self, adapter, product_page):
        assert await adapter._is_on_login_page(product_page) is False

    @pytest.mark.asyncio
    async def test_not_login_on_cadastro_url(self, adapter):
        page = _MockPage(
            url="https://www.mercadolivre.com.br/cadastro",
            title="Cadastre-se",
            locators=_login_page_locators(),
        )
        assert await adapter._is_on_login_page(page) is True


# ===========================================================================
# 5. Full get_deal_info flow — mocked browser context
# ===========================================================================

class TestGetDealInfoFlow:
    @pytest.mark.asyncio
    async def test_returns_deal_with_expected_fields(self, adapter, product_page):
        """End-to-end: get_deal_info with a fully mocked browser context."""
        mock_ctx = AsyncMock()
        mock_ctx.__aenter__ = AsyncMock(return_value=(product_page, mock_ctx, True))
        mock_ctx.__aexit__ = AsyncMock(return_value=False)

        with (
            patch("adapters.mercadolivre.ml_browser_page", return_value=mock_ctx),
            patch.object(adapter, "_extract_meli_la_via_api",
                         new_callable=AsyncMock, return_value="https://meli.la/abc123"),
        ):
            deal = await adapter.get_deal_info(
                "https://www.mercadolivre.com.br/escova-secadora/p/MLB44964696"
            )

        assert deal.title == "Escova Secadora Space Shine Mondial Lilás 1300w Es-21 - Lilás"
        assert deal.price == 189.99
        assert deal.original_price == 249.0
        assert deal.image_url == "https://http2.mlstatic.com/D_NQ_NP_2X_123456-MLA5000000000_000000-F.webp"
        assert deal.marketplace == "mercadolivre"
        assert deal.source_type == SourceType.SCRAPER

    @pytest.mark.asyncio
    async def test_expired_session_raises(self, adapter, login_page):
        """When session expires, get_deal_info should raise RuntimeError."""
        mock_ctx = AsyncMock()
        mock_ctx.__aenter__ = AsyncMock(return_value=(login_page, mock_ctx, True))
        mock_ctx.__aexit__ = AsyncMock(return_value=False)

        with patch("adapters.mercadolivre.ml_browser_page", return_value=mock_ctx):
            with pytest.raises(RuntimeError, match="ML session expired"):
                await adapter.get_deal_info(
                    "https://www.mercadolivre.com.br/produto/p/MLB123"
                )


# ===========================================================================
# 6. Affiliate redirect locator chain fix
# ===========================================================================

class TestAffiliateRedirectLocatorChain:
    @pytest.mark.asyncio
    async def test_uses_second_selector_when_first_empty(self, adapter):
        first = _ClickTrackingLocator(count=0)
        second = _ClickTrackingLocator(count=1)
        page = _MockPage(
            locators={
                'a:has-text("Ir para o produto")': first,
                'a:has-text("Ir para produto")': second,
            },
        )
        await adapter._follow_affiliate_redirect(page)
        assert not first.clicked
        assert second.clicked


# ===========================================================================
# 7. ML scrape concurrency semaphore
# ===========================================================================

class TestMlScrapeConcurrency:
    @pytest.mark.asyncio
    async def test_concurrent_scrapes_are_serialized(self):
        import adapters.mercadolivre as ml_mod

        ml_mod._ml_scrape_semaphore = None
        ml_mod._ml_scrape_semaphore_limit = None

        settings = Settings(max_concurrent_ml_scrapes=1)
        adapter = MercadoLivreAdapter(settings)
        order: list[str] = []

        class SlowCtx:
            async def __aenter__(self):
                order.append("enter")
                await asyncio.sleep(0.05)
                page = _MockPage(locators=_product_page_locators())
                return (page, AsyncMock(), True)

            async def __aexit__(self, *args):
                order.append("exit")

        def slow_browser_page(*args, **kwargs):
            return SlowCtx()

        with (
            patch("adapters.mercadolivre.ml_browser_page", side_effect=slow_browser_page),
            patch.object(
                adapter,
                "_extract_meli_la_via_api",
                new_callable=AsyncMock,
                return_value="https://meli.la/abc123",
            ),
        ):
            t1 = asyncio.create_task(
                adapter.get_deal_info("https://meli.la/a")
            )
            await asyncio.sleep(0.01)
            t2 = asyncio.create_task(
                adapter.get_deal_info("https://meli.la/b")
            )
            await asyncio.gather(t1, t2)

        assert order == ["enter", "exit", "enter", "exit"]
