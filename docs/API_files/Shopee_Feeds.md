# Shopee Affiliate Open API — Product feeds

**Fonte:** `Shopee API Documentation.pdf`  
**Visão geral:** [Shopee_Overview.md](Shopee_Overview.md) · **Erros:** [Shopee_Errors.md](Shopee_Errors.md)

Catálogos de produtos em massa (útil para scheduler / sync offline). Fluxo em dois passos: listar feeds → baixar linhas.

---

## 1. listItemFeeds — GetProductFeedOfferList

Lista snapshots de catálogo disponíveis.

**Query GraphQL:** `listItemFeeds`  
**Result type:** `ItemFeedListConnection!`

### Parâmetros

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `feedMode` | FeedMode | `FULL` (default): catálogo completo; `DELTA`: mudanças desde ontem |

### `ItemFeed` (campos)

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `datafeedId` | String! | Chave para `getItemFeedData` (ex.: `12345_FULL_20260205`) |
| `datafeedName` | String! | Nome exibido (ex.: `HomeAppliance-Preferred`) |
| `referenceId` | String! | ID para mapear delta → full feed |
| `description` | String! | Resumo do catálogo |
| `totalCount` | Int64! | Total de produtos |
| `date` | String! | Data da última sync (ex.: `2026-02-08`) |
| `feedMode` | FeedMode! | `FULL` ou `DELTA` |

### Fluxo recomendado

1. Primeira carga: `feedMode=FULL`.
2. Atualizações diárias: `feedMode=DELTA` + `referenceId` do full correspondente.

---

## 2. getItemFeedData — GetProductFeedOfferDetails

Baixa linhas de um feed específico.

**Query GraphQL:** `getItemFeedData`  
**Result type:** `ItemFeedDataConnection!`

### Parâmetros

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `datafeedId` | String! | ID de `listItemFeeds` — formato `{id}_{feedMode}_{grassDate}` |
| `offset` | Int | Índice inicial (default `0`) |
| `limit` | Int | Linhas por página; **máx. 500** |

### Resposta

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `rows` | [ItemFeedDataRow!]! | Linhas do feed |
| `pageInfo` | ItemFeedPageInfo! | Paginação |

### `ItemFeedDataRow`

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `columns` | String | JSON com nomes/valores das colunas do produto |
| `updateType` | DeltaDataUpdateType | Só em `DELTA`: `NEW`, `UPDATE`, `DELETE` |

### `ItemFeedPageInfo`

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `offset` | Int64! | Índice atual |
| `limit` | Int64! | Limite da requisição |
| `totalCount` | Int64! | Total de registros |
| `hasMore` | Boolean! | Próxima página disponível |

### Paginação

Incrementar `offset` por `limit` enquanto `hasMore == true` (não usa `scrollId`).

---

## Uso potencial no Offer Tracker

- Task 12 (scheduler): importar catálogo FULL/DELTA em vez de N queries `productOfferV2`.
- Hoje **não implementado** no backend — apenas documentado para consulta.
