# Task 8 — Concluída

**Data:** 31/08/2026

## O que foi feito

1. **`site/functions/api/offers.js`** — `POST /api/offers` com:
   - 405 para métodos não-POST
   - Auth `Authorization: Bearer <SYNC_API_TOKEN>` (401 genérico se falha)
   - Validação de payload com mensagens por campo (400)
   - Grava `offer:<slug>` (JSON completo com `affiliate_url`)
   - Atualiza `offers:recent` (sem `affiliate_url`, máx. 100, mais recente primeiro)
   - 200 `{ ok: true, slug }` em sucesso; 500 genérico em falha de KV
2. **`site/README.md`** — Dev, deploy, configuração de `SYNC_API_TOKEN` e exemplo curl.
3. **`site/wrangler.example.toml`** — Comentário sobre secret e `.dev.vars`.
4. **`site/scripts/test-post-offer.json`** / **`test-post-missing-slug.json`** — Fixtures para teste manual.

## Arquivos alterados

- `site/functions/api/offers.js` (novo)
- `site/README.md` (novo)
- `site/wrangler.example.toml`
- `site/scripts/test-post-offer.json` (novo)
- `site/scripts/test-post-missing-slug.json` (novo)

## Validação (critério de aceite)

`wrangler pages dev` + `site/.dev.vars` com `SYNC_API_TOKEN`:

| Teste | Resultado |
|-------|-----------|
| POST sem token | 401 `Unauthorized` |
| POST token errado | 401 `Unauthorized` |
| POST sem `slug` | 400 `Missing required field: slug` |
| POST válido | 200 `{"ok":true,"slug":"teste-curl"}` |
| GET `/api/offers` | 405 |
| `GET /` após POST | slug `teste-curl` na grade |
| `GET /oferta/teste-curl` | título da oferta renderizado |

Sem mudança no backend Python (sync homelab → KV é Task 9).

---

Task 8 — Endpoint de escrita autenticado (POST /api/offers)
Contexto: projeto "Offer Tracker". A Task 7 criou as rotas públicas de leitura do site
(site/functions/). Agora precisamos da rota que o backend Python do homelab vai chamar
pra gravar uma oferta nova no KV, disponibilizando ela pro site instantaneamente.

Objetivo: criar site/functions/api/offers.js implementando POST /api/offers, protegido
por um segredo compartilhado (nunca exposto no frontend).

Requisitos:
1. A function deve aceitar apenas método POST; qualquer outro método retorna 405.
2. Autenticação: exigir um header Authorization: Bearer <token>, comparando com uma
   variável de ambiente/secret do Cloudflare Pages chamada SYNC_API_TOKEN (configurada
   via painel da Cloudflare ou `wrangler pages secret put`, não hardcoded no código). Se o
   token não bater, retornar 401 sem revelar detalhes do motivo da falha.
3. Corpo esperado (JSON): { slug, marketplace, title, price, image_url, affiliate_url,
   source, created_at }. Validar que todos os campos obrigatórios estão presentes e com
   tipos corretos (slug e title como string não vazia, price como número, etc.) — se
   inválido, retornar 400 com mensagem clara do campo problemático.
4. Ao receber um payload válido:
   a. Gravar no KV a chave "offer:<slug>" com o JSON completo (incluindo
      affiliate_url).
   b. Atualizar a chave "offers:recent": ler o array atual (ou array vazio se não
      existir), inserir a nova oferta no início (mais recente primeiro), remover
      affiliate_url do objeto antes de guardar nesse array (a listagem da grade não
      precisa do link de afiliado, só a LP individual precisa), truncar o array pra no
      máximo 100 itens (remover os mais antigos que excederem o limite), e gravar de
      volta.
   c. Retornar 200 com { ok: true, slug } em caso de sucesso.
5. Tratar erros de escrita no KV com try/catch, retornando 500 com mensagem genérica (não
   vazar detalhes internos) e, se possível, logar o erro (console.error, que aparece nos
   logs do Cloudflare Pages).
6. Adicionar ao final de site/README.md (crie esse arquivo se não existir) uma seção
   documentando: como gerar/configurar o SYNC_API_TOKEN via wrangler, e um exemplo de
   chamada curl pra testar o endpoint manualmente.

Critério de aceite: chamar o endpoint com curl e o token correto grava a oferta e ela
aparece imediatamente em GET / e GET /oferta/<slug>; chamar sem token ou com token errado
retorna 401 e não grava nada; payload incompleto retorna 400 com mensagem específica do
campo faltando.
