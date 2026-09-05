"""Affiliate resolver router — detects domain and delegates to adapters."""

from __future__ import annotations

from adapters.base import BaseMarketplaceAdapter
from adapters.mercadolivre import MercadoLivreAdapter
from adapters.url_resolver import clean_affiliate_params, resolve_redirect
from core.db import get_offer_by_id, insert_offer
from core.models import DealData
from core.monitor import LogLevel, event_bus
from core.site_sync import sync_offer_lp_to_site


class AffiliateRouter:
    def __init__(self, adapters: list[BaseMarketplaceAdapter]) -> None:
        self.adapters = adapters

    def find_adapter(self, url: str) -> BaseMarketplaceAdapter | None:
        for adapter in self.adapters:
            if adapter.can_handle(url):
                return adapter
        return None

    async def resolve(self, url: str, source: str = "bot") -> DealData:
        # Step 1: Follow redirects (short URLs, Google share, etc.)
        resolved_url = await resolve_redirect(url)

        # Step 2: Clean affiliate params
        clean_url = clean_affiliate_params(resolved_url)

        # Step 3: Find adapter and resolve
        adapter = self.find_adapter(clean_url)
        if adapter is None:
            event_bus.log(f"No adapter for URL: {clean_url}", level=LogLevel.ERROR)
            raise ValueError(f"Unsupported marketplace URL: {clean_url}")

        event_bus.log(
            f"Routing to {adapter.name} adapter",
            source="router",
        )
        deal = await adapter.resolve(clean_url)

        # Step 4: Persist offer (best-effort, don't break the flow)
        row_id = insert_offer(deal, source=source)
        if row_id is not None:
            event_bus.log(
                f"Offer persisted: {deal.title[:50]} (id={row_id})",
                source="router",
            )
            offer_row = get_offer_by_id(row_id)
            if offer_row is not None:
                deal.slug = offer_row["slug"]
                deal.published_to_site = offer_row["published_to_site"]
                lp_synced = await sync_offer_lp_to_site(offer_row)
                deal.site_synced = lp_synced
                if not lp_synced:
                    event_bus.log(
                        f"LP sync failed for slug={offer_row['slug']} (offer persisted locally)",
                        level=LogLevel.WARNING,
                        source="router",
                    )
            else:
                event_bus.log(
                    f"Failed to load offer row after persist (id={row_id})",
                    level=LogLevel.WARNING,
                    source="router",
                )
        else:
            event_bus.log(
                f"Failed to persist offer: {deal.title[:50]}",
                level=LogLevel.WARNING,
                source="router",
            )

        return deal

    async def resolve_shared_cart(self, url: str, source: str = "bot") -> list[DealData]:
        """Resolve all products in a Mercado Livre shared-cart URL."""
        resolved_url = await resolve_redirect(url)
        clean_url = clean_affiliate_params(resolved_url)

        adapter = self.find_adapter(clean_url)
        if adapter is None:
            event_bus.log(f"No adapter for URL: {clean_url}", level=LogLevel.ERROR)
            raise ValueError(f"Unsupported marketplace URL: {clean_url}")

        if not isinstance(adapter, MercadoLivreAdapter):
            event_bus.log(
                f"Shared cart not supported for adapter: {adapter.name}",
                level=LogLevel.ERROR,
                source="router",
            )
            raise ValueError(f"Shared cart not supported for URL: {clean_url}")

        if not adapter._is_shared_cart_url(clean_url):
            event_bus.log(
                f"Not a shared cart URL: {clean_url}",
                level=LogLevel.ERROR,
                source="router",
            )
            raise ValueError(f"Not a shared cart URL: {clean_url}")

        event_bus.log(
            "Routing shared cart to mercadolivre adapter",
            source="router",
        )
        deals = await adapter.get_deals_from_shared_cart(clean_url)

        persisted: list[DealData] = []
        for deal in deals:
            row_id = insert_offer(deal, source=source)
            if row_id is not None:
                event_bus.log(
                    f"Offer persisted: {deal.title[:50]} (id={row_id})",
                    source="router",
                )
                offer_row = get_offer_by_id(row_id)
                if offer_row is not None:
                    deal.slug = offer_row["slug"]
                    deal.published_to_site = offer_row["published_to_site"]
                    lp_synced = await sync_offer_lp_to_site(offer_row)
                    deal.site_synced = lp_synced
                    if not lp_synced:
                        event_bus.log(
                            f"LP sync failed for slug={offer_row['slug']} "
                            "(offer persisted locally)",
                            level=LogLevel.WARNING,
                            source="router",
                        )
                else:
                    event_bus.log(
                        f"Failed to load offer row after persist (id={row_id})",
                        level=LogLevel.WARNING,
                        source="router",
                    )
            else:
                event_bus.log(
                    f"Failed to persist offer: {deal.title[:50]}",
                    level=LogLevel.WARNING,
                    source="router",
                )
            persisted.append(deal)

        return persisted
