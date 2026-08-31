# Task 7.9 — Concluída

**Data:** 31/08/2026

## O que foi feito

1. **`adapters/mercadolivre.py`** — `_find_first_locator()` substitui cadeia `or` entre
   `Locator`s em `_follow_affiliate_redirect`.
2. **Handler `on_response` meli.la** — log WARNING com exceção antes de `set_result(None)`.
3. **Semáforo ML** — `_get_ml_scrape_semaphore()` + `async with` em `get_deal_info`;
   `max_concurrent_ml_scrapes` em `config.py` (default 1).
4. **`config.py` / `.env.example`** — `MAX_CONCURRENT_ML_SCRAPES=1`.
5. **`tests/test_mercadolivre_adapter.py`** — testes de locator chain e serialização do
   semáforo.

## Arquivos alterados

- `adapters/mercadolivre.py`
- `config.py`
- `.env.example`
- `tests/test_mercadolivre_adapter.py`

## Validação

- `python -m pytest tests/ -v` → **118 passed** (+2 novos)
- Sem `or page.locator` em `mercadolivre.py`
- Semáforo `_get_ml_scrape_semaphore` presente

---

Task 7.9 — Correções no adapter do Mercado Livre (bug de locator, log ausente, limite de concorrência)
Contexto: projeto Offer Tracker. A auditoria de 28-08-2026 encontrou 3 problemas em
adapters/mercadolivre.py, todos no mesmo arquivo, corrigidos juntos nesta task.

Leia AGENTS.md e docs/DECISIONS.md (seção sobre o incidente do captcha_gate) antes de
começar — captcha_gate está em git stash, NÃO toque nele nesta task, é escopo diferente.

Requisitos:

1. Linhas ~303-308 de adapters/mercadolivre.py: existe uma cadeia de seletores usando
   `or` entre objetos `Locator` do Playwright (ex: `locator1 or locator2 or locator3`).
   Isso é um bug: um objeto `Locator` do Playwright é sempre "truthy" em Python
   independente de ele encontrar algum elemento na página ou não — então o `or` sempre
   resolve pro primeiro `Locator` da cadeia, os outros nunca são de fato considerados,
   mesmo que o primeiro não encontre nada na página. Corrigir substituindo por lógica
   sequencial explícita: checar `await locator1.count() > 0` primeiro, se não encontrou
   nada aí sim tentar `locator2`, e assim por diante — só usando o `Locator` que
   efetivamente tem correspondência na página.

2. Linha ~254 de adapters/mercadolivre.py: o handler `on_response` para capturar o link
   `meli.la` tem um `except Exception:` que, em caso de falha, só faz
   `captured.set_result(None)` sem nenhum log. Adicionar um log (nível WARNING, mesmo
   padrão usado no resto do arquivo) antes desse `set_result(None)`, incluindo a exceção
   capturada, pra não ficar impossível de debugar se isso passar a falhar com frequência.

3. Limitar scraping simultâneo do Mercado Livre: hoje nada impede que duas mensagens do
   Telegram cheguem quase ao mesmo tempo e disparem dois scrapes do ML em paralelo, cada
   um abrindo seu próprio `BrowserContext` — no TV box de 2GB RAM isso é um risco real de
   OOM. Adicionar um `asyncio.Semaphore` (valor configurável via config.py, ex:
   `MAX_CONCURRENT_ML_SCRAPES` default 1) que serializa as operações de scraping do ML —
   uma requisição espera a anterior terminar antes de abrir um novo contexto de browser.
   Isso não deve bloquear o resto do bot (comandos, resolução via Shopee que não usa
   Playwright) — só serializar especificamente as operações que envolvem o Chromium do ML.

4. Não alterar a lógica de negócio de extração de dados além do que foi pedido no item 1.

Requisitos de teste:
- Adicionar teste cobrindo o fix do item 1: simular uma página onde o primeiro seletor da
  cadeia não encontra nada mas um seletor posterior encontra, confirmar que o adapter usa
  o seletor correto (isso não seria pego pelos testes antigos, porque eles provavelmente
  não cobriam o caso de "primeiro seletor vazio, segundo com resultado").
- Adicionar teste confirmando que duas chamadas simultâneas de scraping do ML são
  serializadas pelo semáforo (pode mockar o tempo de execução pra tornar o teste rápido e
  determinístico).

Critério de aceite: os testes novos passam; a suíte completa continua passando; inspecionar
o código confirma que não há mais cadeia `or` entre `Locator`s, e que existe um semáforo
limitando scrapes de ML simultâneos.
