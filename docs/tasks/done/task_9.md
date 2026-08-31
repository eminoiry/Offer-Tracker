# Task 9 — Concluída

**Data:** 31/08/2026

## O que foi feito

1. **`config.py`** — `site_sync_url` e `site_sync_token` (SecretStr).
2. **`.env.example`** — `SITE_SYNC_URL` e `SITE_SYNC_TOKEN` documentados (placeholders vazios).
3. **`core/site_sync.py`** — `sync_offer_to_site(offer: dict) -> bool`: POST com httpx,
   timeout 5s, Bearer auth, payload `affiliate_url` (Task 8), best-effort com EventBus.
4. **`core/router.py`** — após `insert_offer`, busca linha persistida e chama sync;
   resultado em `deal.site_synced`.
5. **`core/models.py`** — campo `site_synced: bool = False` em `DealData`.
6. **`core/db.py`** — `get_offer_by_id()` para montar payload com `slug` e `created_at`.
7. **`tests/test_site_sync.py`** — 6 testes (sucesso, timeout, 401, 500, skip sem config,
   router dispara sync com payload correto). Sem rede real.

## Arquivos alterados

- `config.py`
- `.env.example`
- `core/site_sync.py` (novo)
- `core/router.py`
- `core/models.py`
- `core/db.py`
- `tests/test_site_sync.py` (novo)
- `README.md`, `site/README.md` (status)

## Validação

- `python -m pytest tests/ -v` → **124 passed**
- Critério de aceite: mocks cobrem sucesso/falhas; router integração verifica chamada HTTP.

## Configuração em produção (homelab)

No `.env` do TV box (gitignored), não no repo:

```
SITE_SYNC_URL=https://<projeto>.pages.dev/api/offers
SITE_SYNC_TOKEN=<mesmo valor que SYNC_API_TOKEN no Cloudflare>
```

---

Task 9 — Cliente de sincronização no backend Python (homelab → Cloudflare)
Contexto: projeto "Offer Tracker". O backend Python (FastAPI + bot Telegram, já existente,
com persistência em SQLite via core/db.py) precisa, a cada oferta nova processada, enviar
os dados pro endpoint POST /api/offers do Cloudflare Pages (criado na Task 8), pra que o
site público reflita a oferta instantaneamente.

Objetivo: criar core/site_sync.py com uma função sync_offer_to_site(offer) que faz essa
chamada HTTP, de forma resiliente (não pode derrubar o fluxo do bot se a Cloudflare
estiver fora do ar ou o token estiver errado).

Requisitos:
1. Adicionar em config.py (Settings via pydantic-settings, seguindo o padrão já usado no
   projeto) duas novas variáveis: SITE_SYNC_URL (URL completa do endpoint, ex:
   https://seusite.pages.dev/api/offers) e SITE_SYNC_TOKEN (o mesmo valor configurado
   como SYNC_API_TOKEN no Cloudflare Pages). Documentar essas duas no .env.example.
2. Em core/site_sync.py, criar sync_offer_to_site(offer: dict) -> bool, assíncrona (usando
   httpx.AsyncClient, já é dependência do projeto), que faz POST para SITE_SYNC_URL com
   header Authorization: Bearer <SITE_SYNC_TOKEN> e o corpo JSON esperado pela Task 8
   (slug, marketplace, title, price, image_url, affiliate_link, source, created_at).
3. Timeout curto (ex: 5 segundos) — isso precisa ser rápido porque o bot está esperando
   pra responder ao usuário do Telegram.
4. Em caso de falha (timeout, erro de rede, resposta não-200), NÃO lançar exceção pro
   chamador — logar o erro no EventBus (mesmo padrão usado nas outras falhas best-effort
   do projeto, como a inserção no SQLite) e retornar False. O chamador decide o que fazer
   com esse retorno.
5. No core/router.py (AffiliateRouter.resolve), depois do passo de insert_offer no SQLite
   (que já existe da Fase 1), chamar sync_offer_to_site com o mesmo dado. Guardar o
   resultado (True/False) em algum lugar acessível pelo retorno do resolve() — pode ser um
   campo novo em DealData tipo site_synced: bool, ou o AffiliateRouter expor isso separado,
   à sua escolha, mas o bot/telegram_bot.py (Task 10) vai precisar saber se deu certo ou
   não.
6. Adicionar testes em tests/test_site_sync.py mockando o httpx.AsyncClient (sem chamada
   de rede real): sucesso retorna True, timeout retorna False sem exceção subir, resposta
   401/500 retorna False.
7. Não alterar a lógica dos adapters (shopee.py, mercadolivre.py) nem o schema do SQLite
   — escopo é só esse novo módulo de sincronização e a chamada dele no router.

Critério de aceite: com SITE_SYNC_URL apontando pra um servidor de teste (pode ser mockado
no teste automatizado), uma oferta resolvida pelo router dispara a chamada HTTP correta;
testes cobrindo sucesso e as falhas mencionadas passam; nenhum teste faz chamada de rede
real.
