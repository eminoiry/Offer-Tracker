"""Tests for WebUI admin-only routes (e.g. /api/shutdown)."""

from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from web.auth import sign_session

client = TestClient(app, raise_server_exceptions=False)

ADMIN_USER = "seu_username"
REGULAR_USER = "bob"


def _admin_session() -> str:
    return sign_session(ADMIN_USER)


def _regular_session() -> str:
    return sign_session(REGULAR_USER)


class TestShutdownAdminOnly:
    @patch("web.routes.get_settings")
    def test_admin_can_shutdown(self, mock_settings):
        mock_settings.return_value.webui_admin_usernames = [ADMIN_USER]
        client.cookies.set("ot_session", _admin_session())
        resp = client.post("/api/shutdown")
        assert resp.status_code == 200
        assert resp.json()["status"] == "shutting_down"
        client.cookies.clear()

    @patch("web.routes.get_settings")
    def test_regular_user_gets_403(self, mock_settings):
        mock_settings.return_value.webui_admin_usernames = [ADMIN_USER]
        client.cookies.set("ot_session", _regular_session())
        resp = client.post("/api/shutdown")
        assert resp.status_code == 403
        assert resp.json()["error"] == "forbidden: admin only"
        client.cookies.clear()

    def test_unauthenticated_gets_401(self):
        resp = client.post("/api/shutdown")
        assert resp.status_code == 401
        assert resp.json()["error"] == "unauthorized"
