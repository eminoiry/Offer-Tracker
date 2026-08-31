Task 6 — Smoke tests para o scraper do Mercado Livre
Contexto: projeto "Offer Tracker". Os 44 testes existentes cobrem config, models, router,
o adapter do Shopee e o url_resolver, mas o adapter do Mercado Livre (adapters/
mercadolivre.py), que é scraping via Playwright e o ponto mais frágil do sistema (quebra
com mudança de seletor do site, UI nova, sessão expirada), não tem nenhum teste.

Objetivo: adicionar uma camada mínima de smoke tests que detecte quebra estrutural do
scraper sem depender de rodar contra o site real do Mercado Livre em todo test run (isso
seria lento, flaky e poderia disparar bloqueio anti-bot).

Requisitos:
1. Criar tests/test_mercadolivre_adapter.py.
2. Usar mocks/fixtures do Playwright (a própria lib tem suporte a isso, ou usar
   unittest.mock para simular objetos Page) para testar, sem rede real:
   - can_handle() do MercadoLivreAdapter reconhece corretamente URLs válidas de ML
     (mercadolivre.com.br, meli.la) e rejeita URLs de outros domínios.
   - A função de extração de dados do produto (título, preço, imagem) processa
     corretamente um HTML/DOM de exemplo salvo como fixture (capturar um snapshot real
     anonimizado de uma página de produto do ML e salvar em tests/fixtures/, sem dados
     sensíveis).
   - O parser de preço em formato brasileiro (vírgula decimal) funciona com casos como
     "R$ 1.234,56" e casos de borda (preço com desconto, faixa de preço).
   - O fluxo de detecção de sessão expirada (da Task 3, se já implementada; senão, deixar
     esse teste com skip e um comentário TODO referenciando a Task 3) reconhece
     corretamente o cenário de redirect pra tela de login.
3. Não escrever testes que dependam de acessar mercadolivre.com.br de verdade — tudo deve
   rodar offline, contra fixtures/mocks, pra não ficar flaky nem correr risco de detecção
   anti-bot durante CI/execução local repetida.
4. Garantir que os testes novos rodem junto com o restante via
   python -m pytest tests/ -v sem quebrar nenhum dos 44 existentes.

Critério de aceite: tests/test_mercadolivre_adapter.py existe, roda offline, cobre pelo
menos can_handle(), extração de dados via fixture e parsing de preço; suíte completa
(44 + novos) passa.