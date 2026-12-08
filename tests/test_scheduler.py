"""Tests for core/scheduler.py — offline mocks, no real API."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import SecretStr

from adapters.shopee import ShopeeAdapter
from config import Settings
from core.db import insert_offer, mark_offer_published
from core.models import DealData, SourceType
from core.scheduler import run_scheduled_search


def _filters_file(tmp_path: Path, **overrides) -> Path:
    path = tmp_path / "search_filters.json"
    data = {
        "keywords": ["fone"],
        "shopee": {
            "min_commission_rate": 0.05,
            "min_discount_percent": 10,
            "min_sales": 100,
            "min_rating": 4.5,
            "max_price": 500,
            "pages_per_keyword": 1,
            "limit_per_page": 10,
            "sort_type": 5,
        },
        "blocked_keywords": ["vape"],
        "international_markers": ["shopee internacional"],
        "domestic_shipping": {
            "enabled": True,
            "prefer_v4_api": False,
            "fallback_to_markers": True,
        },
        "diversity": {
            "max_per_source_keyword": 1,
            "groups": [
                {"id": "eletronicos", "keywords": ["fone"], "max_offers": 2},
            ],
        },
        "max_offers_per_run": 2,
        "dedup_hours": 24,
    }
    data.update(overrides)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _candidate(name: str, item_id: str, link: str, **extra) -> dict:
    data = {
        "itemId": item_id,
        "shopId": "1",
        "productName": name,
        "commissionRate": "0.08",
        "priceDiscountRate": 20,
        "sales": 200,
        "ratingStar": "4.8",
        "priceMin": "99.90",
        "productLink": link,
        "offerLink": f"https://shope.ee/{item_id}",
    }
    data.update(extra)
    return data


@pytest.fixture
def router():
    settings = Settings(
        shopee_app_id="app",
        shopee_app_secret=SecretStr("secret"),
    )
    shopee = ShopeeAdapter(settings)
    router = MagicMock()
    router.adapters = [shopee]
    router.resolve = AsyncMock(
        side_effect=lambda url, source="scheduler": DealData(
            title=f"Deal {url}",
            price=99.9,
            affiliate_url="https://shope.ee/aff",
            source_url=url,
            marketplace="shopee",
            source_type=SourceType.API,
            slug=f"deal-{url.split('/')[-1]}",
        )
    )
    return router


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path):
    import core.db as db_mod

    db_path = tmp_path / "test_offers.db"
    db_mod.DB_PATH = db_path
    db_mod._engine = None
    db_mod._SessionLocal = None
    db_mod.init_db()
    yield
    db_mod._engine = None
    db_mod._SessionLocal = None


class TestRunScheduledSearch:
    @pytest.mark.asyncio
    async def test_happy_path_publishes(self, router, tmp_path):
        filters = _filters_file(
            tmp_path,
            keywords=["fone", "cabo"],
            diversity={
                "max_per_source_keyword": 1,
                "groups": [
                    {
                        "id": "eletronicos",
                        "keywords": ["fone", "cabo"],
                        "max_offers": 2,
                    },
                ],
            },
        )

        async def search_side_effect(keyword, **kwargs):
            if keyword == "fone":
                return [_candidate("Fone A", "1", "https://shopee.com.br/a-i.1.1")]
            if keyword == "cabo":
                return [_candidate("Cabo B", "2", "https://shopee.com.br/b-i.1.2")]
            return []

        with (
            patch.object(
                ShopeeAdapter,
                "search_offers",
                new=AsyncMock(side_effect=search_side_effect),
            ),
            patch(
                "core.scheduler.get_offer_by_slug",
                side_effect=lambda slug: {"id": 1, "slug": slug, "published_to_site": False},
            ),
            patch(
                "core.scheduler.publish_offer_to_site",
                new=AsyncMock(return_value=True),
            ),
        ):
            result = await run_scheduled_search(
                router,
                filters_path=filters,
            )

        assert result.published == 2
        assert result.duplicates_skipped == 0
        assert router.resolve.await_count == 2

    @pytest.mark.asyncio
    async def test_blocked_keyword_discarded(self, router, tmp_path):
        filters = _filters_file(tmp_path)
        candidates = [
            _candidate("Pod Vape Descartavel", "9", "https://shopee.com.br/vape-i.1.9"),
            _candidate("Fone Bom", "2", "https://shopee.com.br/fone-i.1.2"),
        ]

        with (
            patch.object(
                ShopeeAdapter,
                "search_offers",
                new=AsyncMock(return_value=candidates),
            ),
            patch(
                "core.scheduler.get_offer_by_slug",
                return_value={"id": 1, "slug": "x", "published_to_site": False},
            ),
            patch(
                "core.scheduler.publish_offer_to_site",
                new=AsyncMock(return_value=True),
            ),
        ):
            result = await run_scheduled_search(router, filters_path=filters)

        assert result.published == 1
        assert result.rejected_counts.get("blocked_keyword") == 1

    @pytest.mark.asyncio
    async def test_international_candidate_discarded(self, router, tmp_path):
        filters = _filters_file(tmp_path)
        candidates = [
            _candidate(
                "Creatina Shopee Internacional",
                "99",
                "https://shopee.com.br/intl-i.1.99",
            ),
            _candidate("Fone Bom", "2", "https://shopee.com.br/fone-i.1.2"),
        ]

        with (
            patch.object(
                ShopeeAdapter,
                "search_offers",
                new=AsyncMock(return_value=candidates),
            ),
            patch(
                "core.scheduler.get_offer_by_slug",
                return_value={"id": 1, "slug": "x", "published_to_site": False},
            ),
            patch(
                "core.scheduler.publish_offer_to_site",
                new=AsyncMock(return_value=True),
            ),
        ):
            result = await run_scheduled_search(router, filters_path=filters)

        assert result.published == 1
        assert result.rejected_counts.get("international_seller") == 1

    @pytest.mark.asyncio
    async def test_cb_option_international_discarded(self, router, tmp_path):
        filters = _filters_file(
            tmp_path,
            domestic_shipping={
                "enabled": True,
                "prefer_v4_api": True,
                "fallback_to_markers": True,
            },
        )
        candidates = [
            _candidate(
                "Creatina Importada",
                "99",
                "https://shopee.com.br/intl-i.1.99",
            ),
            _candidate("Fone Bom", "2", "https://shopee.com.br/fone-i.1.2"),
        ]

        async def enrich_side_effect(batch, **kwargs):
            enriched = []
            for candidate in batch:
                merged = dict(candidate)
                if str(candidate.get("itemId")) == "99":
                    merged["cb_option"] = 1
                else:
                    merged["cb_option"] = 0
                enriched.append(merged)
            return enriched

        with (
            patch.object(
                ShopeeAdapter,
                "search_offers",
                new=AsyncMock(return_value=candidates),
            ),
            patch.object(
                ShopeeAdapter,
                "enrich_candidates_domestic",
                new=AsyncMock(side_effect=enrich_side_effect),
            ),
            patch(
                "core.scheduler.get_offer_by_slug",
                return_value={"id": 1, "slug": "x", "published_to_site": False},
            ),
            patch(
                "core.scheduler.publish_offer_to_site",
                new=AsyncMock(return_value=True),
            ),
        ):
            result = await run_scheduled_search(router, filters_path=filters)

        assert result.published == 1
        assert result.rejected_counts.get("international_shipping") == 1

    @pytest.mark.asyncio
    async def test_diversity_limits_per_group(self, router, tmp_path):
        filters = _filters_file(
            tmp_path,
            keywords=["creatina", "shampoo", "creme"],
            max_offers_per_run=5,
            diversity={
                "max_per_source_keyword": 1,
                "groups": [
                    {"id": "suplementos", "keywords": ["creatina"], "max_offers": 1},
                    {"id": "beleza", "keywords": ["shampoo", "creme"], "max_offers": 2},
                ],
            },
        )

        async def search_side_effect(keyword, **kwargs):
            if keyword == "creatina":
                return [
                    _candidate("Creatina A", "1", "https://shopee.com.br/c-a-i.1.1"),
                    _candidate("Creatina B", "2", "https://shopee.com.br/c-b-i.1.2"),
                ]
            if keyword == "shampoo":
                return [_candidate("Shampoo X", "3", "https://shopee.com.br/s-i.1.3")]
            if keyword == "creme":
                return [_candidate("Creme Y", "4", "https://shopee.com.br/cr-i.1.4")]
            return []

        with (
            patch.object(
                ShopeeAdapter,
                "search_offers",
                new=AsyncMock(side_effect=search_side_effect),
            ),
            patch(
                "core.scheduler.get_offer_by_slug",
                side_effect=lambda slug: {"id": 1, "slug": slug, "published_to_site": False},
            ),
            patch(
                "core.scheduler.publish_offer_to_site",
                new=AsyncMock(return_value=True),
            ),
        ):
            result = await run_scheduled_search(router, filters_path=filters)

        assert result.published == 3
        assert router.resolve.await_count == 3

    @pytest.mark.asyncio
    async def test_duplicate_skipped(self, router, tmp_path):
        filters = _filters_file(tmp_path)
        link = "https://shopee.com.br/a-i.1.1"
        insert_offer(
            DealData(
                title="Pending Fone",
                price=99.9,
                affiliate_url="https://shope.ee/p",
                source_url=link,
                marketplace="shopee",
                source_type=SourceType.API,
            ),
            source="scheduler",
        )
        candidates = [_candidate("Fone A", "1", link)]

        with (
            patch.object(
                ShopeeAdapter,
                "search_offers",
                new=AsyncMock(return_value=candidates),
            ),
            patch(
                "core.scheduler.publish_offer_to_site",
                new=AsyncMock(return_value=True),
            ),
        ):
            result = await run_scheduled_search(router, filters_path=filters)

        assert result.published == 0
        assert result.refreshed == 0
        assert result.duplicates_skipped == 1
        router.resolve.assert_not_called()

    @pytest.mark.asyncio
    async def test_published_repeat_refreshes_without_resolve(self, router, tmp_path):
        filters = _filters_file(tmp_path)
        link = "https://shopee.com.br/repeat-i.1.77"
        row_id = insert_offer(
            DealData(
                title="Fone Publicado",
                price=80.0,
                affiliate_url="https://shope.ee/old",
                source_url=link,
                marketplace="shopee",
                source_type=SourceType.API,
            ),
            source="scheduler",
        )
        mark_offer_published(row_id)
        candidates = [_candidate("Fone A", "77", link)]

        refreshed_deal = DealData(
            title="Fone Atualizado",
            price=69.9,
            original_price=99.9,
            discount_percent=30.0,
            affiliate_url="https://shope.ee/new",
            source_url=link,
            marketplace="shopee",
            source_type=SourceType.API,
        )

        with (
            patch.object(
                ShopeeAdapter,
                "search_offers",
                new=AsyncMock(return_value=candidates),
            ),
            patch.object(
                ShopeeAdapter,
                "get_deal_info",
                new=AsyncMock(return_value=refreshed_deal),
            ),
            patch(
                "core.scheduler.refresh_offer_on_site",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "core.scheduler.publish_offer_to_site",
                new=AsyncMock(return_value=True),
            ),
        ):
            result = await run_scheduled_search(router, filters_path=filters)

        assert result.published == 0
        assert result.refreshed == 1
        router.resolve.assert_not_called()


class TestSchedulerNotice:
    """Task 16 — aviso curto aos admins a cada rodada do cron."""

    def test_short_summary_text(self):
        from core.scheduler import SchedulerRunResult, short_summary_text

        result = SchedulerRunResult(published=8, refreshed=3)
        assert short_summary_text(result, "11h") == "Rodada 11h: 8 novas, 3 atualizadas na grade"

    def test_short_summary_text_with_failures(self):
        from core.scheduler import SchedulerRunResult, short_summary_text

        result = SchedulerRunResult(published=1, publish_failed=2, errors=["x"])
        text = short_summary_text(result, "8h")
        assert "2 falhas ao publicar" in text
        assert "1 erros" in text

    @pytest.mark.asyncio
    async def test_job_notifies_admins_on_success(self, monkeypatch):
        import core.scheduler as sched

        sent = []

        async def fake_search(router):
            return sched.SchedulerRunResult(published=2, refreshed=1)

        async def fake_notify(message):
            sent.append(message)
            return True

        monkeypatch.setattr(sched, "run_scheduled_search", fake_search)
        monkeypatch.setattr(sched.notifications, "notify_admins", fake_notify)
        await sched.run_scheduled_search_with_notice(object())
        assert len(sent) == 1
        assert "2 novas, 1 atualizadas" in sent[0]

    @pytest.mark.asyncio
    async def test_job_notifies_admins_on_failure(self, monkeypatch):
        import core.scheduler as sched

        sent = []

        async def boom(router):
            raise RuntimeError("shopee fora")

        async def fake_notify(message):
            sent.append(message)
            return True

        monkeypatch.setattr(sched, "run_scheduled_search", boom)
        monkeypatch.setattr(sched.notifications, "notify_admins", fake_notify)
        await sched.run_scheduled_search_with_notice(object())
        assert len(sent) == 1
        assert "FALHOU" in sent[0] and "shopee fora" in sent[0]
