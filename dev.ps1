<#
.SYNOPSIS
    Starts the ROSPIN FastAPI backend (port 8001) and Vite React frontend (port 5173).
    Press Ctrl+C to stop both cleanly.
#>

$ErrorActionPreference = 'Stop'

Push-Location $PSScriptRoot
try {
    Write-Host "Starting FastAPI backend on http://localhost:8001 ..." -ForegroundColor Cyan
    $api = Start-Process uv `
        -ArgumentList 'run', 'uvicorn', 'hackathon.api.main:app', '--reload', '--port', '8001' `
        -WorkingDirectory $PSScriptRoot `
        -NoNewWindow `
        -PassThru

    Write-Host "Starting Vite frontend on http://localhost:5173 ..." -ForegroundColor Cyan
    try {
        npm --prefix frontend run dev
    }
    finally {
        Write-Host "`nStopping backend (PID $($api.Id))..." -ForegroundColor Yellow
        taskkill /PID $api.Id /T /F 2>$null | Out-Null
    }
}
finally {
    Pop-Location
}
