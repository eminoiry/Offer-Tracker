# Banco de Dados (SQLite)

Verificação contra `docs/DATA_SCHEMA.md` e investigação do erro SQLite no TV box.

## Schema em instalação nova — OK

Executado `PRAGMA table_info(offers)` após `init_db()`:

| Coluna | Tipo | Nullable | PK |
|---|---|---|---|
| `id` | INTEGER | NOT NULL | PK |
| `slug` | TEXT | NOT NULL | |
| `marketplace` | TEXT | NOT NULL | |
| `title` | TEXT | NOT NULL | |
| `price` | FLOAT | NOT NULL | |
| `original_price` | FLOAT | NULL | |
| `discount_percent` | FLOAT | NULL | |
| `image_url` | TEXT | NULL | |
| `affiliate_url` | TEXT | NULL* | |
| `source_url` | TEXT | NULL | |
| `source` | TEXT | NOT NULL | |
| `created_at` | DATETIME | NULL | |

\* `DATA_SCHEMA.md` marca `affiliate_url` como obrigatório; coluna SQLAlchemy sem `nullable=False` — divergência menor doc/código.

**Alinhado com Task 7.2:** `affiliate_link` renomeado, `source_url`, `original_price`, `discount_percent` presentes, `price` como FLOAT.

## `init_db()` não wired em produção — ALTO

| Onde `init_db()` é chamado | |
|---|---|
| `tests/test_db.py` | Sim (fixture autouse) |
| `main.py` lifespan | **Não** |
| `core/router.py` | **Não** |
| `insert_offer` | **Não** |

`_get_engine()` cria pasta `data/` mas **não** cria tabelas. Deploy com DB inexistente → `insert_offer` falha:

```python
# core/db.py:117-119
except Exception:
    logger.exception("Failed to insert offer...")
    return None
```

Router continua (`router.py:48-52` loga warning). Usuário Telegram recebe link; **nada persiste**.

## Sem migração de schema — ALTO

`init_db()` usa `Base.metadata.create_all()` — **não altera** tabelas existentes.

### Cenário TV box com DB pré-Task 7.2

Colunas antigas: `affiliate_link` (não `affiliate_url`), sem `source_url`, `original_price`, `discount_percent`, `price` possivelmente TEXT.

Insert atual:

```python
offer = Offer(
    affiliate_url=deal.affiliate_url,  # coluna pode não existir
    source_url=deal.source_url,
    ...
)
```

→ `sqlite3.OperationalError` → capturado → `None` → falha silenciosa para o usuário.

**Este é o candidato mais forte** ao erro SQLite reportado após deploy no TV box.

### O que o operador deve fazer hoje (manual)

1. Backup: `cp data/offers.db data/offers.db.bak-$(date +%Y%m%d)`
2. Inspecionar: `sqlite3 data/offers.db "PRAGMA table_info(offers);"`
3. Se schema antigo e dados de teste: recriar conforme Task 7.2 (drop + `init_db`)
4. Se dados reais: migração manual ou script futuro

## Contrato de dados vs queries

`get_offer_by_slug` e `get_recent_offers` retornam dicts com todos os campos do schema atual — OK para Task 9 (sync).

Campos expostos no dict incluem `id` interno — **não enviar `id` ao KV** (documentado em `DATA_SCHEMA.md`).

## `insert_offer` e `source`

Parâmetro `source` default `"bot"`. Scheduler futuro usará `"scheduler"` — testado em `test_db.py`.

## Payload KV futuro (Task 8)

Backend produz formato correto após Task 7.2. Site `[slug].js:43` aceita fallback `affiliate_link` por compatibilidade — remover quando Task 8 padronizar em `affiliate_url`.

## Testes de DB

19 testes em `tests/test_db.py` — init, slugify, insert, get_recent, get_by_slug, campos nulos, source scheduler.

**Não testam:** startup lifespan, migração, schema legado.

## Recomendações (não executadas)

1. Chamar `init_db()` no lifespan de `main.py`.
2. Função `ensure_schema()` que detecta colunas legadas e loga/avisa admin.
3. Script `scripts/migrate_db.py` documentado em `DEPLOYMENT.md`.
4. Opcional: falha de insert mais visível no Telegram para admin (não só EventBus warning).

## PRAGMA no TV box (para o operador)

Rodar no servidor e comparar com tabela acima:

```bash
sqlite3 data/offers.db "PRAGMA table_info(offers);"
```

Se aparecer `affiliate_link` ou faltar `source_url`, schema está desatualizado.
