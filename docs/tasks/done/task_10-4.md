# Task 10-4 — Concluída

**Data:** 31/08/2026

## O que foi feito

1. **`web/routes.py`** — GET `/review`, GET `/partials/review`, POST
   `/api/offers/{id}/publish` (admin); `_review_page_context()`; `site_base_url` e
   `pending_review_count` em `_safe_settings()`.
2. **`web/templates/review.html`** — Página de revisão com lista HTMX.
3. **`web/templates/partials/review_list.html`** — Cards com preview, links admin e botão
   Publicar (refresh via HTMX após publish).
4. **`web/templates/dashboard.html`** — Link "Revisão" com badge de pendentes.
5. **`tests/test_web_review.py`** (novo) — 9 testes (auth, publish, partial).

## Arquivos alterados

- `web/routes.py`
- `web/templates/review.html` (novo)
- `web/templates/partials/review_list.html` (novo)
- `web/templates/dashboard.html`
- `tests/test_web_review.py` (novo)

## Validação

- `python -m pytest tests/test_web_review.py -v` → **9 passed**
- `python -m pytest tests/ -v` → **155 passed**

## Próximo passo

Task 10-5 — testes finais consolidados, DECISIONS, docs, alinhar Task 12 (scheduler), mover adendos a `done/`.

---

Task 10-4 — WebUI: aba Revisão e publicação manual no site
Contexto: projeto "Offer Tracker". O administrador precisa ver todas as ofertas processadas
(pendentes de publicação) no dashboard local (FastAPI + HTMX) e aprovar manualmente as que
devem ir à grade/LP pública no Cloudflare KV.

Dependência: **Task 10-2** (`publish_offer_to_site`, `get_offers_pending_review` da 10-1).

Objetivo: LP administrativa no WebUI — listar pendentes, revisar dados do produto, clicar
Publicar para enviar ao KV via pipeline existente (`sync_offer_to_site`).

Requisitos:
1. Rota GET `/review` em `web/routes.py`:
   - Requer sessão autenticada + admin (`_require_admin` ou equivalente ao shutdown).
   - Template `web/templates/review.html` (layout consistente com `dashboard.html`).
2. Partial HTMX `web/templates/partials/review_list.html`:
   - Fonte: `get_offers_pending_review()`
   - Exibir: thumbnail (`image_url`), título, preço, `original_price`/`discount_percent`
     se houver, marketplace, `source`, `created_at`, slug
   - Link preview: `{SITE_BASE_URL}/oferta/{slug}` (nova aba — pode 404 antes de publicar)
   - Links `source_url` e `affiliate_url` visíveis só para admin autenticado
   - Botão **Publicar** → `POST /api/offers/{id}/publish`
3. Endpoint `POST /api/offers/{id}/publish`:
   - Admin only via `_require_admin`
   - Chama `await publish_offer_to_site(id)`
   - JSON: `{ "ok": true, "published": true, "slug": "..." }` ou erro com mensagem
   - Log no EventBus (sucesso ou falha)
4. Navegação: link "Revisão" no header de `web/templates/dashboard.html` (e em
   `review.html` link de volta ao dashboard). Badge com contagem de pendentes (opcional,
   HTMX).
5. Expor `site_base_url` em `_safe_settings()` para templates (não é segredo).
6. Rota partial opcional: `GET /partials/review` para refresh HTMX da lista após publicar.
7. Estilo Tailwind alinhado ao dashboard existente (slate-950, cards, botões).

Critério de aceite: admin abre `/review`, vê ofertas pendentes de um link de teste no bot;
clica Publicar; oferta aparece no KV/site público (validar GET na grade ou LP); oferta sai
da lista de pendentes; não-admin recebe 403 no publish.
