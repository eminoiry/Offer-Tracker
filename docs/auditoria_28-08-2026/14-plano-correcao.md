# Plano de Correção Priorizado

**Status:** proposta — nada executado nesta auditoria.  
**Disciplina:** tasks pequenas (≤3 arquivos), pytest após cada passo (`AGENTS.md` regra 3).

---

## Fase 1 — TV box estável (antes de Task 8)

### Task A — Docker `shm_size`

**Arquivos:** `docker-compose.yml` (1)  
**Esforço:** ~5 min  

```yaml
services:
  offer-tracker:
    shm_size: "512mb"
```

Validar: `docker compose up -d --build`, scrape ML de teste, sem crash Chromium.

---

### Task B — `init_db()` no lifespan

**Arquivos:** `main.py` (1)  
**Esforço:** ~15 min  

Adicionar no lifespan, antes do bot:

```python
from core.db import init_db
init_db()
event_bus.log("Database initialized", source="system")
```

Teste novo opcional: lifespan persiste oferta. Rodar `pytest tests/ -v`.

---

### Task C — Migração / detecção de schema

**Arquivos:** `core/db.py` (1), opcional `scripts/migrate_db.py` (1)  
**Esforço:** 1–2h  

1. Função `check_schema()` — `PRAGMA table_info(offers)`, detectar `affiliate_link` ou colunas faltando.
2. Se legado e `COUNT(*) < N`: backup automático `offers.db.bak-<timestamp>`, drop, `create_all`, log EventBus WARNING.
3. Se legado e dados reais: abortar com mensagem clara + instrução manual.
4. Documentar em `DEPLOYMENT.md` (Task D doc).

**No TV box (manual, antes do deploy):**

```bash
cp data/offers.db data/offers.db.bak-$(date +%Y%m%d)
sqlite3 data/offers.db "PRAGMA table_info(offers);"
```

---

### Task D — Dockerfile `PORT` + doc deploy

**Arquivos:** `Dockerfile` (1), `DEPLOYMENT.md` (1)  
**Esforço:** ~30 min  

Opção CMD:

```dockerfile
CMD uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}
```

Ou entrypoint shell. Alinhar `DEPLOYMENT.md` com compose real (shm, PORT, migração).

---

## Fase 2 — Polimento rápido

### Task E — Fixes `mercadolivre.py`

**Arquivos:** `adapters/mercadolivre.py` (1), opcional teste (1)  
**Esforço:** ~45 min  

1. Linha 254: log antes de `set_result(None)`.
2. Linhas 303-308: loop sequencial de locators com `count()`.

---

### Task F — Semáforo scraping ML

**Arquivos:** `adapters/mercadolivre.py` ou `adapters/browser.py` (1)  
**Esforço:** ~1h  

`asyncio.Semaphore(1)` global para `get_deal_info` ML. Log se job aguardando lock.

---

### Task G — Documentação

**Arquivos:** `README.md`, `docs/tasks/planned/task_8.md`, `AUDIT_REPORT.md` ou `AGENTS.md` (2-3)  
**Esforço:** ~30 min  

- README: `/` não `/dashboard`; link `docs/auditoria/`
- task_8: `affiliate_url`
- Deprecar/mover `AUDIT_REPORT.md`

---

### Task H — Healthcheck

**Arquivos:** `main.py` ou `web/routes.py` (1), `docker-compose.yml` (1)  
**Esforço:** ~20 min  

`GET /health` → `{"status":"ok"}` sem auth. Healthcheck aponta a `/health`.

---

## Fase 3 — Integração (já planejada)

Ordem recomendada:

| Task | Entrega | Depende de |
|---|---|---|
| **Task 8** | `site/functions/api/offers.js` + Bearer auth + KV write | Fase 1 estável |
| **Task 9** | `core/site_sync.py` + `SITE_SYNC_*` em config | Task 8 |
| **Task 10** | `SITE_BASE_URL` no Telegram bot | Task 9 |
| **Task 11** | Scheduler APScheduler + dedup + semáforo ML | Tasks 9 + F |

Cada task: testes novos, atualizar `DATA_SCHEMA.md` se payload muda, task done em `docs/tasks/done/`.

---

## Fase 4 — Pausada

### `captcha_gate`

- **Não** aplicar stash direto
- Branch `feature/captcha-gate`
- Subtasks: (1) `core/captcha_gate.py` isolado, (2) wiring ML adapter, (3) WebUI, (4) Telegram `/ml-continue`
- Validar cada subtask com pytest

Ver `docs/DECISIONS.md` e `docs/tasks/done/T1-T8-security-hardening-e-incidente-captcha.md`.

---

## Fase 5 — Médio prazo (P3)

- GitHub Actions: `python -m pytest tests/ -v`
- Remover `print` de senha admin (`web/routes.py`)
- `console.error` em `kv.js`
- Revisar `rotate_secret_key` policy

---

## Ordem de execução recomendada

```
A (shm) → B (init_db) → C (migração) → pytest
    → D (PORT/doc) → E (ML fixes) → pytest
    → H (health) → G (docs)
    → Task 8 → Task 9 → Task 10 → Task 11
    → captcha_gate (opcional, depois)
```

## Critério de “pronto para Task 8”

- [ ] `shm_size` no compose em produção
- [ ] `init_db()` no startup
- [ ] Schema TV box validado ou migrado
- [ ] 109+ testes passando
- [ ] `DEPLOYMENT.md` alinhado com realidade

---

## Estimativa total Fase 1–2

| Fase | Tasks | Arquivos tocados | Tempo estimado |
|---|---|---|---|
| 1 | A–D | ~5 | 2–4h |
| 2 | E–H, G | ~6 | 3–4h |
| 3 | 8–11 | planejado | sessões separadas |

Não propor mega-task única — histórico do projeto (`captcha_gate`) mostra que escopo grande numa sessão degrada qualidade.
