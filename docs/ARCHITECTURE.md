# Arquitetura — Offer Tracker

## Visão geral

Dois sistemas separados, conectados só por HTTP (nunca compartilham processo, banco, ou
código):

```
Backend (Python, roda no TV box via Docker)     Site público (Cloudflare Pages + KV)
- Bot Telegram                                   - Pages Functions (JavaScript)
- Dashboard admin (FastAPI, só rede local/VPN)   - Cloudflare KV (armazenamento)
- SQLite (fonte da verdade)          --push-->   - Só lê do KV, nunca chama o backend
- Adapters (Shopee API, ML scraper)
```

O backend é dono da verdade (SQLite). O site nunca pergunta nada pro backend — ele só
recebe (push) o que o backend manda via endpoint de sync. Isso mantém o site no ar mesmo
se o TV box cair.

## Backend (Python)

| Arquivo | Responsabilidade |
|---|---|
| `main.py` | Entrypoint FastAPI. Lifespan: inicia bot Telegram, registra adapters, fecha browser no shutdown. |
| `config.py` | `Settings` via pydantic-settings, lê `.env`. Única fonte de verdade de configuração. |
| `core/models.py` | `DealData` (Pydantic) — modelo de domínio de uma oferta. `SourceType` enum. |
| `core/router.py` | `AffiliateRouter.resolve(url)` — pipeline: resolve redirect → limpa params → acha adapter → `adapter.resolve()` → `insert_offer()` no SQLite → (quando a Task 8+ estiver pronta) sync pro site. |
| `core/db.py` | SQLAlchemy + SQLite. Tabela `offers`. CRUD: `insert_offer`, `get_offer_by_slug`, `get_recent_offers`. Ver `DATA_SCHEMA.md` pro schema exato. |
| `core/monitor.py` | `EventBus` + `MonitorState`. Logs em `deque(maxlen=200)`, pub/sub in-memory pro WebSocket do dashboard. |
| `core/captcha_gate.py` | **Feature em pausa** (stashed, não commitada). Fluxo humano-no-loop pra quando o ML pede captcha: pausa o scraper, notifica admin, espera sinal (WebUI ou Telegram) pra continuar. Ver `DECISIONS.md` pro histórico do incidente. |
| `adapters/base.py` | ABC: `can_handle`, `get_deal_info`, `generate_affiliate_link`, `resolve`. |
| `adapters/shopee.py` | API GraphQL Shopee. Auth HMAC-SHA256. Funciona sem fricção. |
| `adapters/mercadolivre.py` | Scraper via Playwright (async). Precisa de sessão logada (`data/ml_session.json`) — gerada rodando `scripts/ml_login.py` num ambiente com tela (não funciona headless/servidor puro). |
| `adapters/browser.py` | Singleton Playwright Chromium async. Um browser, um `BrowserContext` por operação. |
| `adapters/url_resolver.py` | Segue redirects HTTP, limpa params de afiliado, extrai item IDs. |
| `bot/telegram_bot.py` | Comandos `/start`, `/status` (admin), `/post` (admin). Link recebido → `router.resolve()` → posta no canal. |
| `web/routes.py` | Dashboard FastAPI: login 2 etapas, troca de senha, WebSocket de logs (admin-only), `/api/status`, `/api/shutdown` (admin-only). |
| `web/auth.py` | bcrypt + itsdangerous. Sessões assinadas, invalidadas a cada startup (`rotate_secret_key()`). |
| `notifications.py` | Envia DM no Telegram pros admins (sessão ML expirada, senha gerada no 1º login, etc). |

## Site público (Cloudflare Pages Functions, JavaScript)

| Rota | Arquivo | Faz |
|---|---|---|
| `GET /` | `functions/index.js` | Lê `offers:recent` do KV, renderiza grade (últimas 100 ofertas). |
| `GET /oferta/:slug` | `functions/oferta/[slug].js` | Lê `offer:<slug>` do KV, renderiza landing page com botão "Comprar" (link direto pro marketplace — o Referer HTTP dessa navegação é o que satisfaz a regra de página pública de afiliado do Mercado Livre). |
| `POST /api/offers` | `functions/api/offers.js` | Escrita autenticada (Bearer token) que o backend chama pra popular o KV. **AINDA NÃO IMPLEMENTADA** (Task 8, planejada — ver `docs/tasks/planned/`). Só as rotas de leitura (`GET /` e `GET /oferta/:slug`) existem até o momento. |
| — | `functions/_shared/render.js` | `escapeHTML`, `formatPrice`, `formatDate`, template HTML comum. |
| — | `functions/_shared/kv.js` | Helper de leitura do KV. |

## Onde os dois sistemas se conectam

O elo é o endpoint `POST /api/offers` (site) + `core/site_sync.py` (backend, chama esse
endpoint depois de cada `insert_offer` bem-sucedido). **Este elo NÃO EXISTE ainda.** Hoje
os dois sistemas são ilhas: o backend grava só no SQLite, o site só lê do KV (que precisa
ser populado manualmente/via seed até a Task 8 ser implementada). O projeto está
atualmente em fase de auditoria e polimento (ver `docs/AUDITORIA_PERSONALIZADA.md`) antes
de avançar pra essa integração — não assuma que ela existe só porque este documento
descreve o desenho pretendido.

## Infraestrutura

Ver `docs/DEPLOYMENT.md` para: TV box (Armbian/Docker), Tailscale, Cloudflare Pages/KV,
git/GitHub.
