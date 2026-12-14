<#
.SYNOPSIS
    Exercises additional Foundry project validation and compiled contracts.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
$scratch = Join-Path ([IO.Path]::GetTempPath()) "foundry-projects-$([guid]::NewGuid().ToString('N'))"
$null = New-Item -ItemType Directory -Path $scratch
try {
    $module = [IO.Path]::GetRelativePath($scratch, (Join-Path $root 'infra\bicep\constants\naming.bicep')).Replace('\', '/')
    $cases = @(
        @{ projects = @(); error = $false }
        @{ projects = @(@{ name = 'sales-ops' }, @{ name = 'research' }); error = $false }
        @{ projects = @(@{ name = ('a' * 64) }); error = $false }
        @{ projects = @(@{ name = 'a' }); error = $true }
        @{ projects = @(@{ name = ('a' * 65) }); error = $true }
        @{ projects = @(@{ name = '-invalid' }); error = $true }
        @{ projects = @(@{ name = 'bad/name' }); error = $true }
        @{ projects = @(@{ name = 'sales'; displayName = $null }); error = $true }
        @{ projects = @(@{ name = 'sales'; description = $null }); error = $true }
        @{ projects = @(@{ name = 'Sales' }, @{ name = 'sales' }); error = $true }
        @{ projects = @(@{ name = 'PRIMARY' }); error = $true }
    )
    foreach ($case in $cases) {
        ConvertTo-Json -InputObject $case.projects -Depth 10 | Set-Content -LiteralPath (Join-Path $scratch 'inputs.json')
        @"
using none
import { validateAdditionalFoundryProjects } from '$module'
param result = validateAdditionalFoundryProjects(loadJsonContent('inputs.json'), 'primary', true)
"@ | Set-Content -LiteralPath (Join-Path $scratch 'validation.bicepparam')
        $diagnostics = & az bicep build-params --file (Join-Path $scratch 'validation.bicepparam') --outfile (Join-Path $scratch 'validation.json') --only-show-errors 2>&1
        if ($case.error -and $LASTEXITCODE -eq 0) { throw "Expected validation failure for $($case.projects | ConvertTo-Json -Compress)." }
        if (-not $case.error -and $LASTEXITCODE -ne 0) { throw "Valid projects failed validation: $diagnostics" }
    }

    $output = Join-Path $scratch 'main.json'
    & az bicep build --file (Join-Path $root 'infra\bicep\main.bicep') --outfile $output --only-show-errors
    if ($LASTEXITCODE -ne 0) { throw 'Root Bicep compilation failed.' }
    $template = Get-Content -LiteralPath $output -Raw | ConvertFrom-Json -AsHashtable
    if ($template.outputs.Count -ne 64) { throw 'Root Bicep output count must remain exactly 64.' }
    if (-not $template.parameters.Contains('additionalAiFoundryProjects') -or
        @($template.parameters.additionalAiFoundryProjects.defaultValue).Count -ne 0) {
        throw 'Additional project input must exist and default to an empty list.'
    }
    $metadataProjects = $template.outputs.DEPLOYMENT_METADATA.value.resources.foundryProject.additionalProjects
    if ($metadataProjects -cne "[if(and(parameters('deployAiFoundry'), parameters('deployAfProject')), reference('aiFoundry').outputs.additionalProjects.value, createArray())]") {
        throw 'Deployment metadata must expose the current additional project outputs or an empty array.'
    }
    $foundry = $template.resources.aiFoundry.properties.template.resources.aiFoundryAvm.properties.template
    $projects = $foundry.resources.additionalFoundryProjects
    $outputProjects = $foundry.outputs.additionalProjects
    $expectedCount = "[length(parameters('additionalAiFoundryProjects'))]"
    if ($projects.copy.count -cne $expectedCount -or $projects.copy.mode -cne 'serial' -or
        $projects.copy.batchSize -ne 1 -or $outputProjects.copy.count -cne $expectedCount) {
        throw 'Additional project deployments and outputs must follow the configured list, with serialized deployment.'
    }
    if ($projects.properties.parameters.tags.value -cne "[union(parameters('tags'), createObject('agent-lz-managed', 'additional-foundry-project'))]" -or
        $projects.properties.template.resources.project.identity.type -cne 'SystemAssigned') {
        throw 'Every additional project must have the ownership tag and its own system-assigned identity.'
    }
    if ((@($outputProjects.copy.input.Keys | Sort-Object) -join ',') -cne 'endpoint,name,principalId,resourceId') {
        throw 'Additional project outputs must contain exactly name, resourceId, endpoint and principalId.'
    }
    if ($outputProjects.copy.input.name -cne "[parameters('additionalAiFoundryProjects')[copyIndex()].name]" -or
        $outputProjects.copy.input.resourceId -cne "[reference(format('additionalFoundryProjects[{0}]', copyIndex())).outputs.resourceId.value]" -or
        $outputProjects.copy.input.principalId -cne "[reference(format('additionalFoundryProjects[{0}]', copyIndex())).outputs.principalId.value]" -or
        $outputProjects.copy.input.endpoint -cne "[format('https://{0}.services.ai.azure.com/api/projects/{1}', reference('foundryAccount').outputs.name.value, parameters('additionalAiFoundryProjects')[copyIndex()].name)]") {
        throw 'Additional project outputs must use the corresponding deployed child and project endpoint.'
    }
}
finally {
    Remove-Item -LiteralPath $scratch -Recurse -Force
}
Write-Output 'Additional Foundry project Bicep contracts passed.'
