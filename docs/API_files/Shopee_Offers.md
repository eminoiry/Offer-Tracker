# Shopee Affiliate Open API — Ofertas (queries)

**Fonte:** `Shopee API Documentation.pdf`  
**Visão geral:** [Shopee_Overview.md](Shopee_Overview.md) · **Erros:** [Shopee_Errors.md](Shopee_Errors.md)

Três queries de listagem de ofertas. Resposta padrão: `nodes[]` + `pageInfo`.

---

## 1. shopeeOfferV2 — GetShopeeOfferList

Campanhas/ofertas Shopee (coleção ou categoria).

**Query GraphQL:** `shopeeOfferV2`  
**Result type:** `ShopeeOfferConnectionV2!`

### Parâmetros

| Campo | Tipo | Descrição | Exemplo |
|-------|------|-----------|---------|
| `keyword` | String | Busca por nome da oferta | `clothes` |
| `sortType` | Int | `1` = LATEST_DESC; `2` = HIGHEST_COMMISSION_DESC | `1` |
| `page` | Int | Número da página | `2` |
| `limit` | Int | Itens por página | `10` |

### `ShopeeOfferV2` (campos principais)

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `commissionRate` | String | Taxa (ex.: `"0.0123"` = 1,23%) |
| `imageUrl` | String | URL da imagem |
| `offerLink` | String | Link de afiliado |
| `originalLink` | String | Link original |
| `offerName` | String | Nome da oferta |
| `offerType` | Int | `1` = COLLECTION; `2` = CATEGORY |
| `categoryId` | Int64 | Se `offerType` = CATEGORY |
| `collectionId` | Int64 | Se `offerType` = COLLECTION |
| `periodStartTime` | Int | Início (unix) |
| `periodEndTime` | Int | Fim (unix) |

---

## 2. shopOfferV2 — GetShopOfferList

Ofertas por loja.

**Query GraphQL:** `shopOfferV2`  
**Result type:** `ShopOfferConnectionV2`

### Parâmetros

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `shopId` | Int64 | ID da loja |
| `keyword` | String | Nome da loja |
| `shopType` | [Int] | `1` = OFFICIAL_SHOP (Mall); `2` = PREFERRED; `4` = PREFERRED_PLUS |
| `isKeySeller` | Bool | Só key sellers se `true` |
| `sortType` | Int | `1` LATEST_DESC; `2` HIGHEST_COMMISSION_DESC; `3` POPULAR_SHOP_DESC |
| `sellerCommCoverRatio` | String | Ratio produtos com comissão seller (ex.: `"0.123"` ≥ 12,3%) |
| `page` | Int | Página |
| `limit` | Int | Por página |

### `ShopOfferV2` (campos principais)

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `commissionRate` | String | Taxa de comissão |
| `imageUrl` | String | Imagem |
| `offerLink` / `originalLink` | String | Links afiliado / original |
| `shopId` | Int64 | ID loja |
| `shopName` | String | Nome |
| `ratingStar` | String | Rating da loja |
| `shopType` | [Int] | Tipos Mall / Preferred |
| `remainingBudget` | Int | `0` ilimitado; `3` >50%; `2` <50%; `1` <30% |
| `periodStartTime` / `periodEndTime` | Int | Período da campanha |
| `sellerCommCoverRatio` | String | Cobertura comissão seller |
| `bannerInfo` | BannerInfo | Banners da campanha |

### `BannerInfo` / `Banner`

| Campo | Tipo |
|-------|------|
| `count` | Int |
| `banners[]` | `fileName`, `imageUrl`, `imageSize`, `imageWidth`, `imageHeight` |

---

## 3. productOfferV2 — GetProductOfferList

**Principal para o bot** — ofertas de produto (metadados + link afiliado).

**Query GraphQL:** `productOfferV2`  
**Result type:** `ProductOfferConnectionV2`

### Uso no projeto (`adapters/shopee.py`)

O adapter consulta por **`itemId`** extraído da URL do usuário:

```graphql
query ProductOffer($itemId: Int64!) {
  productOfferV2(itemId: $itemId) {
    nodes {
      itemId
      productName
      priceMin
      priceMax
      imageUrl
      productLink
      offerLink
      commissionRate
      sales
      ratingStar
      shopId
      shopName
    }
  }
}
```

Campos usados no `DealData`: `productName`, `priceMin`/`priceMax`, `imageUrl`, `offerLink` (ou `generateShortLink`).

### Parâmetros (listagem / scheduler)

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `shopId` | Int64 | Filtrar por loja |
| `itemId` | Int64 | Filtrar por item (**adapter**) |
| `productCatId` | Int32 | Categoria nível 1/2/3 (ver [category guide BR](https://seller.shopee.com.br/edu/category-guide)) |
| `listType` | Int | Ver tabela abaixo; exige `matchId` quando aplicável |
| `matchId` | Int64 | ID conforme `listType` |
| `keyword` | String | Busca por nome do produto |
| `sortType` | Int | `1` RELEVANCE; `2` ITEM_SOLD_DESC; `3` PRICE_DESC; `4` PRICE_ASC; `5` COMMISSION_DESC |
| `page` | Int | Página |
| `limit` | Int | Por página |
| `isAMSOffer` | Bool | Só ofertas com comissão seller (AMS) |
| `isKeySeller` | Bool | Só key sellers |

### `listType` valores

| Valor | Constante | Uso |
|-------|-----------|-----|
| `0` | ALL | Lista geral (sem sort em alguns casos) |
| `1` | HIGHEST_COMMISSION | **To Be Removed** |
| `2` | TOP_PERFORMING | Top performance |
| `3` | LANDING_CATEGORY | Categoria na landing |
| `4` | DETAIL_CATEGORY | Categoria em detalhe (`matchId` = categoryId) |
| `5` | DETAIL_SHOP | Loja em detalhe (`matchId` = shopId) |
| `6` | DETAIL_COLLECTION | **To Be Removed** |

`listType` só combina com `matchId`; não misturar com `shopId`/`itemId`/`keyword` na mesma query.

### `ProductOfferV2` — campos recomendados

| Campo | Tipo | Notas |
|-------|------|-------|
| `itemId` | Int64 | ID do item |
| `productName` | String | Título |
| `priceMin` / `priceMax` | String | Preço (moeda local) — preferir sobre `price` (removido) |
| `imageUrl` | String | Imagem |
| `productLink` | String | URL produto |
| `offerLink` | String | URL afiliado (ex.: `shope.ee`) |
| `commissionRate` | String | Comissão máxima |
| `sellerCommissionRate` | String | Comissão seller (AMS) |
| `shopeeCommissionRate` | String | Comissão Shopee |
| `commission` | String | Valor estimado (moeda local) |
| `sales` | Int32 | Vendas |
| `ratingStar` | String | Rating produto |
| `productCatIds` | [Int] | IDs categoria níveis 1–3 |
| `priceDiscountRate` | Int | Desconto % (10 = 10%) |
| `shopId` / `shopName` | | Loja |
| `shopType` | [Int] | Mall / Preferred |
| `periodStartTime` / `periodEndTime` | Int | Validade oferta |

### Campos **To Be Removed** (evitar)

`appExistRate`, `appNewRate`, `webExistRate`, `webNewRate`, `price` (usar `priceMin`/`priceMax`).

---

## PageInfo (comum)

| Campo | Tipo |
|-------|------|
| `page` | Int |
| `limit` | Int |
| `hasNextPage` | Bool |

Erros destas queries: [Shopee_Errors.md](Shopee_Errors.md).
