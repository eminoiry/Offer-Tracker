# Task 10-1 — Concluída

**Data:** 31/08/2026

## O que foi feito

1. **`core/db.py`** — Colunas `published_to_site` (Boolean, default False) e `published_at`
   no model `Offer`; helper `_offer_to_dict()`.
2. **Migração** — `_is_pre_task72_legacy_schema()`, `_is_missing_publish_columns()`;
   `_migrate_add_publish_columns()` via `ALTER TABLE`; `check_schema_compatibility` distingue
   pre-7.2 (drop/recreate) vs colunas publish (ALTER).
3. **Queries** — `get_offers_pending_review()`, `mark_offer_published()`; campos novos em
   `get_offer_by_id`, `get_offer_by_slug`, `get_recent_offers`.
4. **`docs/DATA_SCHEMA.md`** — Documentação dos campos internos (não no payload KV).
5. **`tests/test_db.py`** — `TestPublishGate` + testes de migração ALTER para publish columns.

## Arquivos alterados

- `core/db.py`
- `docs/DATA_SCHEMA.md`
- `tests/test_db.py`

## Validação

- `python -m pytest tests/test_db.py -v` → **32 passed**
- `python -m pytest tests/ -v` → **141 passed**

## Próximo passo

Task 10-2 — desacoplar `sync_offer_to_site` do `resolve()` e criar `publish_offer_to_site`.

---

Task 10-1 — Schema SQLite: `published_to_site` e revisão pendente
Contexto: projeto "Offer Tracker". As Tasks 9 e 10 fazem sync automático ao Cloudflare KV em
cada `AffiliateRouter.resolve()`. Os adendos da Task 10 exigem separar "oferta persistida
localmente" de "oferta publicada no site público". Esta subtask adiciona o estado no
SQLite — base para o gate de privacidade nas subtasks 10-2 a 10-4.

Dependência: nenhuma (primeira subtask dos adendos). Task 10 original já concluída.

Objetivo: adicionar colunas e funções de consulta em `core/db.py` para rastrear se uma
oferta já foi enviada ao KV, sem alterar o payload público do `POST /api/offers`.

Requisitos:
1. Adicionar colunas no model `Offer` em `core/db.py`:
   - `published_to_site` — Boolean, default `False`, NOT NULL
   - `published_at` — DateTime, nullable (preenchido ao publicar)
2. Atualizar `docs/DATA_SCHEMA.md` com os dois campos, semântica e valores default.
3. Estender `_is_legacy_offers_schema()` para detectar ausência de `published_to_site` /
   `published_at`. Migração automática (padrão Task 7.7 / `check_schema_compatibility`):
   - Se contagem de linhas &lt; `LEGACY_SCHEMA_ROW_THRESHOLD`: backup do DB + migração
     (`ALTER TABLE` ou drop/recreate conforme política já usada no projeto).
   - Se ≥ threshold: `LegacySchemaMigrationRequiredError` + instrução em
     `docs/DEPLOYMENT.md`.
4. Incluir `published_to_site` e `published_at` (isoformat quando presente) em:
   - `get_offer_by_id`
   - `get_offer_by_slug`
   - `get_recent_offers`
5. Novas funções em `core/db.py`:
   - `get_offers_pending_review(limit: int = 100)` — ofertas com
     `published_to_site=False`, ordenadas por `created_at DESC`
   - `mark_offer_published(offer_id: int) -> bool` — set `published_to_site=True`,
     `published_at=now(UTC)`; retorna False se id não existe
6. `insert_offer` deve deixar `published_to_site=False` implicitamente (default da coluna).
7. **Não** alterar campos do payload em `site/functions/api/offers.js` — o gate é só no
   backend Python.
8. Adicionar testes em `tests/test_db.py` (ou arquivo dedicado): oferta nova tem
   `published_to_site=False`; `mark_offer_published` atualiza flags; pending review lista
   só não publicadas.

Critério de aceite: migração/schema check passa no startup; pytest dos testes de DB passa;
ofertas novas ficam pendentes até `mark_offer_published`; `DATA_SCHEMA.md` atualizado.
