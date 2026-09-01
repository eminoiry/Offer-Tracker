# Task 10-2 — Concluída

**Data:** 31/08/2026

## O que foi feito

1. **`core/router.py`** — Removido `sync_offer_to_site` de `resolve()`; parâmetro
   `source: str = "bot"`; após persist define `slug`, `published_to_site` e `site_synced=False`.
2. **`core/site_publish.py`** (novo) — `publish_offer_to_site(offer_id)`: idempotente se já
   publicado (skip HTTP), chama sync + `mark_offer_published`, logs no EventBus.
3. **`core/models.py`** — Campo `published_to_site` em `DealData`; `site_synced` só True após
   publish explícito (não no resolve).
4. **`tests/test_site_sync.py`** — Router não dispara sync; 3 testes de `publish_offer_to_site`.

## Arquivos alterados

- `core/router.py`
- `core/site_publish.py` (novo)
- `core/models.py`
- `tests/test_site_sync.py`

## Validação

- `python -m pytest tests/test_site_sync.py -v` → **9 passed**
- `python -m pytest tests/ -v` → **144 passed**

## Próximo passo

Task 10-3 — bot sem post no canal para usuários + URL do site sem exigir `site_synced`.

---

Task 10-2 — Desacoplar sync do `resolve()` e `publish_offer_to_site`
Contexto: projeto "Offer Tracker". Hoje `core/router.py` chama `sync_offer_to_site()` após
cada `insert_offer` dentro de `resolve()`. Com o schema da Task 10-1, a publicação no KV
deve ser uma ação explícita (dashboard admin ou scheduler na Task 12), não parte do fluxo
de resolução de link de usuário.

Dependência: **Task 10-1** (colunas `published_to_site`, `mark_offer_published`).

Objetivo: `resolve()` só resolve adapter + persiste no SQLite; criar função dedicada que
sincroniza com Cloudflare e marca a oferta como publicada.

Requisitos:
1. Remover a chamada a `sync_offer_to_site` de `AffiliateRouter.resolve()` em
   `core/router.py`.
2. Adicionar parâmetro `source: str = "bot"` em `resolve()` e passar a
   `insert_offer(deal, source=source)`.
3. Após persist, continuar definindo `deal.slug` a partir de `get_offer_by_id(row_id)` —
   **sem** sync automático.
4. Criar `core/site_publish.py` (ou função em `core/site_sync.py`, se preferir menos
   arquivos) com:
   ```python
   async def publish_offer_to_site(offer_id: int) -> bool
   ```
   - Carrega oferta via `get_offer_by_id(offer_id)`; se não existe, log WARNING + False.
   - Se `published_to_site` já é True, retorna True (idempotente, sem HTTP redundante
     opcional — pode pular sync ou re-sync; documentar: preferir skip HTTP se já publicado).
   - Chama `sync_offer_to_site(offer_row)`; em sucesso, `mark_offer_published(offer_id)`.
   - Loga sucesso/falha no EventBus; nunca engolir exceção sem log.
5. Ajustar `core/models.py` `DealData`:
   - `site_synced`: redefinir semântica — True apenas quando publicado no KV (não ao
     persistir). Default `False` após `resolve()`.
   - Opcional: campo `published_to_site` espelhado no deal quando carregado do DB.
6. Atualizar `tests/test_site_sync.py`: teste que mocka sync no router deve refletir que
   `resolve()` **não** dispara sync por padrão.
7. Adicionar testes básicos de `publish_offer_to_site` (mock httpx): sucesso marca
   published; falha HTTP não marca published.

Critério de aceite: `resolve(url)` não faz POST ao Cloudflare; `publish_offer_to_site(id)`
faz POST e atualiza `published_to_site`; testes passam; nenhuma chamada de rede real nos
testes.
