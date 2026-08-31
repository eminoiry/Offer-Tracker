# Auditoria 28-08-2026

Relatório condensado da auditoria técnica (read-only). Metodologia: `docs/AUDITORIA_PERSONALIZADA.md`.

## Versão condensada (leia esta)

| Arquivo | Conteúdo | ~chars |
|---|---|---|
| [Parte 1 - Auditoria 28-08-2026.md](./Parte%201%20-%20Auditoria%2028-08-2026.md) | Resumo, mapeamento, localhost, config, segurança, arquitetura, banco | ~8k |
| [Parte 2 - Auditoria 28-08-2026.md](./Parte%202%20-%20Auditoria%2028-08-2026.md) | Concorrência, erros, testes, infra, docs, priorização, plano | ~8k |

## Versão expandida (detalhe por seção)

Arquivos `01-resumo-executivo.md` … `14-plano-correcao.md` nesta pasta (e cópia em `docs/auditoria/`).

## Status

- **Testes:** 109 passed
- **Código alterado na auditoria:** nenhum
- **Stash captcha_gate:** presente, não aplicado

## Ação imediata (P0)

1. `shm_size: "512mb"` no `docker-compose.yml`
2. `init_db()` no lifespan de `main.py`
3. Validar schema no TV box: `sqlite3 data/offers.db "PRAGMA table_info(offers);"`

Ver Parte 2 para plano completo.
