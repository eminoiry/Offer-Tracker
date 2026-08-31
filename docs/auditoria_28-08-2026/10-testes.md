# Testes

Estado em 28/08/2026: **`python -m pytest tests/ -v` → 109 passed** (4.41s).

## Distribuição por arquivo

| Arquivo | # | Cobertura |
|---|---|---|
| `test_config.py` | 5 | `proxy_list` parsing |
| `test_db.py` | 19 | SQLite init, slug, insert, queries |
| `test_mercadolivre_adapter.py` | 40 | can_handle, preço BR, DOM mocks, sessão expirada, fluxo |
| `test_models.py` | 5 | DealData, desconto, SourceType |
| `test_router.py` | 8 | Domain → adapter matching |
| `test_shopee.py` | 8 | Item ID extraction, domínios |
| `test_url_resolver.py` | 18 | Params afiliado, redirects, IDs |
| `test_web_admin.py` | 3 | `/api/shutdown` admin-only |
| `test_web_websocket.py` | 3 | `/ws/logs` admin-only |

**Total:** 109. Alinhado com README e baseline T8.

## Estratégia — OK

- Todos offline, sem rede real (`AGENTS.md` convenção).
- ML: mocks Playwright (`_MockPage`, `_MockLocator`), fixtures HTML em `tests/fixtures/`.
- Web: `TestClient` FastAPI, sessões via `tests/conftest.py` `TEST_ADMINS`.
- DB: fixture `tmp_path` isola SQLite por teste.

## Partes críticas **sem** teste

### Alta prioridade (próximas tasks)

| Área | Arquivo futuro | Gap |
|---|---|---|
| Sync site | `core/site_sync.py` | Não existe — Task 9 pede `tests/test_site_sync.py` |
| POST /api/offers | `site/functions/api/offers.js` | Não existe — Task 8 sem testes JS ainda |
| Scheduler | `core/scheduler.py` | Task 11 pede `tests/test_scheduler.py` |

### Média prioridade (estabilidade produção)

| Área | Gap |
|---|---|
| `main.py` lifespan | `init_db()` no startup não testado |
| Migração schema | Schema legado vs novo sem teste |
| Healthcheck Docker | Sem teste de endpoint público |
| `Dockerfile` PORT | Sem teste de config container |

### Baixa prioridade

| Área | Gap |
|---|---|
| Shopee API integration | Só parsing URL; sem mock httpx de GraphQL |
| `notifications.py` | Sem teste de notify_admins |
| Login WebUI flow | Sem teste e2e de 2 etapas |
| `captcha_gate` | Testes no stash, não na suíte ativa |

## `test_captcha_flow.py`

Referenciado no incidente `captcha_gate` (T1-T8 doc) — **não presente** no código ativo. Existe apenas no git stash. Suíte atual não inclui fluxo captcha.

## Cobertura de segurança — adequada

Shutdown e WebSocket admin-only cobertos. Não cobre: brute force login, cookie tampering (itsdangerous confia na lib).

## Cobertura ML adapter — forte

40 testes incluem sessão expirada, parse de preço brasileiro, extração DOM mockada. Não cobre: bug locator chain linha 303, silent except linha 254.

## Cobertura DB — forte para CRUD

Não cobre: comportamento sem `init_db` em app real, insert com schema legado.

## Recomendações para novas tasks

1. Task 9: mock `httpx.AsyncClient` — padrão já usado indiretamente via httpx no projeto.
2. Task 8: testes Vitest ou curl scripts documentados; JS no site sem pytest.
3. Após fix `init_db` em main: um teste que `TestClient` + lifespan persiste oferta.
4. Manter 109+ como gate — `AGENTS.md` regra 4.

## CI/CD

Sem pipeline automatizado. Testes rodam manualmente pre-deploy. Ver [11-infraestrutura.md](./11-infraestrutura.md).
