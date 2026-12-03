# Generates a local .env with strong random secrets. Never overwrites an existing .env.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 [-Domain junin.example.com]
param([string]$Domain = $env:JUNIN_DOMAIN)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (Test-Path ".env") {
  Write-Host "Já existe um .env; nada foi alterado. Para recomeçar, mova o arquivo atual para fora do projeto."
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
  if ($Domain -notmatch '^[A-Za-z0-9.-]+$') { throw "Domínio inválido: use apenas o nome, ex.: junin.exemplo.com.br" }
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

Write-Host ".env criado com segredos novos (acesso restrito ao seu usuário)."
Write-Host "IMPORTANTE: guarde uma cópia de DATA_ENCRYPTION_KEY e BACKUP_ENCRYPTION_KEY fora deste computador."
if ($Domain) { Write-Host "Modo produção para https://$Domain" } else { Write-Host "Modo local: após subir, acesse http://localhost:8080" }
