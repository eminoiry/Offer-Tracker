# seed-local.ps1 - Injeta dados de teste no KV local.
#
# Uso:
#   cd site
#   .\scripts\seed-local.ps1
#
# Escreve no KV local (wrangler kv key put --local). Nao cria arquivos em public/.

$ErrorActionPreference = "Stop"

$siteDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $siteDir

Write-Host ""
Write-Host "=== Offer Tracker - Seed Local ===" -ForegroundColor Cyan
Write-Host ""

# ------------------------------------------------------------------
# Inserir no KV local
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
