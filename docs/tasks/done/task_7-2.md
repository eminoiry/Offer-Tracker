Task 7.2 — Padronizar o schema de dados (backend ↔ site)
Contexto: projeto "Offer Tracker". A auditoria (AUDIT_REPORT.md, seções 3 e 6) encontrou
divergências de schema entre o que o SQLite do backend produz e o que o site Cloudflare
espera consumir. Isso precisa ser resolvido ANTES de implementar o endpoint de escrita
(Task 8), senão ele vai propagar os nomes/tipos errados pro KV.

Divergências confirmadas a corrigir:
- D1: coluna SQLite se chama `affiliate_link`, mas o modelo de domínio (DealData) e o site
  usam `affiliate_url`. PADRONIZAR EM `affiliate_url` em todo o backend (coluna SQLite,
  query dict, qualquer lugar que referencie `affiliate_link`).
- D2: campo `source_url` (URL original do produto, antes da resolução de afiliado) existe
  em DealData mas não tem coluna correspondente na tabela `offers`. Adicionar coluna
  `source_url TEXT`.
- D7/I4: coluna `price` está tipada como String no SQLite (deveria ser numérica). Migrar
  para `Float`.
- I5: `original_price` e `discount_percent` existem em DealData mas não são persistidos.
  Adicionar as duas colunas (`original_price FLOAT NULL`, `discount_percent FLOAT NULL`).

Requisitos:
1. Antes de alterar o schema, verificar quantas linhas existem hoje em data/offers.db
   (SELECT COUNT(*) FROM offers). Se for um número pequeno (ex: menos de 20, tipicamente
   dados de teste da fase de desenvolvimento), a abordagem mais simples é: fazer backup do
   arquivo atual (copiar para data/offers.db.bak-<timestamp>), dropar a tabela, recriar com
   o schema novo. Documente essa decisão no commit/PR. Se houver volume relevante de dados
   reais, escrever uma migração que copie os dados existentes preservando o que for
   possível (ex: `affiliate_link` → `affiliate_url` é uma renomeação direta; `source_url`,
   `original_price`, `discount_percent` ficam NULL para linhas antigas que não tinham esses
   dados).
2. Atualizar core/db.py: schema da tabela, todas as queries (insert_offer,
   get_offer_by_slug, get_recent_offers) para usar os nomes/tipos novos.
3. Atualizar core/router.py e qualquer outro lugar que monte o dict/objeto de oferta pra
   persistir, garantindo que os campos de DealData (`affiliate_url`, `source_url`,
   `original_price`, `discount_percent`) sejam passados corretamente pro insert_offer.
4. Garantir que `price` é sempre gravado e lido como número (float), nunca como string, em
   toda a cadeia (DealData → insert_offer → query de leitura).
5. Atualizar tests/test_db.py e qualquer outro teste que referencie os nomes antigos de
   campo (`affiliate_link`, price como string).
6. Não alterar nada do lado do site (Cloudflare Pages Functions) nesta task — ele já
   espera os nomes corretos (`affiliate_url`, etc.); essa task só ajusta o backend pra
   produzir o formato certo. A conexão entre os dois é a Task 8, ainda não feita.
7. Atualizar o README.md (seção do schema da tabela offers, se documentada) refletindo os
   nomes e tipos novos.

Critério de aceite: rodar os testes de tests/test_db.py e tests/test_router.py (ou onde
quer que a persistência seja testada) passa; inspecionar o schema real do
data/offers.db (PRAGMA table_info(offers)) mostra affiliate_url, source_url,
original_price, discount_percent, e price como REAL/FLOAT.