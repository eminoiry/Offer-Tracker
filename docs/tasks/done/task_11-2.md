# Task 11-2 — Concluída

**Data:** 31/08/2026

## O que foi feito

1. **Removido** módulo REST de metadados: `ML_ITEMS_API_URL`, `ML_API_HEADERS`,
   `_fetch_metadata_for_item_id`, `_fetch_metadata_via_api`, `_extract_mlb_item_ids` /
   `_extract_mlb_item_id`, logs `ML metadata API blocked` e `ML metadata via API`.
2. **`_fetch_metadata`** — session HTTP como único caminho httpx para metadados (GET com
   cookies + parse og/meta); WARNING explícito sem sessão/cookies.
3. **`_get_deal_info_unlocked`** — `http_metadata` / `metadata_from_http`; fast path log
   `ML scrape OK (HTTP fast path)`.
4. **Testes** — `TestFetchMetadata` (substitui REST API tests); `TestGetDealInfoHttpFastPath`;
   removido `TestMlbItemIdExtraction`; +2 testes (sem chamada `api.mercadolibre.com`, sem cookies).

## Arquivos alterados

- `adapters/mercadolivre.py`
- `tests/test_mercadolivre_adapter.py`
- `docs/DECISIONS.md`
- `docs/tasks/done/task_11.md`
- `docs/API_files/ML_403.md`

## Validação

- `python -m pytest tests/ -v` — **195 passed**.
- Execução real creatina `/p/MLB19603205`:
  - `ML metadata via session HTTP` → `createLink` → `HTTP fast path`
  - **Sem** log `ML metadata API blocked` nem chamada a `api.mercadolibre.com`.

## Deploy operacional

Sem deploy de site. Reiniciar container homelab após merge.

---

Task 11-2 — ML: remover REST API de metadados; session HTTP como caminho principal

**Dependência:** Task 11-1. **Antes de:** Task 12 (scheduler).

**Objetivo:** eliminar hop REST 403 inútil; session HTTP primário para metadados.

**Critério de aceite:** pytest ≥ 195; produção sem `ML metadata API blocked`.
