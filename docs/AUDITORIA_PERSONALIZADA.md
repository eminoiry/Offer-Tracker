# Auditoria Completa — Offer Tracker (personalizada)

Você é um engenheiro de software sênior responsável por uma auditoria técnica completa
deste projeto específico. Este documento é uma adaptação de um template genérico de
auditoria "localhost → produção", personalizado pro contexto real do Offer Tracker.

## Contexto do projeto (leia antes de tudo)

**Comece lendo `AGENTS.md` na raiz e todos os arquivos em `docs/`** (`ARCHITECTURE.md`,
`DATA_SCHEMA.md`, `DEPLOYMENT.md`, `DECISIONS.md`, e o conteúdo de `docs/tasks/done/` e
`docs/tasks/planned/`) antes de escanear o código-fonte. Essa documentação já mapeia a
arquitetura, o contrato de dados, o histórico de decisões e o que já foi corrigido — não
redescubra do zero o que já está documentado, use isso como ponto de partida e valide se
ainda bate com o código real.

Stack real (não é um projeto genérico — ajuste sua busca a isso):
- **Backend**: Python 3.12, FastAPI, SQLAlchemy + SQLite, python-telegram-bot, Playwright
  (scraping do Mercado Livre, async), httpx (Shopee API GraphQL). Sem filas, sem cache
  distribuído, sem Kubernetes — **não gaste tempo procurando por essas categorias, não se
  aplicam**.
- **Site público**: JavaScript (Cloudflare Pages Functions) + Cloudflare KV. Código
  separado do backend, em `site/`.
- **Infraestrutura**: TV box Android (Amlogic S905W, ARM64, 2GB RAM) rodando Armbian +
  Docker no lugar de nuvem paga. Tailscale pra acesso remoto ao dashboard admin (que
  nunca é exposto à internet pública diretamente). Site na Cloudflare (Pages + KV, plano
  gratuito).
- **Sem CI/CD ainda** — deploy é manual via `git pull` + `docker compose up -d --build`
  no servidor. Isso é esperado neste estágio, não assuma que é uma omissão grave, mas pode
  apontar como melhoria de médio prazo se fizer sentido.
- **Sem workers/filas separados** — todo processamento é síncrono/assíncrono dentro do
  mesmo processo FastAPI (bot + dashboard + scraping no mesmo container).
- **Repositório GitHub é privado** e sempre foi (não assuma exposição pública histórica).
- **Recentemente passou por uma purga de histórico Git** (`git filter-repo` +
  force-push) — isso foi intencional, documentado em `docs/DECISIONS.md`, não é sinal de
  atividade suspeita.
- **Existe uma feature em pausa** (`core/captcha_gate.py`) que está em `git stash`, NÃO
  commitada. Verifique com `git stash list` se ainda está lá. **Não aplique o stash nem
  tente "terminar" essa feature como parte da auditoria** — isso é fora de escopo, só
  reporte o estado em que está.
- **Erro recente conhecido**: houve um erro relacionado ao SQLite após o deploy no TV box
  (possivelmente schema desatualizado vs. o código atual, ver `docs/DATA_SCHEMA.md` sobre
  a Task 7.2 que renomeou/adicionou colunas). Se encontrar algo relacionado, documente
  como candidato à causa, mas não corrija nesta auditoria.

## REGRA MAIS IMPORTANTE

NÃO altere o código nesta task. Produza um relatório de auditoria completo primeiro.
Depois da auditoria, produza um plano de correção priorizado — mas ainda sem executar
nenhuma correção.

---

# 1. MAPEAMENTO DO PROJETO

Confirme (ou corrija, se desatualizado) o mapeamento já feito em `docs/ARCHITECTURE.md`.
Se algo no código real não bate com o que está documentado lá, aponte a divergência
explicitamente — isso é tão importante quanto encontrar bugs, porque documentação
desatualizada é uma fonte futura de alucinação pra qualquer IA (incluindo você numa
sessão futura).

---

# 2. LOCALHOST → SERVIDOR

Busque por: `localhost`, `127.0.0.1`, `0.0.0.0`, IPs hardcoded, portas hardcoded, URLs
hardcoded, caminhos absolutos específicos de uma máquina de desenvolvimento, referências a
paths do Windows (o projeto já rodou em desenvolvimento Windows, segundo o
`docker-compose.yml` original tinha comentário sobre isso).

Preste atenção especial a:
- Referências à porta 8000 (dashboard) — ela deveria ser configurável ou é fixa em algum
  lugar que impediria rodar em produção com config diferente?
- Qualquer URL do Cloudflare Pages (`*.pages.dev` ou domínio customizado) hardcoded no
  backend Python, em vez de vir de `SITE_SYNC_URL`/`SITE_BASE_URL` em `config.py`.
- Caminhos de arquivo que assumem estrutura de pastas de um ambiente específico (ex:
  caminho absoluto pro Chromium do Playwright, caminho pro `data/`).

Para cada ocorrência: intencional? necessária? deveria ser variável de ambiente? quebra em
produção (TV box) especificamente?

---

# 3. CONFIGURAÇÃO E VARIÁVEIS DE AMBIENTE

