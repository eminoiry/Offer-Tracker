"""Probe Shopee v4 APIs for cb_option / shop_location (homelab validation).

Usage:
  python scripts/shopee_domestic_probe.py --shop-id 123 --item-id 456
  python scripts/shopee_domestic_probe.py --keyword creatina
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from adapters.shopee import ShopeeAdapter
from config import get_settings


async def _probe_pair(adapter: ShopeeAdapter, shop_id: str, item_id: str) -> None:
    product_link = f"https://shopee.com.br/product-i.{shop_id}.{item_id}"
    flags = await adapter.fetch_domestic_flags(
        shop_id,
        item_id,
        product_link=product_link,
    )
    print(f"\n--- shop_id={shop_id} item_id={item_id} ---")
    if flags is None:
        print("  fetch_domestic_flags: FAILED (see logs)")
        print(
            "  Nota: 403 e comum sem sessao browser. "
            "Use prefer_v4_api: false em search_filters.json."
        )
        return
    print(f"  source:         {flags.source}")
    print(f"  cb_option:      {flags.cb_option}")
    print(f"  shop_location:  {flags.shop_location!r}")
    label = "?"
    if flags.cb_option == 0:
        label = "nacional"
    elif flags.cb_option == 1:
        label = "internacional (CB)"
    print(f"  interpretação:  {label}")


async def _probe_keyword(adapter: ShopeeAdapter, keyword: str, limit: int) -> None:
    print(f"Affiliate search keyword={keyword!r} (limit {limit})...")
    nodes = await adapter.search_offers(keyword, pages=1, limit_per_page=limit)
    if not nodes:
        print("  Nenhum candidato retornado.")
        return
    for node in nodes[:limit]:
        shop_id = str(node.get("shopId") or "").strip()
        item_id = str(node.get("itemId") or "").strip()
        name = str(node.get("productName") or "")[:50]
        if not shop_id or not item_id:
            print(f"  skip (missing ids): {name}")
            continue
        print(f"\n  produto: {name}")
        await _probe_pair(adapter, shop_id, item_id)


async def main() -> None:
    parser = argparse.ArgumentParser(description="Probe Shopee domestic shipping flags")
    parser.add_argument("--shop-id", help="Shopee shop ID")
    parser.add_argument("--item-id", help="Shopee item ID")
    parser.add_argument("--keyword", help="Search affiliate API then probe top results")
    parser.add_argument("--limit", type=int, default=3, help="Max products when using --keyword")
    args = parser.parse_args()

    settings = get_settings()
    adapter = ShopeeAdapter(settings)

    if args.keyword:
        await _probe_keyword(adapter, args.keyword, max(1, args.limit))
    elif args.shop_id and args.item_id:
        await _probe_pair(adapter, args.shop_id, args.item_id)
    else:
        parser.error("Provide --shop-id and --item-id, or --keyword")

    print("\nProbe finalizado.")


if __name__ == "__main__":
    asyncio.run(main())
