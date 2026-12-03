# Generates a local .env with strong random secrets. Never overwrites an existing .env.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 [-Domain junin.example.com]
param([string]$Domain = $env:JUNIN_DOMAIN)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (Test-Path ".env") {
  Write-Host "A .env already exists; nothing was changed. To start over, move the current file out of the project."
  exit 0
}

function New-RandomBytes([int]$n) {
  $b = New-Object byte[] $n
  [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
  return $b
}
function New-UrlSecret([int]$n) {
  return ([Convert]::ToBase64String((New-RandomBytes $n))).Replace('+', '-').Replace('/', '_').TrimEnd('=')
}
function New-HexSecret([int]$n) {
  return -join ((New-RandomBytes $n) | ForEach-Object { $_.ToString("x2") })
}

$values = [ordered]@{
  POSTGRES_PASSWORD     = New-HexSecret 24
  SESSION_SECRET        = New-UrlSecret 48
  CSRF_SECRET           = New-UrlSecret 48
  DATA_ENCRYPTION_KEY   = New-UrlSecret 32
  BACKUP_ENCRYPTION_KEY = New-UrlSecret 32
  WA_SERVICE_TOKEN      = New-UrlSecret 48
  WA_HMAC_KEY           = New-UrlSecret 48
}
if ($Domain) {
  if ($Domain -notmatch '^[A-Za-z0-9.-]+$') { throw "Invalid domain: use the bare name, e.g. junin.example.com" }
  $values.APP_ENV = "production"
  $values.APP_BASE_URL = "https://$Domain"
  $values.ALLOWED_ORIGINS = "https://$Domain"
  $values.SITE_ADDRESS = $Domain
  $values.HTTP_BIND = "0.0.0.0:80"
  $values.HTTPS_BIND = "0.0.0.0:443"
}

$lines = Get-Content ".env.example" -Encoding UTF8 | ForEach-Object {
  $line = $_
  foreach ($k in $values.Keys) {
    if ($line -match "^$k=") { $line = "$k=$($values[$k])" }
  }
  $line
}
# UTF-8 without BOM, LF line endings (read by Docker Compose).
[System.IO.File]::WriteAllText((Join-Path (Get-Location) ".env"), (($lines -join "`n") + "`n"), (New-Object System.Text.UTF8Encoding $false))

# Restrict the file to the current user.
icacls ".env" /inheritance:r /grant:r "$($env:USERNAME):(R,W)" | Out-Null

Write-Host ".env created with fresh secrets (access restricted to your user)."
Write-Host "IMPORTANT: keep a copy of DATA_ENCRYPTION_KEY and BACKUP_ENCRYPTION_KEY off this computer."
if ($Domain) { Write-Host "Production mode for https://$Domain" } else { Write-Host "Local mode: once it is up, open http://localhost:8080" }
