"""SQLite persistence for offers via SQLAlchemy."""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import Boolean, Column, DateTime, Float, Integer, Text, create_engine, text
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from core.models import DealData
from config import get_settings
from core.monitor import LogLevel, event_bus

logger = logging.getLogger(__name__)

# Limiar para migração automática de schema legado (Task 7.2 → 7.7).
# Abaixo disso: tratado como dados de teste/desenvolvimento — drop + recreate.
# Acima ou igual: backup + falha de startup com instrução de migração manual.
LEGACY_SCHEMA_ROW_THRESHOLD = 20

# Path do banco. Default vem do .env/settings (chave DB_PATH); testes podem
# sobreescrever db_mod.DB_PATH com um path temporario para isolamento.
DB_PATH = get_settings().db_path

Base = declarative_base()


class LegacySchemaMigrationRequiredError(RuntimeError):
    """Legacy offers schema with too many rows — manual migration required before startup."""


class Offer(Base):
    __tablename__ = "offers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    slug = Column(Text, unique=True, nullable=False)
    marketplace = Column(Text, nullable=False)
    title = Column(Text, nullable=False)
    price = Column(Float, nullable=False)
    original_price = Column(Float, nullable=True)
    discount_percent = Column(Float, nullable=True)
    image_url = Column(Text)
    affiliate_url = Column(Text)
    source_url = Column(Text)
    source = Column(Text, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    published_to_site = Column(Boolean, nullable=False, default=False)
    published_at = Column(DateTime, nullable=True)


_engine = None
_SessionLocal = None


def _get_engine():
    global _engine
    if _engine is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(f"sqlite:///{DB_PATH}", echo=False, pool_pre_ping=True)
    return _engine


def _get_session_factory():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=_get_engine())
    return _SessionLocal


def dispose_db() -> None:
    """Dispose engine and reset session factory. Call in tests teardown."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
        _engine = None
        _SessionLocal = None


def init_db() -> None:
    """Create tables if they don't exist."""
    engine = _get_engine()
    Base.metadata.create_all(engine)


def _offers_table_exists(engine) -> bool:
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='offers'")
        ).fetchone()
    return row is not None


def _get_offers_column_types(engine) -> dict[str, str]:
    """Return {column_name: declared_type} from PRAGMA table_info(offers)."""
    with engine.connect() as conn:
        rows = conn.execute(text("PRAGMA table_info(offers)")).fetchall()
    return {row[1]: row[2] for row in rows}


def _is_pre_task72_legacy_schema(columns: dict[str, str]) -> bool:
    """Detect pre-Task 7.2 schema (affiliate_link, price as text, missing 7.2 columns)."""
    if not columns:
        return False
    if "affiliate_link" in columns:
        return True
    if "affiliate_url" not in columns:
        return True
    price_type = columns.get("price", "").upper()
    if any(token in price_type for token in ("TEXT", "CHAR", "CLOB", "STRING")):
        return True
    for required in ("source_url", "original_price", "discount_percent"):
        if required not in columns:
            return True
    return False


def _is_missing_publish_columns(columns: dict[str, str]) -> bool:
    """Detect post-7.2 schema missing Task 10-1 publish gate columns."""
    if not columns:
        return False
    return "published_to_site" not in columns or "published_at" not in columns


def _is_legacy_offers_schema(columns: dict[str, str]) -> bool:
    """Detect schema that requires migration (pre-7.2 or missing publish columns)."""
    return _is_pre_task72_legacy_schema(columns) or _is_missing_publish_columns(columns)


def _count_offers_rows(engine) -> int:
    with engine.connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM offers")).scalar() or 0


def _backup_database(db_path: Path) -> Path:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    backup_path = db_path.parent / f"offers.db.bak-{timestamp}"
    shutil.copy2(db_path, backup_path)
    return backup_path


def _drop_and_recreate_offers_table() -> None:
    engine = _get_engine()
    with engine.connect() as conn:
        conn.execute(text("DROP TABLE IF EXISTS offers"))
        conn.commit()
    Base.metadata.create_all(engine)


def _migrate_add_publish_columns(engine) -> None:
    """ALTER TABLE to add published_to_site / published_at (Task 10-1)."""
    columns = _get_offers_column_types(engine)
    with engine.connect() as conn:
        if "published_to_site" not in columns:
            conn.execute(
                text(
                    "ALTER TABLE offers ADD COLUMN published_to_site "
                    "INTEGER NOT NULL DEFAULT 0"
                )
            )
        if "published_at" not in columns:
            conn.execute(text("ALTER TABLE offers ADD COLUMN published_at DATETIME"))
        conn.commit()


