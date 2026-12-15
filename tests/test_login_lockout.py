"""Limite de tentativas de senha no POST /login."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from main import app
from web import auth

client = TestClient(app, raise_server_exceptions=False, follow_redirects=False)


@pytest.fixture(autouse=True)
def _clean_fails():
    auth._login_fails.clear()
    yield
    auth._login_fails.clear()


def _login(password: str):
    return client.post("/login", data={"username": "admin", "password": password})


def test_blocks_after_max_failures_even_with_right_password():
    with patch("web.routes.verify_user", side_effect=lambda u, p, s=None: p == "certa"):
        for _ in range(auth.LOGIN_MAX_FAILS):
            assert "inv%C3%A1lidos" in _login("errada").headers["location"]
        blocked = _login("certa")
    assert "Muitas+tentativas" in blocked.headers["location"]


def test_success_clears_failures():
    with patch("web.routes.verify_user", side_effect=lambda u, p, s=None: p == "certa"):
        for _ in range(auth.LOGIN_MAX_FAILS - 1):
            _login("errada")
        assert _login("certa").headers["location"] == "/"
        for _ in range(auth.LOGIN_MAX_FAILS - 1):
            _login("errada")
        assert _login("certa").headers["location"] == "/"


def test_expired_session_is_rejected():
    token = auth.sign_session("admin")
    assert auth.verify_session(token) == "admin"
    with patch.object(auth, "SESSION_MAX_AGE_SECONDS", -1):
        assert auth.verify_session(token) is None


def test_partial_without_session_returns_401_and_hx_redirect():
    client.cookies.clear()
    resp = client.get("/partials/status")
    assert resp.status_code == 401
    assert resp.headers["HX-Redirect"] == "/login"
