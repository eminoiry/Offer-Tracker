# Mercado Libre API — Busca de itens

**Fonte:** documentação oficial ML (copiada em 31/08/2026)  
**Base URL:** `https://api.mercadolibre.com`  
**Auth:** `Authorization: Bearer $ACCESS_TOKEN` em praticamente todos os endpoints abaixo.  
**Erros 403:** ver [ML_403.md](ML_403.md) — distinguir PolicyAgent (sem Bearer) vs FORBIDDEN oficial (scopes/IP/app).

---

## Avisos importantes

### Descontinuação de multiget antigo (até 25/10/2026)

Os endpoints de consulta múltipla legados coexistem com os novos durante a migração. **Migrar antes de 25/10/2026.**

| Endpoint legado | Substituto |
|-----------------|------------|
| `GET /items?ids=ITEM1,ITEM2` | `GET /items/bulk?ids=ITEM1,ITEM2` |
| `GET /users?ids=USER1,USER2` | `GET /users/bulk?ids=USER1,USER2` |

**Mudanças em `/items/bulk`:**

- Campo `code` → `status_code`
- Resposta inclui `id` no nível raiz de cada elemento
- Seleção de campos: prefixo `body.` em cada atributo (ex.: `attributes=body.id,body.price`)

### `available_quantity` em APIs públicas (referencial)

Em recursos públicos de Itens e Buscas, `available_quantity` não é o valor exato — é um **range referencial**:

| Valor API | Dado real |
|-----------|-----------|
| `RANGO_1_50` | 1 |
| `RANGO_51_100` | 50 |
| `RANGO_101_150` | 100 |
| `RANGO_151_200` | 150 |
| `RANGO_201_250` | 200 |
| `RANGO_251_500` | 250 |
| `RANGO_501_5000` | 500 |
| `RANGO_5001_50000` | 5000 |
| `RANGO_50001_99999` | 50000 |

### Erros comuns

Revisar respostas **401** (token inválido/ausente) e **403** (ver [ML_403.md](ML_403.md): PolicyAgent vs scopes/IP/app bloqueada).

---

## Mapa de recursos (resumo)

| Recurso | Descrição | Substituir por |
|---------|-----------|----------------|
| `GET /sites/{SITE_ID}/search?nickname={NICKNAME}` | Itens ativos por nickname | Sem substituto |
| `GET /sites/{SITE_ID}/search?seller_id={SELLER_ID}` | Itens por vendedor (listagens) | `GET /users/{USER_ID}/items/search` |
| `GET /sites/{SITE_ID}/search?seller_id={SELLER_ID}&category={CATEGORY_ID}` | Itens do vendedor em categoria | `GET /users/{USER_ID}/items/search` |
| `GET /users/{USER_ID}/items/search` | Todos os itens da conta do vendedor | Mantém |
| `GET /items?ids=...` | Multiget itens (legado) | `GET /items/bulk?ids=...` |
| `GET /users?ids=...` | Multiget usuários (legado) | `GET /users/bulk?ids=...` |
| `GET /items?ids=...&attributes=...` | Multiget com campos (legado) | `GET /items/bulk?ids=...&attributes=body.*` |
| `GET /users/{USER_ID}/items/search?search_type=scan` | Mais de 1000 itens (scroll) | Mantém |

---

## 1. Busca por vendedor nas listagens públicas

**Endpoint:** `GET /sites/{SITE_ID}/search`

- Resultados = **itens ativos** nas listagens do ML (regras da plataforma).
- Alternativa autenticada na conta: `GET /users/{USER_ID}/items/search` (seção 2).

### Por seller_id

```http
GET /sites/{SITE_ID}/search?seller_id={SELLER_ID}
Authorization: Bearer $ACCESS_TOKEN
```

### Por nickname

```http
GET /sites/{SITE_ID}/search?nickname={NICKNAME}
Authorization: Bearer $ACCESS_TOKEN
```

### Ordenação

Parâmetro `sort` com ID de `available_sorts` (ex.: `price_asc`):

```http
GET /sites/{SITE_ID}/search?seller_id={SELLER_ID}&sort=price_asc
```

### Filtros

Usar IDs de `available_filters`. Exemplo — frete grátis:

```http
GET /sites/{SITE_ID}/search?seller_id={SELLER_ID}&shipping_cost=free
```

Filtro `shipping` → valor `free` em `available_filters`.

### Por categoria

```http
GET /sites/{SITE_ID}/search?seller_id={SELLER_ID}&category={CATEGORY_ID}
```

**Nota:** a busca nas listagens já vem com ordem de relevância definida pelo site.

### Saúde de reputação (ML México, Chile, Brasil)

Filtro `reputation_health_gauge` em `/users/{SELLER_ID}/items/search`:

| Valor | Significado |
|-------|-------------|
| `unhealthy` | Já perdendo exposição |
| `warning` | Pode perder exposição; ainda recuperável |
| `healthy` | Não afetado |

```http
GET /users/{SELLER_ID}/items/search?reputation_health_gauge=unhealthy
```

**Resposta típica:** `seller_id`, `paging`, `results` (lista de item IDs), `orders`, `available_orders`.

---

## 2. Busca na conta do vendedor (autenticada)

**Endpoint:** `GET /users/{USER_ID}/items/search`

