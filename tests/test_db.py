"""Tests for core/db.py — SQLite offer persistence."""

import time
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from core.db import (
    Base,
    LegacySchemaMigrationRequiredError,
    Offer,
    _engine,
    _get_engine,
    _get_session_factory,
    _slugify,
    _unique_slug,
    check_schema_compatibility,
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


def _create_legacy_offers_table(db_path: Path) -> None:
    """Create pre-Task 7.2 offers table for schema compatibility tests."""
    conn = __import__("sqlite3").connect(db_path)
    conn.execute(
        """
        CREATE TABLE offers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug TEXT NOT NULL UNIQUE,
            marketplace TEXT NOT NULL,
            title TEXT NOT NULL,
            price TEXT NOT NULL,
            image_url TEXT,
            affiliate_link TEXT,
            source TEXT NOT NULL,
            created_at TEXT
        )
        """
    )
    conn.commit()
    conn.close()


def _insert_legacy_offer_row(db_path: Path, slug: str) -> None:
    conn = __import__("sqlite3").connect(db_path)
    conn.execute(
        """
        INSERT INTO offers (slug, marketplace, title, price, affiliate_link, source, created_at)
        VALUES (?, 'shopee', 'Legacy Offer', '99.90', 'https://meli.la/abc', 'bot', '2024-01-01')
        """,
        (slug,),
    )
    conn.commit()
    conn.close()


def _offers_column_names(db_path: Path) -> set[str]:
    conn = __import__("sqlite3").connect(db_path)
    rows = conn.execute("PRAGMA table_info(offers)").fetchall()
    conn.close()
    return {row[1] for row in rows}


@pytest.fixture
def legacy_db_path(tmp_path):
    """Isolated DB with legacy schema — does not use autouse init_db."""
    import core.db as db_mod

    db_mod.dispose_db()
    db_path = tmp_path / "legacy_offers.db"
    db_mod.DB_PATH = db_path
    db_mod._engine = None
    db_mod._SessionLocal = None
    _create_legacy_offers_table(db_path)
    yield db_path
    db_mod.dispose_db()


class TestSchemaCompatibility:
    def test_is_legacy_detects_affiliate_link(self, legacy_db_path):
        import core.db as db_mod

        engine = db_mod._get_engine()
        columns = db_mod._get_offers_column_types(engine)
        assert db_mod._is_legacy_offers_schema(columns)

    def test_is_legacy_detects_text_price(self, tmp_path):
        import core.db as db_mod

        db_mod.dispose_db()
        db_path = tmp_path / "text_price.db"
        db_mod.DB_PATH = db_path
        db_mod._engine = None
        db_mod._SessionLocal = None

        conn = __import__("sqlite3").connect(db_path)
        conn.execute(
            """
            CREATE TABLE offers (
                id INTEGER PRIMARY KEY,
                slug TEXT NOT NULL,
                marketplace TEXT NOT NULL,
                title TEXT NOT NULL,
                price TEXT NOT NULL,
                affiliate_url TEXT,
                source_url TEXT,
                original_price REAL,
                discount_percent REAL,
                image_url TEXT,
                source TEXT NOT NULL,
                created_at TEXT
            )
            """
        )
        conn.commit()
        conn.close()

        engine = db_mod._get_engine()
        columns = db_mod._get_offers_column_types(engine)
        assert db_mod._is_legacy_offers_schema(columns)
        db_mod.dispose_db()

    def test_current_schema_passes_check(self):
        check_schema_compatibility()

    def test_auto_migrates_small_legacy_db(self, legacy_db_path):
        import core.db as db_mod

        _insert_legacy_offer_row(legacy_db_path, "legacy-offer-1")
        backups_before = list(legacy_db_path.parent.glob("offers.db.bak-*"))

        check_schema_compatibility()

        backups_after = list(legacy_db_path.parent.glob("offers.db.bak-*"))
        assert len(backups_after) == len(backups_before) + 1
        assert "affiliate_url" in _offers_column_names(legacy_db_path)
        assert "affiliate_link" not in _offers_column_names(legacy_db_path)
        assert db_mod._count_offers_rows(db_mod._get_engine()) == 0

    def test_blocks_startup_when_many_legacy_rows(self, legacy_db_path):
        for i in range(3):
            _insert_legacy_offer_row(legacy_db_path, f"legacy-offer-{i}")

        with pytest.raises(LegacySchemaMigrationRequiredError, match="manual migration"):
            check_schema_compatibility(row_threshold=2)

        assert "affiliate_link" in _offers_column_names(legacy_db_path)
        assert list(legacy_db_path.parent.glob("offers.db.bak-*"))
