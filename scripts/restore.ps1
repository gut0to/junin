# Restores an encrypted backup over the current database after explicit confirmation.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\restore.ps1 junin-backup-YYYYMMDDTHHMMSSZ.jbk
param([Parameter(Mandatory = $true)][string]$File)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

function Invoke-Compose { & docker compose @args; if ($LASTEXITCODE -ne 0) { throw "docker compose $($args -join ' ') falhou" } }

$name = Split-Path $File -Leaf
if ($name -notmatch '^junin-backup-.*\.jbk$') { throw "Invalid backup file: $name" }
if (Test-Path $File -PathType Leaf) {
  $manifest = Join-Path (Split-Path $File -Parent) ($name -replace '\.jbk$', '.manifest.json')
  if (-not (Test-Path $manifest)) { throw "Manifest not found next to the file ($manifest)." }
  Invoke-Compose cp $File "api:/backups/$name"
  Invoke-Compose cp $manifest "api:/backups/$($name -replace '\.jbk$', '.manifest.json')"
}

Write-Host "WARNING: restoring REPLACES the current Junin data with the contents of $name."
Write-Host "A safety backup of the current state is taken first."
$answer = Read-Host "Type RESTORE to continue"
if ($answer -ne "RESTORE") { Write-Host "Cancelled."; exit 1 }

Write-Host "1/4 Safety backup of the current state..."
Invoke-Compose exec -T api junin backup
Write-Host "2/4 Stopping services that write to the database..."
Invoke-Compose stop caddy api worker beat dispatcher
Write-Host "3/4 Restoring (checksum, migrations, tombstones and counts)..."
Invoke-Compose run --rm --no-deps -T migrate junin restore "/backups/$name" --yes
Write-Host "4/4 Starting the services again..."
Invoke-Compose up -d --wait
Write-Host "Restore complete. Check the dashboard and the service status."
