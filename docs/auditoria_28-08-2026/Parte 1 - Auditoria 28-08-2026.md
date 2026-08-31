# Parte 1 — Auditoria 28-08-2026

**Metodologia:** `docs/AUDITORIA_PERSONALIZADA.md` · **Código alterado:** nenhum · **Testes:** 109 passed · **Stash captcha_gate:** `stash@{0}: tentativa captcha_gate - revisar depois` (não aplicado)

---

## Resumo executivo

Offer Tracker **funcional e bem estruturado** para uso real (bot pessoal + TV box ARM64 2GB). Segurança do dashboard (bcrypt, admin-only shutdown/WebSocket, fail-closed sem admins, troca de senha no 1º login) **íntegra** após T1–T8. Schema SQLite em instalação **nova** alinhado com `DATA_SCHEMA.md`.

**Corrigir antes da Task 8:** (1) `shm_size` ausente no compose, (2) `init_db()` não no startup, (3) sem migração de schema no TV box. **Sync backend↔site não existe** (Tasks 8/9) — documentado e confirmado no código.

| Área | Problema | Severidade |
|---|---|---|
| Docker | `shm_size: "512mb"` em DEPLOYMENT mas não no compose | Crítico |
| SQLite | `init_db()` só nos testes | Alto |
| SQLite | DB pré-Task 7.2 → insert falha silenciosamente | Alto |
| Integração | `POST /api/offers` + `site_sync.py` ausentes | Esperado (Tasks 8/9) |
| Docs | README cita `/dashboard`; rota real é `/` | Médio |

**Riscos:** R1 shm_size (CRÍTICO) · R2 init_db (ALTO) · R3 schema legado (ALTO) · R4 senha admin em docker logs `web/routes.py:139-145` (MÉDIO). **Secrets no git:** nenhum — `.env` e `data/` gitignored. Reportar futuros como `SECRET ENCONTRADO — arquivo + linha + tipo`.

**captcha_gate:** só no stash; retomar em `feature/captcha-gate` com tasks pequenas (`docs/DECISIONS.md`).

---

## Mapeamento do projeto

Dois sistemas separados (HTTP push futuro):

```
Backend (TV box/Docker)              Site (Cloudflare Pages + KV)
Bot + Dashboard FastAPI + SQLite  →  Pages Functions JS (só leitura KV)
Adapters Shopee API + ML Playwright    Nunca chama o backend
```

**Hoje:** ilhas — backend só SQLite; site só KV (seed/manual).

### Backend

| Módulo | Responsabilidade | Status |
|---|---|---|
| `main.py` | Lifespan, bot, shutdown browser | OK — falta `init_db()` |
| `config.py` | Settings pydantic-settings | OK |
| `core/router.py` | resolve → adapter → insert_offer | OK, sem sync |
| `core/db.py` | SQLite CRUD | OK — ver banco abaixo |
| `core/monitor.py` | EventBus, deque 200 logs | OK |
| `core/captcha_gate.py` | Humano-no-loop captcha | **Só stash** |
| `adapters/shopee.py` | GraphQL Shopee | OK |
| `adapters/mercadolivre.py` | Playwright ML | OK — bugs abaixo |
| `adapters/browser.py` | Singleton Chromium | OK |
| `bot/telegram_bot.py` | /start, /status, /post, links | OK |
| `web/routes.py`, `web/auth.py` | Dashboard, auth, WS, shutdown | OK |
| `notifications.py` | DM admins Telegram | OK |

### Site

| Rota | Arquivo | Status |
|---|---|---|
| `GET /` | `site/functions/index.js` | OK — grade KV `offers:recent` |
| `GET /oferta/:slug` | `site/functions/oferta/[slug].js` | OK — LP com affiliate |
| `POST /api/offers` | `site/functions/api/offers.js` | **Não existe** (Task 8) |
| `_shared/render.js`, `kv.js` | Templates + KV read/fallback `_data/` | OK |

### Divergências doc ↔ código

| Item | Documentado | Real |
|---|---|---|
| Python | 3.12 | Dockerfile `3.11-slim` |
| Dashboard | README `/dashboard` | `GET /` em `routes.py` |
| `site_sync.py` | ARCHITECTURE | Não existe (Task 9) |
| Playwright | `install --with-deps` | apt manual + `install chromium` |
| `AUDIT_REPORT.md` raiz | README referencia | Desatualizado pré-7.2 |

**Lifespan:** `rotate_secret_key()` invalida sessões WebUI cada restart → `build_adapters()` → bot se token → shutdown adapters + `close_browser()`.

**Conexão futura:** `insert_offer` → `sync_offer_to_site()` (Task 9) → `POST /api/offers` (Task 8) → KV `offer:<slug>` + `offers:recent` (sem `affiliate_url` na grade, sem `id`).

