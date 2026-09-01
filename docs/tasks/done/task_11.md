# Task 11 — Concluída

**Data:** 31/08/2026

## O que foi feito

1. **`_fetch_metadata_via_api`** — extrai MLB id da URL, GET na API pública
   `api.mercadolibre.com/items/{id}` via httpx (10s), retorna title/price/original_price/
   image_url/available; log EventBus `"ML metadata via API: <título>"`.
2. **`_create_affiliate_link_via_api`** — lê cookies do `ml_session.json`, POST
   `createLink` com tag de afiliado; parse `short_url` / `links[0]`; 401/403 aciona
   `_handle_expired_session`; log `"ML affiliate via createLink: <url>"`.
3. **`_get_deal_info_unlocked` refatorado** — metadados: API → DOM Playwright; afiliado:
   createLink → `_extract_meli_la_via_api` → `_fallback_affiliate_url`; fast path sem
   `page.goto()` quando API + createLink ok; `SourceType.SCRAPER` ou `SCRAPER_NEEDS_AUTH`
   conforme caminho.
4. **Testes** — 8 novos em `test_mercadolivre_adapter.py` (a–h); fixture autouse bloqueia
   httpx acidental nos testes legados.

## Arquivos alterados

- `adapters/mercadolivre.py`
- `tests/test_mercadolivre_adapter.py`
- `docs/DECISIONS.md`
- `docs/tasks/done/task_10-adendos.md`

## Validação

- `python -m pytest tests/ -v` — **183 passed** (baseline Task 11); **195 passed** após 11-1.

## Adendo (31/08/2026) — validação produção + Task 11-1

Validação real com sessão (`ml_session.json`):

- Link direto creatina `/p/MLB...` → `ML metadata via session HTTP` + `createLink` +
  `ML scrape OK (API fast path)` (API REST 403 PolicyAgent; session HTTP como fallback).
- Parser createLink: formato real `urls[0].short_url` (não só `links[0]`).

**Gap meli.la de terceiros (resolvido em Task 11-1):** `url_resolver` expande meli.la até
`/social/{perfil}`; createLink falha na URL social. Solução: `_resolve_canonical_product_url_via_http`
extrai `/p/MLB...` do HTML da landing antes de metadata + createLink. Ver
`docs/tasks/done/task_11-1.md`.

**REST items removida (Task 11-2):** `GET api.mercadolibre.com/items/{id}` eliminado — 403
PolicyAgent em 100% dos casos; session HTTP é o único caminho httpx para metadados. Ver
`docs/tasks/done/task_11-2.md`.

## Deploy operacional

Sem deploy de site. Backend homelab: reiniciar container após merge para usar o adapter novo.
Sessão ML (`data/ml_session.json`) continua necessária para createLink; metadados funcionam
sem sessão.

---

Task 11 — ML: metadados e link afiliado via API + httpx (Playwright como fallback)

**Dependência:** adendos Task 10 concluídos. **Antes de:** Task 12 (scheduler).

**Objetivo:** atalhos httpx antes do Playwright para metadados e afiliado; Playwright intacto
como fallback.

**Critério de aceite:** pytest integral verde; em execução real, log EventBus com metadata via
API e createLink sem abrir página do produto quando sessão válida.
