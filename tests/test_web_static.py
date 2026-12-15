"""Static assets and cache-busting URL of the admin panel."""

from fastapi.testclient import TestClient

from main import app

client = TestClient(app, raise_server_exceptions=False)


def test_static_files_served():
    assert client.get("/static/app.css").status_code == 200
    assert client.get("/static/htmx.min.js").status_code == 200
    assert client.get("/static/favicon.png").status_code == 200


def test_login_links_versioned_css():
    resp = client.get("/login")
    assert resp.status_code == 200
    assert "/static/app.css?v=" in resp.text


def test_login_uses_favicon():
    assert "/static/favicon.png?v=" in client.get("/login").text
