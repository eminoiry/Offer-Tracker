# Offer Tracker — Site público (Cloudflare Pages)

Site estático de ofertas com Pages Functions. Lê e grava dados no namespace KV
`OFFERS_KV` (configurado em `wrangler.toml`).

## Dev local

```bash
cd site
cp wrangler.example.toml wrangler.toml   # 1ª vez — preencha os IDs do KV
wrangler pages dev .                     # http://localhost:8788
```

Dados de teste:

```bash
powershell -File scripts/seed-local.ps1   # Windows
bash scripts/seed-local.sh                # Mac/Linux (6 ofertas, KV local; sem instalar: usa npx wrangler)
```

Smoke test de render (preço riscado, OG tags, favicon no HTML):

```bash
node scripts/test-render.mjs
```

## Deploy

O projeto Pages tem dois ambientes no Cloudflare:

| Ambiente | O que atualiza | URL típica |
|----------|----------------|------------|
| **Production** | Site público “de verdade” | `https://<nome-do-projeto>.pages.dev` |
| **Preview** | Deploy de teste (branch/hash) | `https://<hash>.<nome-do-projeto>.pages.dev` |

**Importante:** `wrangler pages deploy` sem `--branch` usa a branch do git local (`main`).
Se a **production branch** configurada no dashboard for outra (ex.: `production`), o deploy
vai para **Preview** — a URL pública não muda.

Confira em: Workers & Pages → seu projeto → Settings → Builds & deployments →
**Production branch**.

### Deploy em production (CLI)

Substitua `<PAGES_PROJECT_NAME>` e `<PRODUCTION_BRANCH>` pelos valores do seu projeto
(nomes ficam no dashboard; **não** commite IDs ou tokens no repo):

**Nunca faça deploy de `.`**: isso publica `.dev.vars` (token) e `wrangler.toml` (IDs do KV)
como arquivos públicos. Monte antes a pasta `dist/` só com os arquivos públicos:

```bash
cd site
bash scripts/build-dist.sh
npx wrangler pages deploy dist \
  --project-name <PAGES_PROJECT_NAME> \
  --branch <PRODUCTION_BRANCH> \
  --commit-dirty=true
```

(O wrangler lê `functions/` da pasta atual; por isso rode de dentro de `site/`.)
Depois do deploy, confira que `/.dev.vars` e `/wrangler.toml` dão 404 no site.

Confirme no dashboard que o deploy aparece como **Production**, não Preview. Alternativa:
promover um preview recente pelo painel (Promote to production).

### Aviso “uncommitted changes”

Se o wrangler mostra que o diretório git tem **alterações não commitadas**, é só um aviso:
ele vai enviar o que está no disco agora, não um commit específico. Não é erro.

- `--commit-dirty=true` **silencia** o aviso (não muda o conteúdo do deploy).
- Para produção, prefira commitar antes ou aceite deployar o working tree local de forma
  consciente.

### Preview vs API / curl

URLs de **preview** podem estar protegidas por Cloudflare Access (redirect 302 para login).
Para testar `POST /api/offers` ou o site público, use sempre a URL de **production**.

O backend homelab (Task 9) também deve chamar a URL de **production**, não preview.

### KV binding em production

No dashboard: Settings → Functions → **KV namespace bindings** → `OFFERS_KV` apontando ao
namespace de produção. Sem isso, `POST /api/offers` pode retornar 500 após auth ok.

Detalhes completos: `docs/DEPLOYMENT.md`.

## `SYNC_API_TOKEN` — autenticação do POST /api/offers

O endpoint `POST /api/offers` exige um token compartilhado entre o backend Python e o
Cloudflare Pages. **Nunca** coloque esse valor no frontend nem commite no repositório.

### Produção (Cloudflare Pages)

1. Gere um token forte (ex.: `openssl rand -hex 32`).
2. Configure como secret no projeto Pages:

```bash
cd site
wrangler pages secret put SYNC_API_TOKEN
# wrangler pede o valor interativamente
```

Ou pelo dashboard: Workers & Pages → seu projeto → Settings → Environment variables →
Add variable → type **Secret** → name `SYNC_API_TOKEN`.

O backend homelab deve usar o mesmo valor em `SITE_SYNC_TOKEN` no `.env` (Task 9).

### Dev local

Crie `site/.dev.vars` (gitignored) com:

```
SYNC_API_TOKEN=seu-token-local-de-teste
```

`wrangler pages dev` carrega secrets de `.dev.vars` automaticamente.

## Testar POST /api/offers manualmente

**Nunca** coloque tokens reais em arquivos versionados. Use variável de ambiente, prompt
interativo do wrangler, ou `site/.dev.vars` (gitignored).

### Dev local

Substitua `TOKEN` pelo valor em `site/.dev.vars`:

```bash
curl -s -X POST "http://localhost:8788/api/offers" \
  -H "Authorization: Bearer TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "slug": "teste-curl",
    "marketplace": "shopee",
    "title": "Produto de teste via curl",
    "price": 99.9,
    "image_url": "https://example.com/img.jpg",
    "affiliate_url": "https://example.com/affiliate",
    "source": "bot",
    "created_at": "2026-08-31T12:00:00Z"
  }'
```

PowerShell: use `curl.exe` (o alias `curl` do PowerShell **não** é o curl real). JSON
grande: `--data-binary "@site/scripts/test-post-offer.json"`.

### Production

1. Confirme que a function está no ar (deploy em **production**):

```bash
curl -s "https://<nome-do-projeto>.pages.dev/api/offers"
```

Esperado com Task 8 deployada: `{"error":"Method not allowed"}` (JSON). HTML “Redirecting…”
indica deploy antigo ainda em production.

2. POST com token (substitua `TOKEN` e a URL):

```powershell
curl.exe -s -w "`nHTTP %{http_code}`n" -X POST "https://<nome-do-projeto>.pages.dev/api/offers" `
  -H "Authorization: Bearer TOKEN" `
  -H "Content-Type: application/json" `
  --data-binary "@site/scripts/test-post-offer.json"
```

Respostas esperadas:

| Situação | Status | Corpo |
|----------|--------|-------|
| Sucesso | 200 | `{"ok":true,"slug":"teste-curl"}` |
| Sem token / token errado | 401 | `{"error":"Unauthorized"}` |
| Campo faltando | 400 | `{"error":"Missing required field: ..."}` |
| Método não permitido | 405 | `{"error":"Method not allowed"}` |

### GET /api/offers (listar KV)

Bearer token igual ao POST. Resposta `{ "offers": [...] }` com `on_homepage` e `has_lp`.
Implementação em `_shared/list_offers.js` (otimizada: sem `kv.get` por item na grade).

Teste offline: `node scripts/test-list-offers.mjs`.

### POST /api/offers/remove

Corpo JSON com `slugs`, `remove_from_homepage`, `remove_lp` (ver `docs/DATA_SCHEMA.md`).

Após sucesso em production, confira:

- `GET https://<nome-do-projeto>.pages.dev/oferta/teste-curl` — landing page
- Com `list_on_homepage: true` no POST: oferta também na grade em `GET /`
- Com `list_on_homepage: false` (default): LP existe, grade **não** inclui a oferta

Após sucesso em dev local:

- `GET http://localhost:8788/oferta/teste-curl` — landing page com botão "Comprar agora"
- `GET http://localhost:8788/` — grade só se o POST incluiu `list_on_homepage: true`
