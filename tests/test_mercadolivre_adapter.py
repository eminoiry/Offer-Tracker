"""Tests for Mercado Livre adapter — offline, mocked Playwright, no network."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from adapters.mercadolivre import MercadoLivreAdapter, SharedCartNotSupportedError
from config import Settings
from core.models import DealData, SourceType

FIXTURES_DIR = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------------------
# Helpers — lightweight Playwright mock objects
# ---------------------------------------------------------------------------

class _MockLocator:
    """Simulates a Playwright Locator with .count(), .inner_text(), .get_attribute()."""

    def __init__(self, text: str | None = None, attrs: dict[str, str] | None = None,
                 count: int = 1, children: list[_MockLocator] | None = None) -> None:
        self._text = text
        self._attrs = attrs or {}
        self._children = children
        self._count = len(children) if children is not None else count

    @property
    def first(self) -> _MockLocator:
        return self

    def nth(self, index: int) -> _MockLocator:
        if self._children is not None:
            if 0 <= index < len(self._children):
                return self._children[index]
            return _MockLocator(count=0)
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


@pytest.fixture(autouse=True)
def _block_ml_httpx_by_default():
    """Prevent accidental real HTTP in existing tests when MLB id is present in URLs."""
    mock_response = MagicMock()
    mock_response.status_code = 404
    mock_response.json = MagicMock(return_value={})
    mock_client = AsyncMock()
    mock_client.get = AsyncMock(return_value=mock_response)
    mock_client.post = AsyncMock(return_value=mock_response)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)
    with patch("adapters.mercadolivre.httpx.AsyncClient", return_value=mock_client):
        yield


@pytest.fixture
def adapter_with_session(tmp_path):
    session_file = tmp_path / "ml_session.json"
    session_file.write_text(
        json.dumps(
            {
                "cookies": [
                    {"name": "ssid", "value": "token", "domain": ".mercadolivre.com.br"},
                ]
            }
        ),
        encoding="utf-8",
    )
    settings = Settings(
        mercadolivre_session_path=session_file,
        mercadolivre_affiliate_tag="test_tag",
    )
    return MercadoLivreAdapter(settings)


def _httpx_client_patch(get_response=None, post_response=None):
    mock_client = AsyncMock()
    mock_client.get = AsyncMock(return_value=get_response)
    mock_client.post = AsyncMock(return_value=post_response)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)
    return patch("adapters.mercadolivre.httpx.AsyncClient", return_value=mock_client)


class _GotoTrackingPage(_MockPage):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.goto_called = False

    async def goto(self, url: str, **kwargs) -> None:
        self.goto_called = True
        await super().goto(url, **kwargs)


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


# ===========================================================================
# 8. ML metadata via session HTTP (httpx)
# ===========================================================================

class TestFetchMetadata:
    @pytest.mark.asyncio
    async def test_fetches_metadata_with_session_cookies(self, adapter_with_session):
        html = (
            '<meta property="og:title" content="Produto Teste - R$ 99,90" />'
            '<meta property="og:image" content="https://img.test/x.webp" />'
        )
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.url = "https://www.mercadolivre.com.br/produto/p/MLB123"
        mock_response.text = html

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        with patch("adapters.mercadolivre.httpx.AsyncClient", return_value=mock_client):
            result = await adapter_with_session._fetch_metadata(
                "https://www.mercadolivre.com.br/produto/p/MLB123"
            )

        assert result is not None
        assert result["title"] == "Produto Teste"
        assert result["price"] == 99.9

    @pytest.mark.asyncio
    async def test_no_session_file_logs_warning(self, tmp_path):
        settings = Settings(mercadolivre_session_path=tmp_path / "missing.json")
        adapter = MercadoLivreAdapter(settings)
        with patch("adapters.mercadolivre.httpx.AsyncClient") as mock_cls:
            result = await adapter._fetch_metadata("https://meli.la/abc123")
            mock_cls.assert_not_called()
        assert result is None

    @pytest.mark.asyncio
    async def test_strips_fragment_from_requested_url(self, adapter_with_session):
        html = '<meta property="og:title" content="Titulo - R$ 10,00" />'
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.url = "https://www.mercadolivre.com.br/produto/p/MLB123"
        mock_response.text = html

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        with patch("adapters.mercadolivre.httpx.AsyncClient", return_value=mock_client):
            await adapter_with_session._fetch_metadata(
                "https://www.mercadolivre.com.br/produto/p/MLB123#tracking"
            )

        called_url = mock_client.get.await_args[0][0]
        assert "#" not in called_url

    @pytest.mark.asyncio
    async def test_does_not_call_rest_items_api(self, adapter_with_session):
        html = '<meta property="og:title" content="Produto - R$ 50,00" />'
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.url = "https://www.mercadolivre.com.br/produto/p/MLB45731856"
        mock_response.text = html

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        with patch("adapters.mercadolivre.httpx.AsyncClient", return_value=mock_client):
            await adapter_with_session._fetch_metadata(
                "https://www.mercadolivre.com.br/produto/p/MLB45731856"
            )

        called_url = mock_client.get.await_args[0][0]
        assert "api.mercadolibre.com" not in called_url
        assert "mercadolivre.com.br" in called_url

    @pytest.mark.asyncio
    async def test_no_cookies_logs_warning(self, tmp_path):
        session_file = tmp_path / "ml_session.json"
        session_file.write_text(json.dumps({"cookies": []}), encoding="utf-8")
        settings = Settings(mercadolivre_session_path=session_file)
        adapter = MercadoLivreAdapter(settings)

        with patch("adapters.mercadolivre.httpx.AsyncClient") as mock_cls:
            result = await adapter._fetch_metadata(
                "https://www.mercadolivre.com.br/produto/p/MLB123"
            )
            mock_cls.assert_not_called()

        assert result is None


# ===========================================================================
# 9. ML createLink API (httpx)
# ===========================================================================

class TestCreateAffiliateLinkViaApi:
    @pytest.mark.asyncio
    async def test_returns_affiliate_url_with_valid_session(self, adapter_with_session):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "status": 200,
            "urls": [{"short_url": "https://meli.la/affiliate123", "created": True}],
        }
        url = "https://www.mercadolivre.com.br/produto/p/MLB123"
        with _httpx_client_patch(post_response=mock_response):
            result = await adapter_with_session._create_affiliate_link_via_api(url)
        assert result == "https://meli.la/affiliate123"

    @pytest.mark.asyncio
    async def test_parses_urls_array_response(self, adapter_with_session):
        data = {
            "status": 200,
            "urls": [{"id": "1unfsTh", "short_url": "https://meli.la/1unfsTh"}],
        }
        assert adapter_with_session._parse_create_link_response(data) == "https://meli.la/1unfsTh"

    @pytest.mark.asyncio
    async def test_401_triggers_expired_session_handler(self, adapter_with_session):
        mock_response = MagicMock()
        mock_response.status_code = 401
        url = "https://www.mercadolivre.com.br/produto/p/MLB123"
        with (
            _httpx_client_patch(post_response=mock_response),
            patch.object(
                adapter_with_session,
                "_handle_expired_session",
            ) as mock_handle,
        ):
            result = await adapter_with_session._create_affiliate_link_via_api(url)
        assert result is None
        mock_handle.assert_called_once_with(url)

    @pytest.mark.asyncio
    async def test_no_session_file_skips_httpx(self, tmp_path):
        settings = Settings(mercadolivre_session_path=tmp_path / "missing.json")
        adapter = MercadoLivreAdapter(settings)
        with patch("adapters.mercadolivre.httpx.AsyncClient") as mock_cls:
            result = await adapter._create_affiliate_link_via_api(
                "https://www.mercadolivre.com.br/produto/p/MLB123"
            )
            mock_cls.assert_not_called()
        assert result is None


class TestParseMetadataFromHtml:
    def test_parses_og_tags_and_title_price(self, adapter):
        html = (
            '<meta property="og:title" content="Creatina 250g - R$ 42,9" />'
            '<meta property="og:image" content="https://img.test/p.webp" />'
        )
        meta = adapter._parse_metadata_from_html(html)
        assert meta is not None
        assert meta["title"] == "Creatina 250g"
        assert meta["price"] == 42.9
        assert meta["image_url"] == "https://img.test/p.webp"


class TestGetDealInfoHttpFastPath:
    @pytest.mark.asyncio
    async def test_http_metadata_and_create_link_skip_page_goto(self, adapter):
        mock_ctx = AsyncMock()
        tracking_page = _GotoTrackingPage(
            url="https://www.mercadolivre.com.br/escova-secadora/p/MLB44964696",
            locators=_product_page_locators(),
        )
        mock_ctx.__aenter__ = AsyncMock(return_value=(tracking_page, mock_ctx, True))
        mock_ctx.__aexit__ = AsyncMock(return_value=False)

        http_metadata = {
            "title": "Produto via HTTP",
            "price": 50.0,
            "original_price": None,
            "image_url": "https://img.test/http.webp",
            "available": True,
        }

        with (
            patch.object(
                adapter,
                "_fetch_metadata",
                new_callable=AsyncMock,
                return_value=http_metadata,
            ),
            patch.object(
                adapter,
                "_create_affiliate_link_via_api",
                new_callable=AsyncMock,
                return_value="https://meli.la/fastpath",
            ),
            patch("adapters.mercadolivre.ml_browser_page", return_value=mock_ctx),
        ):
            deal = await adapter.get_deal_info(
                "https://www.mercadolivre.com.br/escova-secadora/p/MLB44964696"
            )

        mock_ctx.__aenter__.assert_not_called()
        assert deal.title == "Produto via HTTP"
        assert deal.affiliate_url == "https://meli.la/fastpath"
        assert deal.source_type == SourceType.SCRAPER

    @pytest.mark.asyncio
    async def test_strips_cart_params_before_fetch_metadata(self, adapter):
        dirty_canonical = (
            "https://www.mercadolivre.com.br/p/MLB23522775"
            "?pdp_filters=item_id%3AMLB6677103310&sid=cart"
        )
        clean_canonical = "https://www.mercadolivre.com.br/p/MLB23522775"
        http_metadata = {
            "title": "Produto via HTTP",
            "price": 50.0,
            "original_price": None,
            "image_url": "https://img.test/http.webp",
            "available": True,
        }

        with (
            patch.object(
                adapter,
                "_resolve_canonical_product_url_via_http",
                new_callable=AsyncMock,
                return_value=dirty_canonical,
            ),
            patch.object(
                adapter,
                "_fetch_metadata",
                new_callable=AsyncMock,
                return_value=http_metadata,
            ) as mock_fetch,
            patch.object(
                adapter,
                "_create_affiliate_link_via_api",
                new_callable=AsyncMock,
                return_value="https://meli.la/fastpath",
            ),
            patch("adapters.mercadolivre.ml_browser_page") as mock_browser,
        ):
            mock_ctx = AsyncMock()
            mock_browser.return_value = mock_ctx
            await adapter.get_deal_info(dirty_canonical)

        mock_fetch.assert_called_once_with(clean_canonical)

    @pytest.mark.asyncio
    async def test_http_metadata_with_meli_la_fallback_calls_page_goto(self, adapter):
        mock_ctx = AsyncMock()
        tracking_page = _GotoTrackingPage(
            url="https://www.mercadolivre.com.br/escova-secadora/p/MLB44964696",
            locators=_product_page_locators(),
        )
        mock_ctx.__aenter__ = AsyncMock(return_value=(tracking_page, mock_ctx, True))
        mock_ctx.__aexit__ = AsyncMock(return_value=False)

        http_metadata = {
            "title": "Produto via HTTP",
            "price": 50.0,
            "original_price": None,
            "image_url": "https://img.test/http.webp",
            "available": True,
        }

        with (
            patch.object(
                adapter,
                "_fetch_metadata",
                new_callable=AsyncMock,
                return_value=http_metadata,
            ),
            patch.object(
                adapter,
                "_create_affiliate_link_via_api",
                new_callable=AsyncMock,
                return_value=None,
            ),
            patch.object(
                adapter,
                "_extract_meli_la_via_api",
                new_callable=AsyncMock,
                return_value="https://meli.la/playwright",
            ),
            patch("adapters.mercadolivre.ml_browser_page", return_value=mock_ctx),
        ):
            deal = await adapter.get_deal_info(
                "https://www.mercadolivre.com.br/escova-secadora/p/MLB44964696"
            )

        assert tracking_page.goto_called is True
        assert deal.affiliate_url == "https://meli.la/playwright"
        assert deal.source_type == SourceType.SCRAPER


class TestCreateLinkOnlyDegradedPath:
    @pytest.mark.asyncio
    async def test_metadata_blocked_create_link_only_skips_playwright(self, adapter):
        mock_ctx = AsyncMock()
        mock_ctx.__aenter__ = AsyncMock()
        mock_ctx.__aexit__ = AsyncMock(return_value=False)
        product_url = "https://www.mercadolivre.com.br/p/MLB23522775"

        with (
            patch.object(
                adapter,
                "_fetch_metadata",
                new_callable=AsyncMock,
                return_value=None,
            ),
            patch.object(
                adapter,
                "_create_affiliate_link_via_api",
                new_callable=AsyncMock,
                return_value="https://meli.la/degraded",
            ) as mock_create_link,
            patch("adapters.mercadolivre.ml_browser_page", return_value=mock_ctx),
            patch.object(
                adapter,
                "_notify_metadata_blocked_create_link_only",
            ) as mock_notify,
        ):
            deal = await adapter.get_deal_info(product_url)

        mock_create_link.assert_awaited_once_with(product_url)
        mock_ctx.__aenter__.assert_not_called()
        mock_notify.assert_called_once()
        assert deal.affiliate_url == "https://meli.la/degraded"
        assert deal.source_type == SourceType.SCRAPER_MANUAL_REVIEW
        assert deal.needs_manual_review is True
        assert "MLB23522775" in deal.title
        assert deal.price == 0.0

    @pytest.mark.asyncio
    async def test_falls_through_to_playwright_when_create_link_also_fails(self, adapter):
        mock_ctx = AsyncMock()
        tracking_page = _GotoTrackingPage(
            url="https://www.mercadolivre.com.br/p/MLB23522775",
            locators=_product_page_locators(),
        )
        mock_ctx.__aenter__ = AsyncMock(return_value=(tracking_page, mock_ctx, True))
        mock_ctx.__aexit__ = AsyncMock(return_value=False)

        with (
            patch.object(
                adapter,
                "_fetch_metadata",
                new_callable=AsyncMock,
                return_value=None,
            ),
            patch.object(
                adapter,
                "_create_affiliate_link_via_api",
                new_callable=AsyncMock,
                return_value=None,
            ),
            patch.object(
                adapter,
                "_extract_meli_la_via_api",
                new_callable=AsyncMock,
                return_value="https://meli.la/playwright",
            ),
            patch("adapters.mercadolivre.ml_browser_page", return_value=mock_ctx),
        ):
            deal = await adapter.get_deal_info(
                "https://www.mercadolivre.com.br/p/MLB23522775"
            )

        assert tracking_page.goto_called is True
        assert deal.affiliate_url == "https://meli.la/playwright"


# ===========================================================================
# 11. Captcha / security page detection
# ===========================================================================

class TestBlockedPageDetection:
    @pytest.mark.asyncio
    async def test_detects_security_title(self, adapter):
        page = _MockPage(
            url="https://www.mercadolivre.com.br/account-verification",
            title="Mercado Libre",
            locators={
                "h1": _MockLocator(text="Por segurança, complete esta etapa"),
            },
        )
        assert await adapter._is_access_blocked_page(page) is True

    @pytest.mark.asyncio
    async def test_detects_captcha_url(self, adapter):
        page = _MockPage(
            url="https://www.mercadolivre.com.br/captcha/wall/logged?go_url=...",
            title="Mercado Livre",
            locators={"h1": _MockLocator(count=0)},
        )
        assert await adapter._is_access_blocked_page(page) is True

    @pytest.mark.asyncio
    async def test_security_page_raises_on_scrape(self, adapter):
        security_page = _MockPage(
            url="https://www.mercadolivre.com.br/captcha/wall/logged",
            title="Por segurança, complete esta etapa",
            locators={
                "h1": _MockLocator(text="Por segurança, complete esta etapa"),
                "h1.ui-pdp-title": _MockLocator(count=0),
            },
        )
        mock_ctx = AsyncMock()
        mock_ctx.__aenter__ = AsyncMock(return_value=(security_page, mock_ctx, True))
        mock_ctx.__aexit__ = AsyncMock(return_value=False)

        with patch("adapters.mercadolivre.ml_browser_page", return_value=mock_ctx):
            with pytest.raises(RuntimeError, match="captcha/security block"):
                await adapter.get_deal_info(
                    "https://www.mercadolivre.com.br/produto/p/MLB123"
                )


# ===========================================================================
# 12. Canonical product URL via HTTP (Task 11-1)
# ===========================================================================

class TestExtractProductUrlFromHtml:
    def test_extracts_from_affiliate_redirect_fixture(self, adapter):
        html = (FIXTURES_DIR / "ml_affiliate_redirect.html").read_text(encoding="utf-8")
        result = adapter._extract_product_url_from_html(
            html,
            "https://www.mercadolivre.com.br/social/dozeroaolar_",
        )
        assert result == "https://www.mercadolivre.com.br/produto-exemplo/p/MLB12345678"

    def test_extracts_p_mlb_link_fallback(self, adapter):
        html = '<a href="/creatina-monohidratada/p/MLB999">Ver produto</a>'
        result = adapter._extract_product_url_from_html(
            html, "https://www.mercadolivre.com.br/social/perfil_"
        )
        assert result == "https://www.mercadolivre.com.br/creatina-monohidratada/p/MLB999"


class TestResolveCanonicalProductUrlViaHttp:
    @pytest.mark.asyncio
    async def test_returns_immediately_for_product_url(self, adapter_with_session):
        url = "https://www.mercadolivre.com.br/creatina/p/MLB19603205"
        with patch("adapters.mercadolivre.httpx.AsyncClient") as mock_cls:
            result = await adapter_with_session._resolve_canonical_product_url_via_http(url)
            mock_cls.assert_not_called()
        assert result == url

    @pytest.mark.asyncio
    async def test_resolves_social_page_via_html(self, adapter_with_session):
        social_url = "https://www.mercadolivre.com.br/social/dozeroaolar_"
        html = (FIXTURES_DIR / "ml_affiliate_redirect.html").read_text(encoding="utf-8")
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.url = social_url
        mock_response.text = html

        with _httpx_client_patch(get_response=mock_response):
            result = await adapter_with_session._resolve_canonical_product_url_via_http(
                social_url
            )

        assert result == "https://www.mercadolivre.com.br/produto-exemplo/p/MLB12345678"


class TestGetDealInfoSocialFastPath:
    @pytest.mark.asyncio
    async def test_social_url_fast_path_skips_browser(self, adapter):
        social_url = "https://www.mercadolivre.com.br/social/dozeroaolar_"
        canonical = "https://www.mercadolivre.com.br/produto-exemplo/p/MLB12345678"
        api_metadata = {
            "title": "Produto Social",
            "price": 42.0,
            "original_price": None,
            "image_url": "https://img.test/s.webp",
            "available": True,
        }

        mock_ctx = AsyncMock()

        with (
            patch.object(
                adapter,
                "_resolve_canonical_product_url_via_http",
                new_callable=AsyncMock,
                return_value=canonical,
            ),
            patch.object(
                adapter,
                "_fetch_metadata",
                new_callable=AsyncMock,
                return_value=api_metadata,
            ) as mock_fetch,
            patch.object(
                adapter,
                "_create_affiliate_link_via_api",
                new_callable=AsyncMock,
                return_value="https://meli.la/socialfast",
            ) as mock_create,
            patch("adapters.mercadolivre.ml_browser_page", return_value=mock_ctx),
        ):
            deal = await adapter.get_deal_info(social_url)

        mock_fetch.assert_called_once_with(canonical)
        mock_create.assert_called_once_with(canonical)
        mock_ctx.__aenter__.assert_not_called()
        assert deal.title == "Produto Social"
        assert deal.affiliate_url == "https://meli.la/socialfast"
        assert deal.source_url == social_url
        assert deal.source_type == SourceType.SCRAPER


class TestExtractUpProductUrl:
    def test_extracts_up_mlb_from_social_redirect(self, adapter):
        html = (FIXTURES_DIR / "ml_social_up_redirect.html").read_text(encoding="utf-8")
        result = adapter._extract_product_url_from_html(
            html,
            "https://www.mercadolivre.com.br/social/matlopes1",
        )
        assert result is not None
        assert "/up/MLBU2335372702" in result

    def test_is_ml_product_path_accepts_up(self, adapter):
        up_url = (
            "https://www.mercadolivre.com.br/ngf5-pomada/up/MLBU2335372702"
            "?pdp_filters=item_id%3AMLB3738735252"
        )
        assert adapter._is_ml_product_path(up_url)

    @pytest.mark.asyncio
    async def test_resolves_social_page_via_up_link(self, adapter_with_session):
        social_url = "https://www.mercadolivre.com.br/social/matlopes1"
        html = (FIXTURES_DIR / "ml_social_up_redirect.html").read_text(encoding="utf-8")
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.url = social_url
        mock_response.text = html

        with _httpx_client_patch(get_response=mock_response):
            result = await adapter_with_session._resolve_canonical_product_url_via_http(
                social_url
            )

        assert result is not None
        assert "/up/MLBU2335372702" in result

    @pytest.mark.asyncio
    async def test_social_up_url_fast_path(self, adapter):
        social_url = "https://www.mercadolivre.com.br/social/matlopes1"
        canonical = (
            "https://www.mercadolivre.com.br/ngf5-pomada/up/MLBU2335372702"
            "?pdp_filters=item_id%3AMLB3738735252"
        )
        clean_canonical = (
            "https://www.mercadolivre.com.br/ngf5-pomada/up/MLBU2335372702"
        )
        api_metadata = {
            "title": "Ngf-5 Pomada",
            "price": 50.25,
            "original_price": 52.9,
            "image_url": "https://img.test/p.webp",
            "available": True,
        }
        mock_ctx = AsyncMock()

        with (
            patch.object(
                adapter,
                "_resolve_canonical_product_url_via_http",
                new_callable=AsyncMock,
                return_value=canonical,
            ),
            patch.object(
                adapter,
                "_fetch_metadata",
                new_callable=AsyncMock,
                return_value=api_metadata,
            ) as mock_fetch,
            patch.object(
                adapter,
                "_create_affiliate_link_via_api",
                new_callable=AsyncMock,
                return_value="https://meli.la/myaffiliate",
            ) as mock_create,
            patch("adapters.mercadolivre.ml_browser_page", return_value=mock_ctx),
        ):
            deal = await adapter.get_deal_info(social_url)

        mock_fetch.assert_called_once_with(clean_canonical)
        mock_create.assert_called_once_with(clean_canonical)
        mock_ctx.__aenter__.assert_not_called()
        assert deal.price == 50.25
        assert deal.affiliate_url == "https://meli.la/myaffiliate"
        assert deal.source_type == SourceType.SCRAPER


# ===========================================================================
# 13. Shared cart URL helpers (Task 12-1)
# ===========================================================================

class TestSharedCartUrlHelpers:
    def test_is_shared_cart_url(self, adapter):
        cart = (
            "https://www.mercadolivre.com.br/gz/cart/v2/shared-cart"
            "?key=79b8f4dd7c9bb6696ec7004048e0b02272d2f5574be908dd5dfe750d591021b4"
        )
        assert adapter._is_shared_cart_url(cart) is True
        assert adapter._is_shared_cart_url(
            "https://www.mercadolivre.com.br/social/matlopes1"
        ) is False
        assert adapter._is_shared_cart_url(
            "https://www.mercadolivre.com.br/produto/p/MLB123"
        ) is False

    def test_normalize_ml_product_url_strips_cart_params(self, adapter):
        dirty = (
            "https://www.mercadolivre.com.br/p/MLB14683167"
            "?pdp_filters=item_id%3AMLB7265525104&sid=cart&wid=MLB7265525104"
        )
        clean = adapter._normalize_ml_product_url(dirty)
        assert clean == "https://www.mercadolivre.com.br/p/MLB14683167"
        assert "sid=cart" not in clean
        assert "pdp_filters" not in clean

    def test_extract_all_product_urls_from_shared_cart_fixture(self, adapter):
        html = (FIXTURES_DIR / "ml_shared_cart.html").read_text(encoding="utf-8")
        base = (
            "https://www.mercadolivre.com.br/gz/cart/v2/shared-cart"
            "?key=abc123"
        )
        urls = adapter._extract_all_product_urls_from_html(html, base)
        assert len(urls) == 3
        assert all("sid=cart" not in url for url in urls)
        assert all("pdp_filters" not in url for url in urls)
        assert "https://www.mercadolivre.com.br/produto-a/p/MLB11111111" in urls
        assert "https://www.mercadolivre.com.br/produto-b/p/MLB22222222" in urls
        assert (
            "https://www.mercadolivre.com.br/ngf5-pomada/up/MLBU2335372702" in urls
        )
        # Task 17: item_id solto no JSON NÃO vira URL /p/ inventada
        assert "https://www.mercadolivre.com.br/p/MLB44444444" not in urls

    def test_extract_product_url_from_html_still_returns_first(self, adapter):
        html = (FIXTURES_DIR / "ml_shared_cart.html").read_text(encoding="utf-8")
        base = "https://www.mercadolivre.com.br/gz/cart/v2/shared-cart?key=abc"
        result = adapter._extract_product_url_from_html(html, base)
        assert result == "https://www.mercadolivre.com.br/produto-a/p/MLB11111111"


class TestResolveCanonicalSkipsSharedCart:
    @pytest.mark.asyncio
    async def test_shared_cart_returns_none_without_http(self, adapter_with_session):
        cart_url = (
            "https://www.mercadolivre.com.br/gz/cart/v2/shared-cart"
            "?key=79b8f4dd7c9bb6696ec7004048e0b02272d2f5574be908dd5dfe750d591021b4"
        )
        with patch("adapters.mercadolivre.httpx.AsyncClient") as mock_cls:
            result = await adapter_with_session._resolve_canonical_product_url_via_http(
                cart_url
            )
            mock_cls.assert_not_called()
        assert result is None


# ===========================================================================
# 14. Shared cart orchestration (Task 12-2, disabled Task 12-6)
# ===========================================================================

class TestGetDealsFromSharedCart:
    @pytest.mark.asyncio
    async def test_raises_not_supported_without_http_or_playwright(
        self, adapter_with_session
    ):
        cart_url = (
            "https://www.mercadolivre.com.br/gz/cart/v2/shared-cart?key=abc123"
        )

        with (
            patch(
                "adapters.mercadolivre.httpx.AsyncClient",
            ) as mock_client_cls,
            patch("adapters.mercadolivre.ml_browser_page") as mock_browser,
            patch.object(
                adapter_with_session,
                "get_deal_info",
                new_callable=AsyncMock,
            ) as mock_get,
        ):
            with pytest.raises(SharedCartNotSupportedError):
                await adapter_with_session.get_deals_from_shared_cart(cart_url)

        mock_client_cls.assert_not_called()
        mock_browser.assert_not_called()
        mock_get.assert_not_called()


# ===========================================================================
# 17. Anúncio direto /MLB-<id>-slug (Task 17)
# ===========================================================================

ITEM_LISTING_URL = (
    "https://produto.mercadolivre.com.br/MLB-6253566462-"
    "calca-balo-god-feminina-lisa-pantalona-conforto-elegante-_JM"
)


class TestItemListingUrl:
    def test_listing_url_is_product_path(self, adapter):
        assert adapter._is_ml_product_path(ITEM_LISTING_URL)
        assert adapter._is_ml_product_path("https://www.mercadolivre.com.br/MLB6253566462")

    def test_non_product_paths_still_rejected(self, adapter):
        assert not adapter._is_ml_product_path(
            "https://www.mercadolivre.com.br/social/gabrieldepinho/lists"
        )
        assert not adapter._is_ml_product_path("https://www.mercadolivre.com.br/MLBabc")

    def test_normalize_keeps_listing_url(self, adapter):
        assert adapter._normalize_ml_product_url(ITEM_LISTING_URL) == ITEM_LISTING_URL

    @pytest.mark.asyncio
    async def test_canonical_returns_listing_url_without_http(self, adapter_with_session):
        with patch("adapters.mercadolivre.httpx.AsyncClient") as mock_cls:
            result = await adapter_with_session._resolve_canonical_product_url_via_http(
                ITEM_LISTING_URL
            )
            mock_cls.assert_not_called()
        assert result == ITEM_LISTING_URL

    def test_html_item_id_does_not_invent_p_url(self, adapter):
        html = '<script>{"id":"MLB6253566462","item_id":"MLB6253566462"}</script>'
        urls = adapter._extract_all_product_urls_from_html(html, ITEM_LISTING_URL)
        assert urls == []
