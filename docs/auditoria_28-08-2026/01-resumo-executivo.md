# Resumo Executivo

## Conclusão

O Offer Tracker está **funcional e bem estruturado** para o uso real (bot pessoal + TV box ARM64 2GB). A segurança do dashboard — auth bcrypt, rotas admin-only, fail-closed sem admins configurados, troca de senha no primeiro login — **permanece íntegra** após as tasks T1–T8.

O schema SQLite em instalação **nova** está alinhado com `docs/DATA_SCHEMA.md`. Os principais riscos são de **infra Docker** (`shm_size`), **inicialização/migração do banco** e **lacunas planejadas** (sync com Cloudflare KV ainda não implementado).

## O que está bem

- Separação backend (Python/TV box) ↔ site (Cloudflare Pages/KV) respeitada no código.
- Segredos fora do git: `.env`, `data/` inteiro (inclui `ml_session.json`, `.secret_key`, `webui_users.txt`).
- Suite de testes offline robusta: 109 testes, ML adapter com mocks Playwright.
- Documentação de projeto (`AGENTS.md`, `docs/`) excelente para onboarding de humanos e IAs.
- Hardening T1–T8 confirmado: sem default `admin`, shutdown/WebSocket restritos.

## O que precisa de atenção

| Área | Problema | Severidade |
|---|---|---|
| Docker | `shm_size: "512mb"` documentado em `DEPLOYMENT.md` mas **ausente** no `docker-compose.yml` | Crítico |
| SQLite | `init_db()` só nos testes — não wired em `main.py` | Alto |
| SQLite | Sem migração — DB pré-Task 7.2 no TV box falha insert silenciosamente | Alto |
| Integração | `POST /api/offers` e `core/site_sync.py` não existem (Tasks 8/9) | Esperado |
| Docs | `README.md` cita `/dashboard`; rota real é `/` | Médio |

## Riscos Críticos

### R1 — `shm_size` ausente (CRÍTICO)

`docs/DEPLOYMENT.md` declara `shm_size: "512mb"` como **obrigatório** — sem isso o Chromium crasha silenciosamente (limite padrão Docker 64MB). O `docker-compose.yml` commitado não inclui essa configuração.

### R2 — `init_db()` não no startup (ALTO)

`core/db.py` define `init_db()` com `create_all`, mas **apenas** `tests/test_db.py` chama essa função. `main.py` não invoca no lifespan. Deploy limpo pode não ter tabela `offers`; `insert_offer` falha com log e retorna `None` — usuário Telegram ainda recebe link, mas nada persiste.

### R3 — Schema antigo sem migração (ALTO)

`create_all` não altera tabelas existentes. DB no TV box com coluna `affiliate_link` (pré-Task 7.2) causa `OperationalError` no insert. **Candidato principal** ao erro SQLite mencionado no contexto da auditoria. Falha tratada como best-effort no router — sem alerta claro ao usuário.

### R4 — Senha admin em logs do container (MÉDIO)

No primeiro login WebUI, senha auto-gerada é impressa em stdout (`web/routes.py:139-145`) além do Telegram. Logs do Docker podem reter a senha.

## Estado do `captcha_gate`

- Feature **não commitada** — existe apenas no git stash.
- `git stash list` → `stash@{0}: tentativa captcha_gate - revisar depois`
- Não aplicar stash como parte de correções; retomar em branch `feature/captcha-gate` com tasks pequenas (ver `docs/DECISIONS.md`).

## Secrets no repositório

Nenhum secret real encontrado em código versionado. `.env` confirmado gitignored. Se secrets aparecerem no futuro, reportar como: `SECRET ENCONTRADO — arquivo + linha + tipo` (sem expor valor).

## Próximo passo recomendado

Fase 1 do [plano de correção](./14-plano-correcao.md): estabilizar TV box (shm + init_db + migração) **antes** da Task 8 (endpoint de escrita no site).
