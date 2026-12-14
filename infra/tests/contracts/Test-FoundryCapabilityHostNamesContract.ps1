<#
.SYNOPSIS
    Exercises native capability-host name and ownership validation offline.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
function ConvertTo-PortableGraph {
    param($Value, [string]$Path = '')
    if ($Value -is [string]) { return $Value.Replace("`r`n", "`n") }
    if ($Value -is [System.Collections.IDictionary]) {
        if ($Path -ceq '/resources' -or $Path.EndsWith('/template/resources')) {
            $result = [System.Collections.Generic.List[object]]::new()
            foreach ($key in $Value.Keys) {
                $result.Add((ConvertTo-PortableGraph $Value[$key] "$Path/$key"))
            }
            return ,$result.ToArray()
        }
        $result = [ordered]@{}
        [string[]]$keys = @($Value.Keys)
        [Array]::Sort($keys, [StringComparer]::Ordinal)
        foreach ($key in $keys) {
            if ($key -ceq '_generator' -and $Path.EndsWith('/metadata')) { continue }
            $result[$key] = ConvertTo-PortableGraph $Value[$key] "$Path/$key"
        }
        return $result
    }
    if ($Value -is [System.Collections.IEnumerable]) {
        $result = [System.Collections.Generic.List[object]]::new()
        $isResourceCollection = $Path -ceq '/resources' -or $Path.EndsWith('/template/resources')
        $itemPath = if ($isResourceCollection) { "$Path/[]" } else { $Path }
        foreach ($item in $Value) { $result.Add((ConvertTo-PortableGraph $item $itemPath)) }
        return ,$result.ToArray()
    }
    return $Value
}
$root = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
$scratch = Join-Path (Join-Path $root 'infra\bicep') "foundry-host-names-$([guid]::NewGuid().ToString('N'))"
$null = New-Item -ItemType Directory -Path $scratch
$checks = 0
try {
    $module = [IO.Path]::GetRelativePath($scratch, (Join-Path $root 'infra\bicep\constants\naming.bicep')).Replace('\', '/')
    $cases = @(
        @{ account = ''; project = ''; enabled = $false; injected = $false; error = '' }
        @{ account = 'Account_Name'; project = 'Project-Name'; enabled = $true; injected = $false; error = '' }
        @{ account = 'A'; project = ('p' * 255); enabled = $true; injected = $false; error = '' }
        @{ account = ''; project = 'Injected_Project'; enabled = $true; injected = $true; error = '' }
        @{ account = 'Account'; project = ''; enabled = $true; injected = $true; error = 'aiFoundryAccountCapabilityHostName' }
        @{ account = 'Account'; project = ''; enabled = $false; injected = $false; error = 'aiFoundryAccountCapabilityHostName' }
        @{ account = ''; project = 'Project'; enabled = $false; injected = $false; error = 'aiFoundryProjectCapabilityHostName' }
        @{ account = ''; project = 'with/slash'; enabled = $true; injected = $false; error = 'aiFoundryProjectCapabilityHostName' }
        @{ account = ''; project = ' '; enabled = $true; injected = $false; error = 'aiFoundryProjectCapabilityHostName' }
        @{ account = ('a' * 256); project = ''; enabled = $true; injected = $false; error = 'aiFoundryAccountCapabilityHostName' }
    )
    foreach ($case in $cases) {
        $case | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $scratch 'inputs.json')
        Set-Content -LiteralPath (Join-Path $scratch 'names.bicepparam') -Value @"
using none
import { validateCapabilityHostNames } from '$module'
var inputs = loadJsonContent('inputs.json')
param names = validateCapabilityHostNames(inputs.account, inputs.project, inputs.enabled, inputs.injected)
"@
        $diagnostics = & az bicep build-params --file (Join-Path $scratch 'names.bicepparam') --outfile (Join-Path $scratch 'names.json') --only-show-errors 2>&1
        if ($case.error) {
            if ($LASTEXITCODE -eq 0 -or ($diagnostics -join "`n") -notmatch $case.error) {
                throw "Expected native rejection for $($case.error). $diagnostics"
            }
        } else {
            if ($LASTEXITCODE -ne 0) { throw "Native naming validation failed. $diagnostics" }
            $names = (Get-Content -LiteralPath (Join-Path $scratch 'names.json') -Raw | ConvertFrom-Json).parameters.names.value
            if (-not $names.valid -or $names.account -cne $case.account -or $names.project -cne $case.project) {
                throw 'Native validation must preserve exact explicit names.'
            }
        }
        $checks++
    }
    $projectFile = Join-Path $root 'infra\bicep\modules\ai-foundry\foundry\modules\project\main.bicep'
    $projectSource = Get-Content -LiteralPath $projectFile -Raw
    $expressions = @{}
    foreach ($symbol in @('accountCapabilityHost', 'capabilityHost')) {
        $match = [regex]::Match($projectSource, "(?m)^resource $symbol [^\r\n]+\r?\n\s+name: ([^\r\n]+)")
        if (-not $match.Success) { throw "Cannot locate the actual $symbol name expression." }
        $expressions[$symbol] = $match.Groups[1].Value
    }
    $nameCases = @(
        @{ account = ''; project = ''; expectedAccount = 'chagentparentaccount'; expectedProject = 'chagentparentproject' }
        @{ account = ''; project = 'Project_Host'; expectedAccount = 'chagentparentaccount'; expectedProject = 'Project_Host' }
        @{ account = 'Account-Host'; project = ''; expectedAccount = 'Account-Host'; expectedProject = 'chagentparentproject' }
        @{ account = 'Account-Host'; project = 'Project_Host'; expectedAccount = 'Account-Host'; expectedProject = 'Project_Host' }
    )
    foreach ($case in $nameCases) {
        $case | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $scratch 'inputs.json')
        Set-Content -LiteralPath (Join-Path $scratch 'names.bicepparam') -Value @"
using none
var inputs = loadJsonContent('inputs.json')
var accountName = 'parent-account'
var name = 'parent-project'
var accountCapabilityHostName = inputs.account
var projectCapabilityHostName = inputs.project
param account = $($expressions.accountCapabilityHost)
param project = $($expressions.capabilityHost)
"@
        & az bicep build-params --file (Join-Path $scratch 'names.bicepparam') --outfile (Join-Path $scratch 'names.json') --only-show-errors
        if ($LASTEXITCODE -ne 0) { throw 'Actual capability-host naming expressions failed native evaluation.' }
        $names = (Get-Content -LiteralPath (Join-Path $scratch 'names.json') -Raw | ConvertFrom-Json).parameters
        if ($names.account.value -cne $case.expectedAccount -or $names.project.value -cne $case.expectedProject) {
            throw 'Actual resource names do not preserve independent overrides and generated fallbacks.'
        }
        $checks++
    }
    & az bicep build --file $projectFile --outfile (Join-Path $scratch 'project.json') --only-show-errors
    if ($LASTEXITCODE -ne 0) { throw 'Project-module compilation failed.' }
    $compiled = Get-Content -LiteralPath (Join-Path $scratch 'project.json') -Raw | ConvertFrom-Json -AsHashtable
    $resourceSymbols = @($compiled.resources.Keys | Sort-Object -CaseSensitive)
    $expectedResourceSymbols = @(
        'accountCapabilityHost',
        'aiSearch',
        'aiSearchConnectionResource',
        'aiSearchRoleAssignments',
        'capabilityHost',
        'cosmosDb',
        'cosmosDbConnectionResource',
        'cosmosDbRoleAssignments',
        'cosmosDbSqlRoleAssignments',
        'foundryAccount',
        'project',
        'projectLock',
        'storageAccount',
        'storageAccountConnectionResource',
        'storageAccountContainerRoleAssignments',
        'storageAccountRoleAssignments'
    )
    if ((ConvertTo-Json -InputObject $resourceSymbols -Compress) -cne
        (ConvertTo-Json -InputObject $expectedResourceSymbols -Compress)) {
        throw 'Project module resource symbolic names changed.'
    }
    $compiled.resources.accountCapabilityHost.name = 'HOST_NAME_EXPRESSION'
    $compiled.resources.capabilityHost.name = 'HOST_NAME_EXPRESSION'

    $projectExpressions = @{
        description = @{
            before = "[if(not(empty(parameters('desc'))), parameters('desc'), parameters('name'))]"
            after = "[if(parameters('isAdditionalProject'), coalesce(parameters('desc'), parameters('name')), if(not(empty(parameters('desc'))), parameters('desc'), parameters('name')))]"
        }
        displayName = @{
            before = "[if(not(empty(parameters('displayName'))), parameters('displayName'), parameters('name'))]"
            after = "[if(parameters('isAdditionalProject'), coalesce(parameters('displayName'), parameters('name')), if(not(empty(parameters('displayName'))), parameters('displayName'), parameters('name')))]"
        }
    }
    foreach ($field in $projectExpressions.Keys) {
        if ($compiled.resources.project.properties[$field] -cne $projectExpressions[$field].after) {
            throw "Unexpected additional-project $field expression."
        }
        $compiled.resources.project.properties[$field] = $projectExpressions[$field].before
        $checks++
    }
    $additionalHostProperties = "[union(createObject('threadStorageConnections', createArray(format('{0}', parameters('cosmosDbConnection').resourceName)), 'vectorStoreConnections', createArray(format('{0}', parameters('aiSearchConnection').resourceName)), 'storageConnections', createArray(format('{0}', parameters('storageAccountConnection').resourceName))), if(parameters('isAdditionalProject'), createObject(), createObject('capabilityHostKind', 'Agents', 'tags', parameters('tags'))))]"
    if ($compiled.resources.capabilityHost.properties -cne $additionalHostProperties) {
        throw 'Unexpected additional-project capability host properties.'
    }
    $compiled.resources.capabilityHost.properties = @{
        capabilityHostKind = 'Agents'
        threadStorageConnections = @("[format('{0}', parameters('cosmosDbConnection').resourceName)]")
        vectorStoreConnections = @("[format('{0}', parameters('aiSearchConnection').resourceName)]")
        storageConnections = @("[format('{0}', parameters('storageAccountConnection').resourceName)]")
        tags = "[parameters('tags')]"
    }
    $principalOutput = $compiled.outputs.principalId
    if ($principalOutput.Count -ne 3 -or $principalOutput.type -cne 'string' -or
        $principalOutput.metadata.Count -ne 1 -or
        $principalOutput.metadata.description -cne 'Principal ID of the project system-assigned identity.' -or
        $principalOutput.value -cne "[reference('project', '2025-07-01-preview', 'full').identity.principalId]") {
        throw 'Unexpected additional-project principal output.'
    }
    $null = $compiled.outputs.Remove('principalId')
    $checks += 2

    $baseline = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'foundry-capability-host-graph.baseline.json') -Raw | ConvertFrom-Json -AsHashtable
    foreach ($section in @('resources', 'outputs', 'variables')) {
        $portable = ConvertTo-PortableGraph $compiled[$section] "/$section"
        $bytes = [Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -InputObject $portable -Compress -Depth 100))
        $actual = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).ToLowerInvariant()
        if ($actual -cne $baseline.portable[$section]) {
            throw "Unexpected project $section graph drift beyond approved name and additional-project expressions: expected $($baseline.portable[$section]), got $actual."
        }
        $checks++
    }
}
finally {
    Remove-Item -LiteralPath $scratch -Recurse -Force
}
Write-Output "Foundry capability-host names: $checks native/compiled checks passed."
