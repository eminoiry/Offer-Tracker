Task 12 — Scheduler: busca automática de ofertas 3x ao dia
Contexto: projeto "Offer Tracker". Até agora, toda oferta processada vem de alguém mandando
um link manualmente pro bot. Falta o componente que busca ofertas automaticamente, 3 vezes
ao dia, usando filtros configuráveis (palavras-chave, faixa de preço, categoria).

**Publicação no site (após adendos Task 10):** o scheduler é o **único** fluxo que publica
na **grade** (`offers:recent`) sem passar pelo `/review`. Usuários do bot recebem LP
imediata mas não entram na grade até aprovação admin. Ver `docs/tasks/done/task_10-adendos.md`.

Dependência: **Task 11** (ML httpx) recomendada — o scheduler multiplica resoluções ML;
Playwright+captcha em volume degrada o job. Adendos Task 10 concluídos.

Objetivo: job agendado (APScheduler) que alimenta o mesmo pipeline de persistência e sync
já existente (SQLite + Cloudflare KV).

Requisitos:
1. Adicionar apscheduler a requirements.txt se ainda não estiver listado.
2. Criar `core/scheduler.py` com:
   - Filtros em `data/search_filters.json` (termos, faixa de preço opcional) — documentar
     formato se o arquivo não existir.
   - `async run_scheduled_search()` usando adapters (`build_adapters()`) e busca por termo
     (avaliar `BaseMarketplaceAdapter` — método `search()` se necessário).
   - **Pipeline de publicação (Tasks 10-2, 10-4-2):** para cada oferta nova:
     1. `deal = await router.resolve(product_url, source="scheduler")` — persiste no SQLite
        e sincroniza **LP** via `sync_offer_lp_to_site()` (automático no `resolve()`).
     2. Obter `offer_id` (ex.: `get_offer_by_slug(deal.slug)` após resolve).
     3. `await publish_offer_to_site(offer_id)` — grava LP idempotente + adiciona à grade
        (`sync_offer_to_site(..., list_on_homepage=True)`).
   - **Não** chamar só `sync_offer_to_site` no resolve — a grade exige `publish_offer_to_site`.
   - Evitar duplicatas: mesma URL/item_id nas últimas 24h → pular.
3. Registrar job no lifespan do FastAPI (`main.py`) com CronTrigger (ex.: 9h, 15h, 21h
   **America/Sao_Paulo**).
4. Comando `/buscar_agora` (admin only) dispara `run_scheduled_search()` manualmente.
5. Logar no EventBus: termos buscados, ofertas novas, duplicatas puladas.
6. Testes em `tests/test_scheduler.py`: duplicata; fluxo mockado insere + `publish_offer_to_site`.
7. Não quebrar fluxo manual do bot (métodos novos nos adapters são adicionais).

Critério de aceite: `/buscar_agora` insere ofertas no SQLite e na **grade** do site; segunda
execução não duplica; job nos 3 horários no startup; testes novos + suite verde.
