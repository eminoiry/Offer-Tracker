# Decisões de arquitetura — Offer Tracker

Registro em ordem cronológica. Cada entrada: o que foi decidido, por quê, e alternativas
consideradas (quando relevante). Adicione uma entrada nova sempre que uma decisão de
arquitetura for tomada.

## SQLite como persistência (não Postgres/MySQL)

Escala do projeto é pequena (uso pessoal/pequeno grupo), sem necessidade de acesso
concorrente pesado. SQLite em processo, sem servidor separado, é suficiente e mais simples
de rodar num TV box com recursos limitados.

## Site público separado do backend (Cloudflare Pages, não FastAPI servindo direto)

O backend roda num TV box caseiro — uptime não é garantido (queda de luz, internet,
reinício). O Mercado Livre exige página pública de afiliado sempre acessível. Solução:
site estático/edge na Cloudflare (grátis, sempre online), que só *recebe* dados do backend
via push (endpoint de sync), nunca depende dele estar no ar para servir o que já foi
sincronizado.

## Cloudflare KV para o site (não D1, não git+rebuild estático)

Duas alternativas descartadas:
- **Estático + rebuild via git push**: mais simples, mas o rebuild do Cloudflare Pages não
  é instantâneo (30s-poucos minutos) — inaceitável porque o bot devolve o link da oferta
  pro Telegram imediatamente, e a página precisa existir nesse momento.
- **D1 (SQLite de borda)**: também funcionaria, mas KV é mais simples pro caso de uso
  (leitura por chave única, sem necessidade de queries relacionais no lado do site).

## TV box (X96 Mini) + Docker como ambiente de produção

Motivo: já disponível, consumo de energia mínimo (fonte de roteador 5V), viável pra rodar
24/7 sem custo de nuvem. Docker escolhido pra reprodutibilidade (o mesmo ambiente que roda
localmente/testes roda no servidor, sem depender de instalação manual de dependências
ARM64 específicas). Validado: Chromium/Playwright funciona em ARM64 dentro do container
(maior risco da decisão, testado e confirmado em produção).

## Dashboard admin: só rede local/Tailscale, nunca exposto à internet pública diretamente

Decisão consciente, não acidental. Reduz superfície de ataque — autenticação (bcrypt +
sessão assinada) continua sendo a defesa primária, a restrição de rede é uma camada
adicional, não substituta.

## Incidente: sessão de agente travada em loop durante implementação do `captcha_gate`

**O que aconteceu:** uma sessão do Big Pickle (via OpenCode) recebeu a tarefa "planeja e
implementa" um fluxo de captcha humano-no-loop, tocando ~8 arquivos numa sessão só. A
sessão degradou (repetição de output, precisou de compaction de contexto), e mesmo depois
da compaction, ainda carregava um bug próprio: uma variável `retry_url` referenciada mas
nunca definida em `adapters/mercadolivre.py`, quebrando 2 dos 9 testes do fluxo. O usuário
identificou o padrão de degradação e pausou antes de deixar a IA "corrigir" no escuro.

**Causa raiz:** escopo grande demais numa sessão contínua (8 arquivos, feature completa de
uma vez), consumindo contexto até precisar resumir (compaction), que por sua vez perdeu
nuance suficiente pra introduzir/mascarar o bug.

**Recuperação:** como o trabalho nunca foi commitado (`git stash`), a recuperação foi
trivial — voltar pro último commit conhecido bom, sem perda de histórico.

**Lição aplicada daqui pra frente (ver regra 3 em `AGENTS.md`):** features que tocam mais
de ~3 arquivos são divididas em tasks menores, cada uma validada com testes antes da
próxima. Funcionou bem nas Tasks 1-11 do projeto (feitas assim desde o início); o
`captcha_gate` é o único caso em que essa disciplina não foi seguida, e é também o único
caso que quebrou.

**Estado atual:** trabalho do `captcha_gate` está em `git stash` (não commitado, não
descartado). Quando for retomado, fazer numa branch separada (`feature/captcha-gate`),
com tasks pequenas, reaproveitando o desenho já validado (modelo "luz acesa/apagada" pro
gate, threads de retorno via WebUI + Telegram) mas reimplementando/revisando por partes.

## Purga de histórico do Git antes de tornar o repositório público

Repositório **Offer-Tracker** sempre foi privado. Antes de planejar torná-lo
público, uma sessão de IA rodou `git filter-repo --replace-text` pra remover referências
a identificadores pessoais (usuário/canal do Telegram) do histórico de commits, seguido de
force-push. Executado com sucesso, suite de testes validada no commit resultante. Ressalva
técnica: force-push não garante remoção imediata de commits antigos dos servidores do
GitHub (podem ficar acessíveis por SHA direto por um período de retenção) — não é uma
preocupação crítica aqui porque o conteúdo purgado era identificador pessoal, não
credencial secreta, mas vale lembrar antes de assumir que "sumiu de vez".

