Task 5 — Migrar scraping do Mercado Livre para Playwright assíncrono
Contexto: projeto "Offer Tracker" (FastAPI + Telegram bot rodando num único processo
assíncrono). O adapter adapters/mercadolivre.py usa Playwright para scraping do Mercado
Livre. Se ele estiver usando a API síncrona do Playwright (playwright.sync_api) dentro de
um app assíncrono, cada scraping bloqueia o event loop inteiro — travando o dashboard, o
bot do Telegram respondendo a outras mensagens, e futuramente as páginas do site, enquanto
uma única extração do ML está rodando.

Objetivo: garantir que o scraping do ML nunca bloqueie o restante da aplicação.

Requisitos:
1. Primeiro, inspecionar adapters/mercadolivre.py e adapters/browser.py e confirmar qual
   API do Playwright está em uso hoje (sync_api ou async_api). Reportar isso no início da
   task antes de qualquer mudança.
2. Se estiver usando sync_api: migrar para playwright.async_api em browser.py e
   mercadolivre.py — isso inclui trocar sync_playwright() por async_playwright(),
   tornar as funções de navegação, clique e extração (page.goto, page.click,
   interceptação do XHR de compartilhamento, etc.) em funções async com await, e ajustar
   quem chama esses métodos (o AffiliateRouter e o bot/telegram_bot.py) para dar await
   nessas chamadas também, já que o projeto já roda em contexto asyncio (FastAPI).
3. Manter o comportamento do singleton de browser compartilhado (browser.py) — só
   adaptando para o padrão assíncrono, sem abrir uma instância nova de browser por
   requisição.
4. Se por algum motivo a migração completa pra async_api não for viável numa parte
   específica do código, como alternativa aceitável envolva a chamada síncrona com
   asyncio.get_event_loop().run_in_executor(None, ...) para não bloquear o loop principal
   — mas prefira a migração completa para async_api sempre que possível.
5. Rodar scripts/test_adapters.py (smoke test já existente) depois da migração pra
   confirmar que o fluxo ainda funciona.
6. Não alterar a lógica de negócio de extração (quais seletores usar, como interpretar o
   preço, etc.) — só a forma de execução (síncrona → assíncrona).

Critério de aceite: uma extração do ML em andamento não impede o dashboard de responder a
outras requisições simultâneas nem o bot de responder a outras mensagens do Telegram
nesse meio tempo; scripts/test_adapters.py continua passando.