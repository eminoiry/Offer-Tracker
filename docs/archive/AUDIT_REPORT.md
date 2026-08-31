> **Documento desatualizado (arquivado).** Auditoria de 2026-08-24; muitas recomendações
> já foram implementadas ou substituídas. Para o estado atual do projeto, use
> `docs/auditoria_28-08-2026/` (Parte 1 e Parte 2) e `docs/AUDITORIA_PERSONALIZADA.md`.

# AUDIT_REPORT.md — Auditoria Completa do Offer Tracker

Data da auditoria: 2026-08-24
Auditor: big-pickle (código-fonte inteiro lido e analisado)

---

## 1. Mapa real da arquitetura

### Backend (Python — roda localmente)

| Arquivo | Responsabilidade real |
|---|---|
| `main.py` (105 linhas) | Entrypoint FastAPI. Lifespan: inicia bot Telegram, registra adapters, fecha browser no shutdown. Cria a app com `create_app()`. |
| `config.py` (60 linhas) | `Settings` via pydantic-settings lendo `.env`. Lista de campos: Telegram, Shopee API, ML scraper, Playwright, WebUI auth. `@lru_cache` em `get_settings()`. |
| `core/models.py` (43 linhas) | `DealData` (Pydantic BaseModel) — modelo de domínio. `SourceType` enum. `compute_discount` auto-calcula desconto. |
| `core/router.py` (55 linhas) | `AffiliateRouter` — resolve redirect → limpa params → encontra adapter → `adapter.resolve()` → `insert_offer()` no SQLite. Ponte entre bot e adapters. |
| `core/db.py` (150 linhas) | SQLAlchemy + SQLite. Tabela `offers`. CRUD: `insert_offer`, `get_offer_by_slug`, `get_recent_offers`. Geração de slug com MD5. |
| `core/monitor.py` (87 linhas) | `EventBus` + `MonitorState`. Logs em `deque(maxlen=200)`. Pub/sub in-memory para WebSocket do dashboard. Singleton global `event_bus`. |
| `adapters/base.py` (33 linhas) | ABC: `can_handle`, `get_deal_info`, `generate_affiliate_link`, `resolve` (template method). Helper `_domain_matches`. |
| `adapters/shopee.py` (164 linhas) | API GraphQL Shopee. Auth HMAC-SHA256. Query `productOfferV2`, mutation `generateShortLink`. Fallback sem credenciais. |
| `adapters/mercadolivre.py` (456 linhas) | Maior módulo. Playwright scraper: navega página, extrai título/preço/imagem do DOM, intercepta API de afiliado para pegar `meli.la`, detecta login expirado, navega `/social/` seller profiles. |
| `adapters/browser.py` (92 linhas) | Singleton Playwright Chromium. `ml_browser_page()` context manager cria BrowserContext por operação (com sessão ML e proxy), fecha ao final. Round-robin de proxies. |
| `adapters/url_resolver.py` (158 linhas) | Seguir redirects HTTP (httpx), limpar params de afiliado, detectar links de afiliado, extrair item IDs (Shopee/ML) via regex. |
| `bot/telegram_bot.py` (162 linhas) | Bot python-telegram-bot. Comandos: `/start`, `/status` (admin), `/post` (admin). Mensagens com URL → `_process_url` → `router.resolve()`. Publica no canal com foto + botão inline. |
| `web/routes.py` (392 linhas) | Dashboard FastAPI. Login de 2 etapas, change-password, dashboard com HTMX, WebSocket de logs, `/api/status`, `/api/shutdown`. |
| `web/auth.py` (176 linhas) | Auth file-based: bcrypt + itsdangerous. Sessões assinadas, flags de senha default/changed, `rotate_secret_key()` no startup. |
| `notifications.py` (51 linhas) | Wrapper fire-and-forget para enviar mensagens Telegram aos admins. |
| `scripts/ml_login.py` (65 linhas) | CLI interativo: abre browser visível pra login ML, salva `storage_state` em `data/ml_session.json`. |

**Conexões entre módulos:**
- `bot` → `core/router.py` (via `router.resolve(url)`)
- `core/router.py` → `adapters/*` (via `find_adapter` + `adapter.resolve`)
- `core/router.py` → `core/db.py` (via `insert_offer`)
- `web/routes.py` → `core/monitor.py` (via `event_bus`) e `web/auth.py`
- `main.py` → tudo (orchestration)
- `notifications.py` ← `adapters/mercadolivre.py` (session expiry) e `main.py` (init)

