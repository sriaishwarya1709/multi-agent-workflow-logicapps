[CmdletBinding()]
param([string]$BaseUrl = 'http://127.0.0.1:8000')
$ErrorActionPreference = 'Stop'
$headers = @{}
if ($env:OPERATOR_KEY) { $headers['X-API-Key'] = $env:OPERATOR_KEY }
$created = Invoke-RestMethod "$BaseUrl/api/cases" -Method Post -Headers $headers `
    -ContentType 'application/json' -Body '{"scenario":"unauthorized"}'
$id = $created.case_id
for ($attempt = 0; $attempt -lt 90; $attempt++) {
    $case = Invoke-RestMethod "$BaseUrl/api/cases/$id" -Headers $headers
    if ($case.status -eq 'awaiting_approval') { break }
    if ($case.status -in @('failed', 'expired', 'rejected')) { throw "Unexpected state: $($case.status)" }
    Start-Sleep -Seconds 2
}
if ($case.status -ne 'awaiting_approval') { throw 'Agents did not reach human approval.' }
$reviewHeaders = @{}
if ($env:APPROVER_KEY) { $reviewHeaders['X-API-Key'] = $env:APPROVER_KEY }
Invoke-RestMethod "$BaseUrl/api/cases/$id/approval" -Method Post -Headers $reviewHeaders `
    -ContentType 'application/json' `
    -Body '{"decision":"approved","reviewer":"Smoke Reviewer","comment":"Synthetic evidence reviewed for the sample."}' | Out-Null
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    $case = Invoke-RestMethod "$BaseUrl/api/cases/$id" -Headers $headers
    if ($case.status -eq 'completed') { break }
    Start-Sleep -Seconds 2
}
if ($case.status -ne 'completed' -or $case.result.simulated -ne $true) {
    throw "Workflow did not complete safely: $($case.status)"
}
Write-Host "PASS | $id | 3 agents -> human approval -> simulated case update"
