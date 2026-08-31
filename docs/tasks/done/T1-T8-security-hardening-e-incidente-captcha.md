# T1-T8: Hardening de segurança pré-GitHub + Incidente do captcha_gate

**Contexto**: esta rodada aconteceu FORA da sequência numerada de Tasks 1-11 e 7.1-7.5
documentadas neste projeto — foi conduzida diretamente com a IA Big Pickle (via OpenCode),
antes da migração pro Cursor. Objetivo original: revisar e corrigir falhas de segurança
envolvendo dados sensíveis antes de considerar o repositório pronto pra ficar público.
Ocorreu logo após a Task 7.5 (limpeza do site) ter sido concluída.

**Status no momento em que este documento foi escrito: a Task 8 (endpoint de escrita
`POST /api/offers`, integração backend↔site) AINDA NÃO FOI EXECUTADA.** O projeto está em
fase de auditoria e polimento antes de avançar pra ela — não assuma que a sincronização
backend↔site existe só porque outras tasks avançaram.

## O que foi feito (T1-T8)

| # | Item | Resultado |
|---|---|---|
| T1 | Centralizar identificadores fictícios dos testes em `tests/conftest.py` | Concluído — `TestAdmins`/`TEST_ADMINS` centralizados. |
| T2 | Remover default `admin` hardcoded (`config.py`, `web/auth.py`, avisos de login/`routes.py`) | Concluído — lista vazia de admins agora nega acesso por padrão (fail-closed), em vez de assumir `["admin"]`. Avisos adicionados em login/`_require_admin`/WebSocket. Função morta `ensure_admin_user()` removida. |
| T3 | Sincronizar `.env` × `.env.example` × `config.py` | Concluído — `.env.example` reescrito 1:1 com os campos reais de `config.py`. |
| T4 | Manter `deals_channel` como está (opção A) — documentar decisão | Decisão registrada (ver T7). |
| T5 | Trazer `DB_PATH` para `Settings` (`config.py` + `core/db.py`) | Concluído — `db_path: Path = Path("data/offers.db")` adicionado a `Settings`; `core/db.py` passou a ler de `get_settings().db_path` em vez de hardcoded. |
| T6 | Remover `shopee_affiliate_id` (`config.py` + `.env.example`) | Concluído — campo não utilizado removido dos dois lugares. |
| T7 | Documentar tabela de configuração no README | Concluído — tabela `.env → campo → uso → sensível?` adicionada. |
| T8 | Auditoria final + purga de histórico (identificadores pessoais no Git) + force-push + testes | Concluído — ver seção dedicada abaixo, é a parte mais delicada desta rodada. |

### Detalhe do T8 — purga de histórico Git

Motivo: remover do histórico de commits referências a identificadores pessoais (usuário
e canal do Telegram) que apareciam hardcoded em commits antigos, antes de considerar
tornar o repositório público no futuro. **Os valores exatos não são reproduzidos aqui**
— ver regras de higiene em `AGENTS.md` (não commitar handles reais em docs versionados).

Execução: `git-filter-repo --replace-text` (sintaxe usada: `origem==>destino`, **não**
`origem==destino` — erro de sintaxe comum, documentado aqui pra não repetir). Resultado:
histórico reescrito, novo HEAD gerado, force-push executado, branch remota confirmada sem
handles antigos, remote `origin` reconfigurado, suíte completa validada no commit
resultante: **109 testes passando**.

**Ressalva permanente** (ver também `docs/DEPLOYMENT.md`): force-push não garante remoção
imediata dos servidores do GitHub — commits antigos podem ficar acessíveis por SHA direto
por um período de retenção. Não é crítico neste caso porque o conteúdo purgado era
identificador pessoal, não credencial secreta (repositório sempre foi privado), mas não
tratar como "apagado de vez" sem verificação adicional se algum dia isso envolver um
segredo real.

## O incidente: implementação do `captcha_gate`

Depois do T8, foi pedida uma feature nova (fora da lista T1-T8): um fluxo humano-no-loop
para quando o Mercado Livre exibe CAPTCHA durante o scraping — desenho do usuário, modelo
"luz acesa/apagada":

