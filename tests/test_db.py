"""Tests for core/db.py — SQLite offer persistence."""

import time
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from core.db import (
    Base,
    Offer,
    _engine,
    _get_engine,
    _get_session_factory,
    _slugify,
    _unique_slug,
    get_offer_by_slug,
    get_recent_offers,
    insert_offer,
    init_db,
)
from core.models import DealData, SourceType


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path):
    """Use a temporary database for each test."""
    db_path = tmp_path / "test_offers.db"
    import core.db as db_mod

    db_mod.DB_PATH = db_path
    db_mod._engine = None
    db_mod._SessionLocal = None

    init_db()
    yield
    db_mod._engine = None
    db_mod._SessionLocal = None


def _make_deal(
    title: str = "Produto Teste",
    price: float = 99.9,
    *,
    original_price: float | None = None,
    affiliate_url: str = "https://s.shopee.com.br/abc123",
    source_url: str = "https://shopee.com.br/product/123",
) -> DealData:
    return DealData(
        title=title,
        price=price,
        original_price=original_price,
        affiliate_url=affiliate_url,
        source_url=source_url,
        marketplace="shopee",
        source_type=SourceType.API,
    )


class TestInitDb:
    def test_creates_database_file(self, tmp_path):
        import core.db as db_mod

        db_mod.DB_PATH = tmp_path / "new.db"
        db_mod._engine = None
        db_mod._SessionLocal = None

        init_db()
        assert db_mod.DB_PATH.exists()

    def test_creates_data_folder(self, tmp_path):
        import core.db as db_mod

        nested = tmp_path / "sub" / "data" / "test.db"
        db_mod.DB_PATH = nested
        db_mod._engine = None
        db_mod._SessionLocal = None

        init_db()
        assert nested.exists()


class TestSlugify:
    def test_simple_title(self):
        slug = _slugify("Produto Legal")
        assert slug == "produto-legal"

    def test_accents(self):
        slug = _slugify("Camiseta com desconto!")
        assert slug == "camiseta-com-desconto"

    def test_special_chars(self):
        slug = _slugify("Notebook R$ 2.500 (10% OFF)")
        assert "notebook" in slug

    def test_empty(self):
        slug = _slugify("")
        assert slug == "offer"


class TestUniqueSlug:
    def test_different_ids_different_slugs(self):
        s1 = _unique_slug("Produto Teste", 1)
        s2 = _unique_slug("Produto Teste", 2)
        assert s1 != s2

    def test_slug_format(self):
        slug = _unique_slug("Produto Legal", 42)
        assert slug.startswith("produto-legal-")
        assert len(slug) == len("produto-legal-") + 6


class TestInsertOffer:
    def test_insert_returns_id(self):
        deal = _make_deal()
        row_id = insert_offer(deal)
        assert row_id is not None
        assert row_id > 0

    def test_insert_generates_unique_slug(self):
        id1 = insert_offer(_make_deal("Produto A"))
        id2 = insert_offer(_make_deal("Produto A"))
        assert id1 is not None
        assert id2 is not None
        assert id1 != id2

        o1 = get_offer_by_slug(_unique_slug("Produto A", id1))
        o2 = get_offer_by_slug(_unique_slug("Produto A", id2))
        assert o1 is not None
        assert o2 is not None
        assert o1["slug"] != o2["slug"]

    def test_insert_preserves_data(self):
        deal = _make_deal(
            "Fone Bluetooth",
            price=49.9,
            original_price=79.9,
            affiliate_url="https://s.shopee.com.br/xyz",
            source_url="https://shopee.com.br/product/456",
        )
        row_id = insert_offer(deal, source="bot")
        assert row_id is not None

        offer = get_offer_by_slug(_unique_slug("Fone Bluetooth", row_id))
        assert offer is not None
        assert offer["title"] == "Fone Bluetooth"
        assert offer["price"] == 49.9
        assert offer["original_price"] == 79.9
        assert offer["discount_percent"] is not None
        assert offer["marketplace"] == "shopee"
        assert offer["affiliate_url"] == "https://s.shopee.com.br/xyz"
        assert offer["source_url"] == "https://shopee.com.br/product/456"
        assert offer["source"] == "bot"
        assert offer["created_at"] is not None

    def test_insert_with_scheduler_source(self):
        deal = _make_deal()
        row_id = insert_offer(deal, source="scheduler")
        assert row_id is not None

        offer = get_offer_by_slug(_unique_slug("Produto Teste", row_id))
        assert offer["source"] == "scheduler"

    def test_nullable_fields_default_none(self):
        deal = _make_deal("Sem Desconto", price=50.0)
        row_id = insert_offer(deal)
        offer = get_offer_by_slug(_unique_slug("Sem Desconto", row_id))
        assert offer is not None
        assert offer["original_price"] is None
        assert offer["discount_percent"] is None
        assert offer["image_url"] is None


class TestGetRecentOffers:
    def test_empty_database(self):
        offers = get_recent_offers()
        assert offers == []

    def test_respects_limit(self):
        for i in range(10):
            insert_offer(_make_deal(f"Produto {i}"))

        offers = get_recent_offers(limit=5)
        assert len(offers) == 5

    def test_ordered_by_created_at_desc(self):
        ids = []
        for i in range(5):
            ids.append(insert_offer(_make_deal(f"Produto {i}")))
            time.sleep(0.01)  # ensure different timestamps

        offers = get_recent_offers(limit=5)
        timestamps = [o["created_at"] for o in offers]
        assert timestamps == sorted(timestamps, reverse=True)

    def test_limit_larger_than_available(self):
        insert_offer(_make_deal("A"))
        insert_offer(_make_deal("B"))

        offers = get_recent_offers(limit=100)
        assert len(offers) == 2


class TestGetOfferBySlug:
    def test_existing_offer(self):
        row_id = insert_offer(_make_deal("Mouse Gamer"))
        slug = _unique_slug("Mouse Gamer", row_id)
        offer = get_offer_by_slug(slug)
        assert offer is not None
        assert offer["title"] == "Mouse Gamer"

    def test_nonexistent_slug(self):
        offer = get_offer_by_slug("nao-existe-abc123")
        assert offer is None
