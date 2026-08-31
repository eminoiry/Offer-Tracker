# Task 7.6 — Concluída

**Data:** 31/08/2026

## O que foi feito

1. **`docker-compose.yml`** — adicionado `shm_size: "512mb"` ao serviço `offer-tracker`.
2. **`main.py`** — `init_db()` chamado no início do lifespan (antes de `rotate_secret_key`, bot e adapters), com log no EventBus.
3. **`Dockerfile`** — `CMD` alterado de `uvicorn ... --port 8000` para `python main.py`, que já usa `settings.host` e `settings.port` do `.env`.

## Arquivos alterados

- `docker-compose.yml`
- `main.py`
- `Dockerfile`

## Validação

- `python -m pytest tests/ -v` → **109 passed**
- Script de verificação local: banco inexistente + lifespan → tabela `offers` criada; `PORT=9876` lido por `Settings`
- **Docker:** não disponível neste ambiente (Windows dev). No TV box, confirmar:
  - `docker exec <container> df -h /dev/shm` → ~512M
  - primeiro start sem `data/offers.db` → `.tables` mostra `offers`
  - `PORT` no `.env` reflete na porta do processo (ajustar mapping no compose se porta ≠ 8000)

---

Task 7.6 — shm_size, init_db no startup, PORT dinâmico
Contexto: projeto Offer Tracker. A auditoria de 28-08-2026 encontrou 3 problemas
independentes de infraestrutura, todos de baixo risco e poucas linhas cada, então serão
corrigidos juntos nesta task.

Leia AGENTS.md e docs/DATA_SCHEMA.md antes de começar.

Requisitos:

1. docker-compose.yml: adicionar `shm_size: "512mb"` ao serviço (já está documentado como
   obrigatório em docs/DEPLOYMENT.md, mas nunca foi de fato adicionado ao compose real —
   sem isso o Chromium do Playwright pode crashar/travar silenciosamente em produção).

2. main.py: confirmar que `init_db()` (de core/db.py) é chamado explicitamente no lifespan
   de startup da aplicação FastAPI, ANTES de qualquer outra coisa que possa tocar o banco
   (bot, adapters). Hoje `init_db()` só é chamado dentro dos testes (tests/test_db.py),
   nunca no startup real — então um deploy novo, sem tabela criada ainda, sofre uma
   exceção silenciosa na primeira tentativa de insert (capturada pelo `except Exception`
   já existente em core/db.py, que loga mas retorna None, então o usuário recebe o link
   normalmente e a oferta simplesmente não é salva, sem erro visível).

3. Dockerfile: o `CMD` hoje fixa `--port 8000` (ou equivalente) ignorando a variável de
   ambiente PORT definida em config.py/Settings. Ajustar pra usar a porta configurada via
   variável de ambiente (ex: `CMD ["sh", "-c", "python main.py"]` se main.py já lê
   `settings.port` internamente pro uvicorn, OU usar `${PORT:-8000}` no CMD se for
   uvicorn direto na linha de comando — confira como o projeto inicia o servidor hoje e
   ajuste da forma que fizer sentido pra esse padrão específico, sem mudar a forma como o
   servidor é iniciado, só garantindo que a porta é configurável de verdade).

4. Não alterar nenhuma outra lógica além do que foi pedido.

Critério de aceite: `docker compose up -d --build` sobe o serviço com `/dev/shm` de 512mb
(confirme com `docker exec <container> df -h /dev/shm`); um banco `data/offers.db`
inexistente é criado automaticamente no primeiro startup, com a tabela `offers` já
presente (confirme com `sqlite3 data/offers.db ".tables"` logo após o primeiro start);
mudar a variável PORT no .env e resubir reflete a porta nova.
