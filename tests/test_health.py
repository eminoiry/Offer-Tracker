"""Tests for the public health check endpoint."""

from fastapi.testclient import TestClient

from main import app

client = TestClient(app, raise_server_exceptions=False)


class TestHealthEndpoint:
    def test_health_returns_200_without_auth(self):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}

    def test_health_no_session_cookie_required(self):
        client.cookies.clear()
        resp = client.get("/health")
        assert resp.status_code == 200
