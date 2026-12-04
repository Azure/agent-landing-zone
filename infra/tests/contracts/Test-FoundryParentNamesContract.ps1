<#
.SYNOPSIS
    Verifies shared native naming evaluation without Azure access.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
$scratch = Join-Path ([IO.Path]::GetTempPath()) "foundry-parent-names-$([guid]::NewGuid().ToString('N'))"
$null = New-Item -ItemType Directory -Path $scratch
$checks = 0
try {
    $module = [IO.Path]::GetRelativePath($scratch, (Join-Path $root 'infra\bicep\constants\naming.bicep')).Replace('\', '/')
    $cases = @(
        @{ options = @{}; account = 'aif-tbdjaa-naming-fixture-sdc-001'; project = 'aifp-tbdjaa-naming-fixture-sdc-001' }
        @{ options = @{ resourceNamingMode = 'legacy' }; account = 'aif-tbdjaayxie5f4'; project = 'aifp-tbdjaayxie5f4' }
        @{ options = @{ aiFoundryAccountName = 'my-account'; aiFoundryProjectName = 'my-project' }; account = 'my-account'; project = 'my-project' }
        @{ options = @{ resourceNamingMode = 'legacy'; resourceToken = '' }; account = 'aif-'; project = 'aifp-' }
        @{ options = @{ cafWorkloadName = 'MyWorkload'; cafEnvironmentName = 'PROD'; cafRegionName = 'West Europe'; cafInstance = '002' }; account = 'aif-myworkload-prod-weu-002'; project = 'aifp-myworkload-prod-weu-002' }
        @{ options = @{ cafWorkloadName = 'test'; cafRegionName = 'New Region' }; account = 'aif-test-naming-fixture-newre-001'; project = 'aifp-test-naming-fixture-newre-001' }
    )
    foreach ($case in $cases) {
        $case.options | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $scratch 'inputs.json')
        $source = @"
using none
import { foundryParentNames } from '$module'
param names = foundryParentNames('/subscriptions/00000000-0000-0000-0000-000000000001', 'naming-fixture', 'swedencentral', loadJsonContent('inputs.json'))
"@
        Set-Content -LiteralPath (Join-Path $scratch 'names.bicepparam') -Value $source
        & az bicep build-params --file (Join-Path $scratch 'names.bicepparam') --outfile (Join-Path $scratch 'names.json') --only-show-errors
        if ($LASTEXITCODE -ne 0) { throw 'Native parent-name evaluation failed.' }
        $names = (Get-Content -LiteralPath (Join-Path $scratch 'names.json') -Raw | ConvertFrom-Json).parameters.names.value
        if ($names.aiFoundryAccountName -cne $case.account -or $names.aiFoundryProjectName -cne $case.project) {
            throw "Parent-name regression. Expected $($case.account)/$($case.project), got $($names.aiFoundryAccountName)/$($names.aiFoundryProjectName)."
        }
        $checks += 2
    }

    $rootSource = Get-Content -LiteralPath (Join-Path $root 'infra\bicep\main.bicep') -Raw
    $start = $rootSource.IndexOf("@description('Unique token used to build deterministic resource names")
    $end = $rootSource.IndexOf('// Azure AI Foundry Service params', $start)
    if ($start -lt 0 -or $end -lt 0) { throw 'Cannot locate root naming contract.' }
    $namingSource = $rootSource.Substring($start, $end - $start)
    $variableStart = $namingSource.IndexOf('var _namingOptions')
    if ($variableStart -lt 0) { throw 'Root must consume the shared naming options.' }
    $defaults = [regex]::Matches($namingSource.Substring(0, $variableStart), '(?m)^param (\w+) string = (.+)\r?$') |
        ForEach-Object {
            $key = $_.Groups[1].Value
            "var $key = inputs.?$key ?? $($_.Groups[2].Value.Trim())"
        }
    $constants = [IO.Path]::GetRelativePath($scratch, (Join-Path $root 'infra\bicep\constants\constants.bicep')).Replace('\', '/')
    $rootEvaluation = "using none`nimport * as const from '$constants'`nimport { cafTrim, cafNameStem, foundryParentNames } from '$module'`n"
    $rootEvaluation += "var inputs = loadJsonContent('inputs.json')`nvar subscriptionId = '/subscriptions/00000000-0000-0000-0000-000000000001'`n"
    $rootEvaluation += "var environmentName = 'naming-fixture'`nvar location = 'swedencentral'`nvar postgreSqlServerName = ''`n"
    $rootEvaluation += (($defaults -join "`n") + "`n" + $namingSource.Substring($variableStart)).Replace('subscription().id', 'subscriptionId')
    $rootEvaluation += "`nparam names = resourceNames`n"
    $baselines = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'foundry-parent-names.baseline.json') -Raw | ConvertFrom-Json -AsHashtable
    foreach ($baseline in $baselines) {
        $baseline.parameters | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $scratch 'inputs.json')
        Set-Content -LiteralPath (Join-Path $scratch 'names.bicepparam') -Value $rootEvaluation
        & az bicep build-params --file (Join-Path $scratch 'names.bicepparam') --outfile (Join-Path $scratch 'names.json') --only-show-errors
        if ($LASTEXITCODE -ne 0) { throw "Root naming evaluation failed: $($baseline.name)" }
        $names = (Get-Content -LiteralPath (Join-Path $scratch 'names.json') -Raw | ConvertFrom-Json -AsHashtable).parameters.names.value
        if ($names.Count -ne $baseline.names.Count) { throw "Root naming shape changed: $($baseline.name)" }
        foreach ($key in $baseline.names.Keys) {
            if ($names[$key] -cne $baseline.names[$key]) { throw "Root naming regression: $($baseline.name)/$key" }
            $checks++
        }
    }
}
finally {
    Remove-Item -LiteralPath $scratch -Recurse -Force
}
Write-Output "Foundry parent names: $checks native assertions passed."
