"""SQLite persistence for offers via SQLAlchemy."""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import Column, DateTime, Float, Integer, Text, create_engine, text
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


def _is_legacy_offers_schema(columns: dict[str, str]) -> bool:
    """Detect pre-Task 7.2 schema (affiliate_link, price as text, missing new columns)."""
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


def check_schema_compatibility(row_threshold: int | None = None) -> None:
    """Verify offers table matches post-Task 7.2 schema; migrate or abort startup.

    Call after init_db() on application startup. If legacy schema is detected with
  fewer than LEGACY_SCHEMA_ROW_THRESHOLD rows, drops and recreates the table
    (after backup). If row count exceeds the threshold, logs ERROR, attempts admin
    notification, and raises LegacySchemaMigrationRequiredError.
    """
    threshold = row_threshold if row_threshold is not None else LEGACY_SCHEMA_ROW_THRESHOLD
    engine = _get_engine()

    if not _offers_table_exists(engine):
        msg = "Schema check: offers table absent (will be created on first use)"
        logger.info(msg)
        event_bus.log(msg, source="db")
        return

    columns = _get_offers_column_types(engine)
    if not _is_legacy_offers_schema(columns):
        msg = "Schema check passed: offers table matches current schema"
        logger.info(msg)
        event_bus.log(msg, source="db")
        return

    row_count = _count_offers_rows(engine)
    backup_path = _backup_database(DB_PATH)
    backup_msg = (
        f"Legacy offers schema detected ({row_count} rows). "
        f"Backup saved to {backup_path}"
    )
    logger.warning(backup_msg)
    event_bus.log(backup_msg, level=LogLevel.WARNING, source="db")

    if row_count < threshold:
        _drop_and_recreate_offers_table()
        migrate_msg = (
            f"Legacy schema auto-migrated: dropped offers table and recreated "
            f"({row_count} rows < threshold {threshold}). Backup: {backup_path}"
        )
        logger.warning(migrate_msg)
        event_bus.log(migrate_msg, level=LogLevel.WARNING, source="db")
        return

    error_msg = (
        f"Legacy offers schema with {row_count} rows (>= {threshold}). "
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
            }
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
            }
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
            return [
                {
                    "id": o.id,
                    "slug": o.slug,
                    "marketplace": o.marketplace,
                    "title": o.title,
                    "price": o.price,
                    "original_price": o.original_price,
                    "discount_percent": o.discount_percent,
                    "image_url": o.image_url,
                    "affiliate_url": o.affiliate_url,
                    "source_url": o.source_url,
                    "source": o.source,
                    "created_at": o.created_at.isoformat() if o.created_at else None,
                }
                for o in offers
            ]
    except Exception:
        logger.exception("Failed to fetch recent offers")
        return []