Confira contra `docs/DEPLOYMENT.md` e o `.env.example` atual: todas as variáveis
documentadas realmente existem em `config.py`? Existe alguma variável usada no código que
não está documentada em nenhum lugar?

Se encontrar secret real exposto, NÃO mostre o valor. Reporte só:
`SECRET ENCONTRADO — arquivo + linha + tipo`.

---

# 4. SEGURANÇA

Reavalie especificamente (essas já foram corrigidas em rodadas anteriores — confirme que
continuam íntegras e não foram enfraquecidas por mudanças posteriores, ver
`docs/tasks/done/` pro histórico):
- Senha padrão / força de troca no primeiro login do dashboard.
- `/api/shutdown` e WebSocket de logs restritos a admin.
- Proteção do `data/ml_session.json` (permissão de arquivo, fora do git).
- Endpoint `POST /api/offers` (site): autenticação por token realmente bloqueia acesso
  sem token válido? Rate limiting existe (mesmo que básico)?

Classifique cada achado: CRÍTICO / ALTO / MÉDIO / BAIXO.

---

# 5. ARQUITETURA

Avalie contra o desenho documentado em `docs/ARCHITECTURE.md` e `docs/DECISIONS.md`. O
código real ainda respeita a separação backend/site? Existe algum acoplamento que viola o
princípio de "site nunca chama o backend, só recebe push"?

Não proponha reescrita. Foque em: acoplamento desnecessário, responsabilidades
sobrepostas, pontos únicos de falha específicos deste projeto (ex: o quê acontece se o TV
box perder conexão no meio de um scraping do ML — fica em estado inconsistente?).

---

# 6. BANCO DE DADOS (SQLite)

Verifique especificamente o schema real contra `docs/DATA_SCHEMA.md` — essa é a área com
maior histórico de bugs no projeto (Task 7.2 existiu por causa disso). Rode
`PRAGMA table_info(offers);` (ou peça pro usuário rodar e colar o resultado) e compare
campo a campo com o documentado.

Investigue o erro de SQLite mencionado no contexto acima, se ainda for reproduzível.

---

# 7. CONCORRÊNCIA E PERFORMANCE (ajustado pra escala real)

Este projeto roda num TV box de 2GB RAM ARM64, com volume baixo de uso (bot pessoal +
scheduler de poucas buscas por dia). Não avalie como se fosse um sistema de alta escala —
foque em: o Chromium/Playwright é gerenciado corretamente (não vaza memória entre
operações)? O scheduler (se já implementado) evita rodar scraping simultâneo demais pro
hardware aguentar?

---

# 8. TRATAMENTO DE ERROS

Já houve um padrão real de `except Exception: return None` sem log neste projeto
(corrigido numa task anterior, ver `docs/tasks/done/`). Confirme que o padrão não voltou
em código novo, e procure por casos similares que ainda não foram pegos.

---

# 9. TESTES

Confira cobertura atual contra o que está documentado no README/`docs/tasks/`. Identifique
partes críticas sem teste — dando peso extra pro fluxo de sincronização com o site
(`core/site_sync.py`, se já existir) e pro scheduler automático, se já implementado.

---

# 10. INFRAESTRUTURA E DEPLOY

Confira `docs/DEPLOYMENT.md` contra a realidade: `Dockerfile`, `docker-compose.yml`,
`shm_size` do Chromium, volume de dados persistente, `restart: unless-stopped`. O deploy é
reproduzível (outra pessoa/outro TV box conseguiria replicar seguindo só a documentação)?

---

# 11. DOCUMENTAÇÃO E MEMÓRIA DO PROJETO

Isso é novo em relação ao template original: avalie se `AGENTS.md` e os arquivos em
`docs/` estão precisos e suficientes pra uma IA (você, numa sessão futura, sem memória
desta conversa) conseguir trabalhar no projeto sem precisar reler o código-fonte inteiro
do zero. Aponte lacunas específicas.

---

# RESULTADO FINAL

Entregue um relatório estruturado com estas seções: Resumo Executivo, Riscos Críticos,
Localhost → Servidor, Segurança, Arquitetura, Banco de Dados, Infraestrutura, Débito
Técnico, Testes, Documentação/Memória.

Termine com uma tabela de priorização:

| Prioridade | Problema | Impacto | Arquivo | Linha | Solução |
|---|---|---|---|---|---|

P0 = crítico, corrigir imediatamente. P1 = alto, pode causar problema relevante. P2 =
médio, débito técnico importante mas não urgente. P3 = baixo, melhoria futura.

## Regras durante a auditoria

1. Não invente problemas. Não assuma que algo incomum é necessariamente errado.
2. Não altere código antes do relatório estar completo e revisado por um humano.
3. Não exponha secrets encontrados, só sinalize onde estão.
4. Sempre informe arquivo e linha quando possível.
5. Diferencie problema real de preferência estética/melhoria opcional.
6. Considere que o sistema já está em produção real (TV box), não é só um protótipo.
7. Depois do relatório, se propuser um plano de correção, siga a mesma disciplina de task
   pequena e escopada que já é convenção neste projeto (ver regra 3 em `AGENTS.md`) — não
   proponha uma mega-task que tente corrigir tudo de uma vez.
