#!/usr/bin/env bash
# build-dist.sh - monta site/dist/ só com os arquivos PÚBLICOS do site.
#
# Por quê: `wrangler pages deploy .` publica tudo que está em site/, inclusive
# .dev.vars (token) e wrangler.toml (IDs do KV). Deploy seguro:
#   cd site && bash scripts/build-dist.sh
#   npx wrangler pages deploy dist --project-name <PROJETO> --branch <BRANCH>
# (o wrangler lê functions/ da pasta atual, então rode de dentro de site/).
set -euo pipefail
cd "$(dirname "$0")/.."

rm -rf dist
mkdir dist
cp site.css favicon.png apple-touch-icon.png _headers dist/
echo "dist/ pronto:"
ls -1 dist
