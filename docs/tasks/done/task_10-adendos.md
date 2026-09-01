# Task 10 — Adendos: gate de privacidade e publicação no site

**Data de fechamento do índice:** 31/08/2026 (Task 10-5)

## O que foi feito (índice)

Subtasks implementadas em sequência; detalhes em cada `task_10-*.md` em `docs/tasks/done/`:

| Subtask | Resumo |
|---------|--------|
| **10-1** | `published_to_site`, `published_at`; migração SQLite |
| **10-2** | `publish_offer_to_site()`; sync removido do resolve (reintroduzido LP na 10-4-2) |
| **10-3** | Bot sem post no canal; URL do site no preview |
| **10-4** | WebUI `/review`, Publicar na grade |
| **10-4-1** | Remover pontual no SQLite |
| **10-4-2** | LP imediata (`sync_offer_lp_to_site`); grade com `list_on_homepage` |
| **10-4-3** | `/site-offers` (listar/remover KV); Remover todas pendentes |
| **10-5** | Fechamento docs, alinhamento scheduler (`task_12.md`), índice em `done/` |

Task original (URL do site no bot): `docs/tasks/done/task_10.md` — comportamento de
publicação **superseded** pelos adendos acima.

## Motivo (privacidade)

Produto sensível enviado no bot não deve aparecer na **grade** pública sem revisão admin.
A LP individual pode existir imediatamente (link direto para Referer ML) sem listar na home.

**Decisão confirmada:** mensagens de usuários não postam no canal Telegram; resposta
privada com `{SITE_BASE_URL}/oferta/{slug}`. LP sincronizada ao KV na persistência; grade
só após **Publicar na grade** no `/review` (ou scheduler na Task 12).

## Fluxo final

| Origem | SQLite | Canal Telegram | LP (`/oferta/slug`) | Grade (`/`) |
|--------|--------|----------------|---------------------|-------------|
| Usuário (mensagem no bot) | Sim | **Não** | **Imediato** | Só após admin publicar na grade |
| Admin `/post` | Sim | Sim (broadcast explícito) | **Imediato** | Só após admin publicar na grade |
| Scheduler (Task 12) | Sim | (futuro, opcional) | **Automático** | **Automático** (`publish_offer_to_site`) |

## Subtasks 10 (todas concluídas)

1. `docs/tasks/done/task_10-1.md`
2. `docs/tasks/done/task_10-2.md`
3. `docs/tasks/done/task_10-3.md`
4. `docs/tasks/done/task_10-4.md` (+ 10-4-1, 10-4-2, 10-4-3)
5. `docs/tasks/done/task_10-5.md`

## Roadmap após os adendos 10 (ordem cronológica)

| Task | Conteúdo | Status |
|------|----------|--------|
| **11** | ML: metadados + afiliado via httpx (`task_11.md`) | Planejada — **antes** do scheduler |
| **12** | Scheduler 3×/dia + auto-publicação na grade (`task_12.md`) | Planejada — depende de 11 para ML estável |

Numeração ajustada em 31/08/2026: ML passou a ser Task 11; scheduler passou a ser Task 12
(antes scheduler era 11 e ML era 12).

## Referências

- Task 10 original: `docs/tasks/done/task_10.md`
- Sync HTTP: `docs/tasks/done/task_9.md`, `core/site_sync.py`, `core/site_publish.py`
- Gestão KV: `core/site_kv.py`, `/site-offers`
- Contrato: `docs/DATA_SCHEMA.md`
- ML (próximo): `docs/tasks/planned/task_11.md`
- Scheduler: `docs/tasks/planned/task_12.md` (pipeline alinhado na 10-5)

## Notas operacionais

- Ofertas já no KV antes do deploy permanecem no site; `published_to_site=False` após
  migração — republicar na grade é idempotente.
- Slug sem LP no KV: sync LP falhou ou site sem deploy das functions 10-4-2/10-4-3.
- `/post` admin não adiciona à grade sem **Publicar na grade** no dashboard.
- Remoção KV: `/site-offers`; limpar pendentes SQLite: **Remover todas** em `/review`.

## Fora de escopo dos adendos 10

- Implementar ML httpx (Task 11) ou scheduler (Task 12).
- Alterar contrato JS além de `DATA_SCHEMA.md` sem task dedicada.

---

# Task 10 — Adendos (spec histórico)

Índice original das subtasks que alteraram a Task 10. Conteúdo consolidado na seção
“O que foi feito” acima; mantido para contexto de planejamento.

A Task 10 original implementou o bot devolvendo URL do site. Estes adendos alteram o gate
de publicação na grade e a sincronização LP vs home.
