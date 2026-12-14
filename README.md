# Offer Tracker

Bot de Telegram + WebUI dashboard que rastreia ofertas de **Shopee** e **Mercado Livre**, converte links em links de afiliado e posta automaticamente num canal do Telegram.

---

## Dependencias

| Pacote | Funcao |
|--------|--------|
| `fastapi` / `uvicorn` | Servidor web (WebUI dashboard) |
| `python-telegram-bot` | Bot do Telegram |
| `playwright` | Scraping headless do ML (anti-detect, async) |
| `httpx` | Requisicoes HTTP (Shopee API, redirects) |
| `jinja2` | Templates HTML do dashboard |
| `pydantic-settings` | Configuracao via `.env` |
| `bcrypt` / `itsdangerous` | Login WebUI (hash de senhas + cookies assinados) |
| `cryptography` | Utilitarios criptograficos |
| `sqlalchemy` | Persistencia SQLite (ofertas) |
| `tailwindcss` (CDN) / `htmx` (CDN) | Frontend do dashboard |
| `pytest` / `pytest-asyncio` | Testes offline |

---

## Arquivos Relevantes

```
Offer-Tracker/
+-- main.py                         # Entrypoint FastAPI, lifespan, mount routes
+-- config.py                       # Settings (.env): tokens, paths, timeouts
+-- notifications.py                # Telegram admin notifications (fire-and-forget)
+-- requirements.txt                # Dependencias pip
+-- .env / .env.example             # Credenciais e config
+-- .gitignore                      # Nao versiona .env, data/, site/wrangler.toml, caches
+-- .dockerignore                   # Exclui segredos/caches do build da imagem
+-- Dockerfile                      # Imagem Python 3.11-slim + Playwright chromium
+-- docker-compose.yml              # Rodada local: monta ./data:/app/data
+-- pyproject.toml                  # Config do pytest (warnings)
+-- docs/                           # Documentacao (ARCHITECTURE, DATA_SCHEMA, auditoria, tasks)
|
+-- adapters/
|   +-- __init__.py                 # build_adapters() -> [Shopee, ML]
|   +-- base.py                     # ABC: BaseMarketplaceAdapter
|   +-- shopee.py                   # Shopee Open API (GraphQL, HMAC auth)
|   +-- mercadolivre.py             # ML Playwright scraper (meli.la interception)
|   +-- browser.py                  # Browser compartilhado, anti-detect, proxy rotation
|   +-- url_resolver.py             # Redirect following, affiliate cleanup, ID extraction
|
+-- core/
|   +-- models.py                   # DealData (Pydantic), SourceType enum
|   +-- router.py                   # AffiliateRouter: resolve -> clean -> find_adapter -> resolve
|   +-- db.py                       # SQLite persistence: offers table, slugify, CRUD
|   +-- monitor.py                  # EventBus, MonitorState (in-memory logs + state)
|
+-- bot/
|   +-- telegram_bot.py             # Handlers: /start, /status, /post, link conversion
|
+-- web/
|   +-- routes.py                   # FastAPI routes: dashboard, API, WebSocket logs
|   +-- auth.py                     # bcrypt + itsdangerous session management
|   +-- templates/                  # dashboard.html, login.html, change_password.html, partials/
|
+-- scripts/
|   +-- ml_cli.py                   # Menu interativo: login, debug, push e status ML
|   +-- ml_login.py                 # Abre browser para login manual ML, salva sessao
|   +-- ml_debug.py                 # Diagnostico HTTP+browser ML (captcha, shared-cart)
|   +-- push_ml_session.py          # Envia ml_session.json da dev pro TV box via SSH
|   +-- test_adapters.py            # Smoke test dos adapters (manual)
|
+-- search_filters.example.json     # Modelo de keywords/thresholds do scheduler Shopee
+-- tests/                          # 288 testes offline (pytest)
|   +-- fixtures/                   # HTML fixtures anonimizados para testes do ML
|   |   +-- ml_product.html         # Snapshot de pagina de produto ML
|   |   +-- ml_login.html           # Snapshot de pagina de login ML
|   |   +-- ml_affiliate_redirect.html  # Snapshot de redirect de afiliado
|   +-- test_config.py              #  5 testes: proxy_list parsing
|   +-- test_db.py                  # 19 testes: SQLite init, slugify, insert, CRUD
|   +-- test_mercadolivre_adapter.py # 40 testes: can_handle, preco, DOM, sessao, fluxo
|   +-- test_models.py              #  5 testes: DealData, desconto, SourceType
|   +-- test_router.py              #  8 testes: domain matching por adapter
|   +-- test_shopee.py              #  8 testes: extracao de item ID, dominios
|   +-- test_url_resolver.py        # 18 testes: limpeza de params, deteccao de afiliado
|   +-- test_web_admin.py           #  3 testes: shutdown admin-only
|   +-- test_web_websocket.py       #  3 testes: logs WebSocket admin-only
|
+-- site/                           # Site publico Cloudflare Pages Functions
|   +-- wrangler.example.toml       # Modelo do wrangler.toml (IDs do KV vazios)
|   +-- wrangler.toml               # LOCAL: IDs reais do KV (gitignored)
|   +-- functions/
|   |   +-- index.js                # GET / -> grid de ofertas (offers:recent do KV)
|   |   +-- oferta/[slug].js        # GET /oferta/:slug -> landing com link de afiliado
|   |   +-- _shared/kv.js           # Le KV, fallback estatico em /_data/
|   |   +-- _shared/render.js       # Helpers de render/escape
|   +-- scripts/                    # seed-local.ps1, test-offers JSONs (dev local)
|
+-- data/                       # GERADO em runtime (nao versionado - .gitignore)
    +-- ml_session.json         # Sessao Playwright autenticada ML
    +-- offers.db               # SQLite: historico de ofertas processadas
    +-- webui_users.txt         # Usuarios WebUI (bcrypt)
    +-- .password_flags         # Flags default/changed por usuario
    +-- .secret_key             # Chave itsdangerous (rotacionada a cada startup)
```

