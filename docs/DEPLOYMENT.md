# Deploy — Offer Tracker

## Backend: TV box Android (X96 Mini) rodando Armbian + Docker

- Hardware: X96 Mini (Amlogic S905W, 2GB RAM, 16GB eMMC). Fonte de 5V (consumo mínimo,
  adequado pra rodar 24/7).
- SO: Armbian instalado direto na eMMC interna (não SD Card — mais rápido e confiável).
  Chegou a ter um EmuELEC anterior que travava o boot por SD; resolvido com StockROM +
  reinstalação.
- Swap: 4GB configurado (necessário dado só 2GB de RAM física).
- Uso de RAM em idle: ~260MB / 1.75GB disponível — folga confortável mesmo com o app
  rodando (estimativa de footprint do backend: ~150-250MB, sendo o Chromium/Playwright o
  maior consumidor).
- Acesso: SSH direto na rede local, e via Tailscale de qualquer lugar.

## Docker

- `Dockerfile` na raiz: Python 3.11-slim + `playwright install --with-deps chromium`
  (funciona em ARM64, já validado em produção).
- `docker-compose.yml`: `restart: unless-stopped` (sobe sozinho no boot), volume
  `./data:/app/data` (persiste SQLite, sessão ML, etc fora do container),
  **`shm_size: "512mb"` é obrigatório** — sem isso o Chromium crasha silenciosamente
  (limite padrão do Docker de 64MB é insuficiente).
- `.dockerignore` exclui segredos e dados gerados em runtime da imagem.

### Peculiaridade da sessão do Mercado Livre

O Playwright precisa de uma sessão logada (`data/ml_session.json`) pra funcionar. Rodar
`scripts/ml_login.py` direto no servidor headless NÃO funciona (precisa abrir uma janela
de browser pra login manual). Solução usada: gerar a sessão localmente/desktop, e copiar o
arquivo `ml_session.json` manualmente pra `data/` no servidor (via IDE conectada por SSH,
ou `scp`). A sessão expira periodicamente — quando expirar, o admin recebe notificação via
Telegram (ver `core/captcha_gate.py`/`_handle_expired_session` em
`adapters/mercadolivre.py`) e precisa repetir esse processo.

## Rede: Tailscale

Instalado direto no host (Armbian), não dentro do container — mais simples. Dá ao TV box
um IP fixo tipo `100.x.x.x` acessível de qualquer lugar autenticado na mesma tailnet, sem
abrir porta no roteador. É o mecanismo de acesso remoto ao dashboard (que, por decisão de
projeto, fica só em rede local/Tailscale — nunca exposto à internet pública diretamente).

## Site: Cloudflare Pages + Functions + KV

- Deploy separado do backend, feito via `wrangler` (não depende de GitHub — pode ser
  deployado direto da CLI). Guia operacional: **`site/README.md`**.
- Namespace de KV configurado (`OFFERS_KV`), binding em `site/wrangler.toml` (gitignored;
  modelo versionado: `site/wrangler.example.toml` com placeholders).
- Domínio: subdomínio `*.pages.dev` (ou custom domain no dashboard).

### Production vs Preview (crítico)

Cloudflare Pages mantém **production** e **preview** separados. A URL pública
(`https://<projeto>.pages.dev`) só atualiza quando o deploy entra em **Production**.

- A **production branch** é configurada no dashboard (Settings → Builds & deployments).
  Pode ser `main`, `production`, ou outro — **confira no painel**, não assuma.
- `wrangler pages deploy` com `--branch <nome>`: se o nome bate com a production branch,
  o deploy vai a production; caso contrário, vira **preview** (URL com hash).
- Preview pode ter Cloudflare Access — curl sem login falha com 302.
- Backend homelab e testes manuais de `POST /api/offers` devem usar a URL de **production**.

Exemplo (substitua placeholders; nunca commite nome real + secrets):

```bash
cd site
wrangler pages deploy . \
  --project-name <PAGES_PROJECT_NAME> \
  --branch <PRODUCTION_BRANCH> \
  --commit-dirty=true
```

Secret `SYNC_API_TOKEN`: `wrangler pages secret put SYNC_API_TOKEN` (valor interativo;
não versionar). Backend homelab: mesmo valor em `SITE_SYNC_TOKEN` no `.env` (ver
`docs/DEPLOYMENT.md`).

### Aviso wrangler “uncommitted changes”

