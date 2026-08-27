# seed-local.ps1 - Injeta dados de teste no KV local e em arquivos estaticos.
#
# Uso:
#   cd site
#   .\scripts\seed-local.ps1
#
# Faz duas coisas:
#   1. Escreve no KV local (wrangler kv key put --local)
#   2. Copia os JSONs para public/_data/ (fallback pra pages dev)
#
# Isso garante que o site funcione mesmo quando pages dev nao consegue
# ler do KV local corretamente.

$ErrorActionPreference = "Stop"

$siteDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $siteDir

Write-Host ""
Write-Host "=== Offer Tracker - Seed Local ===" -ForegroundColor Cyan
Write-Host ""

# ------------------------------------------------------------------
# 1. Copiar JSONs para public/_data/ (fallback estatico)
# ------------------------------------------------------------------

Write-Host "Copiando JSONs para public/_data/..." -ForegroundColor Yellow

New-Item -ItemType Directory -Path "public\_data\offer" -Force | Out-Null

Copy-Item "scripts\test-offers-recent.json" "public\_data\offers-recent.json" -Force
Copy-Item "scripts\test-offer-escova.json"   "public\_data\offer\escova-mondial.json" -Force
Copy-Item "scripts\test-offer-fone.json"     "public\_data\offer\fone-bluetooth.json" -Force

Write-Host "  -> public/_data/offers-recent.json" -ForegroundColor DarkGray
Write-Host "  -> public/_data/offer/escova-mondial.json" -ForegroundColor DarkGray
Write-Host "  -> public/_data/offer/fone-bluetooth.json" -ForegroundColor DarkGray

# ------------------------------------------------------------------
# 2. Inserir no KV local (backup, caso pages dev leia do KV)
# ------------------------------------------------------------------

Write-Host ""
Write-Host "Inserindo no KV local..." -ForegroundColor Yellow

wrangler kv key put --local --binding OFFERS_KV --path "scripts\test-offers-recent.json" "offers:recent"
wrangler kv key put --local --binding OFFERS_KV --path "scripts\test-offer-escova.json" "offer:escova-mondial"
wrangler kv key put --local --binding OFFERS_KV --path "scripts\test-offer-fone.json" "offer:fone-bluetooth"

Write-Host ""
Write-Host "=== Pronto! ===" -ForegroundColor Green
Write-Host ""
Write-Host "Para ver o site:" -ForegroundColor Cyan
Write-Host "  cd site" -ForegroundColor White
Write-Host "  wrangler pages dev ." -ForegroundColor White
Write-Host ""
Write-Host "  http://localhost:8788/" -ForegroundColor White
Write-Host "  http://localhost:8788/oferta/escova-mondial" -ForegroundColor White
Write-Host "  http://localhost:8788/oferta/fone-bluetooth" -ForegroundColor White
Write-Host ""
