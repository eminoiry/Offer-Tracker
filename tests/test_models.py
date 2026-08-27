"""Tests for core models."""

from core.models import DealData, SourceType


class TestDealData:
    def test_compute_discount_with_original_price(self):
        deal = DealData(
            title="Test",
            price=80.0,
            original_price=100.0,
            affiliate_url="https://example.com",
            source_url="https://example.com",
            marketplace="shopee",
            source_type=SourceType.API,
        )
        assert deal.discount_percent == 20.0

    def test_compute_discount_without_original_price(self):
        deal = DealData(
            title="Test",
            price=50.0,
            affiliate_url="https://example.com",
            source_url="https://example.com",
            marketplace="shopee",
            source_type=SourceType.API,
        )
        assert deal.discount_percent is None

    def test_discount_when_original_equals_price(self):
        deal = DealData(
            title="Test",
            price=100.0,
            original_price=100.0,
            affiliate_url="https://example.com",
            source_url="https://example.com",
            marketplace="shopee",
            source_type=SourceType.API,
        )
        assert deal.discount_percent is None

    def test_needs_manual_review_flag(self):
        deal = DealData(
            title="Test",
            price=50.0,
            affiliate_url="https://example.com",
            source_url="https://example.com",
            marketplace="ml",
            source_type=SourceType.SCRAPER_NEEDS_AUTH,
        )
        assert deal.needs_manual_review is True

    def test_source_type_api(self):
        deal = DealData(
            title="Test",
            price=50.0,
            affiliate_url="https://example.com",
            source_url="https://example.com",
            marketplace="shopee",
            source_type=SourceType.API,
        )
        assert deal.source_type == SourceType.API
        assert deal.needs_manual_review is False
