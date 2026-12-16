#Requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$SubscriptionId,
    [Parameter(Mandatory)][string]$ResourceGroup,
    [string]$Location = 'eastus2',
    [ValidatePattern('^[a-z][a-z0-9-]{2,15}$')][string]$Prefix = 'memberflow',
    [ValidateSet('native', 'mock')][string]$AgentMode = 'native',
    [string]$FoundryProjectResourceId,
    [string]$FoundryProjectEndpoint,
    [string]$ModelDeployment = 'gpt-4.1-mini'
)
$ErrorActionPreference = 'Stop'
$previousOperatorKey = $env:OPERATOR_KEY
$previousApproverKey = $env:APPROVER_KEY
function Invoke-Az {
    param([string[]]$Arguments)
    $result = & az @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Azure CLI operation failed: $($Arguments[0..1] -join ' ')" }
    return $result
}
function New-DemoKey {
    return [Convert]::ToHexString([System.Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
}
Push-Location (Split-Path $PSScriptRoot -Parent)
$parameterFile = $null
try {
    if (-not $IsWindows) { throw 'This deployment helper uses Windows DPAPI for saved keys.' }
    if (-not (Test-Path '.venv\Scripts\python.exe')) { throw 'Install Python dependencies first.' }
    $project = $null
    if ($AgentMode -eq 'native') {
        $pattern = '^/subscriptions/([^/]+)/resourceGroups/([^/]+)/providers/Microsoft.CognitiveServices/accounts/([^/]+)/projects/([^/]+)$'
        if ($FoundryProjectResourceId -notmatch $pattern) {
            throw 'Native mode requires -FoundryProjectResourceId for a Foundry (not hub) project.'
        }
        $projectSubscription, $projectGroup, $accountName, $projectName = $Matches[1..4]
        if ($projectSubscription -ne $SubscriptionId) { throw 'Use a project in the target subscription.' }
        $project = Invoke-Az @('resource', 'show', '--ids', $FoundryProjectResourceId,
            '--api-version', '2025-06-01', '--output', 'json') | ConvertFrom-Json
        $FoundryProjectResourceId = $project.id
        if (-not $FoundryProjectEndpoint) {
            $FoundryProjectEndpoint = $project.properties.endpoints.'AI Foundry API'
        }
        if (-not $FoundryProjectEndpoint) {
            throw 'ARM did not return a project endpoint; supply -FoundryProjectEndpoint from the portal.'
        }
        Invoke-Az @('cognitiveservices', 'account', 'deployment', 'show',
            '--subscription', $SubscriptionId, '--resource-group', $projectGroup,
            '--name', $accountName, '--deployment-name', $ModelDeployment, '--output', 'none')
    }
    Invoke-Az @('extension', 'show', '--name', 'logicapp', '--output', 'none')
    Invoke-Az @('account', 'show', '--subscription', $SubscriptionId, '--output', 'none')
    Invoke-Az @('group', 'create', '--subscription', $SubscriptionId, '--name', $ResourceGroup,
        '--location', $Location, '--output', 'none')
    $common = @('--subscription', $SubscriptionId, '--resource-group', $ResourceGroup)
    $foundation = Invoke-Az (@('deployment', 'group', 'create') + $common + @(
        '--name', "$Prefix-foundation", '--template-file', 'infra\foundation.bicep',
        '--parameters', "prefix=$Prefix", "location=$Location", '--query', 'properties.outputs',
        '--output', 'json')) | ConvertFrom-Json
    $runtimeSharedKey = Invoke-Az @('storage', 'account', 'show', '--subscription',
        $SubscriptionId, '--resource-group', $ResourceGroup, '--name',
        $foundation.runtimeStorageName.value, '--query', 'allowSharedKeyAccess', '--output', 'tsv')
    if (($runtimeSharedKey -join '').Trim() -ne 'true') {
        throw 'Standard runtime/content storage requires Shared Key for this deployment. Azure did not retain the requested runtime storage setting. Resolve the supported hosting configuration with your Azure administrator before retrying; do not weaken case-storage authentication or bypass organization policies.'
    }
    $registry = $foundation.registryName.value
    $imageTag = "demo-$([DateTime]::UtcNow.ToString('yyyyMMddHHmmss'))"
    Invoke-Az @('acr', 'build', '--subscription', $SubscriptionId, '--registry', $registry,
        '--image', "memberflow:$imageTag", '--file', 'Dockerfile', '.', '--no-logs', '--output', 'none')
    New-Item -ItemType Directory -Force -Path '.deploy' | Out-Null
    $agentVersions = @{}
    if ($AgentMode -eq 'native') {
        & '.\.venv\Scripts\python.exe' -m scripts.create_agents --endpoint $FoundryProjectEndpoint `
            --model $ModelDeployment --prefix $Prefix
        if ($LASTEXITCODE -ne 0) { throw 'Foundry agent creation failed; verify SDK, permissions and model.' }
        $agentVersions = Get-Content '.deploy\agents.json' -Raw | ConvertFrom-Json -AsHashtable
    }
    # Keep keys stable during redeployments; saved SecureStrings are encrypted by Windows DPAPI.
    $credentialFile = Join-Path (Get-Location) '.deploy\credentials.xml'
    if (Test-Path $credentialFile) {
        $encrypted = Import-Clixml $credentialFile
        if ($encrypted.subscription -ne $SubscriptionId -or $encrypted.resourceGroup -ne $ResourceGroup -or $encrypted.prefix -ne $Prefix) {
            throw 'Saved credentials target a different deployment. Use a separate working copy.'
        }
        $operatorKey = [System.Net.NetworkCredential]::new('', $encrypted.operator).Password
        $approverKey = [System.Net.NetworkCredential]::new('', $encrypted.approver).Password
        $workflowKey = [System.Net.NetworkCredential]::new('', $encrypted.workflow).Password
    } else {
        $operatorKey = New-DemoKey
        $approverKey = New-DemoKey
        $workflowKey = New-DemoKey
        @{
            subscription = $SubscriptionId; resourceGroup = $ResourceGroup; prefix = $Prefix
            operator = ConvertTo-SecureString $operatorKey -AsPlainText -Force
            approver = ConvertTo-SecureString $approverKey -AsPlainText -Force
            workflow = ConvertTo-SecureString $workflowKey -AsPlainText -Force
        } | Export-Clixml $credentialFile
    }
    $values = @{
        prefix = $Prefix; location = $Location
        image = "$($foundation.registryServer.value)/memberflow:$imageTag"
        registryName = $registry; storageName = $foundation.storageName.value
        runtimeStorageName = $foundation.runtimeStorageName.value
        agentMode = $(if ($AgentMode -eq 'native') { 'foundry-native' } else { 'mock' })
        foundryProjectEndpoint = $FoundryProjectEndpoint
        foundryProjectResourceId = $FoundryProjectResourceId
        agentVersions = $agentVersions
        operatorKey = $operatorKey; approverKey = $approverKey; workflowKey = $workflowKey
    }
    $parameters = @{}
    foreach ($key in $values.Keys) { $parameters[$key] = @{ value = $values[$key] } }
    $parameterFile = Join-Path (Get-Location) ".deploy\parameters-$([Guid]::NewGuid()).json"
    New-Item -ItemType File -Path $parameterFile | Out-Null
    $acl = Get-Acl $parameterFile
    $acl.SetAccessRuleProtection($true, $false)
    $rule = [System.Security.AccessControl.FileSystemAccessRule]::new(
        [System.Security.Principal.WindowsIdentity]::GetCurrent().Name, 'FullControl', 'Allow')
    $acl.AddAccessRule($rule)
    Set-Acl -LiteralPath $parameterFile -AclObject $acl
    @{ parameters = $parameters } | ConvertTo-Json -Depth 10 | Set-Content $parameterFile
    $outputs = Invoke-Az (@('deployment', 'group', 'create') + $common + @(
        '--name', "$Prefix-app", '--template-file', 'infra\main.bicep',
        '--parameters', "@$parameterFile", '--query', 'properties.outputs', '--output', 'json'
    )) | ConvertFrom-Json
    if ($AgentMode -eq 'native') {
        Invoke-Az @('deployment', 'group', 'create', '--subscription', $SubscriptionId,
            '--resource-group', $projectGroup, '--name', "$Prefix-foundry-access",
            '--template-file', 'infra\foundry-access.bicep', '--parameters',
            "accountName=$accountName", "projectName=$projectName",
            "principalId=$($outputs.workflowPrincipalId.value)", '--output', 'none')
    }
    & '.\.venv\Scripts\python.exe' -m scripts.build_workflow --mode $AgentMode
    if ($LASTEXITCODE -ne 0) { throw 'Workflow packaging failed.' }
    Invoke-Az (@('logicapp', 'deployment', 'source', 'config-zip') + $common + @(
        '--name', $outputs.workflowSiteName.value, '--src', '.deploy\logicapps.zip', '--output', 'none'))
    $url = $outputs.dashboardUrl.value
    for ($attempt = 0; $attempt -lt 24; $attempt++) {
        try {
            $health = Invoke-RestMethod "$url/health" -TimeoutSec 15
            $scenarios = Invoke-RestMethod "$url/api/scenarios" `
                -Headers @{ 'X-API-Key' = $operatorKey } -TimeoutSec 15
            if ($health.status -eq 'ok' -and $scenarios.scenarios) { break }
            throw 'App is not ready.'
        } catch {
            if ($attempt -eq 23) { throw }
            Write-Warning 'Waiting for application readiness.'
            Start-Sleep -Seconds 15
        }
    }
    # The smoke script creates one synthetic case and exercises actual agents and the approval gate.
    $env:OPERATOR_KEY = $operatorKey
    $env:APPROVER_KEY = $approverKey
    & '.\scripts\smoke.ps1' -BaseUrl $url
    Write-Host "Dashboard: $url"
    Write-Host "Workflow app: $($outputs.workflowSiteName.value) / dispute-review"
    Write-Host 'Keys saved with Windows DPAPI in .deploy\credentials.xml. See README to copy them.'
} finally {
    if ($parameterFile -and (Test-Path $parameterFile)) { Remove-Item -LiteralPath $parameterFile }
    $env:OPERATOR_KEY = $previousOperatorKey
    $env:APPROVER_KEY = $previousApproverKey
    Pop-Location
}
