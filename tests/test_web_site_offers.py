"""Tests for WebUI site KV management routes."""

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from core.site_kv import SiteKvListResult
from main import app
from tests.conftest import TEST_ADMINS

client = TestClient(app, raise_server_exceptions=False)


class TestSiteOffersPage:
    @patch("web.routes.get_settings")
    def test_admin_can_open_site_offers_shell(self, mock_settings):
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        mock_settings.return_value.site_base_url = "https://example.pages.dev"

        client.cookies.set("ot_session", TEST_ADMINS.admin_session())
        resp = client.get("/site-offers")
        assert resp.status_code == 200
        assert "Ofertas no site" in resp.text
        assert "Carregando ofertas do KV" in resp.text
        client.cookies.clear()

    @patch("web.routes.get_settings")
    @patch("web.routes.fetch_site_offers", new_callable=AsyncMock)
    def test_partial_lists_kv_offers(self, mock_fetch, mock_settings):
        mock_fetch.return_value = SiteKvListResult(
            offers=[
                {
                    "slug": "prod-kv",
                    "title": "Prod KV",
                    "price": 10.0,
                    "marketplace": "shopee",
                    "on_homepage": True,
                    "has_lp": True,
                }
            ]
        )
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        mock_settings.return_value.site_base_url = "https://example.pages.dev"
        mock_settings.return_value.site_kv_timeout_seconds = 30.0

        client.cookies.set("ot_session", TEST_ADMINS.admin_session())
        resp = client.get("/partials/site-offers")
        assert resp.status_code == 200
        assert "prod-kv" in resp.text
        client.cookies.clear()

    @patch("web.routes.get_settings")
    def test_non_admin_gets_403(self, mock_settings):
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        client.cookies.set("ot_session", TEST_ADMINS.regular_session())
        resp = client.get("/site-offers")
        assert resp.status_code == 403
        client.cookies.clear()


class TestSiteOffersRemove:
    @patch("web.routes.get_settings")
    @patch("web.routes.remove_site_offers", new_callable=AsyncMock)
    @patch("web.routes.mark_offer_unpublished_by_slug")
    def test_admin_remove_from_homepage(self, mock_unpublish, mock_remove, mock_settings):
        mock_remove.return_value = {
            "ok": True,
            "removed": {"homepage": ["prod-kv"], "lp": []},
        }
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]

        client.cookies.set("ot_session", TEST_ADMINS.admin_session())
        resp = client.post(
            "/api/site-offers/remove",
            data={
                "slugs": ["prod-kv"],
                "remove_from_homepage": "true",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        mock_remove.assert_awaited_once()
        mock_unpublish.assert_called_once_with("prod-kv")
        client.cookies.clear()

    @patch("web.routes.get_settings")
    def test_non_admin_forbidden(self, mock_settings):
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        client.cookies.set("ot_session", TEST_ADMINS.regular_session())
        resp = client.post(
            "/api/site-offers/remove",
            data={"slugs": ["x"], "remove_lp": "true"},
        )
        assert resp.status_code == 403
        client.cookies.clear()

    @patch("web.routes.get_settings")
    def test_no_slugs_returns_400(self, mock_settings):
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        client.cookies.set("ot_session", TEST_ADMINS.admin_session())
        resp = client.post(
            "/api/site-offers/remove",
            data={"remove_lp": "true"},
        )
        assert resp.status_code == 400
        client.cookies.clear()
