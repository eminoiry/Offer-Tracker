"""Tests for WebUI admin-only routes (e.g. /api/shutdown)."""

from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from tests.conftest import TEST_ADMINS

client = TestClient(app, raise_server_exceptions=False)


class TestShutdownAdminOnly:
    @patch("web.routes.get_settings")
    def test_admin_can_shutdown(self, mock_settings):
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        client.cookies.set("ot_session", TEST_ADMINS.admin_session())
        resp = client.post("/api/shutdown")
        assert resp.status_code == 200
        assert resp.json()["status"] == "shutting_down"
        client.cookies.clear()

    @patch("web.routes.get_settings")
    def test_regular_user_gets_403(self, mock_settings):
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        client.cookies.set("ot_session", TEST_ADMINS.regular_session())
        resp = client.post("/api/shutdown")
        assert resp.status_code == 403
        assert resp.json()["error"] == "forbidden: admin only"
        client.cookies.clear()

    def test_unauthenticated_gets_401(self):
        resp = client.post("/api/shutdown")
        assert resp.status_code == 401
        assert resp.json()["error"] == "unauthorized"