### Site (Cloudflare Pages Functions — JavaScript)

| Rota | Arquivo | O que faz |
|---|---|---|
| `GET /` | `functions/index.js` (83 linhas) | Busca `offers:recent` do KV (ou fallback `/_data/offers-recent.json`). Renderiza grid responsivo com cards. |
| `GET /oferta/:slug` | `functions/oferta/[slug].js` (108 linhas) | Busca `offer:<slug>` do KV (ou fallback `/_data/offer/<slug>.json`). Renderiza landing page com botão "Comprar agora" → link de afiliado. |
| — | `functions/_shared/render.js` (185 linhas) | `escapeHTML`, `formatPrice`, `marketplaceLabel`, `formatDate`, `htmlPage` (wrapper HTML), CSS inline completo. |
| — | `functions/_shared/kv.js` (58 linhas) | Helper de leitura: tenta KV primeiro, fallback para arquivo estático em `/_data/`. |

### Onde os dois sistemas se conectam HOJE

**Não se conectam.** O backend grava no SQLite (`data/offers.db`). O site lê do Cloudflare KV. Não existe nenhum endpoint de escrita, cron job, ou sincronização entre eles.

### Onde DEVERIAM se conectar

O design pretendido é:
1. Bot recebe link → backend resolve → grava no SQLite
2. Backend dispara sync para Cloudflare KV (via `POST /api/offers` ou API propia do Cloudflare Pages)
3. Site público lê do KV e renderiza

A **Task 8** (endpoint de escrita) é o elo faltante. Até lá, os dois sistemas são ilhas.

---

## 2. Qualidade de código — Backend (Python)

### Duplicação e código morto

1. **`adapters/mercadolivre.py:365-376` — `except` duplicado irrecuperável.** O método `_navigate_to_first_product` tem DOIS blocos `except Exception as exc` consecutivos (linhas 365-370 e 371-376). O segundo é unreachable dead code — copiado por engano de `_follow_affiliate_redirect`. Isso é um bug silencioso: se a exceção do primeiro catch for re-levantada pelo log, o segundo `except` nunca será atingido.

2. **`web/routes.py:377` — import de `playwright.sync_api` como teste de disponibilidade.** A função `_safe_settings` faz `import playwright.sync_api` só pra checar se Playwright está instalado. Mas todo o stack é async. O teste de disponibilidade deveria ser `import playwright.async_api` ou, melhor, checar se o módulo `playwright` existe sem importar um submódulo específico.

3. **`web/routes.py:109-110` — import de funções privadas de outro módulo.** `from web.auth import _load_password_flags, _save_password_flags` — importa funções com prefixo `_` de outro módulo dentro de um handler HTTP. Essas funções não são "privadas" de verdade, mas o padrão `_` indica que não são API pública. Se `auth.py` mudar sua interface, esse código quebra silenciosamente.

4. **`config.py:37-39` — campos `mercadolivre_affiliate_template`, `mercadolivre_affiliate_tag`, `mercadolivre_affiliate_param`** ainda existem. O relatório anterior diz que `mercadolivre_affiliate_template` foi removido do config, mas ele ainda está lá na linha 37. A configuração de afiliados do ML parece estar em dois lugares: o adapter gera links via interceptação de API, e o fallback usa esses campos de config. A confusão de responsabilidade persiste.

### Tratamento de erro inconsistente

5. **`core/db.py:97-98` e `core/db.py:120-121` — `except Exception: return None` silencioso.** Tanto `insert_offer` quanto `get_offer_by_slug` engolem qualquer exceção (incluindo `OperationalError`, `IntegrityError`, `ProgrammingError`) e retornam `None`. Isso esconde bugs de schema, corrupção de banco, e erros de conexão. Não há log, não há re-raise. O chamador (`router.py:42`) verifica `if row_id is not None` mas não sabe se deu certo ou se o banco está corrompido.

6. **`core/db.py:149-150` — mesmo padrão em `get_recent_offers`.** `except Exception: return []` engole tudo.

7. **`adapters/url_resolver.py:92` — `level="warning"` em vez de `level=LogLevel.WARNING`.** O parâmetro `level` aceita string, mas todos os outros módulos usam `LogLevel.WARNING` (o enum). Isso funciona porque o `EventBus.log` aceita string, mas é inconsistente com o resto do código.

