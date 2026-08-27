"""Quick smoke test: AffiliateRouter.resolve() for ML and Shopee URLs."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from adapters import build_adapters
from config import Settings, get_settings
from core.router import AffiliateRouter


ML_URL = "https://www.mercadolivre.com.br/escova-secadora-space-shine-mondial-lilas-1300w-es-21/p/MLB44964696"
SHOPEE_URL = "https://shopee.com.br/product/12345/67890"


def print_result(label: str, url: str, result, settings: Settings) -> None:
    is_ml = result.marketplace == "mercadolivre"
    has_meli = "meli.la" in result.affiliate_url

    print(f"\n{'=' * 60}")
    print(f"  {label}")
    print(f"{'=' * 60}")
    print(f"  Titulo      : {result.title}")
    print(f"  Preco       : R$ {result.price:.2f}")
    print(f"  Imagem      : {result.image_url or '(nenhuma)'}")
    print(f"  Fonte       : {result.source_url}")
    print(f"  Marketplace : {result.marketplace}")
    print(f"  Source Type : {result.source_type.value}")
    print(f"  Affiliate   : {result.affiliate_url}")

    if is_ml:
        status = "ATIVA" if settings.mercadolivre_session_path.exists() else "INATIVA"
        print(f"  Sessao ML   : {status}")
        print(f"  meli.la     : {'SIM' if has_meli else 'NAO (fallback)'}")


async def main() -> None:
    settings = get_settings()
    adapters = build_adapters(settings)
    router = AffiliateRouter(adapters)

    print(f"Sessao ML: {settings.mercadolivre_session_path} "
          f"({'existe' if settings.mercadolivre_session_path.exists() else 'nao encontrada'})")

    # ── Mercado Livre ──
    try:
        ml_result = await router.resolve(ML_URL)
        print_result("MERCADO LIVRE", ML_URL, ml_result, settings)
    except Exception as exc:
        print(f"\n[ML] ERRO: {exc}")

    # ── Shopee ──
    try:
        shopee_result = await router.resolve(SHOPEE_URL)
        print_result("SHOPEE", SHOPEE_URL, shopee_result, settings)
    except Exception as exc:
        print(f"\n[SHOPEE] ERRO: {exc}")

    print(f"\n{'=' * 60}")
    print("  Teste finalizado.")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    asyncio.run(main())
