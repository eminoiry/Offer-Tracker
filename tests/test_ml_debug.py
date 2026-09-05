"""Tests for scripts/ml_debug.py helpers — offline, no Playwright."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from ml_debug import (
    is_interesting_url,
    resolve_url,
    session_not_saved_message,
    should_save_response_body,
)


class TestIsInterestingUrl:
    def test_mercadolivre_product(self):
        url = "https://www.mercadolivre.com.br/p/MLB123"
        assert is_interesting_url(url) is True

    def test_meli_la(self):
        assert is_interesting_url("https://meli.la/abc") is True

    def test_mlstatic(self):
        assert is_interesting_url("https://http2.mlstatic.com/D_NQ_NP_2X.webp") is True

    def test_unrelated_domain(self):
        assert is_interesting_url("https://www.google.com/search?q=ml") is False


class TestShouldSaveResponseBody:
    def test_shared_cart_path(self):
        url = "https://www.mercadolivre.com.br/gz/cart/v2/shared-cart?key=abc"
        assert should_save_response_body(url) is True

    def test_create_link_api(self):
        url = (
            "https://www.mercadolivre.com.br/affiliate-program/api/v2/"
            "affiliates/createLink"
        )
        assert should_save_response_body(url) is True

    def test_product_page_not_saved(self):
        assert should_save_response_body("https://www.mercadolivre.com.br/p/MLB1") is False


class TestResolveUrl:
    def test_preset_product(self):
        assert resolve_url("product").endswith("/p/MLB14683167")

    def test_full_https_url(self):
        url = "https://www.mercadolivre.com.br/p/MLB999"
        assert resolve_url(url) == url


class TestSessionNotSavedMessage:
    def test_blocked_page(self):
        msg = session_not_saved_message({"blocked": True, "login_page": False})
        assert "--save-session" in msg or "ml_login" in msg
        assert "captcha" in msg.lower() or "bloqueio" in msg.lower()

    def test_login_page(self):
        msg = session_not_saved_message({"blocked": False, "login_page": True})
        assert "login" in msg.lower()

    def test_ok_page(self):
        msg = session_not_saved_message({"blocked": False, "login_page": False})
        assert "ml_session.json" in msg