---

## Fluxo do Programa

### 1. Startup

```
main.py (FastAPI lifespan)
  |-- rotate_secret_key()              # Invalida todas as sessoes WebUI
  |-- Cria EventBus singleton
  |-- Mount web routes na raiz (`/`)
  |-- Inicia Telegram bot (polling) em background task
  |-- notifications.init()             # Registra admins para notificacoes
  +-- Servidor uvicorn escuta na porta configurada
```

### 2. Usuario envia link no Telegram

```
Telegram message
  -> telegram_bot.py: handle_message()
    -> /start, /status, /post (admin only)
    -> Link detectado -> AffiliateRouter.resolve(url)
```

### 3. Pipeline de resolucao (core/router.py)

```
resolve(url)
  |
  |-- 1. resolve_redirect(url)        # httpx GET, segue ate 10 hops
  |     (br.shp.ee/xxx -> shopee.com.br/product/...)
  |     (meli.la/xxx -> mercadolivre.com.br/...)
  |
  |-- 2. clean_affiliate_params(url)   # Remove matt_tool, ua, click_id, etc.
  |
  |-- 3. find_adapter(clean_url)       # Domain matching por adapter
  |     ShopeeAdapter.can_handle() -> True/False
  |     MercadoLivreAdapter.can_handle() -> True/False
  |
  |-- 4. adapter.resolve(clean_url)    # Retorna DealData
  |
  +-- 5. insert_offer(deal)            # SQLite best-effort (nao quebra o fluxo)
```

### 4a. Shopee (API)

```
ShopeeAdapter.resolve(url)
  |-- extract_shopee_item_id(url)
  |-- productOfferV2 GraphQL query (itemId como string!)
  |     -> productName, priceMin, priceMax, imageUrl, offerLink
  |-- offerLink ja e link afiliado curto (s.shopee.com.br/xxx)
  |     fallback: generateShortLink mutation
  +-- Return DealData(source_type=API)
```

### 4b. Mercado Livre (Playwright Scraper -- async)

