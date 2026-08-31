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

Repositório `eminoiry/Offer-Tracker` sempre foi privado. Antes de planejar torná-lo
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
