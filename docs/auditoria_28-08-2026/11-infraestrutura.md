# Infraestrutura e Deploy

Conferência: `docs/DEPLOYMENT.md` vs `Dockerfile`, `docker-compose.yml`, reprodutibilidade.

## TV box (produção documentada)

- X96 Mini, Amlogic S905W, ARM64, 2GB RAM
- Armbian em eMMC, swap 4GB
- Tailscale no host (não no container)
- Deploy: `git pull` + `docker compose up -d --build` (manual, sem CI)

## Docker — checklist

| Item | DEPLOYMENT.md | `docker-compose.yml` | Status |
|---|---|---|---|
| `restart: unless-stopped` | Sim | Sim | OK |
| Volume `./data:/app/data` | Sim | Sim | OK |
| `shm_size: "512mb"` | **Obrigatório** | **Ausente** | **FALHA** |
| `env_file: .env` | Implícito | Sim | OK |
| Porta 8000 | Sim | `8000:8000` | OK |
| Healthcheck | README menciona | Presente | Problemático* |

\* Healthcheck usa `/api/status` que exige auth — ver [03-localhost-servidor.md](./03-localhost-servidor.md).

## Dockerfile

```dockerfile
FROM python:3.11-slim
# apt: libs Chromium
pip install -r requirements.txt
playwright install chromium
CMD uvicorn main:app --host 0.0.0.0 --port 8000
```

| Item | Doc | Real | Status |
|---|---|---|---|
| Python 3.12 | DEPLOYMENT.md | 3.11-slim | Divergente |
| Playwright ARM64 | Validado produção | Sim | OK |
| `playwright install --with-deps` | DEPLOYMENT texto | apt manual + install | Equivalente |
| `PORT` env | `.env` | CMD fixo 8000 | Ignora PORT |
| `EXPOSE 8000` | — | Sim | OK |
| `mkdir -p data` | — | Sim | OK |

## `.dockerignore` — OK

Exclui `.env`, `data/`, `site/`, caches, `AUDIT_REPORT.md`. Segredos não entram na imagem.

## Reproduzibilidade

**Outra pessoa/outro TV box** conseguiria replicar seguindo docs com ressalvas:

### Funciona bem

1. Clone repo, `cp .env.example .env`, preencher secrets
2. `docker compose up -d --build`
3. Copiar `ml_session.json` para `data/` (processo documentado)
4. Site: `cd site && cp wrangler.example.toml wrangler.toml`, wrangler deploy

### Gaps na documentação

1. **`shm_size` não está no compose commitado** — operador que só lê compose pode ter Chromium instável.
2. **Migração de schema** não documentada para upgrade de versão.
3. **`init_db` implícito** — assume DB já existe ou primeira run cria tabela (não garantido).
4. **README `/dashboard`** — path errado para WebUI.

### Sessão ML (peculiaridade real)

`scripts/ml_login.py` precisa de tela — não roda headless no servidor. Fluxo: gerar local, `scp` ao TV box. Documentado em DEPLOYMENT.md.

## Rede e exposição

Dashboard em `0.0.0.0:8000` dentro do container. Acesso remoto via Tailscale — **não exposto à internet pública** por decisão de projeto. Auth bcrypt continua defesa primária.

## Cloudflare Pages

Deploy separado via wrangler. KV binding `OFFERS_KV`. `wrangler.toml` gitignored — cada ambiente copia example.

Fallback dev: `public/_data/` para JSON estático (`kv.js`).

## Git / GitHub

- Repo privado **Offer-Tracker** (não versionar URL do remote nem handles pessoais nos docs)
- `git filter-repo` + force-push documentado (identificadores pessoais, não secrets)
- Ressalva retenção SHA no GitHub — ver `DECISIONS.md`

## CI/CD

**Não existe.** Esperado neste estágio. Médio prazo: GitHub Actions com `pytest` antes de merge/deploy.

## Ações infra prioritárias

1. **P0:** Adicionar `shm_size: "512mb"` ao compose.
2. **P1:** Endpoint `/health` público ou healthcheck alternativo.
3. **P1:** Dockerfile respeitar `PORT`.
4. **P2:** Alininar Python 3.11 vs 3.12 na doc ou image.
5. **P3:** CI com pytest.

## Comando de deploy referência

```bash
git pull
docker compose up -d --build
# Verificar logs
docker compose logs -f --tail=50
```

Após correção de schema no TV box (se necessário):

```bash
sqlite3 data/offers.db "PRAGMA table_info(offers);"
```
