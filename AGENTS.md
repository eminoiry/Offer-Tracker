# AGENTS.md — Offer Tracker

Leia isto primeiro, sempre. Para detalhes, vá direto no arquivo relevante em `docs/` —
não escaneie o projeto inteiro à toa se a resposta já está documentada.

## O que é este projeto (resumo de 30 segundos)

Bot de Telegram + dashboard admin (Python/FastAPI) que resolve links de produto (Shopee,
Mercado Livre) em links de afiliado, persiste em SQLite, e sincroniza com um site público
(grade de ofertas + landing pages) hospedado separadamente em Cloudflare Pages Functions +
KV. O backend roda num TV box Android (Armbian + Docker) 24/7 em casa, acessível via
Tailscale.

- Visão completa do sistema, módulos e como se conectam: **`docs/ARCHITECTURE.md`**
- Contrato de dados (nomes/tipos de campo entre backend, SQLite e o site): **`docs/DATA_SCHEMA.md`**
- Deploy: TV box, Docker, Tailscale, Cloudflare: **`docs/DEPLOYMENT.md`**
- Decisões de arquitetura e por quê: **`docs/DECISIONS.md`**
- Tasks já concluídas: **`docs/tasks/done/`**
- Tasks planejadas, ainda não feitas: **`docs/tasks/planned/`**

## Regras obrigatórias

1. **Nunca commitar segredos.** `.env`, `data/*.db`, `data/*.json`, `data/.secret_key`,
   `data/webui_users.txt`, `data/.password_flags` já estão no `.gitignore` — confirme que
   continuam lá antes de qualquer commit, nunca assuma.
2. **Não versionar identificadores pessoais em docs** (handles Telegram, nomes de canal,
   URLs de repo com owner real, tokens, IDs de KV). Use placeholders em arquivos
   commitados; detalhes operacionais ficam no `.env`, `wrangler.toml` (gitignored) ou
   notas locais.
3. **Nunca rodar operação destrutiva de git** (`git filter-repo`, `push --force`,
   `reset --hard` em `main`, `git stash drop`) sem antes explicar o plano em texto e
   esperar confirmação explícita do usuário. Sem exceção, mesmo que pareça óbvio.
4. **Tasks que tocam mais de ~3 arquivos: divida em passos menores.** Não tente "planejar
   e implementar tudo de uma vez" numa sessão só. Isso já causou uma sessão travada em
   loop de repetição e um bug (`retry_url` indefinido) que passou despercebido — ver o
   incidente do `captcha_gate` em `docs/DECISIONS.md`. Prefira: um módulo por vez, rodar
   testes, só então o próximo.
5. **Rode `python -m pytest tests/ -v` depois de qualquer mudança no backend.** Não
   considere a task concluída se algum teste quebrar sem explicação clara do porquê.
6. **Nomes de campo de oferta são fixos** (ver `docs/DATA_SCHEMA.md` antes de tocar em
   `core/db.py`, `core/router.py`, ou qualquer coisa em `site/functions/`):
   `affiliate_url` (NÃO `affiliate_link`), `source_url`, `original_price`,
   `discount_percent`, `price` (sempre float/número, nunca string).
7. **Erros não podem ser engolidos silenciosamente.** `except Exception: return None/[]`
   sem log é proibido neste projeto — já foi um problema real (ver `docs/DECISIONS.md`).
   Sempre logar antes de retornar um fallback.
8. **O site em `site/` (Cloudflare Pages) é JavaScript, separado do backend Python.** Não
   confunda os dois sistemas — eles só se conectam via HTTP (endpoint de sync), nunca
   compartilham código ou processo. Deploy e `POST /api/offers`: ver `site/README.md`
   (URL e branch **production** do dashboard; nunca commitar tokens nem `wrangler.toml` real).

## Convenções

- Testes em `tests/`, sempre offline (mocks/fixtures, nunca chamada de rede real).
- Avisos ao admin passam por `notifications.py` (Telegram) e/ou `core/monitor.py`
  (EventBus, aparece no dashboard).
- Toda decisão de arquitetura relevante vira uma entrada nova em `docs/DECISIONS.md`.
- Toda task concluída gera um arquivo novo em `docs/tasks/done/`, resumindo o que foi
  feito, por quê, e quais arquivos mudaram — pra quem (humano ou IA) vier depois não
  precisar reconstruir esse contexto lendo diff de commit antigo.