```
MercadoLivreAdapter.resolve(url)
  |-- ml_browser_page() -> Playwright Chromium async (anti-detect flags)
  |-- page.goto(clean_url)
  |-- _is_on_login_page(page)          # Detecta sessao expirada
  |     +-- Se login -> _handle_expired_session() -> notify admins (30min cooldown)
  |-- _follow_affiliate_redirect(page)
  |     |-- Botao "Ir para produto"? -> clica
  |     +-- URL contem /social/? -> _navigate_to_first_product()
  |           (clica no primeiro a[href*="/p/MLB"])
  |-- Extrai: title, price, image_url (DOM selectors)
  |-- _extract_meli_la_via_api(page)
  |     |-- Clica botao "Compartilhar" (generate_link_button)
  |     |-- Intercepta XHR /affiliate-program/api/v2/stripe/user/links
  |     +-- Captura short_url (meli.la/xxx)
  |           fallback: template com affiliate tag
  +-- Return DealData(source_type=SCRAPER)
```

### 5. Post no canal

```
telegram_bot.py: post_deal(deal)
  |-- Formata mensagem: titulo, preco, desconto, marketplace
  |-- Envia foto + caption + botao inline "Comprar"
  +-- Canal: @seu_canal
```

### 6. WebUI Dashboard

```
http://localhost:8000/
  |-- Login (2 etapas): username -> admin check -> senha (ou auto-gera no 1o acesso)
  |-- Troca obrigatoria de senha no primeiro login
  |-- Status cards: HTMX poll /partials/status (5s)
  |-- Log stream: WebSocket /ws/logs (live, auto-reconnect)
  |-- API: /api/status (JSON), /api/logs (JSON)
  +-- Shutdown: POST /api/shutdown -> SIGTERM (admin only)
```

---

## ACL

### Telegram Bot

| Recurso | Admin | Usuario comum |
|---------|-------|---------------|
| `/start` | Sim | Sim |
| Converter link | Sim | Sim |
| Publicar no canal | Sim | Sim |
| `/status` | Sim | Nao |
| `/post` (forcar) | Sim | Nao |

Admin definido em `.env`: `TELEGRAM_ADMIN_USERNAMES=["seu_username"]`

### WebUI

| Recurso | Admin | Usuario comum |
|---------|-------|---------------|
| Dashboard | Sim (login) | Nao |
| `/api/status` | Sim (login) | Nao |
| `/api/logs` | Sim (login) | Nao |
| `/api/shutdown` | Sim (login) | Nao |
| Trocar senha | Sim (login) | Nao |

Admin definido em `.env`: `WEBUI_ADMIN_USERNAMES=["admin"]`

---

## Setup

### 1. Instalar dependencias

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux/Mac
pip install -r requirements.txt
playwright install chromium
```

### 2. Configurar `.env`

```env
# App
APP_NAME=Offer Tracker
DEBUG=false
HOST=0.0.0.0
PORT=8000

# Persistencia
DB_PATH=data/offers.db

# Telegram
TELEGRAM_BOT_TOKEN=seu_token_aqui
TELEGRAM_DEALS_CHANNEL_ID=@seu_canal
TELEGRAM_ADMIN_USERNAMES=["seu_usuario"]

# Shopee Open API (so existe o APP_ID; nao ha affiliate_id separado)
SHOPEE_APP_ID=seu_app_id
SHOPEE_APP_SECRET=seu_secret

# Mercado Livre
MERCADOLIVRE_AFFILIATE_TAG=sua_tag
MERCADOLIVRE_SESSION_PATH=data/ml_session.json
MERCADOLIVRE_AFFILIATE_PARAM=matt_tool
MERCADOLIVRE_AFFILIATE_TEMPLATE={url}

