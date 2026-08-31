# Tabela de Priorização

P0 = crítico, imediato. P1 = alto. P2 = médio. P3 = baixo/melhoria futura.

| Prioridade | Problema | Impacto | Arquivo | Linha | Solução |
|---|---|---|---|---|---|
| P0 | `shm_size` ausente no Docker Compose | Chromium crash silencioso no TV box | `docker-compose.yml` | — | Adicionar `shm_size: "512mb"` |
| P0 | `init_db()` nunca chamado no startup | Deploy sem tabela → persistência falha silenciosa | `main.py` | 22-62 | Chamar `init_db()` no lifespan |
| P1 | Sem migração de schema SQLite | DB antigo no TV box → OperationalError no insert | `core/db.py` | 71-74 | Script migração ou detect+backup+recreate |
| P1 | Dockerfile ignora `PORT` do `.env` | Porta não configurável em Docker | `Dockerfile` | 22 | CMD com env `PORT` ou shell form |
| P1 | Healthcheck em endpoint autenticado | Falso positivo de saúde do container | `docker-compose.yml` | 12 | `/health` público ou checar processo |
| P2 | `except Exception` sem log (meli.la API) | Erro mascarado; viola regra AGENTS.md | `adapters/mercadolivre.py` | 254 | Log WARNING antes de `set_result(None)` |
| P2 | Bug cadeia de locators ML redirect | Seletor alternativo nunca avaliado | `adapters/mercadolivre.py` | 303-308 | Testar `count()` em cada locator |
| P2 | `ml_session.json` chmod só no login script | Permissão aberta se copiado via scp | `scripts/ml_login.py` | 55 | chmod no deploy doc ou no adapter |
| P2 | Sem limite scraping ML paralelo | OOM no TV box 2GB | `adapters/mercadolivre.py` | 37 | Semáforo async (1 job ML) |
| P2 | README URL `/dashboard` incorreta | Confusão de acesso ao WebUI | `README.md` | 190, 404 | Corrigir para `/` |
| P2 | `AUDIT_REPORT.md` desatualizado versionado | Alucinação para IAs | `AUDIT_REPORT.md` | — | Arquivar ou atualizar |
| P2 | `task_8.md` usa `affiliate_link` | Nome errado propagado na Task 8 | `docs/tasks/planned/task_8.md` | 15-24 | Usar `affiliate_url` |
| P2 | Python 3.11 vs 3.12 documentado | Inconsistência de stack | `Dockerfile` | 1 | Alinhar image ou docs |
| P2 | Integração backend↔site inexistente | Site e SQLite isolados | — | — | Tasks 8 + 9 (planejadas) |
| P3 | Senha admin em stdout/docker logs | Exposição em logs do container | `web/routes.py` | 139-145 | Remover print; só Telegram |
| P3 | Sem CI/CD | Deploy sem gate automático de testes | — | — | GitHub Actions + pytest |
| P3 | `rotate_secret_key` cada restart | Re-login obrigatório após restart | `main.py` | 27 | Documentar ou rotacionar sob demanda |
| P3 | KV.js catch vazio | Erros KV silenciosos no edge | `site/functions/_shared/kv.js` | 20, 31 | `console.error` nos catches |
| P3 | Insert falha sem alerta ao usuário | Oferta não salva, usuário não sabe | `core/router.py` | 48-52 | Notificar admin se insert falha |
| P3 | Scheduler não implementado | Sem busca automática | — | — | Task 11 (planejada) |
| P3 | `captcha_gate` em stash | Feature pausada | git stash | — | Branch separada quando retomar |

## Resumo por prioridade

| Prioridade | Count | Foco |
|---|---|---|
| P0 | 2 | TV box estável (shm + init_db) |
| P1 | 3 | Docker config + schema migração |
| P2 | 9 | Bugs ML, docs, integração planejada |
| P3 | 7 | Melhorias operacionais e features futuras |

## Itens verificados — sem ação

| Item | Nota |
|---|---|
| Secrets no git | OK — gitignored |
| Shutdown admin-only | OK — testado |
| WebSocket admin-only | OK — testado |
| Fail-closed sem admins | OK |
| Separação backend/site | OK |
| Schema novo alinhado DATA_SCHEMA | OK |
| 109 testes passando | OK |
| ml_session fora do git | OK |
| Tailscale-only dashboard | Decisão consciente |

## Classificação de segurança (referência)

| Achado | Nível |
|---|---|
| shm_size / init_db / schema | Operacional / disponibilidade |
| Senha em logs | MÉDIO |
| ml_session chmod | MÉDIO |
| Auth dashboard T1-T8 | Íntegro |
| POST /api/offers | N/A (não existe) |
