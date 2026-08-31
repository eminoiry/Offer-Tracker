# Configuração e Variáveis de Ambiente

Conferência: `docs/DEPLOYMENT.md`, `.env.example`, `config.py`.

## Alinhamento `.env.example` ↔ `config.py`

**Status: OK** (confirmado na task T3).

| Variável `.env` | Campo `Settings` | Default | Documentada |
|---|---|---|---|
| `APP_NAME` | `app_name` | `"Offer Tracker"` | Sim |
| `DEBUG` | `debug` | `False` | Sim |
| `HOST` | `host` | `"0.0.0.0"` | Sim |
| `PORT` | `port` | `8000` | Sim |
| `DB_PATH` | `db_path` | `data/offers.db` | Sim |
| `TELEGRAM_BOT_TOKEN` | `telegram_bot_token` | `SecretStr("")` | Sim |
| `TELEGRAM_DEALS_CHANNEL_ID` | `telegram_deals_channel_id` | `""` | Sim |
| `TELEGRAM_ADMIN_USERNAMES` | `telegram_admin_usernames` | `[]` | Sim |
| `SHOPEE_APP_ID` | `shopee_app_id` | `""` | Sim |
| `SHOPEE_APP_SECRET` | `shopee_app_secret` | `SecretStr("")` | Sim |
| `MERCADOLIVRE_SESSION_PATH` | `mercadolivre_session_path` | `data/ml_session.json` | Sim |
| `MERCADOLIVRE_AFFILIATE_TAG` | `mercadolivre_affiliate_tag` | `""` | Sim |
| `MERCADOLIVRE_AFFILIATE_PARAM` | `mercadolivre_affiliate_param` | `matt_tool` | Sim |
| `MERCADOLIVRE_AFFILIATE_TEMPLATE` | `mercadolivre_affiliate_template` | `{url}` | Sim |
| `PLAYWRIGHT_HEADLESS` | `playwright_headless` | `True` | Sim |
| `SCRAPER_TIMEOUT_MS` | `scraper_timeout_ms` | `30000` | Sim |
| `SCRAPER_PROXIES` | `scraper_proxies` | `""` | Sim |
| `WEBUI_ADMIN_USERNAMES` | `webui_admin_usernames` | `[]` | Sim |
| `WEBUI_USERS_PATH` | `webui_users_path` | `data/webui_users.txt` | Sim |
| `SECRET_KEY_PATH` | `secret_key_path` | `data/.secret_key` | Sim |

## Variáveis usadas no código mas ainda não em `config.py`

Planejadas em tasks futuras — **não é bug atual**:

| Variável planejada | Task | Uso |
|---|---|---|
| `SITE_SYNC_URL` | Task 9 | URL do `POST /api/offers` |
| `SITE_SYNC_TOKEN` | Task 9 | Bearer token sync |
| `SITE_BASE_URL` | Task 10 | URL pública `/oferta/<slug>` no Telegram |

Cloudflare side: `SYNC_API_TOKEN` em Pages Functions (Task 8) — não é variável do backend Python.

## Secrets e gitignore

Verificado:

- `.env` → gitignored (`.gitignore:10`)
- `data/` → gitignored inteiro (`.gitignore:13`) — cobre:
  - `offers.db`
  - `ml_session.json`
  - `.secret_key`
  - `webui_users.txt`
  - `.password_flags`
- `site/wrangler.toml` → gitignored; exemplo em `site/wrangler.example.toml`
- `site/.dev.vars` → gitignored

`git check-ignore -v .env` confirma regra ativa. `git ls-files .env data/` → vazio (não rastreados).

## `.dockerignore`

Exclui `.env`, `data/`, `site/node_modules/`, `AUDIT_REPORT.md`. Imagem não carrega segredos do host.

## `pydantic-settings` behavior

- `env_file=".env"` em `Settings`
- `extra="ignore"` — variáveis extras no `.env` não quebram startup
- `SecretStr` para `telegram_bot_token`, `shopee_app_secret`
- `proxy_list` property parseia `SCRAPER_PROXIES` comma-separated

## Secrets no código versionado

**Nenhum secret real encontrado** em arquivos commitados.

Arquivos sensíveis existem localmente (`.env` no workspace) mas estão gitignored — comportamento esperado de dev.

## Gaps de documentação de config

1. `DEPLOYMENT.md` não menciona que `PORT` no `.env` **não afeta** Docker CMD atual.
2. Tasks 9/10 documentam variáveis que ainda não existem em `config.py` — OK como planejamento, mas `.env.example` ainda não as lista (adicionar quando implementar).
3. `README.md` tabela de config é extensa e alinhada — referência válida.

## Recomendações (não executadas)

1. Ao implementar Task 9: adicionar `SITE_SYNC_*` em `config.py` + `.env.example` no mesmo commit.
2. Ao corrigir Dockerfile: documentar que Docker usa CMD fixo ou passar `PORT` via env no CMD.
3. Manter disciplina T3: qualquer novo campo em `Settings` → `.env.example` no mesmo PR.