def _raise_legacy_migration_required(
    row_count: int, threshold: int, backup_path: Path, reason: str
) -> None:
    error_msg = (
        f"{reason} with {row_count} rows (>= {threshold}). "
        f"Automatic migration refused — manual migration required before startup. "
        f"Backup: {backup_path}. See docs/DEPLOYMENT.md section 'Migração de schema'."
    )
    logger.error(error_msg)
    event_bus.log(error_msg, level=LogLevel.ERROR, source="db")

    try:
        import notifications

        notifications.send_admin_notification(
            "⚠️ Offer Tracker: schema SQLite legado detectado!\n\n"
            f"{row_count} ofertas no banco antigo (limite auto: {threshold}).\n"
            f"Backup: {backup_path}\n\n"
            "Migração manual necessária antes do sistema subir. "
            "Ver docs/DEPLOYMENT.md — Migração de schema."
        )
    except Exception as exc:
        logger.warning("Failed to queue admin notification for legacy schema: %s", exc)

    raise LegacySchemaMigrationRequiredError(error_msg)


def check_schema_compatibility(row_threshold: int | None = None) -> None:
    """Verify offers table matches current schema; migrate or abort startup.

    Call after init_db() on application startup. Pre-Task 7.2 legacy schema with
    fewer than LEGACY_SCHEMA_ROW_THRESHOLD rows: drop + recreate (after backup).
    Missing publish columns (Task 10-1): ALTER TABLE ADD COLUMN — always auto, any row count
    (non-destructive). Pre-Task 7.2 legacy: drop + recreate only below threshold; above
    threshold raises LegacySchemaMigrationRequiredError.
    """
    threshold = row_threshold if row_threshold is not None else LEGACY_SCHEMA_ROW_THRESHOLD
    engine = _get_engine()

    if not _offers_table_exists(engine):
        msg = "Schema check: offers table absent (will be created on first use)"
        logger.info(msg)
        event_bus.log(msg, source="db")
        return

    columns = _get_offers_column_types(engine)
    pre72_legacy = _is_pre_task72_legacy_schema(columns)
    missing_publish = _is_missing_publish_columns(columns)

    if not pre72_legacy and not missing_publish:
        msg = "Schema check passed: offers table matches current schema"
        logger.info(msg)
        event_bus.log(msg, source="db")
        return

    row_count = _count_offers_rows(engine)
    backup_path = _backup_database(DB_PATH)
    backup_msg = (
        f"Offers schema migration required ({row_count} rows). "
        f"Backup saved to {backup_path}"
    )
    logger.warning(backup_msg)
    event_bus.log(backup_msg, level=LogLevel.WARNING, source="db")

    if pre72_legacy:
        if row_count < threshold:
            _drop_and_recreate_offers_table()
            migrate_msg = (
                f"Pre-7.2 schema auto-migrated: dropped offers table and recreated "
                f"({row_count} rows < threshold {threshold}). Backup: {backup_path}"
            )
            logger.warning(migrate_msg)
            event_bus.log(migrate_msg, level=LogLevel.WARNING, source="db")
            return
        _raise_legacy_migration_required(
            row_count, threshold, backup_path, "Pre-Task 7.2 offers schema"
        )

    if missing_publish:
        _migrate_add_publish_columns(engine)
        migrate_msg = (
            f"Publish columns auto-migrated via ALTER TABLE "
            f"({row_count} rows). Backup: {backup_path}"
        )
        logger.warning(migrate_msg)
        event_bus.log(migrate_msg, level=LogLevel.WARNING, source="db")
        return


