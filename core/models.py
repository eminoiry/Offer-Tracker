"""Shared domain models."""

from enum import Enum

from pydantic import BaseModel, Field, model_validator


class SourceType(str, Enum):
    API = "API"
    SCRAPER = "SCRAPER"
    SCRAPER_NEEDS_AUTH = "SCRAPER_NEEDS_AUTH"
    SCRAPER_MANUAL_REVIEW = "SCRAPER_MANUAL_REVIEW"


class DealData(BaseModel):
    title: str
    price: float
    original_price: float | None = None
    image_url: str | None = None
    affiliate_url: str
    source_url: str
    marketplace: str
    source_type: SourceType
    available: bool = True
    discount_percent: float | None = Field(default=None)
    needs_manual_review: bool = False
    site_synced: bool = False
    published_to_site: bool = False
    slug: str | None = None

    @model_validator(mode="after")
    def compute_discount(self) -> "DealData":
        if (
            self.discount_percent is None
            and self.original_price
            and self.original_price > self.price
        ):
            self.discount_percent = round(
                (1 - self.price / self.original_price) * 100, 1
            )
        if self.source_type in (
            SourceType.SCRAPER_NEEDS_AUTH,
            SourceType.SCRAPER_MANUAL_REVIEW,
        ):
            self.needs_manual_review = True
        return self