Por padrão **não** retorna `filters` / `available_filters` (performance). Para incluir: `include_filters=true`.

### Listar todos os itens

```http
GET /users/{USER_ID}/items/search
Authorization: Bearer $ACCESS_TOKEN
```

### Por SKU

```http
# Campo seller_custom_field
GET /users/{USER_ID}/items/search?sku={SELLER_CUSTOM_FIELD}

# Atributo SELLER_SKU
GET /users/{USER_ID}/items/search?seller_sku={SELLER_SKU}
```

### Por status

```http
GET /users/{USER_ID}/items/search?status=active
```

### Product identifier (PI)

```http
# Sem PI carregado
GET /users/{USER_ID}/items/search?missing_product_identifiers=true

# Com PI carregado
GET /users/{USER_ID}/items/search?missing_product_identifiers=false
```

### Filtros e ordenação

Sem parâmetro → resposta enxuta (sem blocos de filtro).

```http
GET /users/{USER_ID}/items/search?include_filters=true
```

**Ordenar:** parâmetro `orders` (ex.: `start_time_desc`):

```http
GET /users/{USER_ID}/items/search?orders=start_time_desc
```

Default do site: `stop_time_asc`.

**Filtrar:** usar IDs de `available_filters`. Exemplo — listing type `gold_pro`:

```http
GET /users/{USER_ID}/items/search?listing_type_id=gold_pro
```

**Nota:** este search **não substitui** notificações de itens — use notificações para dados sempre atualizados.

### Vendedores com +200k itens (restrições)

```http
GET /users/{USER_ID}/items/search/restrictions
```

Resposta exemplo:

```json
{
  "aggregations_allowed": false,
  "query_allowed": true,
  "sort_allowed": true
}
```

- `aggregations_allowed: false` → sem `filters` / `available_filters` mesmo com `include_filters=true` (HTTP **206** se enviado; **200** sem).

---

## 3. Multiget — vários itens/usuários em uma chamada

**Limite:** até **20** IDs por chamada. Resposta **verbose**: cada elemento tem status + `body`.

### Itens (usar bulk em novas integrações)

```http
# Legado (descontinuar)
GET /items?ids={ITEM_ID1},{ITEM_ID2}

# Novo
GET /items/bulk?ids={ITEM_ID1},{ITEM_ID2}
Authorization: Bearer $ACCESS_TOKEN
```

**Resposta (formato legado):**

```json
[
  {
    "code": 200,
    "body": {
      "id": "MLA599260060",
      "site_id": "MLA",
      "title": "Item De Test - Por Favor No Ofertar",
      "price": 130,
      "original_price": null,
      "available_quantity": 1,
      "category_id": "MLA401685",
      "seller_id": 303888594,
      ...
    }
  }
]
```

Em `/items/bulk`: `code` → `status_code`, `id` no nível raiz do elemento.

### Usuários

```http
# Legado
GET /users?ids={USER_ID1},{USER_ID2}

# Novo
GET /users/bulk?ids={USER_ID1},{USER_ID2}
```

---

## 4. Seleção de campos (multiget)

**Legado:**

```http
GET /items?ids=MLA599260060,MLA594239600&attributes=id,price,category_id,title
```

**Novo (`/items/bulk`):** prefixo `body.` em cada atributo:

```http
GET /items/bulk?ids=MLA599260060,MLA594239600&attributes=body.id,body.price,body.title
```

---

## 5. Busca com mais de 1000 registros (scroll)

Para `users/{USER_ID}/items/search` e `questions/search` com mais de 1000 resultados:

### Passo 1 — iniciar scan (sem offset)

```http
GET /users/{USER_ID}/items/search?search_type=scan
```

```http
GET /questions/search?search_type=scan&item={ITEM_ID}
```

### Passo 2 — usar `scroll_id` (expira em 5 minutos)

Resposta inclui algo como:

```json
"scroll_id": "YXBpY29yZS1pdGVtcw==:..."
```

### Passo 3 — próximas páginas (mesmo scroll_id)

```http
GET /users/{USER_ID}/items/search?search_type=scan&scroll_id={SCROLL_ID}
```

Repetir até `scroll_id` retornar `null` (fim da lista).

**Defaults:** sem parâmetros → **50** itens por página; máximo **100** via `limit`.

---

## Relação com Offer Tracker

| Necessidade do projeto | Endpoint relevante | Auth |
|------------------------|-------------------|------|
| Metadados de **um** item por ID (`MLB...`) | `GET /items/{ITEM_ID}` ou `GET /items/bulk?ids=` | Público teoricamente; na prática pode 403 PolicyAgent sem token/rede |
| Metadados de catálogo `/p/MLB...` | **Não é** o mesmo que item ID — ver docs de Products/Catalog | — |
| Scheduler: listar ofertas de vendedor | `GET /users/{USER_ID}/items/search` | Bearer obrigatório |
| Batch de preços/títulos | `GET /items/bulk?ids=` + `attributes=body.title,body.price,...` | Bearer recomendado |

**Task 11** usou `GET /items/{id}` sem Bearer; bloqueio **PolicyAgent** (ver [ML_403.md](ML_403.md)) na rede do homelab — integração oficial (app + OAuth + scopes) necessária para metadados via API. Cookies Playwright não substituem Bearer em `api.mercadolibre.com`.