# WebUI (OBRIGATORIO preencher WEBUI_ADMIN_USERNAMES)
WEBUI_ADMIN_USERNAMES=["seu_usuario"]
WEBUI_USERS_PATH=data/webui_users.txt
SECRET_KEY_PATH=data/.secret_key
```

> **Seguranca**: preencha os valores somente no `.env` (gitignored). Nenhuma credencial
> ou identificador deve ficar hardcoded no codigo — tudo e lido de `get_settings()`
> em `config.py`. Use `.env.example` como modelo (so placeholders).

#### Mapa de configuracoes (`.env` → `config.py`)

| Chave `.env` | Campo em `config.py` | Onde e usado | Sensivel |
|--------------|----------------------|--------------|----------|
| `APP_NAME` | `app_name` | Titulo da app | Nao |
| `DEBUG` | `debug` | reload uvicorn | Nao |
| `HOST` / `PORT` | `host` / `port` | bind uvicorn | Nao |
| `DB_PATH` | `db_path` | SQLite de ofertas (`core/db.py`) | Nao |
| `TELEGRAM_BOT_TOKEN` | `telegram_bot_token` (SecretStr) | bot Telegram (`main.py`, `bot/`) | **Sim** (mascarado) |
| `TELEGRAM_DEALS_CHANNEL_ID` | `telegram_deals_channel_id` | canal de postagem (`bot/`) | Sim* (exibido local) |
| `TELEGRAM_ADMIN_USERNAMES` | `telegram_admin_usernames` | ACL Telegram (`bot/`, `main.py`) | **Sim** |
| `TELEGRAM_ADMIN_CHAT_IDS` | `telegram_admin_chat_ids` | destino dos avisos aos admins (`notifications.py`) | **Sim** |
| `SHOPEE_APP_ID` | `shopee_app_id` | assinatura API Shopee | **Sim** |
| `SHOPEE_APP_SECRET` | `shopee_app_secret` (SecretStr) | assinatura API Shopee | **Sim** (mascarado) |
| `MERCADOLIVRE_SESSION_PATH` | `mercadolivre_session_path` | sessao Playwright ML | Nao (path) |
| `MERCADOLIVRE_AFFILIATE_TAG` | `mercadolivre_affiliate_tag` | link afiliado ML | **Sim** |
| `MERCADOLIVRE_AFFILIATE_PARAM` | `mercadolivre_affiliate_param` | link afiliado ML | Nao |
| `MERCADOLIVRE_AFFILIATE_TEMPLATE` | `mercadolivre_affiliate_template` | link afiliado ML | Nao |
| `PLAYWRIGHT_HEADLESS` | `playwright_headless` | headless | Nao |
| `SCRAPER_TIMEOUT_MS` | `scraper_timeout_ms` | timeout scraping | Nao |
| `SCRAPER_PROXIES` | `scraper_proxies` (`proxy_list`) | rotacao de proxy | **Sim** (embute user:pass) |
| `WEBUI_ADMIN_USERNAMES` | `webui_admin_usernames` | ACL WebUI admin | **Sim** |
| `WEBUI_USERS_PATH` | `webui_users_path` | arquivo de usuarios | Nao (path) |
| `SECRET_KEY_PATH` | `secret_key_path` | chave de sessao | Nao (path) |

\* `deals_channel` e exibido no dashboard **local** (admin); nao e segredo publico, mas
aparece no payload de status. `_safe_settings()` (web/routes.py) so expoe as secrets
(token, app_secret, proxies) como booleano, nunca o valor.

### 3. Autenticar ML (sessao Playwright)

Atalho com menu interativo (login, debug, push, status):

```bash
python scripts/ml_cli.py
```

Ou scripts individuais:

```bash
python scripts/ml_login.py
# Abre browser -> faca login -> pressione Enter no terminal
```

Enviar sessao para o TV box (homelab via Tailscale):

```bash
# Configure ML_SERVER_HOST, ML_SERVER_USER, ML_SERVER_DATA_PATH no .env da dev
python scripts/push_ml_session.py
# Digite a senha SSH do TV box quando solicitado

python scripts/push_ml_session.py --restart   # opcional: reinicia o container
```

Para diagnosticar captcha/bloqueio ou shared-cart (spike local, nao altera o bot):

```bash
python scripts/ml_debug.py --url "https://www.mercadolivre.com.br/p/MLB..."
# após resolver captcha no browser, persistir cookies no bot:
python scripts/ml_debug.py --url "..." --save-session
```

### 3b. Scheduler Shopee (busca automatica na grade)

```bash
# Copie e edite termos de busca em diversity.groups, filtros BR etc. (data/ no .gitignore):
cp search_filters.example.json data/search_filters.json

