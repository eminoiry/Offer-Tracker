# Mapeamento do Projeto

Confirmação e correções ao mapeamento em `docs/ARCHITECTURE.md`.

## Visão geral — confirmada

Dois sistemas separados, conectados só por HTTP push (quando Task 8/9 existir):

```
Backend (Python, TV box/Docker)          Site (Cloudflare Pages + KV)
- Bot Telegram                           - Pages Functions (JS)
- Dashboard FastAPI (local/Tailscale)    - KV read-only
- SQLite (fonte da verdade)   --push-->  - Nunca chama o backend
- Adapters Shopee API + ML scraper
```

**Hoje:** backend grava só SQLite; site lê só KV (populado manualmente/seed). Elo de sync **não existe** — documentação e código concordam.

## Módulos backend — confirmados

| Arquivo | Responsabilidade | Status |
|---|---|---|
| `main.py` | FastAPI lifespan, bot Telegram, shutdown browser | OK |
| `config.py` | `Settings` pydantic-settings | OK |
| `core/models.py` | `DealData`, `SourceType` | OK |
| `core/router.py` | `AffiliateRouter.resolve()` → adapter → `insert_offer` | OK, sem sync |
| `core/db.py` | SQLAlchemy SQLite, CRUD offers | OK, ver [07-banco-dados.md](./07-banco-dados.md) |
| `core/monitor.py` | `EventBus`, deque 200 logs | OK |
| `core/captcha_gate.py` | Feature em pausa | **Só no stash** |
| `adapters/shopee.py` | API GraphQL Shopee | OK |
| `adapters/mercadolivre.py` | Playwright scraper ML | OK, ver bugs em [06-arquitetura.md](./06-arquitetura.md) |
| `adapters/browser.py` | Singleton Chromium async | OK |
| `adapters/url_resolver.py` | Redirects, limpeza params | OK |
| `bot/telegram_bot.py` | `/start`, `/status`, `/post`, links | OK |
| `web/routes.py` | Dashboard, auth, WebSocket, shutdown | OK |
| `web/auth.py` | bcrypt + itsdangerous | OK |
| `notifications.py` | DM Telegram admins | OK |

## Site público — confirmado

| Rota | Arquivo | Status |
|---|---|---|
| `GET /` | `site/functions/index.js` | Implementado |
| `GET /oferta/:slug` | `site/functions/oferta/[slug].js` | Implementado |
| `POST /api/offers` | `site/functions/api/offers.js` | **Não existe** (Task 8) |
| `_shared/render.js` | Templates HTML | OK |
| `_shared/kv.js` | Leitura KV + fallback `_data/` | OK |

## Divergências documentação ↔ código

| Item | Documentado | Real | Ação |
|---|---|---|---|
| Python | 3.12 (`AUDITORIA_PERSONALIZADA.md`, `DEPLOYMENT.md`) | `python:3.11-slim` no Dockerfile | Alinhar versão ou doc |
| Dashboard URL | `README.md` → `/dashboard` | `web/routes.py` → `GET /` | Corrigir README |
| `core/site_sync.py` | Descrito em ARCHITECTURE | Arquivo não existe | Task 9 |
| `POST /api/offers` | ARCHITECTURE diz “ainda não” | Confirmado ausente | Task 8 |
| Playwright install | `playwright install --with-deps chromium` | Dockerfile: apt manual + `playwright install chromium` | Equivalente funcional |
| `captcha_gate` | Stashed | `git stash list` confirma | Sem ação na auditoria |

## Entrypoint e lifecycle

`main.py` lifespan:

1. `rotate_secret_key()` — invalida sessões WebUI em cada startup.
2. `build_adapters()` → `AffiliateRouter`.
3. Bot Telegram se `TELEGRAM_BOT_TOKEN` definido.
4. Shutdown: adapters, `close_browser()`.

**Ausente no lifespan:** `init_db()` — ver [07-banco-dados.md](./07-banco-dados.md).

## Onde os sistemas se conectam (futuro)

```
insert_offer() bem-sucedido
    → core/site_sync.py::sync_offer_to_site()  [Task 9]
    → POST /api/offers no Cloudflare            [Task 8]
    → KV: offer:<slug> + offers:recent
```

Pipeline Telegram bot usa `router.resolve()` que já persiste em SQLite; quando Tasks 8+9 existir, sync deve ser chamada após insert sem duplicar lógica no bot.

## `AUDIT_REPORT.md` na raiz

Arquivo de auditoria anterior (Task 7.1) **versionado e desatualizado** — schema pré-Task 7.2, referências a `affiliate_link`. Pode confundir IAs que leem a raiz antes de `docs/auditoria/`. Ver [12-documentacao.md](./12-documentacao.md).