- CAPTCHA detectado (`/captcha/wall`) → gate liga a "luz" (`pending=True`), notifica admin
  com o link **original** (ex: `meli.la/xxx`, não a URL já resolvida — reload da página
  resolvida só recarregaria o próprio captcha, causando loop).
- Admin resolve manualmente no próprio navegador (sistema não abre browser automático) e
  sinaliza via botão na WebUI **ou** comando `/ml-continue` no Telegram — os dois canais
  acionam o mesmo `signal()`.
- Enquanto a luz está apagada, clicar no botão/comando não faz nada (idempotente).
- Timeout de 10 min. Se não resolvido em 1 min, avisa quem mandou o link original
  ("administrador foi notificado"). Se estourar os 10 min sem sinal, fallback: busca o
  título do produto na Shopee e gera link de afiliado por lá.

### O que deu errado

A implementação foi pedida como "planeja e implementa" numa sessão só, tocando ~8 arquivos
(`adapters/mercadolivre.py`, `adapters/shopee.py`, `bot/telegram_bot.py`,
`core/captcha_gate.py` [novo], `core/router.py`, `scripts/ml_debug.py` [novo],
`tests/test_captcha_flow.py` [novo], `web/routes.py`, `web/templates/dashboard.html`). A
sessão degradou: repetição de output em loop, precisou de compaction de contexto no meio
do trabalho. Mesmo após a compaction, restou um bug concreto: `adapters/mercadolivre.py`
referenciava uma variável `retry_url` nunca definida (linhas ~66, 72, 78, 82, 92) — deveria
ser `original_url`, o parâmetro que de fato carrega o link original pro retry. Esse bug
quebrava 2 dos 9 testes do fluxo de captcha (`test_captcha_then_signal_retries_from_original_url`,
`test_captcha_timeout_falls_back_to_shopee_by_title`).

O usuário reconheceu o padrão de degradação (looping, necessidade de compaction, bug
próprio da sessão) e decidiu pausar antes de deixar a IA continuar corrigindo no escuro —
decisão correta, validada depois: o trabalho nunca chegou a ser commitado.

### Recuperação

Como nada do `captcha_gate` foi commitado (estava tudo como mudança não rastreada no
working tree), a recuperação foi direta e sem risco:

```bash
git stash push -u -m "tentativa captcha_gate - revisar depois"
python -m pytest tests/ -v   # confirmado: voltou a 109 passed, baseline do T8 restaurado
```

O trabalho ficou preservado no stash (não descartado), disponível pra revisão/retomada
futura via `git stash list` / `git stash show -p`.

## Estado atual e próximos passos

- `core/captcha_gate.py` e os demais arquivos tocados **existem apenas dentro do git
  stash**, não fazem parte do código ativo do projeto. Não assuma que essa feature está
  disponível até que seja explicitamente retomada e recommitada.
- Quando o `captcha_gate` for retomado: fazer numa branch separada (`feature/captcha-gate`),
  dividido em tasks pequenas e validadas uma a uma (módulo `core/captcha_gate.py` sozinho
  primeiro, depois wiring no adapter, depois WebUI, depois Telegram) — não repetir o
  padrão de "implementa tudo de uma vez" que causou este incidente. O desenho funcional (o
  modelo da luz, os 3 canais de sinal, os timeouts) continua válido; o problema foi só de
  execução/escopo da sessão, não de design.
- Prioridade atual do projeto (conforme decisão do usuário): terminar a auditoria e
  polimento geral (ver `docs/AUDITORIA_PERSONALIZADA.md`) antes de avançar pra Task 8.
  `captcha_gate` fica pausado até depois disso.

## Lição aplicada ao projeto

Motivou a regra 3 em `AGENTS.md` ("tasks que tocam mais de ~3 arquivos: divida em passos
menores") e a entrada correspondente em `docs/DECISIONS.md`. É o único caso, entre todas as
tasks já realizadas neste projeto, em que a disciplina de escopo pequeno não foi seguida —
e é também o único caso que quebrou.
