#!/usr/bin/env bash
# seed-local.sh - Mac/Linux: injeta ofertas de teste no KV LOCAL (nunca toca no KV real).
#
# Uso:  cd site && bash scripts/seed-local.sh
# Depois: npx wrangler pages dev .   ->  http://localhost:8788/
#
# Gera 6 ofertas (com/sem desconto, com/sem imagem, shopee e ML) numa pasta
# temporaria e grava no KV local do wrangler (--local).
set -euo pipefail
cd "$(dirname "$0")/.."

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

node - "$TMP" <<'JS'
const fs = require("fs"), path = require("path");
const dir = process.argv[2];
const img = (c) => "data:image/svg+xml;utf8," + encodeURIComponent(
  `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><rect x='22' y='18' width='56' height='64' rx='10' fill='${c}'/><circle cx='50' cy='46' r='14' fill='#fff' opacity='.6'/></svg>`);
// [slug, marketplace, titulo, preco, preco_original, desconto, cor, minutos_atras]
const rows = [
  ["fone-bluetooth", "shopee", "Fone Bluetooth sem fio com cancelamento de ruído", 79.9, 199.9, 60, "#9db3e6", 10],
  ["escova-mondial", "mercadolivre", "Escova Secadora Space Shine Mondial Lilás 1300W", 189.99, null, null, "#c7a6e6", 50],
  ["air-fryer-4l", "shopee", "Air Fryer 4L Digital Painel Touch Preta", 229.0, 399.0, 43, "#e6b89d", 90],
  ["kit-panelas", "mercadolivre", "Kit 3 Panelas Antiaderentes com Tampa de Vidro", 149.9, 259.9, 42, "#9de6c1", 130],
  ["smartwatch-s9", "shopee", "Smartwatch Série 9 Pro Tela AMOLED GPS", 129.0, 349.0, 63, "#e69da6", 170],
  ["sem-imagem", "shopee", "Oferta de teste sem imagem e com um título bem comprido para testar quebra de linha no card da home", 59.9, null, null, "", 210],
];
const now = Date.now();
const recent = [];
for (const [slug, mk, title, price, orig, disc, color, ago] of rows) {
  const o = { slug, marketplace: mk, title, price, image_url: color ? img(color) : "",
    created_at: new Date(now - ago * 60000).toISOString() };
  if (orig) { o.original_price = orig; o.discount_percent = disc; }
  recent.push(o);
  fs.writeFileSync(path.join(dir, `offer-${slug}.json`), JSON.stringify({
    ...o, affiliate_url: "https://example.com/afiliado/" + slug, source_url: "https://example.com/produto/" + slug }));
}
fs.writeFileSync(path.join(dir, "recent.json"), JSON.stringify(recent));
JS

W="npx --yes wrangler"
$W kv key put --local --preview --binding OFFERS_KV --path "$TMP/recent.json" "offers:recent"
for f in "$TMP"/offer-*.json; do
  slug="$(basename "$f" .json)"; slug="${slug#offer-}"
  $W kv key put --local --preview --binding OFFERS_KV --path "$f" "offer:$slug"
done
echo "Pronto. Agora: npx wrangler pages dev .   (http://localhost:8788/)"
