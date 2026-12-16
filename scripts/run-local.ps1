[CmdletBinding()]
param([int]$Port = 8000, [switch]$Foundry)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    if (-not (Test-Path '.venv\Scripts\python.exe')) {
        throw 'Create the virtual environment and install dependencies first; see README.md.'
    }
    $env:APP_ENV = 'local'
    $env:ORCHESTRATOR = 'local'
    $env:AGENT_MODE = if ($Foundry) { 'foundry' } else { 'mock' }
    if ($Foundry -and -not $env:FOUNDRY_ENDPOINT) {
        throw 'Set FOUNDRY_ENDPOINT and MODEL_DEPLOYMENT before using -Foundry.'
    }
    Write-Host "MemberFlow: http://127.0.0.1:$Port | $env:AGENT_MODE agents | local simulator"
    & '.\.venv\Scripts\python.exe' -m uvicorn app.main:app --host 127.0.0.1 --port $Port --no-access-log
    if ($LASTEXITCODE -ne 0) { throw 'Sample server exited with an error.' }
} finally {
    Pop-Location
}