8. **`adapters/mercadolivre.py:204-217` — `import notifications` dentro do `try`.** O import tardio de `notifications` dentro de `_handle_expired_session` é pra evitar circular import, mas está dentro de um `try/except Exception` que engole falhas de notificação. Se o import falhar por qualquer motivo, o admin nunca sabe que a sessão expirou.

9. **`notifications.py:48-51` — `except RuntimeError: pass`.** Se não houver event loop rodando, a notificação é silenciosamente descartada. Não há log nem fallback.

### Nomenclatura e padrões inconsistentes

10. **Campo `affiliate_link` (SQLite) vs `affiliate_url` (DealData, KV).** O modelo de domínio usa `affiliate_url`, a tabela SQLite usa `affiliate_link`, os seed data do site usam `affiliate_url`. Quando chegar a Task 8, isso vai causar confusão.

11. **`core/router.py` é síncrono mas chama métodos `async`.** O método `resolve` é `async` e usa `await`, mas `find_adapter` e `insert_offer` são síncronos. Funciona, mas a separação sync/async é inconsistente — `insert_offer` poderia ser async pra não bloquear o event loop.

12. **Module-level singletons sem proteção contra re-entrada.** `db.py` usa `_engine = None` + `_get_engine()` sem lock. Em teoria, múltiplas threads (uvicorn com workers) poderiam criar engines duplicadas. Na prática, uvicorn em modo single-worker não tem problema, mas não está documentado como restrição.

---

## 3. Qualidade de código — Site (JavaScript/Cloudflare)

### Código morto e workarounds

1. **`site/index.html` — redirect placeholder desnecessário.** Este arquivo redireciona para `/` via `window.location.replace("/")`. Mas o Pages Function `functions/index.js` já responde a `GET /`. Este arquivo é servido como estático e CRIA UM LOOP POTENCIAL: o browser carrega `/`, recebe `index.html` (porque funções e assets estáticos coexistem), que redireciona para `/` de novo. Na prática o Pages Functions provavelmente tem prioridade sobre assets estáticos para rotas que têm função, mas é um confusion point.

2. **`functions/_shared/kv.js:24-31` — fallback `fetch()` pode causar loop infinito em produção.** O fallback faz `fetch(new URL("/_data/offers-recent.json", request.url))`. Em Cloudflare Pages, isso faz a função chamar a si mesma (ou o asset estático). Se o KV estiver configurado mas vazio, e o arquivo `/_data/offers-recent.json` não existir em produção (está no `.gitignore`), o fallback retorna 404 silenciosamente — ok. Mas se por alguma razão o fetch retornar a própria página HTML (fallback do Pages), `resp.json()` vai jogar exceção e cair no catch silencioso. Funciona, mas é frágil.

3. **`public/_data/` está no `.gitignore` — dados de seed nunca vão para produção.** Isso é intencional (só pra dev local), mas significa que em produção, o fallback estático NUNCA vai retornar dados. Se o KV falhar ou não estiver bindado, o site mostrará sempre "Nenhuma oferta ainda". Não há fallback para "modo degradado".

### XSS / Escape de HTML

4. **`escapeHTML` é aplicado consistentemente em TODOS os locais de interpolação de dados externos.** Verificação completa:
   - `index.js:61-67` — `slug`, `title`, `image_url`, `mkt` — todos escapados ✅
   - `[slug].js:39-43` — `title`, `mkt`, `affiliate` — todos escapados ✅
   - `render.js:75` — `title` no `<title>` do HTML — escapado ✅
   - `formatPrice` retorna string numérica formatada (sem risco) ✅
   - `marketplaceLabel` retorna valor de mapa lookup — mas o fallback `map[slug] || slug` poderia retornar string arbitrária, e é escapado com `escapeHTML(mkt)` ✅

   **Conclusão: Não há vulnerabilidade de XSS identificada.** O escape é robusto (cobre `&`, `<`, `>`, `"`, `'`).

5. **`[slug].js:43` — `affiliate_url || affiliate_link || "#"`** aceita ambos os nomes de campo. Isso é uma defesa pragmática, não um bug, mas torna explícita a inconsistência de nomenclatura entre backend e site.

### Divergências de formato de dados (CRÍTICO pra Task 8)

