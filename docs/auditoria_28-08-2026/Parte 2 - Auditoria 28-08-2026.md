# Parte 2 — Auditoria 28-08-2026

*Continuação Parte 1 — resumo, mapeamento, localhost, config, segurança, arquitetura, banco.*

---

## Concorrência e performance

TV box X96 Mini 2GB, swap 4GB, volume baixo. Não alta escala.

### Playwright — OK com ressalvas

Singleton browser (`browser.py:41-50`). `ml_browser_page` fecha page+context no `finally`. `close_browser()` no shutdown. Sem leak pages evidente. Browser não reinicia entre scrapes — monitorar memória dias (**BAIXO**).

### shm_size — CRÍTICO P0

`DEPLOYMENT.md` exige `shm_size: "512mb"`. **Ausente `docker-compose.yml`** → Chromium crash/timeout ML silencioso.

### Scraping simultâneo — MÉDIO

`active_scraping_jobs` monitora, **não limita**. 2 links ML = 2 BrowserContext → OOM risco 2GB. Shopee httpx leve. Bot: 2º link durante scrape inicia scrape paralelo (sem lock). Task 11 scheduler amplifica — semáforo `asyncio.Semaphore(1)` antes.

### Outros

SQLite processo único OK. EventBus deque 200 OK. Site KV não impacta TV box.

| Área | Status |
|---|---|
| Fechar page/context | OK |
| shm_size | **Falta** |
| Limite ML paralelo | **Falta** |
| SQLite | Adequado |

---

## Tratamento de erros

Regra `AGENTS.md`: `except Exception: return None/[]` **sem log** proibido.

### OK (corrigidos)

- `core/db.py:117,144,177` — `logger.exception` antes fallback.
- `url_resolver.py:89` — log WARNING + return url.
- `telegram_bot.py:104` — log + msg usuário.
- `mercadolivre.py` — outer except log+re-raise; helpers redirect log WARNING.

### Regressão — MÉDIO P2

`mercadolivre.py:254` on_response meli.la:

```python
except Exception:
    if not captured.done():
        captured.set_result(None)  # SEM LOG
```

### Aceitáveis

`auth.py` BadSignature→None; `routes.py` unauthorized→[]; `notifications.py:38` logger.warning; parse price ValueError→None.

### Site `kv.js`

`catch {}` fallback `_data/` — `console.error` recomendado (**BAIXO P3**).

### Router `router.py:48-52`

Insert fail → EventBus WARNING, usuário não informado (**MÉDIO P3**).

**Checklist novo código:** log antes fallback; Tasks 8/9/11 mesma regra.

---

## Testes

`python -m pytest tests/ -v` → **109 passed** (28/08/2026, baseline T8).

| Arquivo | # | Cobertura |
|---|---|---|
| test_config.py | 5 | proxy_list |
| test_db.py | 19 | init, slug, insert, queries, nulls, scheduler source |
| test_mercadolivre_adapter.py | 40 | can_handle, preço BR, DOM mocks, sessão expirada, fluxo |
| test_models.py | 5 | DealData, desconto, SourceType |
| test_router.py | 8 | domain→adapter |
| test_shopee.py | 8 | item ID, domínios |
| test_url_resolver.py | 18 | affiliate params, IDs |
| test_web_admin.py | 3 | shutdown admin/regular/anon |
| test_web_websocket.py | 3 | WS admin/regular/anon |

100% offline. ML: `_MockPage`, fixtures `tests/fixtures/`. Web: `TestClient`, `TEST_ADMINS` conftest.

### Lacunas

| Prioridade | Gap |
|---|---|
| Alta | site_sync (9), api/offers (8), scheduler (11) — não existem |
| Média | lifespan+init_db, schema legado, healthcheck, Dockerfile PORT |
| Baixa | Shopee GraphQL httpx, notifications, login e2e, captcha_flow (stash) |
| Bugs sem teste | ML locator 303-308, except 254 |

Segurança shutdown/WS coberta. Sem CI — pytest manual pre-deploy.

---

## Infraestrutura e deploy

**TV box:** X96 Mini ARM64 2GB, Armbian eMMC, swap 4GB, Tailscale host. Deploy: `git pull` + `docker compose up -d --build`. Sem CI (esperado).

### Docker vs DEPLOYMENT

| Item | Doc | Real | Status |
|---|---|---|---|
| restart unless-stopped | Sim | Sim | OK |
| volume data | Sim | Sim | OK |
| shm_size 512mb | **Obrigatório** | **Ausente** | **P0** |
| env_file .env | — | Sim | OK |
| healthcheck | README | /api/status auth | Enganoso P1 |

### Dockerfile

`python:3.11-slim` (doc 3.12). apt Chromium deps + `playwright install chromium` ARM64 OK. CMD `--port 8000` fixo ignora PORT. EXPOSE 8000. `.dockerignore` OK.