---

## Localhost → servidor

Sem IPs de máquina ou paths Windows no Python produção.

| Local | Intencional? | Nota |
|---|---|---|
| `config.py:22` `0.0.0.0` | Sim (`HOST`) | OK TV box |
| `Dockerfile:22` port 8000 | Parcial | Ignora `PORT` .env |
| `compose:5` `8000:8000` | Sim padrão | PORT não muda mapping |
| Healthcheck `/api/status` | In-container localhost | Exige auth → 200 unauthorized |
| README `/dashboard` | Doc dev | Errado — usar `/` |
| `*.pages.dev` no Python | — | Nenhum; `SITE_SYNC_URL` futuro |

Caminhos `data/*` relativos — OK volume Docker. Chromium sem path dev absoluto.

---

## Configuração

`.env.example` ↔ `config.py` alinhados (T3). `pydantic-settings`, `extra=ignore`, `SecretStr` para tokens.

**Todas variáveis:** APP_NAME, DEBUG, HOST, PORT, DB_PATH, TELEGRAM_*, SHOPEE_*, MERCADOLIVRE_*, PLAYWRIGHT_*, SCRAPER_*, WEBUI_*.

**Futuras:** `SITE_SYNC_URL`, `SITE_SYNC_TOKEN` (9), `SITE_BASE_URL` (10), Cloudflare `SYNC_API_TOKEN` (8).

**Gitignore:** `.env`, `data/` completo, `site/wrangler.toml`, `.dev.vars`. `.dockerignore` exclui segredos da imagem.

---

## Segurança (T1–T8 revalidado)

### Íntegro

- 1º login: senha auto, flag default, troca obrigatória 8+ chars, WS bloqueado senha default (4001).
- `/api/shutdown` admin-only — `test_web_admin.py`.
- `/ws/logs` admin-only — `test_web_websocket.py`.
- `WEBUI_ADMIN_USERNAMES` vazio = fail-closed login/admin/WS.
- Sem default `admin` (T2).

### ml_session.json

Fora git OK. `chmod 600` só `ml_login.py:55` — scp sem chmod (**MÉDIO**). Expiração: `_is_on_login_page`, notificação Telegram cooldown 30min OK.

### POST /api/offers — N/A (Task 8)

### Outros

| Item | Nível |
|---|---|
| Senha em print/docker logs `routes.py:139-145` | MÉDIO |
| Cookie sem Secure | BAIXO (Tailscale HTTP) |
| Sem rate limit login | BAIXO |
| rotate_secret_key cada restart `main.py:27` | BAIXO |
| Telegram qualquer user posta canal | Intencional |

---

## Arquitetura

Site nunca chama backend. `AffiliateRouter` → `insert_offer` — sync deve ser hook após insert (Task 9), não no bot. EventBus memória; ofertas SQLite. ACL dupla Telegram/WebUI.

**Falhas únicas:** TV box down → site KV OK; SQLite sem backup auto; ml_session expira; Chromium singleton crash.

**Scrape ML interrompido:** `active_scraping_jobs` finally OK. Scrape OK + insert fail → user tem link, DB vazio (router WARNING).

**Bugs ML (MÉDIO):** `mercadolivre.py:303-308` locator `or` chain — Locator truthy, só 1º seletor. Sem semáforo scrape paralelo → OOM 2GB.

**Não implementado:** site_sync (9), api/offers (8), scheduler (11), SITE_BASE_URL (10), captcha_gate (stash).

---

## Banco de dados

### Schema novo — OK (Task 7.2)

`id` PK, `slug` UNIQUE, `marketplace`, `title`, `price` FLOAT, `original_price`, `discount_percent`, `image_url`, `affiliate_url`, `source_url`, `source`, `created_at`. = `DATA_SCHEMA.md`.

### init_db() — ALTO

Só `tests/test_db.py` chama. `main.py` **não**. Deploy sem tabela → insert exception → None → WARNING → user recebe link.

### Migração — ALTO (erro SQLite TV box)

`create_all` não altera tabelas. DB pré-7.2 (`affiliate_link`, sem novas colunas) → OperationalError → silencioso.

```bash
cp data/offers.db data/offers.db.bak-$(date +%Y%m%d)
sqlite3 data/offers.db "PRAGMA table_info(offers);"
```

Teste: `affiliate_link` presente = desatualizado. Teste COUNT pequeno: backup+recreate. Dados reais: migração manual.

### Contrato

Queries retornam `id` — não enviar ao KV. `[slug].js:43` fallback `affiliate_link` — remover após Task 8. 19 testes `test_db.py`; não cobrem lifespan/schema legado.

---

*Continua Parte 2 — concorrência, erros, testes, infra, docs, priorização, plano.*