6. **Campo `price`: SQLite armazena como `String` (coluna `String`, linha 28 de `db.py`).** A query `get_recent_offers` converte com `float(o.price)`. O site espera número. O seed data tem `"price": 189.99` (número). **Mas:** se o backend gravar no KV sem converter, e vier `"price": "189.99"` (string), o `formatPrice` do site vai funcionar (faz `Number(value)`), mas a lógica de sort por `created_at` pode falhar silenciosamente.

7. **Campo `affiliate_link` vs `affiliate_url`:**
   - `DealData` (modelo de domínio): `affiliate_url`
   - SQLite coluna: `affiliate_link`
   - DB query dict: `affiliate_link`
   - KV seed data: `affiliate_url`
   - Site `[slug].js:43`: lê `offer.affiliate_url || offer.affiliate_link`
   
   **Divergência confirmada.** O endpoint de escrita (Task 8) vai precisar mapear `affiliate_link` → `affiliate_url` ou padronizar.

8. **Campo `source_url`: existe no KV seed data mas NÃO existe no resultado de `get_recent_offers()` nem `get_offer_by_slug()` em `db.py`.** A tabela SQLite não tem coluna `source_url` — o campo `source` (linha 31 de `db.py`) armazena string como "bot" ou "scheduler", não a URL de origem. **Campo ausente: `source_url` será `undefined` no KV se o backend gravar direto das queries atuais.**

9. **Campo `source`: existe no SQLite como "bot"/"scheduler", mas não existe no KV seed data.** O site não usa esse campo, então não é um problema pra visualização, mas é perda de dados.

10. **Campo `id` (SQLite row ID): existe nas queries do backend mas não no KV seed data.** O site usa `slug` como identificador, não `id`. Correto — o `id` interno do SQLite não deveria vazar pro público.

11. **Campo `original_price` e `discount_percent`: existem no `DealData` mas não na tabela SQLite.** A tabela `offers` não tem essas colunas. Se o endpoint de escrita gravar direto do DealData, esses dados serão perdidos. Se gravar do SQLite, nunca existiram.

12. **Formato de data:** SQLite retorna `isoformat()` (ex: `2026-08-24T13:00:00+00:00`), seed data usa `2026-08-24T13:00:00Z`. O `formatDate` do site faz `new Date(iso).toLocaleDateString("pt-BR")` — ambos os formatos funcionam. **OK.**

---

## 4. Segurança

### Backend — Reavaliação das Tasks 1-3

13. **Senha padrão / primeiro login (Task 2) — INTEGRA.** O fluxo de 2 etapas no login funciona assim:
    - Usuário envia username → se não existe no `webui_users.txt`, cria com senha aleatória e force redirect pra `/change-password`.
    - `_load_password_flags` rastreia `default`/`changed`.
    - `_PASSWD_CHANGE_EXEMPT` bloqueia acesso a rotas protegidas até trocar a senha.
    - `rotate_secret_key()` no startup invalida todas as sessões antigas.
    
    **Único ponto fraco:** `routes.py:119-125` imprime a senha gerada no `print()` do terminal. Se alguém tiver acesso ao log do servidor, vê a senha. Em produção, isso deveria ser notificado via Telegram em vez de print.

14. **Shutdown admin-only (Task 3) — INTEGRA.** `_require_admin()` verifica `webui_admin_usernames`. Teste em `test_web_admin.py` valida os 3 cenários (admin, regular user, unauthenticated). OK.

15. **Sessão ML proteção (Task 3) — INTEGRA.** `os.chmod(0o600)` em `ml_login.py:55`. `storage_state` path configurável. Session expiry detection com cooldown de 30 min e notificação Telegram.

16. **WebSocket sem autorização adequada.** `routes.py:319-345` — O WebSocket verifica a session cookie e rejeita se for `default_password`, mas NÃO verifica se o usuário é admin. Um usuário regular que logou (e trocou a senha) pode conectar ao WebSocket de logs. Os logs contêm informações de debug (URLs de afiliado, erros de scraping) que podem ser sensíveis.

### Site público

17. **Nenhuma informação sensível exposta.** O site só lê do KV e renderiza: título, preço, imagem, slug, marketplace, datas. Não expõe tokens, IDs internos, ou paths de sistema.

18. **`/_data/*` paths não expostos.** O fallback estático está no `.gitignore` e não é deployado. Em produção, `/_data/offers-recent.json` retorna 404. Não há informação vazando por aí.

### Segurança por obscuridade