# (Opcional) Probe v4 — homelab retorna 403; manter prefer_v4_api: false no JSON:
# python scripts/shopee_domestic_probe.py --keyword creatina

# Disparo manual (admin no Telegram):
/buscar_agora

# Cron automatico no startup: 8h, 11h, 14h, 17h, 20h (America/Sao_Paulo)
```

### 4. Iniciar

```bash
python main.py
```

### 4b. Alternativa: Docker (build local)

```bash
docker compose up --build
```

- O `Dockerfile` usa `python:3.11-slim` + `playwright install chromium`
- `docker-compose.yml` monta `./data:/app/data` como volume — segredos (`data/.secret_key`, `webui_users.txt`, `ml_session.json`) vivem só no host e são injetados via `env_file: .env`
- `.dockerignore` exclui `.env`, `data/`, `.venv/` e caches do contexto de build
- Healthcheck: `GET /api/status` em `localhost:8000`

Na primeira execucao, o usuario `admin` e criado automaticamente com uma senha aleatoria exibida no terminal **e enviada aos admins via mensagem direta no Telegram** (`notifications.py`). Use essa senha para fazer login no dashboard e troque-a imediatamente.

> **Nota**: a cada startup, todas as sessoes WebUI existentes sao invalidadas (`rotate_secret_key()`). Usuarios precisam fazer login novamente.

---

## Comandos do Bot Telegram

| Comando | Quem | Descricao |
|---------|------|-----------|
| `/start` | Todos | Mensagem de boas-vindas |
| `/help` | Todos | Lista comandos disponiveis (admin ve mais) |
| `/status` | Admin | Status do sistema (conexao, sessao ML, stats) |
| `/post` | Admin | Forca post de um link especifico |
| `/search <termo ou link>` | Todos | Busca ate 5 ofertas Shopee (LP do site, preview OG) |
| `/search --help` | Todos | Ajuda da busca (admin ve referencia ao search_admin) |
| `/search_admin [flags] <termo>` | Admin | Busca com filtros opcionais (`--sem-afiliado`, `--sem-filtros`, etc.) |
| `/search_admin --help` | Admin | Lista completa de flags |
| `/buscar_agora` | Admin | Executa busca automatica Shopee e publica na grade |
| *link Shopee/ML (sem comando)* | Todos | Converte link por `itemId` e gera LP (nao e `/search`) |

### Limitacoes do `/search`

O `/search` usa `productOfferV2(keyword)` da API de afiliados Shopee — **nao** e a busca do
site nem a navegacao por categoria do painel de afiliados.

| Fluxo | Comportamento |
|-------|----------------|
| **Link direto** no chat (sem comando) | Converte por `itemId`; funciona para a maioria dos produtos comissionaveis |
| **`/search` com termo** | Busca por keyword; ok para categorias genericas (eletronicos, casa, etc.) |
| **`/search` com link** | Deriva keyword do titulo e busca *similares* — pode retornar vazio mesmo quando o link converte |
| **Produtos +18 / bem-estar sexual** | Descoberta por termo costuma falhar (API retorna 0 ou itens irrelevantes); use link do painel de afiliados |

Flags do `/search_admin` aceitam `-`, `--` e `—` (o Telegram pode trocar `--` por travessao).

---

## Testes

```bash
python -m pytest tests/ -v
```

360 testes cobrindo (todos offline, sem rede real):

| Arquivo | # | O que testa |
|---------|---|-------------|
| `test_config.py` | 5 | Parsing de proxy_list |
| `test_db.py` | 40 | SQLite init, slugify, insert, publish gate, dedup 24h, migracoes |
| `test_bot_help.py` | 11 | Textos de /help e --help (incl. em dash Telegram) |
| `test_bot_search.py` | 19 | /search: flags admin, rank sem blocklist, keyword from link, persist LP |
| `test_offer_ranking.py` | 21 | Ranking: blocked, BR local, diversidade por grupo |
| `test_health.py` | 2 | Endpoint `/health` |
| `test_mercadolivre_adapter.py` | 75 | ML: HTTP fast path, createLink, captcha, shared-cart, degraded path |
| `test_ml_cli.py` | 11 | Menu ML CLI: builders argv, status, wizard mock |
| `test_ml_debug.py` | 12 | Helpers do script de diagnostico ML |
| `test_push_ml_session.py` | 17 | Validacao e comando SSH do push de sessao |
| `test_models.py` | 5 | DealData, desconto, SourceType |
| `test_router.py` | 10 | Domain matching, shared-cart, sync LP |
| `test_scheduler.py` | 5 | Pipeline scheduler: diversidade, BR, dedup, publish mock |
| `test_shopee.py` | 12 | Item ID, dominios, search_offers mock GraphQL |
| `test_site_kv.py` | 5 | Fetch/remove ofertas no KV do site |
| `test_site_sync.py` | 11 | POST /api/offers, publish gate |
| `test_telegram_bot.py` | 26 | Bot: preview, post, /search, /help, /buscar_agora, shared-cart |
| `test_url_resolver.py` | 18 | Limpeza de params, deteccao de afiliado, extracao de IDs |
| `test_web_admin.py` | 3 | Shutdown admin-only |
| `test_web_review.py` | 13 | Review/publish/delete ofertas pendentes |
| `test_web_site_offers.py` | 5 | Pagina de ofertas publicadas no site |
| `test_web_websocket.py` | 3 | WebSocket de logs admin-only |

> Config de warnings em `pyproject.toml` (`[tool.pytest.ini_options]`), que também centraliza os filtros.

### Estrategia de testes do ML adapter

Os testes do Mercado Livre rodam 100% offline usando mocks leves do Playwright:

- `_MockLocator` e `_MockPage` simulam a API async do Playwright (`.count()`, `.inner_text()`, `.get_attribute()`, `.click()`, `.goto()`, `.title()`)
- `patch("adapters.mercadolivre.ml_browser_page")` mocka o context manager do browser para testes de integracao do `get_deal_info`
- HTML fixtures em `tests/fixtures/` representam snapshots anonimizados de paginas reais do ML
- Nenhuma chamada de rede e feita -- tudo roda contra fixtures/mocks

---

## Estrategias de Afiliado

### Shopee

- **API oficial**: GraphQL endpoint `https://open-api.affiliate.shopee.com.br/graphql`
- **Query**: `productOfferV2` -> dados do produto + `offerLink` (ja e link afiliado curto)
- **Auth**: HMAC-SHA256 com `app_id`, `app_secret`, timestamp
- **Fallback**: `generateShortLink` mutation para gerar link curto a partir de URL original
- **Dominios suportados**: `shopee.com.br`, `shope.ee`, `br.shp.ee`, `s.shopee.com.br`