def _slugify(text: str) -> str:
    """Convert text to a URL-friendly slug."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = text.lower()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[-\s]+", "-", text).strip("-")
    return text[:80] if text else "offer"


def _unique_slug(title: str, row_id: int) -> str:
    """Generate a unique slug from title + short hash of id."""
    base = _slugify(title)
    suffix = hashlib.md5(str(row_id).encode()).hexdigest()[:6]
    return f"{base}-{suffix}"


def _offer_to_dict(offer: Offer) -> dict:
    return {
        "id": offer.id,
        "slug": offer.slug,
        "marketplace": offer.marketplace,
        "title": offer.title,
        "price": offer.price,
        "original_price": offer.original_price,
        "discount_percent": offer.discount_percent,
        "image_url": offer.image_url,
        "affiliate_url": offer.affiliate_url,
        "source_url": offer.source_url,
        "source": offer.source,
        "created_at": offer.created_at.isoformat() if offer.created_at else None,
        "published_to_site": bool(offer.published_to_site),
        "published_at": offer.published_at.isoformat() if offer.published_at else None,
    }


def insert_offer(deal: DealData, source: str = "bot") -> int | None:
    """Persist an offer. Returns the new row id, or None on failure."""
    try:
        SessionLocal = _get_session_factory()
        with SessionLocal() as session:
            offer = Offer(
                slug="pending",
                marketplace=deal.marketplace,
                title=deal.title,
                price=deal.price,
                original_price=deal.original_price,
                discount_percent=deal.discount_percent,
                image_url=deal.image_url,
                affiliate_url=deal.affiliate_url,
                source_url=deal.source_url,
                source=source,
                created_at=datetime.now(timezone.utc),
            )
            session.add(offer)
            session.flush()

            offer.slug = _unique_slug(deal.title, offer.id)
            session.commit()
            return offer.id
    except Exception:
        logger.exception("Failed to insert offer: title=%s marketplace=%s", deal.title, deal.marketplace)
        return None


def get_offer_by_id(row_id: int) -> dict | None:
    """Fetch a single offer by internal id."""
    try:
        SessionLocal = _get_session_factory()
        with SessionLocal() as session:
            offer = session.query(Offer).filter(Offer.id == row_id).first()
            if not offer:
                return None
            return _offer_to_dict(offer)
    except Exception:
        logger.exception("Failed to fetch offer by id: %s", row_id)
        return None


def get_offer_by_slug(slug: str) -> dict | None:
    """Fetch a single offer by slug."""
    try:
        SessionLocal = _get_session_factory()
        with SessionLocal() as session:
            offer = session.query(Offer).filter(Offer.slug == slug).first()
            if not offer:
                return None
            return _offer_to_dict(offer)
    except Exception:
        logger.exception("Failed to fetch offer by slug: %s", slug)
        return None


def get_recent_offers(limit: int = 100) -> list[dict]:
    """Fetch the most recent offers, ordered by created_at desc."""
    try:
        SessionLocal = _get_session_factory()
        with SessionLocal() as session:
            offers = (
                session.query(Offer)
                .order_by(Offer.created_at.desc())
                .limit(limit)
                .all()
            )
            return [_offer_to_dict(o) for o in offers]
    except Exception:
        logger.exception("Failed to fetch recent offers")
        return []


def get_offers_pending_review(limit: int = 100) -> list[dict]:
    """Offers not yet published to the public site (KV), newest first."""
    try:
        SessionLocal = _get_session_factory()
        with SessionLocal() as session:
            offers = (
                session.query(Offer)
                .filter(Offer.published_to_site.is_(False))
                .order_by(Offer.created_at.desc())
                .limit(limit)
                .all()
            )
            return [_offer_to_dict(o) for o in offers]
    except Exception:
        logger.exception("Failed to fetch offers pending review")
        return []


def _shopee_item_url_pattern(item_id: str) -> str:
    return f"%{item_id}%"


def find_published_offer_by_shopee_item(item_id: str) -> dict | None:
    """Return the most recently published offer for a Shopee item_id, or None."""
    if not item_id:
        return None
    try:
        SessionLocal = _get_session_factory()
        pattern = _shopee_item_url_pattern(item_id)
        with SessionLocal() as session:
            offer = (
                session.query(Offer)
                .filter(
                    Offer.marketplace == "shopee",
                    Offer.published_to_site.is_(True),
                    Offer.source_url.like(pattern),
                )
                .order_by(Offer.published_at.desc(), Offer.id.desc())
                .first()
            )
            if offer is None:
                return None
            return _offer_to_dict(offer)
    except Exception:
        logger.exception("Failed to find published offer for item_id=%s", item_id)
        return None


def list_published_slugs_by_shopee_item(item_id: str) -> list[str]:
    """Return all published slugs for a Shopee item_id (newest first)."""
    if not item_id:
        return []
    try:
        SessionLocal = _get_session_factory()
        pattern = _shopee_item_url_pattern(item_id)
        with SessionLocal() as session:
            offers = (
                session.query(Offer)
                .filter(
                    Offer.marketplace == "shopee",
                    Offer.published_to_site.is_(True),
                    Offer.source_url.like(pattern),
                )
                .order_by(Offer.published_at.desc(), Offer.id.desc())
                .all()
            )
            return [offer.slug for offer in offers if offer.slug]
    except Exception:
        logger.exception("Failed to list published slugs for item_id=%s", item_id)
        return []


def update_offer_prices(
    offer_id: int,
    *,
    price: float,
    original_price: float | None = None,
    discount_percent: float | None = None,
    title: str | None = None,
    image_url: str | None = None,
) -> bool:
    """Update price fields (and optional title/image) on an existing offer."""
    try:
        SessionLocal = _get_session_factory()
        with SessionLocal() as session:
            offer = session.query(Offer).filter(Offer.id == offer_id).first()
            if not offer:
                return False
            offer.price = price
            offer.original_price = original_price
            offer.discount_percent = discount_percent
            if title is not None:
                offer.title = title
            if image_url is not None:
                offer.image_url = image_url
            session.commit()
            return True
    except Exception:
        logger.exception("Failed to update offer prices: id=%s", offer_id)
        return False


def touch_offer_published_at(offer_id: int) -> bool:
    """Bump published_at to now for an already-published offer."""
    try:
        SessionLocal = _get_session_factory()
        with SessionLocal() as session:
            offer = session.query(Offer).filter(Offer.id == offer_id).first()
            if not offer:
                return False
            offer.published_at = datetime.now(timezone.utc)
            session.commit()
            return True
    except Exception:
        logger.exception("Failed to touch published_at: id=%s", offer_id)
        return False


def offer_exists_recent(
    source_url: str,
    *,
    item_id: str | None = None,
    hours: int = 24,
) -> bool:
    """Return True if the same product URL or Shopee item was stored recently."""
    if not source_url:
        return False
    try:
        SessionLocal = _get_session_factory()
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, hours))
        with SessionLocal() as session:
            exact = (
                session.query(Offer.id)
                .filter(Offer.created_at >= cutoff, Offer.source_url == source_url)
                .first()
            )
            if exact:
                return True
            if item_id:
                pattern = f"%{item_id}%"
                fuzzy = (
                    session.query(Offer.id)
                    .filter(
                        Offer.created_at >= cutoff,
                        Offer.marketplace == "shopee",
                        Offer.source_url.like(pattern),
                    )
                    .first()
                )
                if fuzzy:
                    return True
        return False
    except Exception:
        logger.exception(
            "Failed dedup check for source_url=%s item_id=%s", source_url, item_id
        )
        return False


def mark_offer_published(offer_id: int) -> bool:
    """Mark offer as published to the public site. Returns False if id not found."""
    try:
        SessionLocal = _get_session_factory()
        with SessionLocal() as session:
            offer = session.query(Offer).filter(Offer.id == offer_id).first()
            if not offer:
                return False
            offer.published_to_site = True
            offer.published_at = datetime.now(timezone.utc)
            session.commit()
            return True
    except Exception:
        logger.exception("Failed to mark offer published: id=%s", offer_id)
        return False


def delete_offer(offer_id: int) -> bool:
    """Delete a single offer from SQLite. Does not remove from Cloudflare KV."""
    try:
        SessionLocal = _get_session_factory()
        with SessionLocal() as session:
            offer = session.query(Offer).filter(Offer.id == offer_id).first()
            if not offer:
                return False
            session.delete(offer)
            session.commit()
            return True
    except Exception:
        logger.exception("Failed to delete offer: id=%s", offer_id)
        return False


def delete_all_pending_offers() -> dict:
    """Delete all unpublished offers from SQLite. Does not remove from Cloudflare KV."""
    try:
        SessionLocal = _get_session_factory()
        with SessionLocal() as session:
            offers = session.query(Offer).filter(Offer.published_to_site.is_(False)).all()
            slugs = [o.slug for o in offers]
            for offer in offers:
                session.delete(offer)
            session.commit()
            return {"deleted_count": len(slugs), "slugs": slugs}
    except Exception:
        logger.exception("Failed to delete all pending offers")
        return {"deleted_count": 0, "slugs": []}


def mark_offer_unpublished_by_slug(slug: str) -> bool:
    """Clear grade publish flags for an offer by slug. Returns False if slug not found."""
    try:
        SessionLocal = _get_session_factory()
        with SessionLocal() as session:
            offer = session.query(Offer).filter(Offer.slug == slug).first()
            if not offer:
                return False
            offer.published_to_site = False
            offer.published_at = None
            session.commit()
            return True
    except Exception:
        logger.exception("Failed to mark offer unpublished: slug=%s", slug)
        return False