19. **Dashboard admin NÃO depende de obscuridade.** O WebUI do backend (FastAPI) roda em `0.0.0.0:8000` e é protegido por autenticação bcrypt + sessão assinada. Não é "escondido" — é protegido por auth. Isso é correto.

20. **O site público não tem painel admin.** Não há rota admin no site Cloudflare Pages. Toda adminstração é feita pelo backend local.

---

## 5. Estimativa de custo de recursos (RAM/CPU) do backend

### Playwright/Chromium — O maior consumidor

21. **Browser fica aberto persistentemente.** `adapters/browser.py:14` mantém `_browser: Browser | None` como global. Uma vez inicializado (primeira operação ML), o Chromium roda até o shutdown da aplicação (`close_browser()` em `main.py:81`).

22. **Cada operação ML cria um BrowserContext novo (não um browser novo).** `browser.py:71` faz `browser.new_context(...)`. Um BrowserContext consome ~10-30MB RAM. O browser Chromium em si consome ~80-150MB em idle (headless).

23. **Contextos são criados e destruídos por operação.** O `ml_browser_page` context manager (linhas 53-82) faz `yield page, context` e depois `page.close(); context.close()`. Não há vazamento de contexts — cada operação limpa após si.

24. **Em operação simultânea, há UM browser com N contexts.** Se 3 requests ML acontecerem ao mesmo tempo, há 1 Chromium + 3 contexts (~80MB + 3×20MB = ~140MB). Na prática, o bot processa sequencialmente (cada mensagem é resolvida antes da próxima), então normalmente há 0-1 context ativo.

25. **Estimativa total para Playwright:** ~80-150MB RAM em idle, ~100-200MB durante operação ML. Isso é o componente mais pesado.

### FastAPI + Uvicorn

26. **Leve.** FastAPI em si consome ~15-30MB. Uvicorn com 1 worker. SemNenhum cache em memória com tamanho ilimitado.

### SQLite

27. **In-process, sem servidor separado.** `data/offers.db` — zero overhead de processo. A biblioteca SQLAlchemy adiciona ~5-10MB. Operações de INSERT/SELECT são rápidas pra volumes pequenos.

### Telegram Bot (python-telegram-bot)

28. **Polling mode.** `application.updater.start_polling()` — consome ~10-20MB. Faz HTTP long-polling pro servidor Telegram. CPU negligible.

### MonitorState / EventBus

29. **`deque(maxlen=200)`** — limite configurado, não cresce indefinidamente. ~200 objetos `LogEvent` em memória, negligible.

### Resumo para TV Box Android (2GB RAM, ARM)

| Componente | RAM estimada | Notas |
|---|---|---|
| Chromium (Playwright headless) | 80-150 MB | Maior consumidor. Pode ser problemático com apps Android rodando ao mesmo tempo. |
| FastAPI + Uvicorn | 15-30 MB | Leve. |
| Telegram bot polling | 10-20 MB | Leve. |
| SQLite (SQLAlchemy) | 5-10 MB | In-process. |
| Python runtime + libs | 30-50 MB | Base. |
| **Total estimado** | **~150-250 MB** | **Cabível em 2GB, mas apertado.** |

**Recomendação:** Em 2GB RAM, o Chromium é o gargalo. Se o usuário não precisa do scraper ML em tempo real (só posta links do bot), pode desligar Playwright quando não precisa. Se precisar de scraping constante, 2GB vai ser suficiente mas não sobra margem pra outras coisas.

---

## 6. Consistência do fluxo de dados ponta a ponta

### Caminho atual: "alguém manda link no bot"

```
1. Usuário envia URL no Telegram
   └→ telegram_bot.py:handle_message (linha 83)
   
2. Bot extrai URL do texto
   └→ telegram_bot.py:_process_url (linha 90)

3. Router resolve a URL
   └→ router.py:resolve (linha 22)
   ├→ url_resolver.resolve_redirect() — segue redirects HTTP
   ├→ url_resolver.clean_affiliate_params() — limpa tracking params
   ├→ router.find_adapter() — encontra Shopee ou ML adapter
   └→ adapter.resolve()
       ├→ adapter.get_deal_info() — busca dados do produto
       └→ adapter.generate_affiliate_link() — gera link de afiliado

4. Bot formata e envia pro canal
   └→ telegram_bot.py:post_deal (linha 112)

5. Router grava no SQLite
   └→ core/router.py:insert_offer (linha 42)
   └→ core/db.py:insert_offer (linha 76)
```

