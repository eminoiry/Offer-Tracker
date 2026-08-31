# Documentação e Memória do Projeto

Avaliação de `AGENTS.md` e `docs/` para trabalho futuro sem reler o código inteiro.

## Pontos fortes

### `AGENTS.md` — excelente

- Resumo 30s do projeto
- Links diretos aos docs certos
- Regras obrigatórias (secrets, git destrutivo, tasks pequenas, pytest, campos fixos, erros silenciosos, separação backend/site)
- Incidente `captcha_gate` referenciado

**Suficiente** como ponto de entrada para IA.

### `docs/ARCHITECTURE.md` — bom, com ressalvas

- Mapeamento de módulos correto
- Explicita que sync **não existe** ainda — crítico para não alucinar
- Referência a `captcha_gate` stashed

**Atualizar após esta auditoria:** link a `docs/auditoria/` como relatório formal.

### `docs/DATA_SCHEMA.md` — crítico e preciso

- Contrato campo a campo
- Erros históricos documentados (`affiliate_link`, price string)
- Payload KV e regras de exclusão (`id`, `affiliate_url` na grade)

**Manter como fonte de verdade** em qualquer mudança de schema.

### `docs/DECISIONS.md` — bom

- SQLite, site separado, KV, TV box, Tailscale, incidente captcha, filter-repo
- Cronológico e com alternativas descartadas

### `docs/DEPLOYMENT.md` — bom mas desalinhado do compose

- Hardware, swap, sessão ML, Tailscale, Cloudflare
- **`shm_size` documentado mas não no compose commitado** — lacuna perigosa

### `docs/tasks/done/` — valioso

Tasks 1–7.x, T1-T8 com contexto que diff de commit não preserva. Especialmente `T1-T8-security-hardening-e-incidente-captcha.md`.

### `docs/tasks/planned/` — tasks 8–11

Bem escopadas. **task_8.md** ainda usa `affiliate_link` — desalinhado com `DATA_SCHEMA.md`.

## Lacunas específicas

### 1. `AUDIT_REPORT.md` na raiz (Task 7.1)

- Versionado, referenciado no README
- Conteúdo **pré-Task 7.2** (affiliate_link, schema antigo)
- Pode ser lido antes de `docs/auditoria/` e induzir IA ao erro
- **Ação:** arquivar, atualizar README para apontar a `docs/auditoria/`

### 2. README.md

| Problema | Local |
|---|---|
| URL `/dashboard` | linhas ~190, 404 |
| Referência tasks via `AUDIT_REPORT.md` | linha ~447 |
| Mount routes em `/dashboard` | linha ~110 (diagrama) |
| Conteúdo geral | Rico e útil — manter |

### 3. Sem doc de migração SQLite

Operador com TV box em produção não tem playbook para schema upgrade. Deveria estar em `DEPLOYMENT.md` ou `docs/DATA_SCHEMA.md`.

### 4. Sem `site/README.md`

Task 8 pede criação. Site sem README próprio além de comentários em functions.

### 5. `docs/AUDITORIA_PERSONALIZADA.md`

Template/processo — não é o resultado. Resultado agora em `docs/auditoria/`.

### 6. Variáveis futuras não em `.env.example`

`SITE_SYNC_*`, `SITE_BASE_URL` — OK até Tasks 9/10; documentar ao implementar.

### 7. Comportamento `rotate_secret_key` no startup

README menciona invalidação de sessões — OK. Não está em `DECISIONS.md` como decisão explícita.

## Avaliação para IA futura

| Pergunta | Pode responder sem código? |
|---|---|
| O que é o projeto? | Sim — AGENTS.md |
| Schema de ofertas? | Sim — DATA_SCHEMA.md |
| Sync existe? | Sim — ARCHITECTURE diz que não |
| Como deploy TV box? | Parcial — falta shm no compose real |
| Segurança dashboard? | Parcial — tasks T1-T8 + docs/auditoria/05 |
| captcha_gate ativo? | Sim — stash, DECISIONS.md |
| O que fazer primeiro? | Sim — docs/auditoria/14-plano-correcao.md |

**Veredicto:** documentação **suficiente** para 80% do trabalho. Lacunas principais: relatório legado na raiz, README paths errados, migração DB, alinhamento compose/DEPLOYMENT.

## Sugestões de manutenção doc (não executadas)

1. README: `/` em vez de `/dashboard`; link `docs/auditoria/README.md`
2. ARCHITECTURE: link ao relatório de auditoria
3. DEPLOYMENT: sincronizar com compose após fix shm
4. task_8.md: `affiliate_url` no payload
5. Mover ou deprecar `AUDIT_REPORT.md`
6. AGENTS.md: adicionar `docs/auditoria/` na lista de leitura inicial
