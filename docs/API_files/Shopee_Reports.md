# Shopee Affiliate Open API — Relatórios

**Fonte:** `Shopee API Documentation.pdf`  
**Visão geral:** [Shopee_Overview.md](Shopee_Overview.md) · **Erros:** [Shopee_Errors.md](Shopee_Errors.md)

Queries de conversões (pendentes) e validadas (billing). **Não usadas** pelo bot de ofertas hoje.

---

## Paginação com scrollId (crítico)

Relatórios usam **cursor `scrollId`**, não `page`:

| Regra | Detalhe |
|-------|---------|
| Validade | ~**30 segundos** após emissão |
| Página 1 | `scrollId` vazio |
| Páginas 2+ | **Obrigatório** usar `scrollId` da resposta anterior |
| Intervalo | Sem `scrollId`: esperar **> 30s** entre requisições |
| Limite | Máx. **500** registros por página |
| One-shot | Cada `scrollId` é uso único — próxima página em < 30s |

Violação → cursor expira; reiniciar consulta da página 1.

---

## 1. conversionReport — GetConversionReportdata

Conversões / pedidos (estimativa antes de validação final).

**Query GraphQL:** `conversionReport`  
**Result type:** `ConversionReportConnection!`

### Filtros principais

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `purchaseTimeStart` / `purchaseTimeEnd` | Int | Unix — horário do pedido |
| `completeTimeStart` / `completeTimeEnd` | Int | Unix — horário de conclusão |
| `shopName` / `shopId` | | Loja |
| `shopType` | [String] | `SHOPEE_MALL_CB`, `C2C_NON_CB`, `PREFERRED_CB`, etc. |
| `conversionId` | Int64 | ID conversão (substitui `checkoutId` removido) |
| `orderId` / `productName` / `productId` | | Pedido / produto |
| `categoryLv1Id` … `categoryLv3Id` | Int64 | Categoria |
| `orderStatus` | String | `ALL`, `UNPAID`, `PENDING`, `COMPLETED`, `CANCELLED` |
| `buyerType` | String | `ALL`, `NEW`, `EXISTING` |
| `attributionType` | String | Same shop / different shop |
| `device` | String | `ALL`, `APP`, `WEB` |
| `fraudStatus` | String | `ALL`, `UNVERIFIED`, `VERIFIED`, `FRAUD` |
| `limit` | Int | Máx. retorno |
| `scrollId` | String | Cursor — ver seção acima |
| `campaignPartnerName` | String | Parceiro campanha MCN |
| `campaignType` | String | Seller Open/Target, MCN, Non-Seller |

### `ConversionReport` (campos principais)

| Campo | Tipo | Notas |
|-------|------|-------|
| `purchaseTime` / `clickTime` | Int | Timestamps |
| `conversionId` | Int64 | ID conversão |
| `shopeeCommissionCapped` | String | Comissão Shopee após cap |
| `sellerCommission` | String | Comissão seller |
| `totalCommission` | String | Total bruto após cap (antes MCN fee) |
| `netCommission` | String | Líquido após cap e MCN |
| `buyerType` | String | New / Existing |
| `utmContent` | String | Sub-IDs do link |
| `device` / `referrer` | String | |
| `orders` | [ConversionReportOrder]! | Pedidos na conversão |
| `linkedMcnName` / `mcnContractId` | | MCN |
| `mcnManagementFeeRate` / `mcnManagementFee` | String | Fee MCN |
| `campaignType` | String | Tipo campanha |

Campos **To Be Removed**: `checkoutId`, `conversionStatus`, `grossCommission`, `cappedCommission`, `estimatedTotalCommission`, etc.

### `ConversionReportOrder` / `ConversionReportOrderItem`

Estrutura aninhada: pedido → itens com `itemId`, `itemName`, `itemPrice`, `qty`, comissões por item (`itemTotalCommission`, `itemSellerCommission`, `itemShopeeCommissionCapped`, rates), `fraudStatus`, `displayItemStatus`, categorias globais, `campaignType`, etc.

---

## 2. validatedReport — GetValidatedReportData

Conversões **validadas** (billing).

**Query GraphQL:** `validatedReport`  
**Result type:** `ValidatedReportConnection!`

### Filtros

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `validationId` | Int64 | ID em Billing Information |
| `limit` | Int | Máx. registros |
| `scrollId` | String | Mesmas regras de cursor |

### `ValidatedReport`

Similar a `ConversionReport` (comissões validadas, `orders[]`, MCN, `campaignType`). Estruturas `ValidatedReportOrder` e `ValidatedReportOrderItem` espelham conversão com campos de item validados (`refundAmount` para produto digital, etc.).

### PageInfo (relatórios)

| Campo | Tipo |
|-------|------|
| `limit` | Int |
| `hasNextPage` | Bool |
| `scrollId` | String |

---

## Uso no Offer Tracker

Não integrado. Referência para futura dashboard de comissões ou reconciliação com billing Shopee.