**Aqui o fluxo para.** A oferta está no SQLite. Nada mais acontece.

### Caminho que NÃO EXISTE: SQLite → Cloudflare KV → Site público

```
❌ NÃO EXISTE: Leitura do SQLite + escrita no Cloudflare KV
❌ NÃO EXISTE: Endpoint POST /api/offers no backend
❌ NÃO EXISTE: Script de sync SQLite → KV
❌ NÃO EXISTE: Cron job que popula o KV
```

### Formatos de dados — Mapeamento exato

| Campo | `DealData` | SQLite coluna | SQLite query dict | KV seed data | Site `[slug].js` lê |
|---|---|---|---|---|---|
| `slug` | — (gerado depois) | `slug` (Text) | `slug` | `slug` | `context.params.slug` |
| `title` | `title: str` | `title` (Text) | `title` | `title` | `offer.title` |
| `price` | `price: float` | `price` (String!) | `float(price)` | `price: 189.99` | `formatPrice(offer.price)` |
| `image_url` | `image_url: str\|None` | `image_url` (Text) | `image_url` | `image_url` | `offer.image_url` |
| `affiliate_url` | `affiliate_url: str` | **`affiliate_link` (Text)** | **`affiliate_link`** | **`affiliate_url`** | `offer.affiliate_url \|\| offer.affiliate_link` |
| `source_url` | `source_url: str` | **NÃO EXISTE** | **NÃO RETORNA** | `source_url` | Não usado |
| `marketplace` | `marketplace: str` | `marketplace` (Text) | `marketplace` | `marketplace` | `offer.marketplace` |
| `source_type` | `source_type: SourceType` | **NÃO EXISTE** | **NÃO RETORNA** | — | — |
| `source` | — | `source` (Text) | `source` | — | — |
| `original_price` | `original_price: float\|None` | **NÃO EXISTE** | **NÃO RETORNA** | — | — |
| `discount_percent` | `discount_percent: float\|None` | **NÃO EXISTE** | **NÃO RETORNA** | — | — |
| `needs_manual_review` | `needs_manual_review: bool` | **NÃO EXISTE** | **NÃO RETORNA** | — | — |
| `created_at` | — | `created_at` (DateTime) | `isoformat()` | `created_at` | `formatDate(offer.created_at)` |

### Divergências que vão causar problema na Task 8

| # | Divergência | Severidade | Onde corrigir |
|---|---|---|---|
| D1 | `affiliate_link` (SQLite) vs `affiliate_url` (KV/site) | **Alta** | `db.py` query OU endpoint de escrita |
| D2 | `source_url` não existe no SQLite | **Alta** | Adicionar coluna `source_url` na tabela `offers` |
| D3 | `original_price` não existe no SQLite | **Média** | Adicionar coluna OU aceitar perda |
| D4 | `discount_percent` não existe no SQLite | **Baixa** | Pode ser recalculado |
| D5 | `source_type` não existe no SQLite | **Baixa** | Informação de debug, site não usa |
| D6 | `needs_manual_review` não existe no SQLite | **Baixa** | Informação interna, site não usa |
| D7 | `price` armazenado como String no SQLite | **Baixa** | Já é convertido com `float()`, mas frágil |
| D8 | `source` no SQLite é "bot"/"scheduler", não URL | **Alta** | Renomear coluna ou adicionar `source_url` |

---

## 7. Recomendações priorizadas

### 🔴 Bloqueadores reais (corrigir ANTES da Task 8)

| # | Problema | Arquivo:Linha | Ação |
|---|---|---|---|
| B1 | Campo `affiliate_link` vs `affiliate_url` — o endpoint de escrita vai gravar com nome errado | `db.py:30`, `db.py:87`, `db.py:116` | Padronizar: renomear coluna SQLite para `affiliate_url` OU mapear no endpoint. Recomendação: adicionar coluna `affiliate_url` e migrar dados. |
| B2 | Campo `source_url` não existe no SQLite — dados serão `undefined` no KV | `db.py` (tabela `offers` não tem coluna) | Adicionar coluna `source_url TEXT` na tabela `offers`. Mapear de `DealData.source_url` no `insert_offer`. |
| B3 | `except Exception: return None` silencioso esconde falhas de DB | `db.py:97-98`, `db.py:120-121`, `db.py:149-150` | Adicionar `logging.exception(...)` antes do return, ou re-raise como exceção customizada. Pelo menos logar. |
| B4 | `except` duplicado unreachable em `_navigate_to_first_product` | `mercadolivre.py:365-376` | Remover o segundo bloco `except Exception as exc` (linhas 371-376). |

