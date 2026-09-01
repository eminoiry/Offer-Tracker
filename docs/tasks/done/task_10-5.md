# Task 10-5 — Concluída

**Data:** 31/08/2026

## O que foi feito

1. **`docs/tasks/done/task_10.md`** — nota no topo apontando a `task_10-adendos.md` e
   resumindo LP imediata vs grade com gate.
2. **`docs/tasks/planned/task_12.md`** — pipeline scheduler: `resolve` + LP automático +
   `publish_offer_to_site` (`list_on_homepage=true`); único fluxo auto-grade.
   (Na 10-5 o arquivo era `task_11.md`; renumerado — scheduler = Task 12, ML = Task 11.)
3. **`docs/DECISIONS.md`** — entrada consolidada “Gate de privacidade (Tasks 10-1–10-5)”.
4. **`docs/tasks/done/task_10-adendos.md`** — índice movido de `planned/` com resumo de
   todas as subtasks 10-1 … 10-4-3 e link à 10-5.

## Arquivos alterados

- `docs/tasks/done/task_10.md`
- `docs/tasks/planned/task_12.md`
- `docs/DECISIONS.md`
- `docs/tasks/done/task_10-adendos.md` (novo, de `planned/`)
- `docs/tasks/done/task_10-5.md` (este arquivo)

## Validação

- `python -m pytest tests/ -v` — **175 passed** após fechamento.

---

Task 10-5 — Fechamento dos adendos 10: docs, scheduler (Task 12), índice
Dependência: Tasks 10-1 … 10-4-3 concluídas.

Objetivo: consolidar documentação, alinhar spec do scheduler, mover índice de adendos a `done/`.

Critério de aceite: task_10 e task_12 (scheduler) atualizados; adendos e 10-5 em `done/`; pytest verde.
