<#
.SYNOPSIS
    Verifies the additional-project host graph without deploying resources.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
$scratch = Join-Path ([IO.Path]::GetTempPath()) "foundry-project-hosts-$([guid]::NewGuid().ToString('N'))"
$null = New-Item -ItemType Directory -Path $scratch
try {
    $module = Join-Path $root 'infra\bicep\modules\ai-foundry\foundry\main.bicep'
    $output = Join-Path $scratch 'foundry.json'
    & az bicep build --file $module --outfile $output --only-show-errors
    if ($LASTEXITCODE -ne 0) { throw 'Foundry module compilation failed.' }
    $template = Get-Content -LiteralPath $output -Raw | ConvertFrom-Json -AsHashtable
    if (-not $template.resources.Contains('additionalFoundryProjects')) {
        throw 'Foundry module must create a project module for each additional project.'
    }
    $projectModule = $template.resources.additionalFoundryProjects
    if ($projectModule.copy.mode -ne 'serial' -or $projectModule.copy.batchSize -ne 1) {
        throw 'Additional project writes must be serialized.'
    }
    if ($projectModule.properties.parameters.createAccountCapabilityHost.value -ne $false) {
        throw 'Additional projects must not create another account capability host.'
    }
    if ($projectModule.properties.parameters.isAdditionalProject.value -ne $true) {
        throw 'Additional projects must select the schema-compliant project-host payload.'
    }
    if ($projectModule.copy.count -cne "[length(parameters('additionalAiFoundryProjects'))]" -or
        $projectModule.properties.parameters.createProjectCapabilityHost.value -cne "[variables('createCapabilityHosts')]" -or
        $template.resources.foundryProject.properties.parameters.createAccountCapabilityHost.value -cne "[and(variables('createCapabilityHosts'), empty(tryGet(tryGet(parameters('aiFoundryConfiguration'), 'networking'), 'agentServiceSubnetResourceId')))]") {
        throw 'Each configured project needs a host, while the single account host remains disabled for agent-subnet injection.'
    }
    foreach ($connection in @('cosmosDbConnection', 'storageAccountConnection', 'aiSearchConnection')) {
        $primaryConnection = $template.resources.foundryProject.properties.parameters[$connection]
        if ($projectModule.properties.parameters[$connection] -cne $primaryConnection) {
            throw "Additional projects must use the same scoped $connection as the primary project."
        }
    }
    $child = $projectModule.properties.template.resources
    foreach ($symbol in @('project', 'capabilityHost', 'cosmosDbConnectionResource', 'storageAccountConnectionResource', 'aiSearchConnectionResource', 'cosmosDbRoleAssignments', 'cosmosDbSqlRoleAssignments', 'storageAccountRoleAssignments', 'storageAccountContainerRoleAssignments', 'aiSearchRoleAssignments')) {
        if (-not $child.Contains($symbol)) { throw "Additional-project module must include $symbol." }
    }
    $hostResource = $child.capabilityHost
    if ($hostResource.properties -isnot [string] -or $hostResource.properties -notmatch 'union\(') {
        throw 'The project-host payload must omit account-only properties for additional projects.'
    }
    foreach ($connection in @('threadStorageConnections', 'storageConnections', 'vectorStoreConnections')) {
        if ($hostResource.properties -notmatch $connection) {
            throw "Project host must explicitly reference $connection."
        }
    }
    foreach ($grant in @('cosmosDbRoleAssignments', 'cosmosDbSqlRoleAssignments', 'storageAccountRoleAssignments', 'storageAccountContainerRoleAssignments', 'aiSearchRoleAssignments')) {
        $primaryGrant = ConvertTo-Json -InputObject $template.resources.foundryProject.properties.template.resources[$grant] -Depth 100 -Compress
        $additionalGrant = ConvertTo-Json -InputObject $child[$grant] -Depth 100 -Compress
        if ($additionalGrant -cne $primaryGrant) {
            throw "Additional-project $grant must preserve the primary project's scopes, conditions and identities."
        }
    }
}
finally {
    Remove-Item -LiteralPath $scratch -Recurse -Force
}
Write-Output 'Additional Foundry project host contracts passed.'
