# Shopee Affiliate Open API — Visão geral

**Fonte:** `Shopee API Documentation.pdf` (copiado em 31/08/2026)  
**Base URL (Brasil):** `https://open-api.affiliate.shopee.com.br/graphql`  
**Protocolo:** GraphQL (POST JSON)  
**Erros e auth:** ver [Shopee_Errors.md](Shopee_Errors.md)

---

## Uso neste projeto

| Módulo | Operações usadas hoje |
|--------|------------------------|
| `adapters/shopee.py` | `productOfferV2` (por `itemId`) + `generateShortLink` (fallback) |
| Task 12 (scheduler) | Provável: `productOfferV2` (busca/lista), feeds, ofertas de campanha |

Credenciais: `SHOPEE_APP_ID` + `SHOPEE_APP_SECRET` no `.env` (`config.py`).

---

## Autenticação (SHA256)

Cada request POST inclui header `Authorization` e body JSON com `query` / `variables`.

**Header:**

```http
Authorization: SHA256 Credential={APP_ID}, Signature={SIGNATURE}, Timestamp={TIMESTAMP}
Content-Type: application/json
```

**Assinatura** (implementação em `adapters/shopee.py`):

```text
payload = APP_ID + TIMESTAMP + JSON_BODY + APP_SECRET
SIGNATURE = SHA256_hex(payload)
```

- `TIMESTAMP`: unix em segundos (string).
- `JSON_BODY`: corpo exato enviado no POST (sem espaços extras que alterem o hash).

**Exemplo curl** (`generateShortLink`):

```bash
curl -X POST 'https://open-api.affiliate.shopee.com.br/graphql' \
  -H 'Authorization: SHA256 Credential=123456, Signature=..., Timestamp=1577836800' \
  -H 'Content-Type: application/json' \
  --data-raw '{"query":"mutation { generateShortLink(input:{originUrl:\"https://shopee.com.br/...\", subIds:[\"s1\",\"s2\",\"s3\",\"s4\",\"s5\"]}) { shortLink } }"}'
```

Erros de assinatura/expiração: códigos `10020` em [Shopee_Errors.md](Shopee_Errors.md).

---

## Mapa de operações GraphQL

| Operação (PDF) | Tipo | Query/Mutation | Documento |
|----------------|------|----------------|-----------|
| GetProductOfferList | Query | `productOfferV2` | [Shopee_Offers.md](Shopee_Offers.md#3-productofferlist) |
| GetShopOfferList | Query | `shopOfferV2` | [Shopee_Offers.md](Shopee_Offers.md#2-shopofferlist) |
| GetShopeeOfferList | Query | `shopeeOfferV2` | [Shopee_Offers.md](Shopee_Offers.md#1-shopeeofferlist) |
| GetShortLink | Mutation | `generateShortLink` | [Shopee_ShortLink.md](Shopee_ShortLink.md) |
| GetProductFeedOfferList | Query | `listItemFeeds` | [Shopee_Feeds.md](Shopee_Feeds.md) |
| GetProductFeedOfferDetails | Query | `getItemFeedData` | [Shopee_Feeds.md](Shopee_Feeds.md) |
| GetConversionReportdata | Query | `conversionReport` | [Shopee_Reports.md](Shopee_Reports.md) |
| GetValidatedReportData | Query | `validatedReport` | [Shopee_Reports.md](Shopee_Reports.md) |

---

## Paginação comum (`PageInfo`)

Várias queries retornam `nodes` + `pageInfo`:

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `page` | Int | Página atual |
| `limit` | Int | Itens por página |
| `hasNextPage` | Bool | Existe próxima página |

Relatórios usam **`scrollId`** (cursor, válido ~30s) em vez de `page` — ver [Shopee_Reports.md](Shopee_Reports.md).

---

## Campos “To Be Removed”

O PDF marca vários campos como remoção futura (`appExistRate`, `price`, `checkoutId`, etc.). Preferir campos `New` na documentação de ofertas e relatórios. Lista completa em cada arquivo de domínio.

---

## Links úteis (categorias BR)

- Categorias produto (para `productCatId`): https://seller.shopee.com.br/edu/category-guide
- Acesso à plataforma Open API: https://help.shopee.com.br/portal/webform/bbce78695c364ba18c9cbceb74ec9091

---

## Referências internas

- Adapter: `adapters/shopee.py`
- URLs / item id: `adapters/url_resolver.py` (`extract_shopee_item_id`)
- PDF original: `docs/API_files/Shopee API Documentation.pdf`
