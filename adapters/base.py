"""Abstract base class for marketplace adapters."""

from abc import ABC, abstractmethod
from urllib.parse import urlparse

from core.models import DealData


class BaseMarketplaceAdapter(ABC):
    name: str = "base"
    domains: tuple[str, ...] = ()

    @abstractmethod
    def can_handle(self, url: str) -> bool:
        """Return True if this adapter supports the given URL."""

    @abstractmethod
    async def get_deal_info(self, url: str) -> DealData:
        """Fetch product metadata and build a DealData object."""

    @abstractmethod
    async def generate_affiliate_link(self, url: str) -> str:
        """Convert a raw product URL into an affiliate link."""

    async def resolve(self, url: str) -> DealData:
        """Full pipeline: affiliate link + deal metadata."""
        deal = await self.get_deal_info(url)
        deal.affiliate_url = await self.generate_affiliate_link(url)
        return deal

    def _domain_matches(self, url: str) -> bool:
        host = urlparse(url).netloc.lower().removeprefix("www.")
        return any(host == d or host.endswith(f".{d}") for d in self.domains)
