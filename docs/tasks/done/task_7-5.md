Task 7.5 — Limpeza do site (Cloudflare Pages)
Contexto: projeto "Offer Tracker". A auditoria encontrou um arquivo estático no site que
pode causar confusão/loop de redirecionamento, já que a rota já é servida por uma Pages
Function.

Requisitos:
1. Localizar site/index.html (ou onde estiver, na pasta do site Cloudflare Pages) — ele
   faz `window.location.replace("/")`, mas a rota GET / já é totalmente servida por
   functions/index.js. Remover esse arquivo estático, já que ele não cumpre nenhuma função
   e é uma fonte de confusão (dois handlers concorrendo pela mesma rota).
2. Depois de remover, testar localmente (`wrangler pages dev site`, ou equivalente já
   documentado no site/README.md) que GET / continua funcionando normalmente, servido só
   pela Pages Function.
3. Revisar rapidamente se há outros arquivos estáticos na pasta pública do site (ex:
   public/ ou raiz do projeto Pages) que dupliquem rotas já cobertas por Pages Functions, e
   reportar (sem necessariamente remover, a menos que seja claramente redundante como este
   caso) qualquer outro caso semelhante encontrado.
4. Não alterar a lógica das Pages Functions (index.js, oferta/[slug].js, _shared/*) nesta
   task — escopo é só remoção de arquivo estático redundante e verificação.

Critério de aceite: site/index.html removido (ou outro nome equivalente encontrado); GET /
funciona normalmente via wrangler pages dev; nenhuma rota quebrada.