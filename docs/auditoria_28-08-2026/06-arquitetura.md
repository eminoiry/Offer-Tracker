# Arquitetura

Avaliação contra `docs/ARCHITECTURE.md` e `docs/DECISIONS.md`.

## Separação backend / site — OK

- Backend Python e site JS **não compartilham** código, processo ou banco.
- Site lê KV via Pages Functions (`site/functions/`).
- Backend grava SQLite via `core/db.py`.
- **Site nunca chama o backend** — princípio respeitado.

Conexão futura: backend **push** HTTP → `POST /api/offers` (Task 8). Não existe pull do site ao TV box.

## Acoplamento no backend — aceitável

### `AffiliateRouter` → `insert_offer` direto

`core/router.py:42` chama `insert_offer(deal)` após adapter. Sync com site deve ser adicionada aqui ou via hook após insert (Task 9) — **não duplicar** no `telegram_bot.py`.

### EventBus em memória

Logs e contadores (`success_count`, `ml_session_active`) não persistem. Ofertas persistem em SQLite. Decisão consciente (Task 4).

### Dois ACLs independentes

- `telegram_admin_usernames` — bot Telegram
- `webui_admin_usernames` — dashboard

Sem unificação — documentado no README.

## Pontos únicos de falha (escala do projeto)

### TV box offline

- Site continua servindo ofertas já no KV.
- Novas ofertas não sincronizam até Tasks 8/9.
- Bot Telegram inacessível enquanto container down.

### SQLite single-file

- Adequado para uso pessoal.
- Sem backup automatizado documentado — risco operacional BAIXO.

### Sessão ML única

- `data/ml_session.json` — expira periodicamente.
- Sem sessão: ML usa fallback template ou falha com notificação admin.

### Chromium singleton

- Um browser compartilhado (`adapters/browser.py`).
- Falha grave no browser afeta todos os scrapes ML subsequentes até restart.

## Scraping ML interrompido (rede/conexão)

Fluxo em `mercadolivre.py`:

1. `active_scraping_jobs += 1` no início.
2. `finally` decrementa contador — **sem estado inconsistente** no EventBus.
3. Exceção propagada ao `telegram_bot` — usuário recebe mensagem genérica.
4. `insert_offer` só roda se adapter retorna `DealData` — oferta parcial não persiste.

**Sem transação** entre scrape e insert — se scrape OK mas insert falha, usuário tem link mas DB sem registro. Router loga warning (`router.py:48-52`).

## Bugs / débito no adapter ML

### Cadeia de locators incorreta — MÉDIO

`mercadolivre.py:303-308`:

```python
redirect_btn = (
    page.locator('a:has-text("Ir para o produto")').first
    or page.locator('a:has-text("Ir para produto")').first
    ...
)
```

Em Python, `Locator` é sempre truthy — `or` nunca avalia alternativas. Só o primeiro seletor é efetivo.

### Sem limite de scraping paralelo — MÉDIO

Múltiplos links ML simultâneos (Telegram) abrem múltiplos `BrowserContext`. Em TV box 2GB, risco de OOM. Scheduler futuro (Task 11) amplifica o risco.

**Recomendação:** semáforo async (1 job ML ativo).

## Features planejadas não implementadas

| Componente | Task | Impacto arquitetural |
|---|---|---|
| `core/site_sync.py` | 9 | Elo backend→site |
| `POST /api/offers` | 8 | Escrita KV |
| `core/scheduler.py` | 11 | Busca automática 3x/dia |
| `SITE_BASE_URL` no bot | 10 | Link LP no Telegram |
| `captcha_gate` | stash | Humano-no-loop captcha |

## Violações de princípio arquitetural

**Nenhuma violação grave** do desenho “site nunca chama backend”. O gap principal é o elo de push **ainda não construído**, já documentado como fase atual do projeto.

## `captcha_gate` (stash)

Desenho validado em `docs/DECISIONS.md` (modelo luz acesa/apagada). Implementação pausada por incidente de escopo grande. **Não faz parte da arquitetura ativa.**
