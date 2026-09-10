"""Tests for core/scheduler_selection.py."""

import json
from pathlib import Path

import pytest

from core.db import insert_offer, mark_offer_published
from core.models import DealData, SourceType
from core.offer_ranking import SchedulerPublishConfig, load_search_filters
from core.scheduler_selection import partition_and_select


def _make_deal(**kwargs) -> DealData:
    defaults = {
        "title": "Produto",
        "price": 99.9,
        "affiliate_url": "https://shope.ee/x",
        "source_url": "https://shopee.com.br/p-i.1.1",
        "marketplace": "shopee",
        "source_type": SourceType.API,
    }
    defaults.update(kwargs)
    return DealData(**defaults)


def _candidate(item_id: str, link: str, score: float = 50.0) -> tuple:
    return (
        {
            "itemId": item_id,
            "productLink": link,
            "productName": f"Item {item_id}",
        },
        score,
        "fone",
    )


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path):
    import core.db as db_mod

    db_mod.DB_PATH = tmp_path / "selection.db"
    db_mod._engine = None
    db_mod._SessionLocal = None
    db_mod.init_db()
    yield
    db_mod._engine = None
    db_mod._SessionLocal = None


def _load_config(tmp_path: Path):
    path = tmp_path / "filters.json"
    path.write_text(
        json.dumps(
            {
                "keywords": ["fone"],
                "shopee": {"min_commission_rate": 0.05},
                "diversity": {
                    "groups": [{"id": "g", "keywords": ["fone"], "max_offers": 15}],
                },
                "max_offers_per_run": 15,
                "dedup_hours": 24,
                "scheduler_publish": {
                    "min_new_offers": 10,
                    "max_repeat_refreshes": 5,
                },
            }
        ),
        encoding="utf-8",
    )
    return load_search_filters(path)


class TestPartitionAndSelect:
    def test_splits_new_and_repeat_slots(self, tmp_path):
        config = _load_config(tmp_path)
        publish = SchedulerPublishConfig(min_new_offers=10, max_repeat_refreshes=5)

        row_id = insert_offer(
            _make_deal(source_url="https://shopee.com.br/old-i.9.9"),
            source="scheduler",
        )
        mark_offer_published(row_id)

        candidates = [
            _candidate("1", "https://shopee.com.br/n1-i.1.1", 90),
            _candidate("9", "https://shopee.com.br/old-i.9.9", 80),
            _candidate("2", "https://shopee.com.br/n2-i.1.2", 70),
        ]

        selection = partition_and_select(candidates, config, publish)

        assert len(selection.new_slots) == 2
        assert {c[0]["itemId"] for c in selection.new_slots} == {"1", "2"}
        assert len(selection.repeat_slots) == 1
        assert selection.repeat_slots[0][3]["id"] == row_id

    def test_skips_recent_unpublished_duplicate(self, tmp_path):
        config = _load_config(tmp_path)
        publish = SchedulerPublishConfig(min_new_offers=10, max_repeat_refreshes=5)

        insert_offer(
            _make_deal(source_url="https://shopee.com.br/pend-i.5.5"),
            source="scheduler",
        )

        candidates = [_candidate("5", "https://shopee.com.br/pend-i.5.5", 90)]
        selection = partition_and_select(candidates, config, publish)

        assert selection.new_slots == []
        assert selection.repeat_slots == []
        assert selection.duplicates_skipped == 1

    def test_only_three_new_available(self, tmp_path):
        config = _load_config(tmp_path)
        publish = SchedulerPublishConfig(min_new_offers=10, max_repeat_refreshes=5)

        candidates = [
            _candidate("1", "https://shopee.com.br/a-i.1.1", 90),
            _candidate("2", "https://shopee.com.br/b-i.1.2", 80),
            _candidate("3", "https://shopee.com.br/c-i.1.3", 70),
        ]
        selection = partition_and_select(candidates, config, publish)

        assert len(selection.new_slots) == 3
        assert selection.repeat_slots == []

    def test_many_repeats_still_fills_new_quota(self, tmp_path):
        config = _load_config(tmp_path)
        publish = SchedulerPublishConfig(min_new_offers=10, max_repeat_refreshes=5)

        winners: list[tuple] = []
        for i in range(14, 28):
            item_id = f"900{i:02d}"
            url = f"https://shopee.com.br/product/100000/{item_id}"
            row_id = insert_offer(
                _make_deal(source_url=url, title=f"Repeat {item_id}"),
                source="scheduler",
            )
            mark_offer_published(row_id)
            winners.append(_candidate(item_id, url, 100.0 - i))

        for i in range(1, 13):
            item_id = f"800{i:02d}"
            winners.append(
                _candidate(
                    item_id,
                    f"https://shopee.com.br/product/200000/{item_id}",
                    50.0 - i * 0.1,
                )
            )

        selection = partition_and_select(winners, config, publish)

        assert selection.new_pool_size == 12
        assert selection.repeat_pool_size == 14
        assert len(selection.new_slots) == 10
        assert len(selection.repeat_slots) == 5
