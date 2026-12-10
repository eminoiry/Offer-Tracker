"""Tests for URL resolver utilities."""

from adapters.url_resolver import (
    clean_affiliate_params,
    extract_ml_item_id,
    extract_shopee_item_id,
    is_affiliate_link,
    is_google_share,
)


class TestCleanAffiliateParams:
    def test_removes_matt_tool(self):
        url = "https://produto.mercadolivre.com.br/MLB-123?matt_tool=12345&other=value"
        result = clean_affiliate_params(url)
        assert "matt_tool" not in result
        assert "other=value" in result

    def test_removes_multiple_affiliate_params(self):
        url = "https://example.com?matt_tool=1&ua=abc&click_id=xyz&normal=1"
        result = clean_affiliate_params(url)
        assert "matt_tool" not in result
        assert "ua" not in result
        assert "click_id" not in result
        assert "normal=1" in result

    def test_preserves_clean_url(self):
        url = "https://example.com/product?category=1&sort=price"
        result = clean_affiliate_params(url)
        assert result == url

    def test_no_query_params(self):
        url = "https://example.com/product"
        result = clean_affiliate_params(url)
        assert result == url


class TestIsAffiliateLink:
    def test_meli_la_is_affiliate(self):
        assert is_affiliate_link("https://meli.la/abc123")

    def test_s_shopee_is_affiliate(self):
        assert is_affiliate_link("https://s.shopee.com.br/abc123")

    def test_matt_tool_is_affiliate(self):
        assert is_affiliate_link("https://example.com/product?matt_tool=123")

    def test_ua_param_is_affiliate(self):
        assert is_affiliate_link("https://example.com/product?ua=abc")

    def test_normal_link_not_affiliate(self):
        assert not is_affiliate_link("https://www.mercadolivre.com.br/produto/MLB123")

    def test_shopee_direct_not_affiliate(self):
        assert not is_affiliate_link("https://shopee.com.br/product/123/456")


class TestIsGoogleShare:
    def test_google_share(self):
        assert is_google_share("https://share.google/zsyrtPR2noeNM4wdC")

    def test_not_google_share(self):
        assert not is_google_share("https://google.com/search?q=test")


class TestExtractShopeeItemId:
    def test_dash_i_format(self):
        url = "https://shopee.com.br/Caneca-i.377241105.22599038006"
        assert extract_shopee_item_id(url) == "22599038006"

    def test_itemid_param(self):
        url = "https://shopee.com.br/product?itemid=99999"
        assert extract_shopee_item_id(url) == "99999"

    def test_no_match(self):
        url = "https://shopee.com.br/short/abc123"
        assert extract_shopee_item_id(url) is None


class TestExtractMlItemId:
    def test_mlb_dash_format(self):
        url = "https://produto.mercadolivre.com.br/MLB-5721390972"
        assert extract_ml_item_id(url) == "MLB-5721390972"

    def test_mlb_no_dash_format(self):
        url = "https://www.mercadolivre.com.br/produto/p/MLB26069306"
        assert extract_ml_item_id(url) == "MLB26069306"

    def test_no_match(self):
        url = "https://www.mercadolivre.com.br/produto"
        assert extract_ml_item_id(url) is None


def test_clean_unwraps_ml_account_verification_go_param():
    url = (
        "https://www.mercadolivre.com.br/gz/account-verification?go="
        "https%3A%2F%2Fwww.mercadolivre.com.br%2Fp%2FMLB78181309"
        "%3Fmatt_tool%3D1%26pdp_filters%3Ditem_id%253AMLB5121737265&tid=abc"
    )
    result = clean_affiliate_params(url)
    assert result.startswith("https://www.mercadolivre.com.br/p/MLB78181309")
    assert "matt_tool" not in result and "account-verification" not in result