### 🟡 Importante mas não bloqueador (corrigir em paralelo ou depois)

| # | Problema | Arquivo:Linha | Ação |
|---|---|---|---|
| I1 | `level="warning"` hardcoded em vez de `LogLevel.WARNING` | `url_resolver.py:92` | Trocar por `level=LogLevel.WARNING` pra manter consistência. |
| I2 | `import playwright.sync_api` pra checar disponibilidade | `routes.py:377` | Trocar por `importlib.util.find_spec("playwright")` ou checar módulo async. |
| I3 | Import de funções privadas `_load_password_flags`, `_save_password_flags` de outro módulo | `routes.py:110` | Tornar públicas (remover `_`) ou criar uma função pública `mark_needs_password_change()`. |
| I4 | `price` como String no SQLite | `db.py:28` | Migrar coluna para `Float` ou `Numeric`. Na Task 8, garantir que o endpoint faz `float()`. |
| I5 | `original_price` e `discount_percent` não persistidos | `db.py`, `models.py` | Decidir se são importantes o suficiente pra adicionar colunas. Se sim, adicionar antes da Task 8. |
| I6 | `site/index.html` — placeholder que redireciona pra `/` pode causar loops | `site/index.html` | Remover este arquivo. O Pages Function já cuida de `GET /`. |
| I7 | WebSocket aceita usuários não-admin | `routes.py:319-345` | Adicionar verificação de admin igual as outras rotas. |
| I8 | Senha gerada impressa no `print()` do terminal | `routes.py:119-125` | Usar `notifications.send_admin_notification()` em vez de `print()`. |

### 🟢 Nice-to-have

| # | Problema | Arquivo | Ação |
|---|---|---|---|
| N1 | `config.py:37` — `mercadolivre_affiliate_template` ainda existe | `config.py` | Verificar se ainda é usado no fallback. Se não, remover. |
| N2 | Teste do Shopee adapter (`test_shopee.py`) tem só 8 testes vs 38 do ML | `tests/test_shopee.py` | Adicionar testes pra `get_deal_info` com mock (como foi feito pro ML). |
| N3 | Sem testes pra `web/auth.py` (bcrypt, sessions, password flags) | `tests/` | Adicionar testes unitários pra auth. |
| N4 | Sem testes pra `notifications.py` | `tests/` | Adicionar testes com mock do Telegram bot. |
| N5 | `core/__init__.py` exporta `event_bus` como singleton | `core/__init__.py` | Considerar se o export público é intencional ou se `event_bus` deveria ser acessível só via `core.monitor`. |
| N6 | User-Agent hardcoded como Chrome 122 | `browser.py:18-22` | Atualizar periodicamente ou usar lista rotativa. Chrome 122 é de 2024. |
| N7 | `_safe_settings` não lista todas as configurações relevantes | `routes.py:370-392` | Adicionar status do `webui_admin_usernames`, `secret_key_path`, etc. |
| N8 | `DealData.compute_discount` pode gerar NaN se `original_price == price` com float impreciso | `models.py:35-36` | Adicionar guard `self.original_price > self.price` já protege, OK. |
| N9 | `requirements.txt` não tem versão upper-bound | `requirements.txt` | Adicionar upper bounds pra evitar breaking changes em upgrades. |

---

## Resumo executivo

**O sistema funciona.** O backend está bem estruturado para um projeto em fase inicial, com boa separação de responsabilidades, testes razoáveis (105 testes passando), e medidas de segurança reais implementadas. O site público é funcional e visually responsivo.

**Os problemas mais urgentes são de integração**, não de código individual:
1. O schema do SQLite não tem campos que o site espera (`source_url`, `affiliate_url` com nome diferente)
2. Os erros são silenciados em excesso no `db.py` (3 locais com `except Exception: return None`)
3. Dead code no `mercadolivre.py` (except duplicado)

**Nenhuma vulnerabilidade de XSS foi encontrada** no site público. O `escapeHTML` é aplicado consistentemente.

**Pra TV Box Android (2GB RAM):** o backend cabe, mas o Chromium é o calcanhar de Aquiles (~100-150MB idle). Se o usuário não precisa de scraping ML em tempo real, pode gerenciar o lifecycle do browser manualmente.
