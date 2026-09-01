# Contrato de dados — Offer Tracker

Este é o documento mais importante pra evitar retrabalho. As divergências de nome de
campo entre backend e site já causaram um problema real (Task 7.2 existiu pra corrigir
isso). Qualquer mudança de schema precisa atualizar backend E site juntos, e atualizar
este arquivo no mesmo commit.

## Tabela `offers` (SQLite, `core/db.py`) — pós Task 7.2

| Campo | Tipo | Obrigatório | Observação |
|---|---|---|---|
| `id` | INTEGER (PK autoincrement) | sim | Interno, NUNCA expor no site público. |
| `slug` | TEXT (unique) | sim | Identificador público, usado na URL da LP (`/oferta/<slug>`). |
| `marketplace` | TEXT | sim | Ex: "shopee", "mercadolivre". |
| `title` | TEXT | sim | |
| `price` | FLOAT | sim | **Sempre número, nunca string** — era `String` antes da Task 7.2, corrigido. |
| `original_price` | FLOAT | não | Adicionado na Task 7.2. Pode ser `NULL`. |
| `discount_percent` | FLOAT | não | Adicionado na Task 7.2. Pode ser `NULL`, ou recalculado a partir de price/original_price. |
| `image_url` | TEXT | não | |
| `affiliate_url` | TEXT | sim | **Nome correto é `affiliate_url`, NÃO `affiliate_link`** (renomeado na Task 7.2). |
| `source_url` | TEXT | não | Adicionado na Task 7.2 — URL original do produto, antes da resolução de afiliado. |
| `source` | TEXT | sim | `"bot"` ou `"scheduler"` — de onde a oferta veio, não confundir com `source_url`. |
| `created_at` | DATETIME | sim | Gravado como `isoformat()`. |
| `published_to_site` | BOOLEAN (INTEGER) | sim | Default `False`. `True` quando a oferta está na **grade** (`offers:recent` no KV), após aprovação admin ou scheduler. **Não** indica se a LP individual existe — LP é sincronizada ao persistir (Task 10-4-2). **Não** enviar no payload público do site. |
| `published_at` | DATETIME | não | Preenchido ao listar na grade; `NULL` enquanto pendente de revisão na home. |

Campos `published_to_site` e `published_at` são **internos ao backend/SQLite** — o endpoint
`POST /api/offers` e o KV público não incluem esses campos (o gate de publicação roda só no
Python antes do POST).

## Payload esperado pelo endpoint `POST /api/offers` (site, Cloudflare)

```json
{
  "slug": "string",
  "marketplace": "string",
  "title": "string",
  "price": 189.99,
  "original_price": 249.90,
  "discount_percent": 24.0,
  "image_url": "string ou null",
  "affiliate_url": "string",
  "source_url": "string ou null",
  "source": "bot | scheduler",
  "created_at": "ISO 8601",
  "list_on_homepage": false
}
```

Campo opcional `list_on_homepage` (boolean): controla se o POST também atualiza a grade
`offers:recent`. Default implícito `false`. A LP individual (`offer:<slug>`) é **sempre**
gravada. O campo **não** é persistido no KV — só instrui o Worker na requisição.
Scheduler e `publish_offer_to_site` enviam `true`; sync imediato após persistir envia
`false` (Task 10-4-2).

### GET `/api/offers` (Task 10-4-3)

Bearer `SYNC_API_TOKEN`. Lista ofertas unificadas do KV:

```json
{
  "offers": [
    {
      "slug": "string",
      "title": "string",
      "price": 99.9,
      "marketplace": "string",
      "created_at": "ISO 8601",
      "on_homepage": true,
      "has_lp": true
    }
  ]
}
```

### POST `/api/offers/remove` (Task 10-4-3)

```json
{
  "slugs": ["slug-a", "slug-b"],
  "remove_from_homepage": true,
  "remove_lp": false
}
```

Resposta: `{ "ok": true, "removed": { "homepage": [...], "lp": [...] } }`. Pelo menos um
de `remove_from_homepage` ou `remove_lp` deve ser `true`.

## O que o KV guarda

- `offer:<slug>` → JSON completo acima (inclui `affiliate_url` — só a LP individual lê
  esse campo).
- `offers:recent` → array de até 100 objetos, **sem** `affiliate_url` (a grade não precisa
  do link de afiliado, só a LP individual precisa) e **sem** `id` interno do SQLite.

## Erros já cometidos aqui (não repita)

- `affiliate_link` (nome antigo, SQLite) vs `affiliate_url` (DealData, site) — causou
  divergência real, corrigida na Task 7.2. Se você ver `affiliate_link` em qualquer lugar
  novo do código, é bug, não característica.
- `price` como `String` no SQLite — corrigido pra `Float` na Task 7.2. Nunca volte a
  guardar como string.
