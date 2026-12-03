# NeerMithran 2.0 — one-click start for the gateway and dashboard.
# Usage (from the repository folder):  .\start.ps1
# Sets up anything missing on the first run, then opens the dashboard.

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$gateway = Join-Path $root "gateway"
$dashboard = Join-Path $root "dashboard"
$python = Join-Path $gateway ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    Write-Host "First run: creating Python environment..." -ForegroundColor Cyan
    python -m venv (Join-Path $gateway ".venv")
    & $python -m pip install --quiet -r (Join-Path $gateway "requirements.txt")
}

if (-not (Test-Path (Join-Path $dashboard "dist\index.html"))) {
    Write-Host "Building dashboard..." -ForegroundColor Cyan
    Push-Location $dashboard
    try {
        if (-not (Test-Path "node_modules")) { npm install --silent }
        npm run build
    } finally {
        Pop-Location
    }
}

Write-Host "Starting NeerMithran gateway. Press Ctrl+C to stop." -ForegroundColor Green
Start-Job -ScriptBlock { Start-Sleep 3; Start-Process "http://localhost:8000" } | Out-Null
Push-Location $gateway
try {
    & $python -m neermithran
} finally {
    Pop-Location
}
