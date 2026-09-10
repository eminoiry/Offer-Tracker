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
    _is_missing_publish_columns,
    _slugify,
    _unique_slug,
    check_schema_compatibility,
    get_offer_by_id,
    get_offer_by_slug,
    get_offers_pending_review,
    get_recent_offers,
    insert_offer,
    init_db,
    mark_offer_published,
    find_published_offer_by_shopee_item,
    list_published_slugs_by_shopee_item,
    update_offer_prices,
    touch_offer_published_at,
    offer_exists_recent,
    delete_offer,
    delete_all_pending_offers,
    mark_offer_unpublished_by_slug,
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
        assert offer["published_to_site"] is False
        assert offer["published_at"] is None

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


class TestPublishGate:
    def test_new_offer_not_published(self):
        row_id = insert_offer(_make_deal("Pendente"))
        offer = get_offer_by_id(row_id)
        assert offer is not None
        assert offer["published_to_site"] is False
        assert offer["published_at"] is None

    def test_mark_offer_published(self):
        row_id = insert_offer(_make_deal("Publicar"))
        assert mark_offer_published(row_id) is True
        offer = get_offer_by_id(row_id)
        assert offer is not None
        assert offer["published_to_site"] is True
        assert offer["published_at"] is not None

    def test_mark_offer_published_unknown_id(self):
        assert mark_offer_published(99999) is False

    def test_delete_offer(self):
        row_id = insert_offer(_make_deal("Remover"))
        assert delete_offer(row_id) is True
        assert get_offer_by_id(row_id) is None

    def test_delete_offer_unknown_id(self):
        assert delete_offer(99999) is False

    def test_delete_all_pending_offers(self):
        id_a = insert_offer(_make_deal("Pendente A"))
        id_b = insert_offer(_make_deal("Pendente B"))
        id_pub = insert_offer(_make_deal("Publicado"))
        mark_offer_published(id_pub)

        result = delete_all_pending_offers()
        assert result["deleted_count"] == 2
        assert len(result["slugs"]) == 2
        assert get_offer_by_id(id_a) is None
        assert get_offer_by_id(id_b) is None
        assert get_offer_by_id(id_pub) is not None

    def test_mark_offer_unpublished_by_slug(self):
        row_id = insert_offer(_make_deal("Unpublish Grade"))
        mark_offer_published(row_id)
        row = get_offer_by_id(row_id)
        assert row is not None
        assert row["published_to_site"] is True

        assert mark_offer_unpublished_by_slug(row["slug"]) is True
        row = get_offer_by_id(row_id)
        assert row is not None
        assert row["published_to_site"] is False
        assert row["published_at"] is None

    def test_mark_offer_unpublished_unknown_slug(self):
        assert mark_offer_unpublished_by_slug("slug-inexistente") is False

    def test_pending_review_lists_only_unpublished(self):
        id_pending = insert_offer(_make_deal("Ainda Pendente"))
        id_published = insert_offer(_make_deal("Ja Publicado"))
        mark_offer_published(id_published)

        pending = get_offers_pending_review()
        pending_ids = {o["id"] for o in pending}
        assert id_pending in pending_ids
        assert id_published not in pending_ids

    def test_get_recent_includes_published_flags(self):
        row_id = insert_offer(_make_deal("Flags"))
        offers = get_recent_offers()
        row = next(o for o in offers if o["id"] == row_id)
        assert row["published_to_site"] is False
        assert row["published_at"] is None


def _create_post72_without_publish_columns(db_path: Path) -> None:
    conn = __import__("sqlite3").connect(db_path)
    conn.execute(
        """
        CREATE TABLE offers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug TEXT NOT NULL UNIQUE,
            marketplace TEXT NOT NULL,
            title TEXT NOT NULL,
            price REAL NOT NULL,
            original_price REAL,
            discount_percent REAL,
            image_url TEXT,
            affiliate_url TEXT,
            source_url TEXT,
            source TEXT NOT NULL,
            created_at TEXT
        )
        """
    )
    conn.commit()
    conn.close()