### Mercado Livre

- **Scraping**: Playwright Chromium headless async com anti-detect
- **Extracao**: Clica "Compartilhar" -> intercepta XHR -> captura `meli.la` short link
- **Sessao**: `data/ml_session.json` (Playwright storage_state)
- **Anti-detect**: `--disable-blink-features=AutomationControlled`, User-Agent real, `navigator.webdriver` override
- **Fallback**: template `{url}?matt_tool=...&matt_word=...`
- **Perfis de vendedor** (`/social/`): navega automaticamente para primeiro produto da lista
- **Sessao expirada**: detectada por `_is_on_login_page()` (URL patterns + form detection + titulo); admins sao notificados via Telegram com cooldown de 30min

---

## WebUI

- **URL**: `http://localhost:8000/`
- **Login**: 2 etapas -- username (admin check) -> senha. Se 1o acesso, senha e auto-gerada, exibida no terminal e enviada via Telegram aos admins.
- **Troca de senha**: obrigatoria no primeiro login (antes de qualquer outra acao)
- **Sessoes**: invalidadas a cada startup via `rotate_secret_key()`
- **Status cards**: HTMX polling (5s) -- Telegram, scraping jobs, sucessos, falhas, sessao ML
- **Logs**: WebSocket com auto-reconnect (3s), ultimos 20 logs + streaming live. **Admin-only**: usuarios regulares autenticados sao recusados (fecha com codigo 1008), pois os logs podem conter URLs de afiliado e detalhes de erro de scraping.
- **Shutdown**: botao "Desligar" -> SIGTERM no processo (admin only)

