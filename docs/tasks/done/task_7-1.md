Task 7.1: Auditoria geral
Contexto: projeto "Offer Tracker". É composto por DOIS sistemas separados que precisam
ser auditados juntos, mas sem se misturar na análise:

1. BACKEND Python (bot Telegram + FastAPI dashboard admin + SQLite + adapters de
   scraping/afiliados), que roda localmente (homelab). Já passou pelas Tasks 1-6 (correções
   de segurança e arquitetura da Fase 1).
2. SITE PÚBLICO (Cloudflare Pages Functions em JavaScript + Cloudflare KV), criado na
   Task 7, servindo a grade de ofertas e as landing pages individuais. Foi implementado com
   dificuldade ("bastante erros" até funcionar) e ainda não está integrado de verdade ao
   backend — a integração de escrita (POST /api/offers) é a próxima etapa, ainda não feita.

Objetivo desta task: fazer uma AUDITORIA COMPLETA de tudo que já existe (backend + site),
identificar problemas, inconsistências e riscos, e produzir um relatório escrito. NÃO
fazer nenhuma alteração de código nesta task — é diagnóstico, não correção. As correções
virão depois, em tasks separadas, uma vez que o relatório for revisado por um humano.

Produza o relatório em um novo arquivo AUDIT_REPORT.md na raiz do projeto, estruturado
exatamente nas seções abaixo:

## 1. Mapa real da arquitetura
Descreva o que EXISTE de fato hoje (não o que foi planejado) em cada sistema:
- Backend: liste cada módulo/arquivo relevante e sua responsabilidade real, uma frase
  cada. Note qualquer módulo cuja responsabilidade ficou confusa ou sobreposta com outro.
- Site: liste as rotas/functions existentes em site/functions/ (ou onde quer que tenham
  sido criadas) e o que cada uma faz de fato.
- Aponte explicitamente onde os dois sistemas se conectam hoje (se em algum lugar) e onde
  DEVERIAM se conectar segundo o desenho pretendido (backend grava no KV via API própria,
  site só lê do KV) mas ainda não se conectam.

## 2. Qualidade de código — Backend (Python)
Para cada módulo em adapters/, core/, bot/, web/:
- Duplicação de lógica, funções muito longas, tratamento de erro inconsistente (algumas
  partes fazem try/except silencioso, outras deixam propagar — isso é intencional ou
  acidental?).
- Qualquer coisa que pareça meio-implementada ou com TODO esquecido.
- Consistência de nomenclatura e padrões entre os módulos criados em momentos diferentes
  do projeto (Fase 1 vs código mais recente).

## 3. Qualidade de código — Site (JavaScript/Cloudflare)
- Como esse código foi criado "com bastante erros" até funcionar, procure especificamente
  por: código morto (tentativas anteriores comentadas ou não removidas), tratamento de
  erro ausente ou genérico demais, valores hardcoded que deveriam estar em variável de
  ambiente/config, e qualquer workaround que resolveu o sintoma sem resolver a causa.
- Verifique se o escape de HTML (contra XSS) está implementado consistentemente em todo
  lugar que interpola dado externo (título de produto, nome de marketplace, etc.) nas
  páginas renderizadas.
- Verifique se o formato de dados que o site espera ler do KV (campos, tipos, nomes)
  bate exatamente com o que o SQLite do backend produz hoje (schema da tabela offers em
  core/db.py) — aponte qualquer divergência de nome de campo, tipo, ou formato (ex:
  price como número vs string, datas em formatos diferentes) ANTES de implementarmos o
  endpoint de escrita que vai conectar os dois, porque é mais barato corrigir isso agora
  do que depois de tudo integrado.

## 4. Segurança
- Reavalie rapidamente se as correções das Tasks 1-3 (senha padrão, shutdown admin-only,
  proteção da sessão do ML) continuam íntegras e não foram enfraquecidas por nenhuma
  mudança posterior.
- No site novo: o endpoint de leitura pública expõe alguma informação sensível sem
  querer (ex: algum campo interno, token, ou path que não deveria estar visível na
  resposta HTTP)?
- Existe alguma rota ou comportamento no site que dependa de "security through
  obscurity" (URL não listada) da forma como o usuário está planejando fazer pro
  dashboard admin? Se sim, isso está documentado como decisão consciente ou é acidental?

## 5. Estimativa de custo de recursos (RAM/CPU) do backend
Isso é importante pra uma decisão de infraestrutura que vai ser tomada com base neste
relatório: o usuário está avaliando hospedar o backend num dispositivo bem limitado (TV
box Android, 2GB RAM, ARM, rodando Linux). Baseado no código real (não em estimativas
genéricas de biblioteca):
- Qual parte do backend hoje mais consome RAM/CPU? (Chromium via Playwright é o suspeito
  óbvio — confirme isso analisando adapters/browser.py e adapters/mercadolivre.py: o
  browser fica aberto persistentemente ou abre/fecha por operação? Quantas instâncias
  simultâneas podem existir?)
- O restante do backend (FastAPI, SQLite, bot polling) tem algum ponto de consumo alto de
  memória que não seja óbvio à primeira vista (ex: cache em memória sem limite, deque sem
  tamanho máximo em algum lugar além do EventBus já conhecido)?
- Isso não precisa incluir benchmark real, só uma análise qualificada do código pra
  orientar a decisão de infraestrutura.

## 6. Consistência do fluxo de dados ponta a ponta
Trace o caminho completo de uma oferta, desde "alguém manda um link no bot" até "a oferta
apareceria no site público", e aponte cada lugar onde esse caminho está incompleto, com
formato inconsistente, ou dependente de algo que ainda não existe (isso é esperado em
alguns pontos, já que a Task 8/9 ainda não foram feitas — só deixe claro exatamente onde
termina o que já funciona e começa o que falta).

## 7. Recomendações priorizadas
Termine o relatório com uma lista ordenada (mais importante primeiro) do que precisa ser
corrigido ANTES de prosseguir pra Task 8 (o endpoint de escrita), separando claramente:
- Bloqueadores reais (vai quebrar ou gerar retrabalho se não corrigir agora)
- Importante mas não bloqueador (pode ser corrigido em paralelo ou logo depois)
- Nice-to-have (mencione mas não recomende parar o projeto por causa disso)

Restrições desta task:
- NÃO altere nenhum arquivo de código, só crie o AUDIT_REPORT.md.
- NÃO rode nenhum comando que modifique o estado do banco de dados, do KV, ou de
  qualquer arquivo de configuração.
- Pode rodar comandos read-only (ls, cat, grep, pytest em modo leitura, wrangler pages
  dev apenas para inspecionar comportamento sem persistir mudança) livremente.
- Seja específico: sempre que apontar um problema, cite o arquivo e, se possível, a
  função/linha aproximada — "o tratamento de erro está inconsistente" sem apontar onde
  não ajuda a agir depois.