## `rotate_secret_key()` em cada startup invalida sessões WebUI

**Contexto:** `main.py` chama `rotate_secret_key()` no lifespan do FastAPI antes de montar
as rotas WebUI. Isso gera uma nova chave de sessão (persistida em `data/.secret_key`) e
invalida cookies de sessão existentes.

**Decisão:** manter esse comportamento — é intencional. Após cada restart do container ou
redeploy, o admin precisa fazer login novamente no WebUI. Evita sessões órfãs com chave
antiga após recriação do volume ou restore de backup, e reduz risco de sessão persistida
após incidente de segurança.

**Trade-off aceito:** inconveniência de re-login após cada restart vs. segurança e
consistência da chave de sessão com o estado atual do processo.

## Gate de privacidade e publicação (Tasks 10-1–10-5)

**Resumo end-to-end:**

| Origem | LP `/oferta/slug` | Grade `/` |
|--------|-------------------|-----------|
| Usuário (bot) | Imediato (10-4-2) | Admin `/review` (10-4) |
| Admin `/post` | Imediato | Admin `/review` |
| Scheduler (Task 12) | Automático | Automático (`publish_offer_to_site`) |

Usuários não postam no canal (10-3). `published_to_site` = listada na grade, não “existe LP”.
Detalhes: entradas **LP vs grade** (10-4-2) e **gestão KV WebUI** (10-4-3) abaixo. Índice
completo: `docs/tasks/done/task_10-adendos.md`.

## Dois níveis de visibilidade no site (LP vs grade) — Task 10-4-2

**Contexto:** o gate de privacidade (Tasks 10-1–10-4) bloqueava **toda** sincronização ao
KV até o admin clicar Publicar. O bot já devolvia `{SITE_BASE_URL}/oferta/{slug}`, mas a LP
retornava 404 porque `offer:{slug}` não existia no KV.

**Decisão:** separar visibilidade em dois níveis:

1. **LP individual** (`offer:{slug}`) — sincronizada imediatamente após `insert_offer` no
   `resolve()`, via `sync_offer_lp_to_site()` com `list_on_homepage=false`. O link direto
   funciona; produto sensível não aparece na home.
2. **Grade** (`offers:recent`, página `/`) — só quando `list_on_homepage=true`: aprovação
   admin (`publish_offer_to_site`) ou scheduler (Task 12).

**Semântica de `published_to_site` no SQLite:** indica listagem na **grade**, não existência
da LP. `site_synced` no `DealData` reflete sucesso do sync da LP (diagnóstico).

**Contrato HTTP:** `POST /api/offers` aceita `list_on_homepage` (boolean opcional); sempre
grava `offer:{slug}`; atualiza `offers:recent` apenas se `true`.

## Gestão KV via WebUI admin — Task 10-4-3

**Contexto:** após 10-4-2, remover ofertas da grade ou apagar LPs exigia editar o KV manualmente
no dashboard Cloudflare.

**Decisão:** endpoints autenticados no Worker (`GET /api/offers`, `POST /api/offers/remove`)
com o mesmo `SYNC_API_TOKEN`; página admin `/site-offers` no WebUI lista o KV e aplica remoções
selecionadas (grade e/ou LP). `core/site_kv.py` encapsula o HTTP. Remover da grade também
limpa `published_to_site` no SQLite quando a linha existe. **Remover todas** em `/review` apaga
só pendentes no SQLite (não KV), complemento da 10-4-1.

## ML metadados e afiliado via httpx — Task 11

**Contexto:** o adapter ML abria Playwright para tudo (DOM + clique em Compartilhar). O ML
passou a exibir captcha com frequência, bloqueando scraping.

**Decisão:** atalhos httpx na frente do Playwright:

1. **Metadados** — session HTTP (GET página do produto com cookies de `ml_session.json` +
   parse og/meta). REST `api.mercadolibre.com/items/{id}` **removida** na Task 11-2 (403
   PolicyAgent permanente sem OAuth).
2. **Afiliado** — POST `createLink` com cookies do `storage_state` Playwright.

Playwright permanece como fallback: DOM quando session HTTP falha; `_extract_meli_la_via_api`
quando createLink falha. Fast path evita `page.goto()` quando session HTTP + createLink
retornam dados.

**Limitação observada (31/08/2026):** `api.mercadolibre.com` retorna 403 PolicyAgent sem Bearer OAuth.
createLink responde com `urls[0].short_url` (não só `links[0]`). Ver `ML_403.md`.

**Task 11-1 (31/08/2026):** `createLink` exige URL de **produto** (`/p/MLB...`), não URL
`/social/` ou landing de afiliado. Resolução via `_resolve_canonical_product_url_via_http`
(GET landing com cookies + parse HTML "Ir para produto" / `href*="/p/MLB"`). Fast path
meli.la de terceiros sem Playwright quando canonical + session HTTP + createLink ok.

**Motivo:** reduz carga de browser e captcha antes do scheduler (Task 12) em volume.
