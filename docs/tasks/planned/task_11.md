Task 11 — Scheduler: busca automática de ofertas 3x ao dia
Contexto: projeto "Offer Tracker". Até agora, toda oferta processada vem de alguém mandando
um link manualmente pro bot. Falta o componente que você pediu desde o início: um
scheduler que busca ofertas automaticamente, sem depender de link manual, 3 vezes ao dia,
usando os filtros que você definir (palavras-chave, faixa de preço, categoria).

Objetivo: implementar um job agendado (APScheduler, já é dependência indireta do projeto
via python-telegram-bot ou adicionar como dependência nova se ainda não estiver em
requirements.txt) que roda a busca automática e alimenta o mesmo pipeline já existente
(SQLite + sync com o site).

Requisitos:
1. Adicionar apscheduler a requirements.txt se ainda não estiver listado.
2. Criar core/scheduler.py com:
   - Uma função de configuração de filtros: por enquanto, ler de um arquivo simples
     data/search_filters.json (lista de termos de busca, faixa de preço opcional por
     termo) — se o arquivo não existir, criar um exemplo comentado/documentado no
     .env.example ou no próprio README explicando o formato esperado.
   - Uma função async run_scheduled_search() que, pra cada termo de busca configurado,
     usa os adapters já existentes (adapters/__init__.py: build_adapters()) da MESMA forma
     que o fluxo manual do bot usa — ou seja, reaproveite o AffiliateRouter ou uma função
     equivalente de busca por termo (confira se os adapters de Shopee e Mercado Livre já
     suportam busca por palavra-chave além de resolução de URL única; se não suportarem,
     isso pode exigir um método novo can_search()/search() na interface
     BaseMarketplaceAdapter — avalie o que já existe em adapters/base.py antes de decidir
     se adiciona um método novo ou reaproveita o que já tem).
   - Cada resultado da busca deve passar pelo MESMO pipeline de persistência e
     sincronização já existente (insert_offer com source="scheduler", seguido de
     sync_offer_to_site) — não duplicar essa lógica, reaproveitar as funções das Tasks
     4 e 9.
   - Evitar duplicar ofertas já vistas recentemente: antes de inserir, checar se já existe
     uma oferta com o mesmo produto/URL de origem nas últimas N horas (defina um critério
     razoável, ex: mesmo item_id/URL base nas últimas 24h) e pular se for duplicata.
3. Registrar o job no lifespan do FastAPI (main.py) usando um CronTrigger com os 3
   horários (ex: 9h, 15h, 21h, horário de Brasília — considere timezone explicitamente,
   não confie no timezone default do servidor).
4. Adicionar um comando /buscar_agora (admin only, seguindo o mesmo padrão de
   autorização usado em /status e /post) no bot do Telegram que dispara
   run_scheduled_search() manualmente, útil pra testar sem esperar o horário agendado.
5. Logar no EventBus o início/fim de cada execução do scheduler (quantos termos buscados,
   quantas ofertas novas encontradas, quantas puladas por duplicata) — isso já vai
   aparecer no dashboard existente sem trabalho extra, já que o dashboard já consome o
   EventBus.
6. Adicionar testes em tests/test_scheduler.py cobrindo: detecção de duplicata funciona
   (não insere de novo algo visto há pouco tempo), e o fluxo básico com adapters mockados
   insere e sincroniza corretamente ofertas novas.
7. Não alterar os adapters de forma que quebre o fluxo manual existente (link único
   mandado no bot) — qualquer método novo deve ser adicional, não substituir o que já
   funciona.

Critério de aceite: rodar /buscar_agora manualmente resulta em ofertas novas aparecendo no
SQLite e no site (via sync); rodar de novo logo em seguida não duplica as mesmas ofertas;
o job agendado aparece registrado no startup do FastAPI nos 3 horários configurados; testes
novos passam junto com o restante da suíte.