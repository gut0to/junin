# Restores an encrypted backup over the current database after explicit confirmation.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\restore.ps1 junin-backup-YYYYMMDDTHHMMSSZ.jbk
param([Parameter(Mandatory = $true)][string]$File)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

function Invoke-Compose { & docker compose @args; if ($LASTEXITCODE -ne 0) { throw "docker compose $($args -join ' ') falhou" } }

$name = Split-Path $File -Leaf
if ($name -notmatch '^junin-backup-.*\.jbk$') { throw "Arquivo de backup inválido: $name" }
if (Test-Path $File -PathType Leaf) {
  $manifest = Join-Path (Split-Path $File -Parent) ($name -replace '\.jbk$', '.manifest.json')
  if (-not (Test-Path $manifest)) { throw "Manifesto não encontrado ao lado do arquivo ($manifest)." }
  Invoke-Compose cp $File "api:/backups/$name"
  Invoke-Compose cp $manifest "api:/backups/$($name -replace '\.jbk$', '.manifest.json')"
}

Write-Host "ATENÇÃO: a restauração SUBSTITUI os dados atuais do Junin pelo conteúdo de $name."
Write-Host "Antes disso será feito um backup de segurança do estado atual."
$answer = Read-Host "Digite RESTAURAR para continuar"
if ($answer -ne "RESTAURAR") { Write-Host "Cancelado."; exit 1 }

Write-Host "1/4 Backup de segurança do estado atual..."
Invoke-Compose exec -T api junin backup
Write-Host "2/4 Parando serviços que escrevem no banco..."
Invoke-Compose stop caddy api worker beat dispatcher
Write-Host "3/4 Restaurando (checksum, migrações, tombstones e contagens)..."
Invoke-Compose run --rm --no-deps -T migrate junin restore "/backups/$name" --yes
Write-Host "4/4 Subindo os serviços novamente..."
Invoke-Compose up -d --wait
Write-Host "Restauração concluída. Confira o painel e o status dos serviços."