Wrangler detecta alterações git não commitadas no working tree. O deploy usa o disco
local; o aviso só indica que não há commit correspondente. `--commit-dirty=true` silencia
o aviso sem alterar o payload enviado.

## Git / GitHub

- Repositório **Offer-Tracker**, **sempre privado** até o momento (nunca foi
  público — importante saber isso antes de decidir se credenciais antigas precisam ser
  rotacionadas).
- Passou por um `git filter-repo` + force-push pra purgar identificadores pessoais
  (usuário/canal do Telegram) do histórico antes de eventualmente tornar público. Ver
  `DECISIONS.md` pro contexto completo desse evento.

## Migração de schema (SQLite `offers`)

A tabela `offers` foi padronizada na Task 7.2 (`affiliate_url`, `source_url`,
`original_price`, `discount_percent`, `price` como REAL). Bancos criados **antes** dessa
task têm schema legado (`affiliate_link`, `price` como texto, colunas faltando).

### O que o startup faz automaticamente

Logo após `init_db()`, `check_schema_compatibility()` em `core/db.py` inspeciona o schema:

1. **Schema atual** — log INFO no EventBus; nada mais.
2. **Schema legado pré-Task 7.2 com menos de 20 linhas** — tratado como dado de teste/desenvolvimento:
   - Backup automático: `data/offers.db.bak-<timestamp>`
   - Drop da tabela `offers` + recriação com schema novo
   - Log WARNING no EventBus e no processo
3. **Colunas `published_to_site` / `published_at` faltando (Task 10-1)** — migração
   automática via `ALTER TABLE` **sempre** (preserva todas as linhas; backup antes).
4. **Schema legado pré-7.2 com 20 ou mais linhas** — tratado como dado potencialmente real:
   - Backup automático (mesmo padrão de nome)
   - Log ERROR no EventBus
   - Tentativa de notificação Telegram aos admins (se o bot já estiver inicializado;
     no startup normal falha **antes** do bot — ver logs do container)
   - **Startup abortado** com `LegacySchemaMigrationRequiredError` (processo não continua
     “funcionando” com inserts silenciosamente falhando)

O limiar de 20 linhas está definido em `LEGACY_SCHEMA_ROW_THRESHOLD` (`core/db.py`).

### Migração manual (caso com muitas linhas)

1. Confirmar backup criado pelo startup: `ls -la data/offers.db.bak-*`
2. Inspecionar schema legado:
   ```bash
   sqlite3 data/offers.db "PRAGMA table_info(offers);"
   ```
3. **Opção A — SQLite 3.25+** (`RENAME COLUMN` disponível):
   ```bash
   sqlite3 data/offers.db "
   ALTER TABLE offers RENAME COLUMN affiliate_link TO affiliate_url;
   ALTER TABLE offers ADD COLUMN source_url TEXT;
   ALTER TABLE offers ADD COLUMN original_price REAL;
   ALTER TABLE offers ADD COLUMN discount_percent REAL;
   "
   ```
   Se `price` era TEXT, migrar valores numéricos (exemplo com tabela temporária):
   ```bash
   sqlite3 data/offers.db "
   CREATE TABLE offers_new (
     id INTEGER PRIMARY KEY AUTOINCREMENT,
     slug TEXT NOT NULL UNIQUE,
     marketplace TEXT NOT NULL,
     title TEXT NOT NULL,
     price REAL NOT NULL,
     original_price REAL,
     discount_percent REAL,
     image_url TEXT,
     affiliate_url TEXT,
     source_url TEXT,
     source TEXT NOT NULL,
     created_at DATETIME
   );
   INSERT INTO offers_new (
     id, slug, marketplace, title, price, image_url, affiliate_url, source, created_at
   )
   SELECT
     id, slug, marketplace, title,
     CAST(REPLACE(price, ',', '.') AS REAL),
     image_url, affiliate_link, source, created_at
   FROM offers;
   DROP TABLE offers;
   ALTER TABLE offers_new RENAME TO offers;
   "
   ```
4. **Opção B — dados de teste** (sem valor real): restaurar backup se necessário, depois
   `rm data/offers.db` e reiniciar o container (`init_db` recria vazio).
5. Validar:
   ```bash
   sqlite3 data/offers.db "PRAGMA table_info(offers);"
   sqlite3 data/offers.db "SELECT COUNT(*) FROM offers;"
   ```
6. Reiniciar: `docker compose up -d`

Ver contrato completo em `docs/DATA_SCHEMA.md`.

