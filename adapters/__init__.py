from adapters.base import BaseMarketplaceAdapter
from adapters.mercadolivre import MercadoLivreAdapter
from adapters.shopee import ShopeeAdapter

__all__ = [
    "BaseMarketplaceAdapter",
    "ShopeeAdapter",
    "MercadoLivreAdapter",
    "build_adapters",
]


def build_adapters(settings) -> list[BaseMarketplaceAdapter]:
    """Instantiate adapters in priority order: Shopee → ML."""
    return [
        ShopeeAdapter(settings),
        MercadoLivreAdapter(settings),
    ]
