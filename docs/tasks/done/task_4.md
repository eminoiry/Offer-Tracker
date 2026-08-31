Task 4 — Migrar estado em memória para SQLite (base para histórico de ofertas)
Contexto: projeto "Offer Tracker". Hoje todo o estado (logs, status, ofertas processadas)
vive em memória (EventBus singleton, deque de 200 logs, sem banco de dados) — se o
processo reiniciar, tudo se perde. O próximo passo do projeto é construir um site com
grade de ofertas, histórico de 100 itens e landing pages persistentes por oferta, e isso
depende de existir uma camada de dados persistente. Esta task NÃO é o site em si — é só a
fundação de dados.

Objetivo: introduzir SQLite como armazenamento persistente de ofertas, sem quebrar o
funcionamento atual do bot nem do dashboard.

Requisitos:
1. Adicionar SQLite via sqlite3 da stdlib ou SQLAlchemy (escolha SQLAlchemy se o projeto
   já tende a crescer, dado que o próximo passo envolve mais queries — mas mantenha
   simples, sem over-engineering de ORM completo se não for necessário). Adicionar a
   dependência em requirements.txt se usar SQLAlchemy.
2. Criar core/db.py com:
   - Inicialização do banco em data/offers.db (criar o arquivo se não existir, criar a
     pasta data/ se necessário).
   - Tabela offers com colunas: id (PK autoincrement), slug (TEXT UNIQUE), marketplace
     (TEXT), title (TEXT), price (REAL), image_url (TEXT), affiliate_url (TEXT), source
     (TEXT — valores possíveis: "bot" ou "scheduler", mesmo que "scheduler" só seja usado
     numa task futura), created_at (TEXT ISO 8601 ou DATETIME).
   - Função para gerar slug único a partir do título (slugify + sufixo curto do id ou
     hash, pra evitar colisão entre ofertas com título parecido).
   - Funções CRUD básicas: insert_offer(deal_data, marketplace, source), get_offer_by_slug
     (slug), get_recent_offers(limit=100).
3. No pipeline core/router.py (AffiliateRouter.resolve), depois que o adapter retorna o
   DealData com sucesso, persistir a oferta no banco via insert_offer, ANTES de devolver o
   resultado pro bot/telegram_bot.py. Se a inserção falhar, logar o erro no EventBus mas
   não quebrar o fluxo de resposta pro usuário do Telegram (a pessoa ainda deve receber o
   link mesmo que a persistência falhe — logar e seguir).
4. Manter o EventBus e o deque de logs em memória como estão — essa task troca só a
   camada de "ofertas processadas", não o sistema de log ao vivo do dashboard.
5. Adicionar testes em tests/test_db.py cobrindo: criação do banco do zero, insert_offer
   gera slug único mesmo com títulos duplicados, get_recent_offers respeita o limite e a
   ordenação por created_at desc.
6. Atualizar o README.md: seção "Notas Técnicas" deixa de dizer "tudo em memória... sem
   banco de dados" e passa a descrever a tabela offers e onde o arquivo .db fica.
7. Não implementar ainda as rotas do site (grade, LP individual, scheduler 3x/dia) — isso
   é a próxima etapa do projeto, fora do escopo desta task.

Critério de aceite: rodar o bot e mandar um link de produto real (Shopee ou ML) resulta
numa linha nova na tabela offers do SQLite, com slug único; reiniciar o processo mantém o
histórico; os testes novos e os 44 já existentes passam.