def _insert_post72_offer_row(db_path: Path, slug: str) -> None:
    conn = __import__("sqlite3").connect(db_path)
    conn.execute(
        """
        INSERT INTO offers (
            slug, marketplace, title, price, affiliate_url, source_url, source, created_at
        )
        VALUES (?, 'shopee', 'Offer Pre Publish', 10.0,
                'https://s.shopee.com.br/abc', 'https://shopee.com.br/p', 'bot', '2024-06-01')
        """,
        (slug,),
    )
    conn.commit()
    conn.close()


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

    def test_is_legacy_detects_missing_publish_columns(self, tmp_path):
        import core.db as db_mod

        db_mod.dispose_db()
        db_path = tmp_path / "no_publish_cols.db"
        db_mod.DB_PATH = db_path
        db_mod._engine = None
        db_mod._SessionLocal = None
        _create_post72_without_publish_columns(db_path)

        engine = db_mod._get_engine()
        columns = db_mod._get_offers_column_types(engine)
        assert db_mod._is_missing_publish_columns(columns)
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

    def test_auto_migrates_missing_publish_columns(self, tmp_path):
        import core.db as db_mod

        db_mod.dispose_db()
        db_path = tmp_path / "migrate_publish.db"
        db_mod.DB_PATH = db_path
        db_mod._engine = None
        db_mod._SessionLocal = None
        _create_post72_without_publish_columns(db_path)
        _insert_post72_offer_row(db_path, "pre-publish-offer")

        check_schema_compatibility()

        cols = _offers_column_names(db_path)
        assert "published_to_site" in cols
        assert "published_at" in cols
        assert db_mod._count_offers_rows(db_mod._get_engine()) == 1

        offer = get_offer_by_slug("pre-publish-offer")
        assert offer is not None
        assert offer["published_to_site"] is False
        assert offer["published_at"] is None
        db_mod.dispose_db()

    def test_auto_migrates_many_rows_missing_publish_columns(self, tmp_path):
        import core.db as db_mod

        db_mod.dispose_db()
        db_path = tmp_path / "many_no_publish.db"
        db_mod.DB_PATH = db_path
        db_mod._engine = None
        db_mod._SessionLocal = None
        _create_post72_without_publish_columns(db_path)
        for i in range(25):
            _insert_post72_offer_row(db_path, f"offer-{i}")

        check_schema_compatibility()

        cols = _offers_column_names(db_path)
        assert "published_to_site" in cols
        assert "published_at" in cols
        assert db_mod._count_offers_rows(db_mod._get_engine()) == 25
        db_mod.dispose_db()


class TestPublishedOfferLookup:
    def test_find_published_by_item_id(self):
        url = "https://shopee.com.br/fone-i.1.12345"
        row_id = insert_offer(_make_deal(source_url=url), source="scheduler")
        mark_offer_published(row_id)
        found = find_published_offer_by_shopee_item("12345")
        assert found is not None
        assert found["id"] == row_id
        assert found["published_to_site"] is True

    def test_find_published_returns_none_when_unpublished(self):
        url = "https://shopee.com.br/fone-i.1.99999"
        insert_offer(_make_deal(source_url=url), source="scheduler")
        assert find_published_offer_by_shopee_item("99999") is None

    def test_list_published_slugs_returns_all_for_item(self):
        item_id = "55555"
        url_old = f"https://shopee.com.br/produto-i.99.{item_id}"
        url_new = f"https://shopee.com.br/product/99/{item_id}"
        old_id = insert_offer(_make_deal(source_url=url_old, title="Old"), source="scheduler")
        new_id = insert_offer(_make_deal(source_url=url_new, title="New"), source="scheduler")
        mark_offer_published(old_id)
        mark_offer_published(new_id)

        slugs = list_published_slugs_by_shopee_item(item_id)
        assert len(slugs) == 2
        row_new = get_offer_by_id(new_id)
        row_old = get_offer_by_id(old_id)
        assert row_new["slug"] in slugs
        assert row_old["slug"] in slugs
        assert slugs[0] == row_new["slug"]

    def test_update_offer_prices(self):
        row_id = insert_offer(_make_deal(price=50.0), source="bot")
        ok = update_offer_prices(
            row_id,
            price=39.9,
            original_price=59.9,
            discount_percent=33.4,
            title="Novo titulo",
        )
        assert ok is True
        row = get_offer_by_id(row_id)
        assert row["price"] == 39.9
        assert row["original_price"] == 59.9
        assert row["discount_percent"] == 33.4
        assert row["title"] == "Novo titulo"

    def test_touch_offer_published_at(self):
        row_id = insert_offer(_make_deal(), source="bot")
        mark_offer_published(row_id)
        before = get_offer_by_id(row_id)["published_at"]
        time.sleep(0.01)
        assert touch_offer_published_at(row_id) is True
        after = get_offer_by_id(row_id)["published_at"]
        assert after >= before


class TestOfferExistsRecent:
    def test_exact_source_url_match(self):
        url = "https://shopee.com.br/fone-i.1.12345"
        insert_offer(_make_deal(source_url=url))
        assert offer_exists_recent(url, hours=24) is True

    def test_different_url_not_duplicate(self):
        insert_offer(_make_deal(source_url="https://shopee.com.br/a-i.1.1"))
        assert offer_exists_recent("https://shopee.com.br/b-i.1.2", hours=24) is False

    def test_item_id_fuzzy_match(self):
        url = "https://shopee.com.br/produto-i.99.55555"
        insert_offer(_make_deal(source_url=url))
        assert offer_exists_recent(
            "https://shopee.com.br/other-i.1.55555",
            item_id="55555",
            hours=24,
        ) is True
