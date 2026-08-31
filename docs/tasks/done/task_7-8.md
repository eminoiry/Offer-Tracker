# Task 7.8 — Concluída

**Data:** 31/08/2026

## O que foi feito

1. **`web/routes.py`** — `GET /health` público (sem auth). Verifica SQLite com `SELECT 1`.
   Retorna `200 {"status": "ok"}` ou `503 {"status": "unavailable"}` sem detalhes sensíveis.
2. **`docker-compose.yml`** — healthcheck aponta a `http://localhost:8000/health` (via
   `python urllib`, imagem slim sem curl). `timeout: 5s`, `interval: 30s`, `retries: 3`.
3. **`tests/test_health.py`** — 2 testes: 200 sem auth e sem cookie de sessão.

## Arquivos alterados

- `web/routes.py`
- `docker-compose.yml`
- `tests/test_health.py` (novo)

## Validação

- `python -m pytest tests/ -v` → **116 passed**
- `GET /health` via TestClient → 200 sem cookie

## Docker (TV box)

Confirmar após deploy: `docker compose ps` → healthy; `curl http://localhost:8000/health` → 200.

---

Task 7.8 — Health check desacoplado de autenticação
Contexto: projeto Offer Tracker. O `docker-compose.yml` (ou a documentação de deploy)
referencia `/api/status` como endpoint de healthcheck, mas essa rota exige autenticação
admin — um healthcheck do Docker não tem cookie de sessão, então sempre recebe 401/403 e
o Docker interpretaria o serviço como "unhealthy" mesmo quando está funcionando
normalmente (ou, se o healthcheck não estiver de fato configurado no compose ainda, isso é
uma lacuna a fechar).

Requisitos:

1. Em web/routes.py, adicionar uma rota `GET /health` SEM autenticação, que faz uma
   verificação mínima e rápida (ex: consegue abrir uma conexão com o SQLite e rodar um
   `SELECT 1`) e retorna HTTP 200 com um JSON simples `{"status": "ok"}` se tudo estiver
   bem, ou HTTP 503 se a verificação falhar. Não expor nenhuma informação sensível nessa
   rota (sem detalhes de erro, sem versão de dependências, sem paths de sistema).

2. Em docker-compose.yml, adicionar (ou corrigir, se já existir apontando pro endpoint
   errado) a diretiva `healthcheck` do serviço, usando `curl` ou `wget` contra
   `http://localhost:8000/health` (ajustar a porta se for dinâmica, conforme a Task 7.6).
   Intervalo e timeout razoáveis (ex: `interval: 30s`, `timeout: 5s`, `retries: 3`).

3. Adicionar um teste em tests/test_web_admin.py (ou um arquivo novo
   tests/test_health.py) confirmando que `GET /health` responde 200 sem qualquer cookie de
   sessão.

Critério de aceite: `docker compose ps` mostra o serviço como "healthy" depois de subir
normalmente; `curl http://localhost:8000/health` sem nenhum header de auth retorna 200;
teste novo passa.
