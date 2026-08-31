# Task 7.10 — Concluída

**Data:** 31/08/2026

## O que foi feito

1. **`README.md`** — Rotas WebUI corrigidas de `/dashboard` para `/` (fluxo de startup,
   seção WebUI, diagrama). Árvore de arquivos aponta a `docs/` em vez de `AUDIT_REPORT.md`
   na raiz. Referência à Task 8 atualizada para `docs/tasks/planned/task_8.md` + link à
   auditoria `docs/auditoria_28-08-2026/`.
2. **`docs/DEPLOYMENT.md`** — Python documentado como `3.11-slim`, alinhado ao Dockerfile.
3. **`docs/archive/AUDIT_REPORT.md`** — Arquivo movido da raiz; nota de desatualização no
   topo apontando à auditoria de 28-08-2026.
4. **`docs/tasks/planned/task_8.md`** — Campo do payload corrigido: `affiliate_link` →
   `affiliate_url` (conforme `docs/DATA_SCHEMA.md`).
5. **`docs/DECISIONS.md`** — Entrada sobre `rotate_secret_key()` invalidando sessões WebUI
   em cada startup (comportamento intencional).
6. **`.dockerignore`** — Exclusão atualizada de `AUDIT_REPORT.md` para `docs/archive/`.

## Arquivos alterados

- `README.md`
- `docs/DEPLOYMENT.md`
- `docs/DECISIONS.md`
- `docs/tasks/planned/task_8.md`
- `.dockerignore`
- `docs/archive/AUDIT_REPORT.md` (movido da raiz)
- `docs/tasks/planned/task_7-10.md` → este arquivo em `done/`

## Validação (critério de aceite)

- `grep /dashboard README.md` → sem rotas `/dashboard`
- `DEPLOYMENT.md` → `3.11-slim` (bate com `Dockerfile`)
- `docs/archive/AUDIT_REPORT.md` → nota de arquivo desatualizado no topo
- `task_8.md` → só `affiliate_url`, sem `affiliate_link`
- `DECISIONS.md` → entrada `rotate_secret_key()`

Sem mudança de código Python/JS; pytest não necessário para esta task.

---

Task 7.10 — Limpeza de documentação e alinhamento de versões
Contexto: projeto Offer Tracker. A auditoria de 28-08-2026 encontrou várias divergências
entre documentação e código real — nenhuma delas é um bug funcional, mas todas comprometem
a confiabilidade da documentação como fonte de verdade pra futuras sessões de IA (o
objetivo original de manter docs/ atualizado). Esta task é só limpeza, sem mudança de
comportamento do sistema — por isso agrupa mais arquivos que o normal, mas todos de baixo
risco.

Requisitos:

1. README.md: corrigir referências à rota do dashboard — o texto atual menciona
   `/dashboard` em pelo menos duas linhas, mas a rota real hoje é `/` (raiz). Corrigir
   pra refletir a rota real.

2. Verificar a versão do Python: o Dockerfile usa `python:3.11-slim`, mas
   docs/ARCHITECTURE.md (ou onde quer que esteja documentado) menciona Python 3.12. Como o
   projeto já funciona em produção com 3.11, a correção mais segura é ATUALIZAR A
   DOCUMENTAÇÃO pra dizer 3.11 (não trocar a imagem base do Dockerfile só por alinhamento
   cosmético — isso teria risco de quebrar algo sem benefício real). Só mude o Dockerfile
   se, ao investigar, você encontrar um motivo concreto pra precisar de 3.12 especificamente.

3. O arquivo AUDIT_REPORT.md na raiz do projeto é de uma auditoria anterior (pré-Task 7.2),
   está desatualizado e foi substituído pela auditoria de 28-08-2026 (em
   docs/auditoria_28-08-2026/, se essa pasta já existir no projeto). Mover esse arquivo
   pra uma pasta docs/archive/ (criar se não existir) em vez de simplesmente deletar —
   preserva o histórico sem deixar confundir com informação atual. Adicionar uma nota no
   topo do arquivo movido indicando que está desatualizado e apontando pra auditoria mais
   recente.

4. Em docs/tasks/planned/ (ou onde estiver salvo o prompt da Task 8), o texto ainda
   referencia o campo `affiliate_link` no payload esperado do endpoint POST /api/offers —
   isso está incorreto desde a Task 7.2, o nome correto é `affiliate_url` (ver
   docs/DATA_SCHEMA.md). Corrigir o texto desse arquivo de documentação/prompt.

5. Em docs/DECISIONS.md, adicionar uma entrada curta documentando o comportamento de
   `rotate_secret_key()` sendo chamado a cada startup do processo (invalida todas as
   sessões do dashboard a cada restart) — isso já é intencional (camada extra de
   segurança), só não estava registrado como decisão consciente em nenhum lugar.

6. Esta task não deve alterar nenhum arquivo de código (.py, .js) além do que já foi
   listado como documentação — se encontrar algo que pareça exigir mudança de código,
   reporte em vez de alterar, é fora de escopo aqui.

Critério de aceite: README não menciona mais `/dashboard` como rota; documentação de
versão do Python bate com o Dockerfile real; AUDIT_REPORT.md antigo está em
docs/archive/ com nota de desatualização; prompt da Task 8 usa `affiliate_url`;
DECISIONS.md documenta o rotate_secret_key.
