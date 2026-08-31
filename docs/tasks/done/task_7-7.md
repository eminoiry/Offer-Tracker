# Task 7.7 — Concluída

**Data:** 31/08/2026

## O que foi feito

1. **`core/db.py`** — `check_schema_compatibility()` com detecção de schema legado
   (`affiliate_link`, `price` TEXT, colunas Task 7.2 ausentes). Limiar
   `LEGACY_SCHEMA_ROW_THRESHOLD = 20`. Backup `offers.db.bak-<timestamp>`. Migração
   automática (drop + recreate) se `< 20` linhas. `LegacySchemaMigrationRequiredError` se
   `>= 20` linhas (ERROR EventBus + tentativa Telegram + abort startup).
2. **`main.py`** — `check_schema_compatibility()` logo após `init_db()`.
3. **`docs/DEPLOYMENT.md`** — seção "Migração de schema" com comportamento automático,
   limiar, e comandos SQL para migração manual.
4. **`tests/test_db.py`** — 5 testes em `TestSchemaCompatibility` (detecção, price TEXT,
   schema atual OK, auto-migração, bloqueio com `row_threshold=2`).

## Arquivos alterados

- `core/db.py`
- `main.py`
- `docs/DEPLOYMENT.md`
- `tests/test_db.py`

## Validação

- `python -m pytest tests/ -v` → **114 passed** (+5 testes novos)

## Nota operacional

A notificação Telegram no caso de bloqueio (≥20 linhas) é tentada via
`notifications.send_admin_notification`, mas o startup falha **antes** do bot subir — o
admin verá o erro principalmente nos logs do container (`docker compose logs`).

---

Task 7.7 — Detecção e migração segura de schema legado
Contexto: projeto Offer Tracker. A tabela `offers` já passou por uma mudança de schema
(Task 7.2: renomeou `affiliate_link` para `affiliate_url`, adicionou `source_url`,
`original_price`, `discount_percent`, mudou `price` de String pra Float — ver
docs/DATA_SCHEMA.md pro schema correto atual). Um banco `data/offers.db` criado ANTES
dessa mudança (schema legado) causa falha silenciosa hoje: `SQLAlchemy create_all()` não
altera tabelas já existentes, então inserts contra o schema novo falham contra uma tabela
com colunas antigas, e o erro é engolido pelo tratamento de exceção já existente (loga,
mas não impede o app de subir "funcionando" aparentemente).

Este é o problema mais delicado desta rodada — schema/dados merece cuidado extra.

Requisitos:

1. Em core/db.py, criar uma função `check_schema_compatibility()` (ou nome equivalente)
   que roda no startup (chamada logo após `init_db()`, de main.py) e verifica se a tabela
   `offers` existente bate com o schema esperado — especificamente: checar se a coluna
   `affiliate_link` (nome antigo) existe (sinal de schema legado), e se `price` está como
   tipo texto/String em vez de numérico.

2. Se detectar schema legado:
   a. Fazer backup do arquivo atual: copiar `data/offers.db` para
      `data/offers.db.bak-<timestamp>` ANTES de qualquer alteração.
   b. Contar quantas linhas existem na tabela `offers`.
   c. Se o número de linhas for pequeno (defina um limiar razoável, ex: menos de 20 —
      documentar a escolha), tratar como dado de teste/desenvolvimento: dropar a tabela e
      recriar com `init_db()` no schema novo, logando claramente o que foi feito (via
      EventBus e no log do processo).
   d. Se o número de linhas for maior que o limiar, tratar como dado potencialmente real:
      NÃO migrar automaticamente. Em vez disso, logar um erro claro (EventBus nível ERROR
      + notificação Telegram pro admin via notifications.py) explicando que schema legado
      foi detectado, o backup foi feito, e uma migração manual é necessária antes do
      sistema continuar — e impedir o startup normal do FastAPI nesse caso (falhar de
      forma clara, não silenciosa).
3. Se o schema já estiver no formato novo, não fazer nada além de logar (nível INFO/DEBUG)
   que a verificação passou.

4. Atualizar docs/DEPLOYMENT.md com uma seção "Migração de schema" documentando esse
   comportamento: o que acontece automaticamente, o que exige intervenção manual, e como
   proceder manualmente se cair no caso (d) — incluindo os comandos SQL/Python necessários
   pra migrar dados reais preservando o que for possível (ex: renomear coluna via
   `ALTER TABLE`, se o SQLite da versão em uso suportar `RENAME COLUMN`; senão, criar
   tabela nova, copiar dados convertidos, dropar a antiga, renomear).

5. Adicionar testes em tests/test_db.py cobrindo: detecção de schema legado funciona
   (criar uma tabela de teste com o schema antigo e confirmar que a função identifica
   corretamente), o caminho de poucas linhas migra automaticamente, o caminho de muitas
   linhas bloqueia o startup com mensagem clara (pode mockar/parametrizar o limiar pra não
   precisar inserir 20+ linhas de verdade no teste).

Critério de aceite: um `data/offers.db` de teste com o schema antigo (`affiliate_link`,
`price` como texto) e poucas linhas é migrado automaticamente no próximo startup, com
backup preservado; o mesmo banco com muitas linhas simuladas bloqueia o startup com
mensagem clara e notificação ao admin; testes novos passam junto com o resto da suíte.
