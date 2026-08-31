Task 7 — Cloudflare Pages Functions: site público (grade + LP)
Contexto: projeto "Offer Tracker" (backend Python/FastAPI já existente, rodando num
homelab). Vamos criar a parte pública do projeto: um site servido via Cloudflare Pages,
usando Pages Functions (JavaScript, runtime Cloudflare Workers) para renderizar páginas
dinamicamente a partir de dados guardados no Cloudflare KV — sem depender do backend
Python estar online.

Objetivo: criar a estrutura do site em uma pasta nova na raiz do projeto, ex: site/, com:

1. site/functions/index.js — Pages Function pra rota GET / (grade de ofertas):
   - Lê do KV (binding chamado OFFERS_KV, já deve estar disponível via env no contexto da
     function) a chave "offers:recent", que contém um JSON com um array de até 100 objetos
     de oferta, cada um com: slug, marketplace, title, price, image_url, created_at
     (NÃO incluir affiliate_link na listagem da grade — isso só aparece na LP individual).
   - Se a chave não existir ainda (site recém-criado, sem ofertas), renderizar uma grade
     vazia com mensagem amigável ("Nenhuma oferta ainda, volte em breve!") em vez de
     quebrar.
   - Renderizar HTML simples e responsivo (CSS inline ou em site/functions/_assets, sem
     dependência de build step tipo React/Vue — mantenha vanilla HTML/CSS/JS, já que Pages
     Functions não tem um bundler de frontend configurado neste projeto): grid de cards,
     cada card com imagem, título, preço, marketplace, e um link pra /oferta/<slug>.
   - Ordenar por created_at desc (o array já deve vir ordenado do lado do backend Python,
     mas trate defensivamente caso não esteja).

2. site/functions/oferta/[slug].js — Pages Function pra rota GET /oferta/:slug (LP
   individual):
   - Lê do KV a chave "offer:<slug>" (JSON com todos os campos, incluindo
     affiliate_link).
   - Se a chave não existir, retornar HTTP 404 com uma página simples "Oferta não
     encontrada ou expirada" com um botão pra voltar pra grade.
   - Renderizar uma página com: imagem grande, título, preço, marketplace, um botão
     "Comprar" (bem destacado, cor de call-to-action) que linka DIRETO para o
     affiliate_link (target="_blank", rel="noopener"), e um botão secundário "Ver mais
     ofertas" que linka para "/".
   - Importante: o botão "Comprar" precisa ser um link <a href> normal (não JS/fetch),
     porque o requisito de negócio é que o navegador registre o Referer da navegação
     saindo desta página em direção ao marketplace — não usar redirect server-side nem
     rel="noreferrer" (isso quebraria o propósito do fluxo).

3. site/functions/_shared/render.js (ou nome equivalente) — funções auxiliares de
   template compartilhadas entre index.js e oferta/[slug].js (escape de HTML pra evitar
   XSS ao interpolar title/marketplace vindos do KV, formatação de preço em R$, cabeçalho/
   rodapé comum).

4. site/wrangler.toml (ou o arquivo de config que o Cloudflare Pages Functions usar hoje
   para bindings de KV em ambiente de desenvolvimento local com `wrangler pages dev`) —
   configurar o binding OFFERS_KV apontando pro namespace criado manualmente (deixe um
   placeholder claro tipo "SEU_NAMESPACE_ID_AQUI" com comentário indicando que precisa
   preencher com o ID real do painel Cloudflare).

5. Não implementar ainda a rota de escrita (POST /api/offers) — isso é a Task 8, separada
   de propósito porque envolve autenticação e é mais sensível.

6. Não mexer em nada do código Python existente nesta task — escopo é só a pasta site/
   nova.

Critério de aceite: rodando `wrangler pages dev site` localmente com um valor de teste
inserido manualmente no KV local (via `wrangler kv:key put` no namespace de dev), acessar
http://localhost:8788/ mostra a grade, e http://localhost:8788/oferta/<slug-de-teste>
mostra a LP com o botão "Comprar" apontando pro link certo.