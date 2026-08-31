Task 7.4 — Pequenas correções de consistência e segurança pontual
Contexto: projeto "Offer Tracker". A auditoria encontrou alguns pontos pequenos mas que
valem correção antes de seguir: uma checagem de segurança faltando no WebSocket, uma
senha sensível só sendo impressa no terminal, um import inconsistente, e imports de
funções "privadas" entre módulos.

Requisitos:
1. web/routes.py, WebSocket de logs (por volta das linhas 319-345): hoje só verifica se o
   usuário está autenticado e não está com senha default, mas NÃO verifica se é admin. Os
   logs podem conter URLs de afiliado e detalhes de erro de scraping. Adicionar a mesma
   checagem de admin usada nas outras rotas protegidas (ex: `/api/status`, `/api/shutdown`)
   antes de aceitar a conexão WebSocket. Se não for admin, fechar a conexão com um código
   de erro apropriado (ex: 1008 Policy Violation) em vez de aceitar.
2. web/routes.py (por volta das linhas 119-125): a senha gerada automaticamente no
   primeiro login hoje só é exibida via `print()` no terminal. Trocar (ou complementar)
   para também notificar via `notifications.py` (o mesmo mecanismo já usado para avisar
   admins sobre sessão ML expirada), mandando a senha gerada por mensagem direta do
   Telegram para os admins. Manter o `print()` como registro adicional no log do processo,
   mas garantir que o admin recebe a informação por um canal que não depende de estar
   olhando o terminal no momento exato do primeiro start.
3. web/routes.py (linha ~377): trocar `import playwright.sync_api` (usado só pra checar se
   Playwright está instalado) por uma checagem que não dependa de importar a API síncrona
   num projeto que é inteiramente async — usar `importlib.util.find_spec("playwright")` ou
   equivalente.
4. adapters/url_resolver.py (linha ~92): trocar o `level="warning"` (string) por
   `level=LogLevel.WARNING` (o enum já usado em todo o resto do projeto), por consistência.
5. web/routes.py (linha ~109-110): o import `from web.auth import _load_password_flags,
   _save_password_flags` usa funções com prefixo `_` (indicando privadas) de outro módulo.
   Em web/auth.py, criar versões públicas (sem `_`) dessas funções, ou uma função pública
   única com nome descritivo (ex: `mark_password_as_changed(username)`), e atualizar
   routes.py pra usar a versão pública. Manter as funções `_` originais como implementação
   interna se fizer sentido, só não import cross-module de algo prefixado com `_`.
6. Adicionar (ou confirmar que já existe) um teste em tests/test_web_admin.py ou
   tests/test_web_websocket.py cobrindo que um usuário não-admin autenticado não consegue
   se conectar ao WebSocket de logs.

Critério de aceite: usuário comum autenticado tenta conectar no WebSocket de logs e é
recusado; senha do primeiro login chega também via Telegram pros admins; nenhum import de
função privada entre módulos; testes novos e existentes passam.