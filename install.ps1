# One-command install for Windows: secrets, build, start, owner account, browser.
# Usage (PowerShell, in the project folder):  powershell -ExecutionPolicy Bypass -File install.ps1
# Or double-click install.cmd. Safe to run again: it never overwrites .env or existing data.
param([string]$Domain = $env:JUNIN_DOMAIN)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Step([string]$text) { Write-Host ""; Write-Host "==> $text" -ForegroundColor Cyan }
function Fail([string]$text) { Write-Host ""; Write-Host $text -ForegroundColor Red; exit 1 }

Step "Checking Docker"
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  Fail "Docker was not found. Install Docker Desktop (https://www.docker.com/products/docker-desktop/), open it once, then run this again."
}
docker info *> $null
if ($LASTEXITCODE -ne 0) { Fail "Docker is installed but not running. Open Docker Desktop, wait until it says 'running', then run this again." }
docker compose version *> $null
if ($LASTEXITCODE -ne 0) { Fail "Docker Compose v2 is required (it ships with Docker Desktop). Update Docker Desktop and try again." }

Step "Creating .env with fresh secrets (kept if it already exists)"
& (Join-Path $PSScriptRoot "scripts\setup.ps1") -Domain $Domain

Step "Building and starting Junin (the first run downloads images and can take several minutes)"
docker compose up -d --build --wait
if ($LASTEXITCODE -ne 0) { Fail "Junin did not start. See what failed with: docker compose logs --tail=100" }

Step "Owner account"
docker compose exec -T api junin has-owner
if ($LASTEXITCODE -eq 3) {
  Write-Host "Create your login (the password is typed here and never shown):"
  docker compose exec api junin create-owner
  if ($LASTEXITCODE -ne 0) { Fail "The owner was not created. Run again: docker compose exec api junin create-owner" }
} elseif ($LASTEXITCODE -ne 0) {
  Fail "Could not check the owner account. See: docker compose logs api --tail=100"
} else {
  Write-Host "An owner already exists; keeping it."
}

$url = (Get-Content ".env" | Where-Object { $_ -match '^APP_BASE_URL=' } | Select-Object -First 1) -replace '^APP_BASE_URL=', ''
if (-not $url) { $url = "http://localhost:8080" }
Step "Done. Opening $url"
Write-Host "Next, in the app: Ajustes > Integracoes > Conectar WhatsApp (read the QR) and, if you want AI, paste a key there."
Start-Process $url
