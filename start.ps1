# =====================================================================
# GitHub Open Source Trends Warehouse — one-command start (Windows)
#   powershell -ExecutionPolicy Bypass -File .\start.ps1
# Options:  -NoBrowser   don't open the dashboard
#           -Rebuild     force image rebuild
# =====================================================================
param([switch]$NoBrowser, [switch]$Rebuild)
$ErrorActionPreference = 'Stop'
Set-Location -Path $PSScriptRoot

function Write-Step($msg) { Write-Host "==> $msg" -ForegroundColor Magenta }

Write-Step 'Checking Docker'
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    $dd = 'C:\Program Files\Docker\Docker\Docker Desktop.exe'
    if (Test-Path $dd) {
        Write-Host 'Starting Docker Desktop...'
        Start-Process $dd
        for ($i = 0; $i -lt 60; $i++) { Start-Sleep 5; docker info *> $null; if ($LASTEXITCODE -eq 0) { break } }
    }
    docker info *> $null
    if ($LASTEXITCODE -ne 0) { throw 'Docker is not running. Start Docker Desktop and try again.' }
}

if (-not (Test-Path '.env')) {
    Write-Step 'Creating .env from .env.example (add your GITHUB_TOKEN there for full coverage)'
    Copy-Item '.env.example' '.env'
}

Write-Step 'Building and starting containers (db, etl scheduler, api, web, metabase)'
if ($Rebuild) { docker compose up -d --build --force-recreate } else { docker compose up -d --build }
if ($LASTEXITCODE -ne 0) { throw 'docker compose failed' }

Write-Step 'Waiting for the API'
$ok = $false
for ($i = 0; $i -lt 60; $i++) {
    try { $r = Invoke-RestMethod -Uri 'http://localhost:8000/api/health' -TimeoutSec 3; if ($r.status -eq 'ok') { $ok = $true; break } } catch {}
    Start-Sleep 3
}
if (-not $ok) { Write-Warning 'API not healthy yet - check: docker compose logs api' }

$envFile = Get-Content '.env' | Where-Object { $_ -match '^\s*[A-Z_]+=.*' }
$webPort = ($envFile | Where-Object { $_ -match '^WEB_PORT=' }) -replace 'WEB_PORT=', ''
if (-not $webPort) { $webPort = '8080' }

Write-Host ''
Write-Host 'GitHub AI Trends Warehouse is running' -ForegroundColor Green
Write-Host "  Dashboard        http://localhost:$webPort"
Write-Host '  REST API docs    http://localhost:8000/docs'
Write-Host '  Metabase BI      http://localhost:3000   (admin@example.com / see MB_ADMIN_PASSWORD in .env)'
Write-Host '  PostgreSQL       localhost:5433  db=github_dw user=dwbi'
Write-Host ''
Write-Host 'The ETL runs on start-up if today has no snapshot, then daily at 02:00 UTC.'
Write-Host 'Follow it with:  docker compose logs -f etl'
if (-not $NoBrowser) { Start-Process "http://localhost:$webPort" }
