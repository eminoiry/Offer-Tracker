# Task 10-3 — Concluída

**Data:** 31/08/2026

## O que foi feito

1. **`bot/telegram_bot.py`** — `handle_message` com `publish=False` (sem post no canal);
   `_deal_public_url` usa site URL quando há `slug` + `SITE_BASE_URL` (sem `site_synced`);
   preview com "Ver oferta no site" e nota de revisão admin; removido
   `_notify_sync_failure_if_needed`; `/post` admin mantém post no canal com URL do site.
2. **`tests/test_telegram_bot.py`** — 11 testes: URL do site sem sync, sem canal para
   usuários, preview com nota, `/post` admin posta no canal.

## Arquivos alterados

- `bot/telegram_bot.py`
- `tests/test_telegram_bot.py`

## Validação

- `python -m pytest tests/test_telegram_bot.py -v` → **11 passed**
- `python -m pytest tests/ -v` → **146 passed**

## Próximo passo

Task 10-4 — WebUI aba Revisão + endpoint `POST /api/offers/{id}/publish`.

---

Task 10-3 — Bot: URL do site sem auto-canal e sem sync automático
Contexto: projeto "Offer Tracker". A Task 10 original devolve URL do site quando
`site_synced=True`. Com os adendos, o bot deve sempre devolver `{SITE_BASE_URL}/oferta/{slug}`
após persistir (slug existe no SQLite), mesmo antes da LP estar no KV. Usuários não devem
ver post automático no canal Telegram — só resposta privada.

Dependência: **Task 10-2** (`resolve()` sem sync; `site_synced` não setado no resolve).

Objetivo: ajustar `bot/telegram_bot.py` para privacidade (sem canal) e mensagem clara de
que a LP pública só ativa após revisão do administrador.

Requisitos:
1. `handle_message`: processar URL com `publish=False` — **nunca** chamar `post_deal` para
   mensagens de usuários comuns.
2. `_deal_public_url(deal)`: montar `{SITE_BASE_URL}/oferta/{slug}` quando `deal.slug` e
   `SITE_BASE_URL` existem — **sem** exigir `deal.site_synced`.
3. `_format_deal_preview`: atualizar texto:
   - Link com label "Ver oferta no site" (ou equivalente)
   - Nota: "A página fica ativa após revisão do administrador." (ou equivalente claro)
4. Remover ou adaptar `_notify_sync_failure_if_needed` — o fluxo de usuário não chama sync
   no resolve; falhas de publicação são responsabilidade do dashboard/EventBus na 10-4.
5. `cmd_post` (admin only): manter `post_deal` no canal Telegram com URL do site (slug);
   **não** chamar `publish_offer_to_site` automaticamente — LP pública só via dashboard.
6. Atualizar `tests/test_telegram_bot.py`:
   - URL do site retornada mesmo com `site_synced=False` e slug presente
   - `handle_message` / usuário não-admin não dispara `post_deal` (mock send_photo/message
     ao canal)
   - Preview contém nota de revisão
   - `/post` admin ainda posta no canal
7. Não alterar adapters nem schema SQLite nesta subtask.

Critério de aceite: usuário recebe link do site em chat privado; canal não recebe a oferta;
LP pública retorna 404 até publicação no dashboard; testes do bot passam.
