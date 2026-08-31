# Tratamento de Erros

Verificação do padrão proibido: `except Exception: return None/[]` **sem log** (regra 6 em `AGENTS.md`).

## Correções anteriores — confirmadas

### `core/db.py` — OK

```python
except Exception:
    logger.exception("Failed to insert offer...")
    return None
```

Idem `get_offer_by_slug`, `get_recent_offers` com `logger.exception` antes de fallback.

### `adapters/url_resolver.py` — OK

`resolve_redirect`: `event_bus.log(..., level=WARNING)` antes de `return url`.

### `bot/telegram_bot.py` — OK

`_process_url`: `event_bus.log` + mensagem amigável ao usuário.

### `adapters/mercadolivre.py` — maior parte OK

`get_deal_info` outer except: log + re-raise. `_handle_expired_session` notification failure: log. Helpers de redirect/navegação: log em WARNING.

## Regressão / caso não corrigido

### `mercadolivre.py:254` — MÉDIO

Handler `on_response` para API meli.la:

```python
except Exception:
    if not captured.done():
        captured.set_result(None)
```

**Sem log.** Viola regra do projeto. Erro de parse JSON ou response body mascarado — meli.la extraction falha silenciosamente, fallback template usado.

**Correção:** `event_bus.log(..., level=WARNING)` ou `logger.exception` antes de `set_result(None)`.

## Casos aceitáveis (não violam a regra)

| Local | Comportamento | Por quê OK |
|---|---|---|
| `web/auth.py:91` | `BadSignature` → `None` | Fluxo auth esperado |
| `web/routes.py:291` | unauthorized → `[]` | API logs protegida |
| `mercadolivre.py:234` | share button não encontrado → `None` | Log antes (`WARNING`) |
| `mercadolivre.py:450` | `ValueError` em parse price → `None` | Parse helper, não swallow de I/O |
| `config.py:proxy_list` | `return []` | Default vazio, não except |
| `notifications.py:38` | `logger.warning` antes de continuar loop | OK |

## Site JavaScript (`site/functions/_shared/kv.js`)

```javascript
} catch { /* KV failed — try fallback */ }
```

Silent catch com fallback a `_data/` estático. Edge runtime — `console.error` recomendado mas não viola regra Python do backend.

**Classificação:** BAIXO para site.

## Router: falha de persistência

`router.py:48-52` — insert falha logada como WARNING no EventBus, fluxo continua. Usuário não é informado que oferta não foi salva.

**Classificação:** MÉDIO operacional — considerar notificação admin se insert falha repetidamente.

## Shopee adapter

`get_deal_info` sem try/except interno — exceções httpx propagam ao telegram handler. API failure → mensagem genérica ao usuário. OK.

`_fallback_deal` quando credenciais ausentes — retorna DealData com price 0, não exceção. Documentado como degradado.

## Padrão geral

O padrão problemático da task anterior **não voltou em massa**. Um caso em handler async interno do ML adapter + falta de visibilidade ao usuário quando DB falha.

## Checklist para código novo

1. Qualquer `except Exception` deve ter `logger.exception` ou `event_bus.log` com level ≥ WARNING.
2. Fallback `return None/[]` só após log.
3. Tasks 8/9/11: aplicar mesma disciplina em `site_sync.py` e scheduler.
