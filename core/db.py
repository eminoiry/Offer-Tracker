"""SQLite persistence for offers via SQLAlchemy."""

from __future__ import annotations

import hashlib
import logging
import re
import unicodedata
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Float, Integer, Text, create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from core.models import DealData
from config import get_settings

logger = logging.getLogger(__name__)

# Path do banco. Default vem do .env/settings (chave DB_PATH); testes podem
# sobreescrever db_mod.DB_PATH com um path temporario para isolamento.
DB_PATH = get_settings().db_path

Base = declarative_base()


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
