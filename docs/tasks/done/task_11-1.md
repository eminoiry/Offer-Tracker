# Task 11-1 — Concluída

**Data:** 31/08/2026

## O que foi feito

1. **`_resolve_canonical_product_url_via_http`** — resolve URL canônica `/p/MLB...` via GET
   httpx com cookies de `ml_session.json` quando a entrada é `/social/` ou landing de afiliado;
   retorno imediato se o path já contém `/p/MLB`; até 3 hops com log; sucesso:
   `ML canonical URL via HTTP: <url>`.
2. **`_extract_product_url_from_html`** — parse regex (sem Playwright): link "Ir para produto",
   `href*="/p/MLB"`, `link rel="canonical"`; `html.unescape` em hrefs; fixture
   `tests/fixtures/ml_affiliate_redirect.html`.
3. **`_get_deal_info_unlocked`** — após `_clean_ml_scrape_url`, usa `canonical_url` em
   metadata API, session HTTP e `createLink`; `source_url` mantém URL original do usuário;
   fast path sem Playwright quando canonical + metadata + createLink ok.
4. **`_create_affiliate_link_via_api`** — log detalhado quando HTTP 200 sem `short_url`
   (`urls`, `total_success`, `total_error`, `status`).
5. **`_extract_mlb_item_ids`** — `finditer` restrito ao `path` (não query com `pdp_filters`).
6. **Testes** — 5 novos em `test_mercadolivre_adapter.py` (seção 12).

## Arquivos alterados

- `adapters/mercadolivre.py`
- `tests/test_mercadolivre_adapter.py`
- `docs/tasks/done/task_11.md` (adendo meli.la)
- `docs/DECISIONS.md`

## Validação

- `python -m pytest tests/ -v` — **195 passed**.
- Execução real com `data/ml_session.json`:
  - `/social/dozeroaolar_` → `ML canonical URL via HTTP` + session HTTP metadata +
    `createLink` + `ML scrape OK (API fast path)` — sem Playwright.
  - Link direto creatina `/p/MLB19603205` — regressão fast path OK.

## Deploy operacional

Sem deploy de site. Backend homelab: reiniciar container após merge. Sessão ML continua
necessária para resolução canonical HTTP e createLink.

---

Task 11-1 — ML: URL canônica via HTTP (meli.la / social → fast path sem Playwright)

**Dependência:** Task 11. **Antes de:** Task 12 (scheduler).

**Objetivo:** resolver `/p/MLB...` via HTTP antes de createLink para landings social/afiliado.

**Critério de aceite:** pytest integral verde; meli.la/social em fast path sem logs de
Playwright (`Clicking share button`, `Found affiliate redirect page`).
