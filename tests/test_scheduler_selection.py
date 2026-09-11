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


def _candidate(
    item_id: str,
    link: str,
    score: float = 50.0,
    keyword: str = "fone",
) -> tuple:
    return (
        {
            "itemId": item_id,
            "productLink": link,
            "productName": f"Item {item_id}",
        },
        score,
        keyword,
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


def _load_config(tmp_path: Path, *, extra_keywords: list[str] | None = None):
    path = tmp_path / "filters.json"
    group_keywords = ["fone", "fone-a", "fone-b", "fone-c"]
    if extra_keywords:
        group_keywords.extend(extra_keywords)
    path.write_text(
        json.dumps(
            {
                "keywords": group_keywords,
                "shopee": {"min_commission_rate": 0.05},
                "diversity": {
                    "max_per_source_keyword": 3,
                    "groups": [{"id": "g", "keywords": group_keywords, "max_offers": 15}],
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
            _candidate("1", "https://shopee.com.br/n1-i.1.1", 90, "fone-a"),
            _candidate("9", "https://shopee.com.br/old-i.9.9", 80, "fone-b"),
            _candidate("2", "https://shopee.com.br/n2-i.1.2", 70, "fone-c"),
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
            _candidate("1", "https://shopee.com.br/a-i.1.1", 90, "fone-a"),
            _candidate("2", "https://shopee.com.br/b-i.1.2", 80, "fone-b"),
            _candidate("3", "https://shopee.com.br/c-i.1.3", 70, "fone-c"),
        ]
        selection = partition_and_select(candidates, config, publish)

        assert len(selection.new_slots) == 3
        assert selection.repeat_slots == []

    def test_many_repeats_still_fills_new_quota(self, tmp_path):
        repeat_keywords = [f"repeat-900{i:02d}" for i in range(14, 28)]
        new_keywords = [f"new-800{i:02d}" for i in range(1, 13)]
        config = _load_config(tmp_path, extra_keywords=repeat_keywords + new_keywords)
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
            winners.append(_candidate(item_id, url, 100.0 - i, f"repeat-{item_id}"))

        for i in range(1, 13):
            item_id = f"800{i:02d}"
            winners.append(
                _candidate(
                    item_id,
                    f"https://shopee.com.br/product/200000/{item_id}",
                    50.0 - i * 0.1,
                    f"new-{item_id}",
                )
            )

        selection = partition_and_select(winners, config, publish)

        assert selection.new_pool_size == 12
        assert selection.repeat_pool_size == 14
        assert len(selection.new_slots) == 10
        assert len(selection.repeat_slots) == 5

    def test_keyword_fallback_uses_second_candidate_when_first_is_published(self, tmp_path):
        config = _load_config(tmp_path)
        publish = SchedulerPublishConfig(min_new_offers=10, max_repeat_refreshes=5)

        row_id = insert_offer(
            _make_deal(source_url="https://shopee.com.br/top-i.9.9"),
            source="scheduler",
        )
        mark_offer_published(row_id)

        candidates = [
            (
                {
                    "itemId": "9",
                    "productLink": "https://shopee.com.br/top-i.9.9",
                    "productName": "Top published",
                },
                90.0,
                "air fryer",
            ),
            (
                {
                    "itemId": "2",
                    "productLink": "https://shopee.com.br/new-i.2.2",
                    "productName": "Second new",
                },
                70.0,
                "air fryer",
            ),
        ]

        selection = partition_and_select(candidates, config, publish)

        assert len(selection.repeat_slots) == 1
        assert selection.repeat_slots[0][0]["itemId"] == "9"
        assert len(selection.new_slots) == 1
        assert selection.new_slots[0][0]["itemId"] == "2"

    def test_repeat_selection_respects_group_caps(self, tmp_path):
        path = tmp_path / "filters.json"
        path.write_text(
            json.dumps(
                {
                    "keywords": ["natura", "avon", "air fryer"],
                    "shopee": {"min_commission_rate": 0.05},
                    "diversity": {
                        "groups": [
                            {
                                "id": "beleza",
                                "keywords": ["natura", "avon"],
                                "max_offers": 2,
                            },
                            {
                                "id": "cozinha",
                                "keywords": ["air fryer"],
                                "max_offers": 3,
                            },
                        ],
                    },
                    "max_offers_per_run": 15,
                    "dedup_hours": 24,
                    "scheduler_publish": {
                        "min_new_offers": 10,
                        "max_repeat_refreshes": 3,
                    },
                }
            ),
            encoding="utf-8",
        )
        config = load_search_filters(path)
        publish = SchedulerPublishConfig(min_new_offers=10, max_repeat_refreshes=3)

        for item_id, keyword, score in [
            ("101", "natura", 100.0),
            ("102", "avon", 99.0),
            ("103", "natura", 98.0),
            ("104", "avon", 97.0),
        ]:
            url = f"https://shopee.com.br/product/100000/{item_id}"
            row_id = insert_offer(_make_deal(source_url=url, title=f"Repeat {item_id}"), source="scheduler")
            mark_offer_published(row_id)

        winners = [
            (
                {
                    "itemId": item_id,
                    "productLink": f"https://shopee.com.br/product/100000/{item_id}",
                    "productName": f"Repeat {item_id}",
                },
                score,
                keyword,
            )
            for item_id, keyword, score in [
                ("101", "natura", 100.0),
                ("102", "avon", 99.0),
                ("103", "natura", 98.0),
                ("104", "avon", 97.0),
            ]
        ]

        selection = partition_and_select(winners, config, publish)

        assert len(selection.repeat_slots) == 2
        repeat_keywords = [slot[2] for slot in selection.repeat_slots]
        assert "natura" in repeat_keywords
        assert "avon" in repeat_keywords