### Reproduzibilidade

OK: clone, .env, compose up, ml_session scp, wrangler site. Gaps: shm, migração, init_db implícito, README path.

### ML sessão

`ml_login.py` headless=false local → scp `data/ml_session.json`. Documentado DEPLOYMENT.

### Rede / Git / Cloudflare

Dashboard `0.0.0.0:8000`, Tailscale, não internet pública. Repo privado, filter-repo documentado. wrangler separado, KV OFFERS_KV, wrangler.toml gitignored.

```bash
git pull && docker compose up -d --build
sqlite3 data/offers.db "PRAGMA table_info(offers);"
```

---

## Documentação

### Fortes

`AGENTS.md` (regras, links), `DATA_SCHEMA.md` (contrato), `DECISIONS.md`, `tasks/done/` (T1-T8), `ARCHITECTURE.md` (sync não existe).

### Lacunas

`AUDIT_REPORT.md` raiz stale pré-7.2 · README `/dashboard` · DEPLOYMENT≠compose shm · sem migração playbook · sem `site/README.md` · `task_8.md` affiliate_link · rotate_secret_key não em DECISIONS.

IA futura: ~80% sem reler código. Corrigir README, deprecar AUDIT_REPORT, link `docs/auditoria_28-08-2026/`.

---

## Priorização completa

| P | Problema | Arquivo | Linha | Solução |
|---|---|---|---|---|
| P0 | shm_size ausente | docker-compose.yml | — | shm_size 512mb |
| P0 | init_db não startup | main.py | 22-62 | init_db lifespan |
| P1 | sem migração schema | core/db.py | 71-74 | detect+backup+migrate |
| P1 | Dockerfile ignora PORT | Dockerfile | 22 | ${PORT:-8000} |
| P1 | healthcheck auth endpoint | docker-compose.yml | 12 | GET /health |
| P2 | except sem log meli.la | mercadolivre.py | 254 | log WARNING |
| P2 | locator chain bug | mercadolivre.py | 303-308 | count() sequencial |
| P2 | ml_session chmod scp | ml_login.py | 55 | chmod deploy |
| P2 | scrape ML paralelo | mercadolivre.py | 37 | Semaphore(1) |
| P2 | README /dashboard | README.md | 190,404 | → / |
| P2 | AUDIT_REPORT stale | raiz | — | arquivar |
| P2 | task_8 affiliate_link | task_8.md | 15-24 | affiliate_url |
| P2 | Python 3.11 vs 3.12 | Dockerfile | 1 | alinhar |
| P2 | sync inexistente | — | — | Tasks 8+9 |
| P3 | senha docker logs | routes.py | 139-145 | sem print |
| P3 | sem CI/CD | — | — | GitHub Actions |
| P3 | rotate_secret_key | main.py | 27 | documentar |
| P3 | kv.js catch | kv.js | 20,31 | console.error |
| P3 | insert fail UX | router.py | 48-52 | notify admin |
| P3 | scheduler | — | — | Task 11 |
| P3 | captcha_gate stash | stash | — | branch separada |

**OK:** secrets gitignored · shutdown/WS admin · fail-closed · separação backend/site · schema novo · 109 testes · ml_session gitignored · Tailscale-only.

---

## Plano de correção (não executado)

≤3 arquivos/task, pytest após cada (`AGENTS.md` regra 3).

### Fase 1 — TV box (antes Task 8)

**A** compose shm_size · **B** main.py init_db · **C** db.py check_schema+migração+DEPLOYMENT · **D** Dockerfile PORT+doc.

### Fase 2 — Polimento

**E** ML fixes 254+303 · **F** Semaphore ML · **G** README/task_8/AUDIT_REPORT · **H** /health endpoint.

### Fase 3 — Integração

Task 8 api/offers.js → 9 site_sync+config → 10 SITE_BASE_URL bot → 11 scheduler+dedup+semáforo.

### Fase 4 — Pausada

captcha_gate branch feature/captcha-gate, **não** aplicar stash.

### Fase 5 — P3

CI pytest · print senha · kv.js log · rotate_secret_key policy.

### Ordem

`A→B→C→pytest→D→E→pytest→H→G→Task8→9→10→11→captcha(opcional)`

### Pronto Task 8

- [ ] shm produção
- [ ] init_db startup
- [ ] schema TV box OK
- [ ] 109+ pytest
- [ ] DEPLOYMENT alinhado

Estimativa Fase 1-2: ~5-8h, **não** sessão única (lição captcha_gate).

---

## Índice auditoria condensada

| Parte | Conteúdo |
|---|---|
| Parte 1 | Resumo, mapeamento, localhost, config, segurança, arquitetura, banco |
| Parte 2 | Concorrência, erros, testes, infra, docs, priorização, plano |

Detalhe expandido: arquivos `01-14` em `docs/auditoria_28-08-2026/` e `docs/auditoria/`.
