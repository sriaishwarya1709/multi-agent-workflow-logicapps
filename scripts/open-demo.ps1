#Requires -Version 5.1
[CmdletBinding()]
param([string]$Url = 'https://memberflow-api.redbeach-c25b20f5.eastus2.azurecontainerapps.io')
& (Join-Path $PSScriptRoot 'open-dashboard.ps1') -Url $Url
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
