# Concorrência e Performance

Contexto: TV box X96 Mini, ARM64, 2GB RAM, swap 4GB, volume baixo (bot pessoal + poucas buscas/dia).

## Playwright / Chromium

### Gerenciamento de browser — OK

`adapters/browser.py`:

- Singleton `_browser` + `_playwright` — reutiliza instância entre operações.
- `ml_browser_page` context manager: cria context + page, **fecha ambos no `finally`** (`browser.py:80-82`).
- `close_browser()` no shutdown de `main.py` — libera browser no SIGTERM.

Sem evidência de leak de pages/contexts no fluxo normal (finally garantido).

### Singleton persistente — BAIXO

Browser não é reiniciado entre scrapes. Em volume baixo, aceitável. Memória Chromium pode crescer ao longo de dias — monitorar no TV box; restart do container como workaround.

### `shm_size` Docker — CRÍTICO

Chromium em Docker precisa de shared memory adequada. `DEPLOYMENT.md` exige `shm_size: "512mb"`. `docker-compose.yml` **não tem** — ver [11-infraestrutura.md](./11-infraestrutura.md).

Sem isso: crashes intermitentes, timeouts, comportamento “silencioso” no ML scraper.

## Scraping simultâneo

### Contador `active_scraping_jobs`

`mercadolivre.py:37` incrementa; `finally` decrementa. Dashboard mostra jobs ativos. **Não limita** concorrência — só monitora.

### Cenário de risco

Dois usuários (ou dois links rápidos) → dois `ml_browser_page` paralelos → dois Chromium contexts + páginas ML. Em 2GB RAM com bot + FastAPI + Chromium base:

- Estimativa doc: ~150–250MB footprint backend com Chromium
- Segundo contexto ML pode empurrar toward swap

**Classificação:** MÉDIO para escala atual; ALTO quando scheduler (Task 11) rodar múltiplos termos.

### Shopee adapter

HTTP via httpx — leve, sem browser. Múltiplas requisições paralelas menos críticas.

## Scheduler (não implementado)

Task 11 planeja APScheduler 3x/dia com múltiplos termos de busca. **Sem controle de concorrência** hoje — implementar semáforo antes ou junto com scheduler.

Recomendação: máximo 1 scrape ML ativo globalmente; fila ou skip se job já rodando.

## SQLite concorrência

SQLite em processo único, async I/O mas SQLAlchemy sync no `db.py`. Volume baixo — sem contention relevante. `pool_pre_ping=True` em engine — OK.

## EventBus / WebSocket

Pub/sub in-memory, deque 200 logs. Sem backpressure complexo. WebSocket envia logs ao admin — volume baixo.

## Bot Telegram polling

Polling async padrão python-telegram-bot. Sem fila de mensagens explícita — mensagens processadas sequencialmente por handler, mas `await router.resolve()` pode demorar (scrape ML) e bloquear handler até completar.

Usuário que manda segundo link enquanto primeiro scrape roda: segundo handler inicia scrape paralelo (não há lock global no bot).

## Performance do site (Cloudflare)

Edge KV read — irrelevante para carga do TV box. Site não impacta backend performance.

## Resumo

| Área | Avaliação |
|---|---|
| Fechar page/context ML | OK |
| Fechar browser no shutdown | OK |
| `shm_size` Docker | **Falta — crítico** |
| Limite scraping paralelo | **Falta — médio** |
| Memória long-running Chromium | Monitorar — baixo |
| SQLite | Adequado à escala |

Não avaliar como sistema de alta escala — foco correto para este projeto.
