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
  "created_at": "ISO 8601"
}
```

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
