# Segurança

Reavaliação dos controles corrigidos em T1–T8. Classificação: CRÍTICO / ALTO / MÉDIO / BAIXO.

## Dashboard WebUI

### Senha padrão e troca no primeiro login — OK

- Primeiro login admin: senha auto-gerada, flag `default` em `.password_flags`
- `is_default_password()` bloqueia rotas (`_must_change_password`)
- WebSocket fecha com código 4001 se senha ainda é default (`routes.py:352-354`)
- Troca exige mínimo 8 caracteres e confirmação (`routes.py:217-227`)
- `change_password()` limpa flag default (`web/auth.py:164`)

**Classificação:** íntegro.

### `/api/shutdown` admin-only — OK

Testes em `tests/test_web_admin.py`:

- Admin → 200 `shutting_down`
- Regular → 403 `forbidden: admin only`
- Sem auth → 401 `unauthorized`

**Classificação:** íntegro.

### WebSocket `/ws/logs` admin-only — OK

Testes em `tests/test_web_websocket.py`:

- Admin conecta
- Regular → código 1008
- Sem auth → código 4001

Logs podem conter URLs de afiliado — restrição admin é correta.

**Classificação:** íntegro.

### Fail-closed sem admins configurados — OK

`WEBUI_ADMIN_USERNAMES` vazio:

- Login bloqueado com aviso (`routes.py:106-116`)
- `_require_admin` retorna 403 (`routes.py:65-72`)
- WebSocket bloqueado (`routes.py:357-364`)

Remove default `admin` hardcoded (T2).

**Classificação:** íntegro.

### Sessões invalidadas no startup — BAIXO

`rotate_secret_key()` em `main.py:27` — todas as sessões WebUI expiram em cada restart do container. Segurança extra; UX de re-login. Documentar como comportamento esperado.

## `data/ml_session.json`

### Fora do git — OK

`data/` inteiro no `.gitignore`.

### Permissão de arquivo — MÉDIO

- `os.chmod(session_path, 0o600)` apenas em `scripts/ml_login.py:55`
- Arquivo copiado via `scp`/IDE ao TV box **não** recebe chmod automático
- Container roda como usuário do processo — risco depende de permissões do host

**Classificação:** MÉDIO — endurecer no deploy ou chmod no adapter ao detectar sessão.

### Detecção de sessão expirada — OK

`mercadolivre.py`: `_is_on_login_page()`, `_handle_expired_session()` com cooldown 30 min e notificação Telegram.

## `POST /api/offers` (site)

**Não implementado** (Task 8). Não avaliável em produção.

Quando implementar:

- Bearer `SYNC_API_TOKEN` via secret Cloudflare (não hardcoded)
- 401 sem detalhes em token inválido
- Rate limiting básico recomendado (não existe hoje em nenhum endpoint)

## Outros achados

### Senha admin em stdout/docker logs — MÉDIO

`web/routes.py:139-145` — `print()` da senha gerada no primeiro login. Também enviada via Telegram (`routes.py:147-151`). Logs do container podem reter credencial.

### Cookie de sessão — BAIXO

`httponly=True`, `samesite="lax"`, sem `Secure`. Aceitável em HTTP local/Tailscale. Se expor dashboard via HTTPS no futuro, adicionar `Secure`.

### Rate limiting no login — BAIXO

Não existe. Superfície reduzida: dashboard só Tailscale/rede local.

### Telegram: post no canal por qualquer usuário — intencional

`handle_message` com `publish=True` para todos (`telegram_bot.py:88`). README documenta: qualquer link → converte e posta no canal. **Não é vulnerabilidade** — design do bot para amigos.

### `rotate_secret_key` vs `_get_signer` — OK

Chave em `data/.secret_key` (gitignored). Signer lê do arquivo; rotação no startup reescreve arquivo.

## Resumo por severidade

| Severidade | Item | Status |
|---|---|---|
| CRÍTICO | — | Nenhum achado novo |
| ALTO | — | Nenhum achado novo em auth |
| MÉDIO | Senha em docker logs | Aberto |
| MÉDIO | ml_session chmod só no login script | Aberto |
| BAIXO | Sem rate limiting login | Aceitável |
| BAIXO | Cookie sem Secure | Aceitável hoje |
| BAIXO | Re-login após restart | Documentar |

Controles T1–T8 **não foram enfraquecidos** por mudanças posteriores verificadas nesta auditoria.