---

## Site publico (Cloudflare Pages Functions)

Site estatico de exibicao de ofertas, deployado como Cloudflare Pages. Independe do backend: le dados de um namespace **Cloudflare KV** (nao do SQLite).

### Rotas

| Rota | Pages Function | Comportamento |
|------|----------------|---------------|
| `GET /` | `functions/index.js` | Busca `offers:recent` do KV (fallback `/_data/offers-recent.json`) e renderiza grid responsivo |
| `GET /oferta/:slug` | `functions/oferta/[slug].js` | Busca `offer:<slug>` no KV e renderiza landing page com botao "Comprar agora" -> link de afiliado |

### Dev local

```bash
cd site
cp wrangler.example.toml wrangler.toml   # 1a vez (preencha os IDs reais do KV)
wrangler pages dev .                      # http://localhost:8788
```

Opcao 1 (dados de teste no KV local):
```bash
powershell -File scripts/seed-local.ps1   # injeta JSONs de teste no KV local
```

O `wrangler.toml` e **local** (gitignored): contem os IDs reais do seu namespace KV. NUNCA commite IDs reais -- use o `wrangler.example.toml` como modelo (placeholders `REPLACE_ME_*`). Obtenha os IDs com `wrangler kv namespace list` ou pelo dashboard Cloudflare.

### Deploy

Ver **`site/README.md`** (production branch, secrets, teste de API). Resumo:

```bash
cd site
wrangler pages deploy . --project-name <PAGES_PROJECT_NAME> --branch <PRODUCTION_BRANCH> --commit-dirty=true
```

Use a production branch do dashboard — deploy na branch errada só atualiza preview.

> **Status atual**: o site e o backend estão ligados via `POST /api/offers` (Tasks 8+9).
> Cada oferta persistida no SQLite é sincronizada ao KV automaticamente quando
> `SITE_SYNC_URL` e `SITE_SYNC_TOKEN` estão no `.env`. Ver `site/README.md` e
> `docs/DEPLOYMENT.md`. Auditoria tecnica recente: `docs/auditoria_28-08-2026/`.

---

## Notas Tecnicas

- **Ofertas**: persistidas em SQLite (`data/offers.db`) via SQLAlchemy. Tabela `offers` com slug unico, marketplace, titulo, preco (float), preco original, percentual de desconto, imagem, link de afiliado (`affiliate_url`), URL de origem do produto (`source_url`), source e timestamp. Insercao best-effort no pipeline do router (nao quebra o fluxo do bot se falhar).
- **Logs**: EventBus singleton com deque de 200 logs em memoria (tempo de execucao).
- **Proxy rotation**: implementada em `browser.py` com `itertools.cycle`, mas desativada por enquanto.
- **Playwright compartilhado**: singleton via context manager em `browser.py`. Toda a stack usa `playwright.async_api` (async_playwright + await) -- nenhum bloco sincrono no event loop.
- **GraphQL Int64**: variaveis devem ser passadas como string, nao int (bug documentado).
- **meli.la redirects**: resolvidos via GET (nao HEAD) para evitar bloqueio.
- **Price parsing**: `meta[itemprop='price']` + DOM fallback, suporta formato brasileiro (virgula decimal, ponto de milhar).
- **ACL dupla**: Telegram (`telegram_admin_usernames`) e WebUI (`webui_admin_usernames`) sao sistemas de auth independentes.
- **Primeiro login**: usuario admin e criado no POST /login (username-only) com senha auto-gerada; `.password_flags` controla se precisa trocar.
