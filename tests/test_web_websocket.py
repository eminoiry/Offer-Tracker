"""Tests for WebSocket admin access control."""

from unittest.mock import patch

import pytest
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


class TestWsLogsAdminOnly:
    @patch("web.routes.get_settings")
    def test_admin_can_connect(self, mock_settings):
        mock_settings.return_value.webui_admin_usernames = [ADMIN_USER]
        with client.websocket_connect(
            "/ws/logs",
            headers={"Cookie": f"ot_session={_admin_session()}"},
        ) as ws:
            # Admin connects successfully — server accepted and sent initial logs
            pass

    @patch("web.routes.get_settings")
    def test_non_admin_rejected(self, mock_settings):
        mock_settings.return_value.webui_admin_usernames = [ADMIN_USER]
        with pytest.raises(Exception):
            with client.websocket_connect(
                "/ws/logs",
                headers={"Cookie": f"ot_session={_regular_session()}"},
            ) as ws:
                pass

    def test_unauthenticated_rejected(self):
        with pytest.raises(Exception):
            with client.websocket_connect("/ws/logs") as ws:
                pass
