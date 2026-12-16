#Requires -Version 5.1
[CmdletBinding()]
param([string]$Url = 'https://memberflow-api.redbeach-c25b20f5.eastus2.azurecontainerapps.io')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root '.venv\Scripts\python.exe'
$credentialFile = Join-Path $root '.deploy\credentials.xml'
if (-not (Test-Path $python)) { throw 'Project Python environment missing. Run: py -3.12 -m venv .venv' }
if (-not (Test-Path $credentialFile)) { throw 'Sample credentials not found. Deploy the sample first with scripts\deploy.ps1.' }
if ($env:OS -ne 'Windows_NT') { throw 'This launcher requires Windows DPAPI and Microsoft Edge.' }
$keys = Import-Clixml $credentialFile
$operator = [System.Net.NetworkCredential]::new('', $keys.operator).Password
$approver = [System.Net.NetworkCredential]::new('', $keys.approver).Password
if (-not $operator -or -not $approver) { throw 'The saved operator or reviewer key is missing.' }
Push-Location $root
try {
    & $python -c 'import playwright' 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'Installing the browser launcher dependency (first run only)...'
        & $python -m pip install -e '.[browser]'
        if ($LASTEXITCODE -ne 0) { throw 'Could not install browser launcher dependency.' }
    }
    Write-Host 'Opening Microsoft Edge and loading the sample. Keep this terminal open; close Edge when finished.'
    @{ operator = $operator; approver = $approver } | ConvertTo-Json -Compress |
        & $python -m scripts.open_dashboard --url $Url
    if ($LASTEXITCODE -ne 0) { throw 'Browser launcher failed. See the message above.' }
} finally {
    Pop-Location
    $operator = $null
    $approver = $null
    $keys = $null
}
