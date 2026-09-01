"""Tests for WebUI offer review and publish routes."""

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from core.models import DealData, SourceType
from main import app
from tests.conftest import TEST_ADMINS

client = TestClient(app, raise_server_exceptions=False)


def _insert_pending_offer(tmp_path) -> int:
    import core.db as db_mod

    db_mod.dispose_db()
    db_path = tmp_path / "web_review.db"
    db_mod.DB_PATH = db_path
    db_mod._engine = None
    db_mod._SessionLocal = None
    db_mod.init_db()

    deal = DealData(
        title="Oferta Web Review",
        price=42.0,
        affiliate_url="https://affiliate.example.com/x",
        source_url="https://shopee.com.br/product/99",
        marketplace="shopee",
        source_type=SourceType.API,
    )
    row_id = db_mod.insert_offer(deal, source="bot")
    assert row_id is not None
    return row_id


class TestReviewPage:
    @patch("web.routes.get_settings")
    def test_admin_can_open_review(self, mock_settings):
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        mock_settings.return_value.site_base_url = "https://example.pages.dev"
        client.cookies.set("ot_session", TEST_ADMINS.admin_session())
        resp = client.get("/review")
        assert resp.status_code == 200
        assert "Revisão de ofertas" in resp.text
        client.cookies.clear()

    def test_unauthenticated_redirects_to_login(self):
        resp = client.get("/review", follow_redirects=False)
        assert resp.status_code == 303
        assert resp.headers["location"] == "/login"

    @patch("web.routes.get_settings")
    def test_non_admin_gets_403(self, mock_settings):
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        client.cookies.set("ot_session", TEST_ADMINS.regular_session())
        resp = client.get("/review")
        assert resp.status_code == 403
        client.cookies.clear()


class TestPublishOffer:
    @patch("web.routes.get_settings")
    @patch("web.routes.publish_offer_to_site", new_callable=AsyncMock)
    def test_admin_publish_success(self, mock_publish, mock_settings, tmp_path):
        mock_publish.return_value = True
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        row_id = _insert_pending_offer(tmp_path)

        client.cookies.set("ot_session", TEST_ADMINS.admin_session())
        resp = client.post(f"/api/offers/{row_id}/publish")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["published"] is True
        assert data["slug"]
        mock_publish.assert_awaited_once_with(row_id)
        client.cookies.clear()

    @patch("web.routes.get_settings")
    @patch("web.routes.publish_offer_to_site", new_callable=AsyncMock)
    def test_admin_publish_failure_returns_500(self, mock_publish, mock_settings, tmp_path):
        mock_publish.return_value = False
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        row_id = _insert_pending_offer(tmp_path)

        client.cookies.set("ot_session", TEST_ADMINS.admin_session())
        resp = client.post(f"/api/offers/{row_id}/publish")
        assert resp.status_code == 500
        data = resp.json()
        assert data["ok"] is False
        assert data["published"] is False
        client.cookies.clear()

    @patch("web.routes.get_settings")
    def test_non_admin_gets_403(self, mock_settings, tmp_path):
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        row_id = _insert_pending_offer(tmp_path)

        client.cookies.set("ot_session", TEST_ADMINS.regular_session())
        resp = client.post(f"/api/offers/{row_id}/publish")
        assert resp.status_code == 403
        assert resp.json()["error"] == "forbidden: admin only"
        client.cookies.clear()

    def test_unauthenticated_gets_401(self):
        resp = client.post("/api/offers/1/publish")
        assert resp.status_code == 401

    @patch("web.routes.get_settings")
    def test_publish_unknown_offer_404(self, mock_settings, tmp_path):
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        _insert_pending_offer(tmp_path)

        client.cookies.set("ot_session", TEST_ADMINS.admin_session())
        resp = client.post("/api/offers/99999/publish")
        assert resp.status_code == 404
        client.cookies.clear()


class TestReviewPartial:
    @patch("web.routes.get_settings")
    def test_partial_lists_pending_offer(self, mock_settings, tmp_path):
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        mock_settings.return_value.site_base_url = "https://example.pages.dev"
        row_id = _insert_pending_offer(tmp_path)

        client.cookies.set("ot_session", TEST_ADMINS.admin_session())
        resp = client.get("/partials/review")
        assert resp.status_code == 200
        assert "Oferta Web Review" in resp.text
        assert f"/api/offers/{row_id}/publish" in resp.text
        assert f"/api/offers/{row_id}/delete" in resp.text
        client.cookies.clear()


class TestDeleteOffer:
    @patch("web.routes.get_settings")
    def test_admin_delete_success(self, mock_settings, tmp_path):
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        row_id = _insert_pending_offer(tmp_path)

        client.cookies.set("ot_session", TEST_ADMINS.admin_session())
        resp = client.post(f"/api/offers/{row_id}/delete")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["deleted"] is True

        import core.db as db_mod
        assert db_mod.get_offer_by_id(row_id) is None
        client.cookies.clear()

    @patch("web.routes.get_settings")
    def test_non_admin_delete_forbidden(self, mock_settings, tmp_path):
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        row_id = _insert_pending_offer(tmp_path)

        client.cookies.set("ot_session", TEST_ADMINS.regular_session())
        resp = client.post(f"/api/offers/{row_id}/delete")
        assert resp.status_code == 403
        client.cookies.clear()


class TestDeleteAllPending:
    @patch("web.routes.get_settings")
    def test_admin_delete_all_pending(self, mock_settings, tmp_path):
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        import core.db as db_mod

        db_mod.dispose_db()
        db_path = tmp_path / "delete_all.db"
        db_mod.DB_PATH = db_path
        db_mod._engine = None
        db_mod._SessionLocal = None
        db_mod.init_db()

        from core.models import DealData, SourceType

        for title in ("A", "B", "C"):
            deal = DealData(
                title=f"Oferta {title}",
                price=10.0,
                affiliate_url="https://affiliate.example.com/x",
                source_url="https://shopee.com.br/p",
                marketplace="shopee",
                source_type=SourceType.API,
            )
            db_mod.insert_offer(deal, source="bot")

        client.cookies.set("ot_session", TEST_ADMINS.admin_session())
        resp = client.post("/api/offers/delete-all-pending")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["deleted_count"] == 3
        assert len(data["slugs"]) == 3
        assert db_mod.get_offers_pending_review() == []
        client.cookies.clear()

    @patch("web.routes.get_settings")
    def test_non_admin_delete_all_forbidden(self, mock_settings):
        mock_settings.return_value.webui_admin_usernames = [TEST_ADMINS.admin_user]
        client.cookies.set("ot_session", TEST_ADMINS.regular_session())
        resp = client.post("/api/offers/delete-all-pending")
        assert resp.status_code == 403
        client.cookies.clear()
