# Localhost → Servidor

Busca por `localhost`, `127.0.0.1`, `0.0.0.0`, IPs/portas/URLs hardcoded.

## Resumo

Nenhum IP de máquina específica ou path Windows (`C:\Users\...`) no código Python de produção. Referências a `localhost` aparecem em documentação, healthcheck Docker e dev do site — contextos esperados.

## Ocorrências por arquivo

### `config.py:22` — `host = "0.0.0.0"`

| | |
|---|---|
| Intencional? | Sim — bind em todas as interfaces do container |
| Variável de ambiente? | Sim — `HOST` no `.env` |
| Quebra no TV box? | Não |

### `Dockerfile:22` — `CMD uvicorn ... --port 8000`

| | |
|---|---|
| Intencional? | Parcial |
| Variável de ambiente? | **Não** — ignora `PORT` do `.env` |
| Quebra no TV box? | Só se precisar porta diferente de 8000 sem alterar Dockerfile |

`main.py` usa `settings.port` quando rodado via `python main.py`, mas container Docker usa CMD fixo.

### `docker-compose.yml:5` — `"8000:8000"`

| | |
|---|---|
| Intencional? | Sim para setup padrão |
| Configurável? | Mapping fixo — mudar `PORT` no `.env` não atualiza o compose |
| TV box | OK no setup atual (8000) |

### `docker-compose.yml:12` — healthcheck `http://localhost:8000/api/status`

| | |
|---|---|
| Intencional? | Sim — `localhost` dentro do container |
| Problema | `/api/status` exige cookie de sessão (`web/routes.py:277`) |
| Efeito | HTTP 200 com `{"error":"unauthorized"}` — healthcheck passa sem validar app saudável de verdade |

### `README.md` — `http://localhost:8000/dashboard`

| | |
|---|---|
| Intencional? | Doc de dev local |
| Problema | Rota real do dashboard é `GET /`, não `/dashboard` |
| TV box | Usuário acessa via Tailscale na porta 8000 — path errado na doc |

### `.env.example:12-13` — `HOST=0.0.0.0`, `PORT=8000`

Correto e alinhado com `config.py`.

### `site/wrangler.example.toml:9` — `localhost:8788`

Dev local do Cloudflare Pages — não afeta backend Python.

### `docs/tasks/planned/task_9.md`, `task_10.md` — `*.pages.dev`

Exemplos de URL em tasks planejadas — não hardcoded no código Python. `SITE_SYNC_URL` e `SITE_BASE_URL` **ainda não existem** em `config.py` (esperado até Tasks 9/10).

## Porta 8000 — configurabilidade

| Camada | Usa `PORT` do .env? |
|---|---|
| `config.py` | Sim (`port: int = 8000`) |
| `python main.py` | Sim (`uvicorn.run(..., port=settings.port)`) |
| `Dockerfile CMD` | **Não** — hardcoded 8000 |
| `docker-compose.yml` | **Não** — mapping fixo |
| Healthcheck | Hardcoded 8000 |

Para produção no TV box com porta padrão 8000: **funciona**. Para porta customizada via `.env` apenas: **não funciona** no Docker sem editar Dockerfile/compose.

## Caminhos de arquivo

| Path | Tipo | TV box |
|---|---|---|
| `data/offers.db` | Relativo, via `DB_PATH` | OK com volume `./data:/app/data` |
| `data/ml_session.json` | Relativo, via `MERCADOLIVRE_SESSION_PATH` | OK — copiado manualmente |
| Playwright Chromium | Instalado no image, sem path absoluto | OK ARM64 validado |

Sem referência a Chromium de instalação Windows ou path absoluto de dev.

## URLs Cloudflare no backend

**Nenhuma** URL `*.pages.dev` ou domínio customizado hardcoded no Python. Quando sync existir, deve vir de `SITE_SYNC_URL` / `SITE_BASE_URL` em `config.py` (Tasks 9/10).

## Conclusão

Problemas reais para produção no TV box:

1. **Docker CMD ignora `PORT`** — baixa prioridade se 8000 é fixo por decisão.
2. **Healthcheck enganoso** — endpoint autenticado.
3. **README com path `/dashboard` errado** — confusão de acesso, não quebra deploy.

Não há bloqueio de “localhost preso em produção” no código de runtime — o bind `0.0.0.0` é correto para container.
