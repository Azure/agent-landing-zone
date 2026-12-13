<#
.SYNOPSIS
    Validates the Bicep private endpoint name override input contract.

.DESCRIPTION
    Offline evidence only. Confirms the optional object input has an empty
    default, both parameter seeds preserve that default, endpoint creation
    consumes the map, and deployment outputs remain unchanged.
#>

[CmdletBinding()]
param(
    [string]$MainFile = (Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) 'bicep\main.bicep')
)

$ErrorActionPreference = 'Stop'
$repositoryRoot = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
$compiledFile = Join-Path ([System.IO.Path]::GetTempPath()) "private-endpoint-names-contract-$([guid]::NewGuid()).json"
$script:checks = 0

function Assert-Contract {
    param([Parameter(Mandatory)] [bool]$Condition, [Parameter(Mandatory)] [string]$Message)
    if (-not $Condition) { throw "Private endpoint names contract failed: $Message" }
    $script:checks++
}

try {
    & az bicep build --file $MainFile --outfile $compiledFile
    if ($LASTEXITCODE -ne 0) { throw "Bicep compilation failed: $LASTEXITCODE" }
    $template = Get-Content -LiteralPath $compiledFile -Raw | ConvertFrom-Json -AsHashtable -Depth 100

    $parameter = $template.parameters.privateEndpointNames
    Assert-Contract ($parameter.type -eq 'object' -and $parameter.defaultValue.Count -eq 0) `
        'privateEndpointNames must be an optional empty object.'

    foreach ($seedPath in @(
        (Join-Path $repositoryRoot 'main.parameters.json'),
        (Join-Path $repositoryRoot 'infra\bicep\main.parameters.json')
    )) {
        $seed = Get-Content -LiteralPath $seedPath -Raw | ConvertFrom-Json -AsHashtable -Depth 100
        Assert-Contract ($seed.parameters.privateEndpointNames.value.Count -eq 0) `
            "The parameter seed must preserve the empty default: $seedPath"
    }

    $centralEndpointExpression = $template.resources.privateEndpoints.properties.parameters.endpoints.value
    Assert-Contract ($centralEndpointExpression.Contains("parameters('privateEndpointNames')")) `
        'The central endpoint collection must select names from privateEndpointNames.'
    foreach ($logicalKey in @(
        'durableTask', 'storage', 'cosmos', 'search', 'foundrySearch',
        'keyVault', 'appConfig', 'containerApps', 'acr', 'speech'
    )) {
        Assert-Contract ($centralEndpointExpression.Contains("'$logicalKey'")) `
            "The central endpoint collection must preserve the '$logicalKey' mapping."
    }
    $centralFallbacks = @{
        durableTask  = "format('pe-dts-{0}', parameters('resourceToken'))"
        storage      = "variables('resourceNames').storageAccountName"
        cosmos       = "variables('resourceNames').dbAccountName"
        search       = "variables('resourceNames').searchServiceName"
        foundrySearch = "variables('resourceNames').aiFoundrySearchServiceName"
        keyVault     = "variables('resourceNames').keyVaultName"
        appConfig    = "variables('resourceNames').appConfigName"
        containerApps = "variables('resourceNames').containerEnvName"
        acr          = "variables('resourceNames').containerRegistryName"
        speech       = "variables('resourceNames').speechServiceName"
    }
    foreach ($logicalKey in $centralFallbacks.Keys) {
        Assert-Contract ($centralEndpointExpression.Contains($centralFallbacks[$logicalKey])) `
            "The '$logicalKey' endpoint must retain its prior generated-name fallback."
    }
    Assert-Contract (
        $centralEndpointExpression.Contains("'privateLinkServiceId'") -and
        $centralEndpointExpression.Contains("'groupIds'") -and
        $centralEndpointExpression.Contains("'privateDnsZoneGroup'") -and
        $centralEndpointExpression.Contains("parameters('applicationPeSubnetName')")
    ) 'Central endpoint targets, connection groups, DNS groups, and subnet selection must remain present.'

    foreach ($resourceName in @('postgreSqlPrivateEndpoint', 'privateEndpointPrivateLinkScope')) {
        $nameExpression = $template.resources[$resourceName].properties.parameters.name
        Assert-Contract ($nameExpression.Contains("parameters('privateEndpointNames')")) `
            "$resourceName must select its endpoint name from privateEndpointNames."
    }
    Assert-Contract (
        $template.resources.postgreSqlPrivateEndpoint.properties.parameters.name.Contains("'postgresql'") -and
        $template.resources.postgreSqlPrivateEndpoint.properties.parameters.name.Contains("variables('resourceNames').postgreSqlServerName") -and
        $template.resources.privateEndpointPrivateLinkScope.properties.parameters.name.Contains("'ampls'") -and
        $template.resources.privateEndpointPrivateLinkScope.properties.parameters.name.Contains("parameters('resourceToken')")
    ) 'Standalone PostgreSQL and AMPLS endpoints must use their stable logical keys.'

    $storageEndpointName = $template.resources.aiFoundryStorageAccount.properties.parameters.privateEndpointName.value
    Assert-Contract ($storageEndpointName.Contains("parameters('privateEndpointNames')")) `
        'The Foundry storage helper must receive its endpoint name override.'
    Assert-Contract ($storageEndpointName.Contains("'foundryStorage'")) `
        'The Foundry storage helper must use the foundryStorage logical key.'
    $storageHelperPath = Join-Path $repositoryRoot 'infra\bicep\modules\ai-foundry\storage-account.bicep'
    $storageHelperSource = Get-Content -LiteralPath $storageHelperPath -Raw
    Assert-Contract (
        $storageHelperSource.Contains('empty(privateEndpointName) ? ''pe-${name}-blob'' : privateEndpointName')
    ) 'The Foundry storage helper must preserve its existing endpoint-name fallback.'

    $foundryEndpointNames = $template.resources.aiFoundry.properties.parameters.privateEndpointNames.value
    Assert-Contract ($foundryEndpointNames -eq "[parameters('privateEndpointNames')]") `
        'The Foundry module must receive the complete endpoint-name map.'

    $rootBicepPath = Join-Path $repositoryRoot 'infra\bicep\main.bicep'
    $rootBicepSource = Get-Content -LiteralPath $rootBicepPath -Raw
    foreach ($fallback in @(
        'pep-${resourceNames.aiFoundryAccountName}-account',
        'pep-${resourceNames.aiFoundryCosmosDbName}-Sql-0',
        'pep-${const.abbrs.security.keyVault}ai-${resourceToken}-vault-0'
    )) {
        Assert-Contract ($rootBicepSource.Contains($fallback)) `
            "The '$fallback' Foundry endpoint default must remain available to the uniqueness contract."
    }
    foreach ($assertionName in @(
        'privateEndpointNamesUseSupportedKeys',
        'privateEndpointNamesAreUnique',
        'customNetworkInterfaceNamesAreUnique'
    )) {
        $assertionExpression = $template.asserts[$assertionName]
        $uniqueNamesVariable = if ($assertionName -eq 'privateEndpointNamesAreUnique') {
            $template.variables._uniquePrivateEndpointNames
        } elseif ($assertionName -eq 'privateEndpointNamesUseSupportedKeys') {
            $template.variables._unsupportedPrivateEndpointNameKeys
        } else {
            $template.variables._uniqueCustomNetworkInterfaceNames
        }
        $assertionIsValid = if ($assertionName -eq 'privateEndpointNamesUseSupportedKeys') {
            $assertionExpression.Contains('empty') -and $uniqueNamesVariable.Contains('items') -and
                $uniqueNamesVariable.Contains('filter')
        } else {
            $assertionExpression.Contains('length') -and $uniqueNamesVariable.Contains('union')
        }
        Assert-Contract $assertionIsValid "The compiled template must enforce '$assertionName' with a compiled assertion."
    }
    Assert-Contract (
        (@($template.variables._supportedPrivateEndpointNameKeys) -join ',') -ceq
        'postgresql,durableTask,storage,cosmos,search,keyVault,appConfig,containerApps,acr,speech,ampls,foundrySearch,foundryStorage,foundry,foundryCosmos,foundryKeyVault'
    ) 'Bicep and the public contract must retain the complete stable endpoint-key inventory.'
    $copyNames = @($template.variables.copy | ForEach-Object name)
    foreach ($copyName in @(
        '_normalizedPrivateEndpointNames',
        '_customNetworkInterfaceNamesForContract',
        '_normalizedCustomNetworkInterfaceNames'
    )) {
        Assert-Contract (@($copyNames | Where-Object { $_ -ceq $copyName }).Count -eq 1) `
            "The duplicate-name assertions must retain the '$copyName' derivation."
    }

    $foundryModulePath = Join-Path $repositoryRoot 'infra\bicep\modules\ai-foundry\foundry\main.bicep'
    $foundrySource = Get-Content -LiteralPath $foundryModulePath -Raw
    foreach ($logicalKey in @('foundry', 'foundryCosmos', 'foundryKeyVault')) {
        Assert-Contract ($foundrySource.Contains("privateEndpointNames.?$logicalKey")) `
            "The Foundry module must consume the '$logicalKey' endpoint name."
    }
    Assert-Contract (
        [regex]::Matches($foundrySource, 'name: empty\(privateEndpointNames\.\?foundry\)').Count -eq 2
    ) 'Both Foundry account endpoint paths must honor the custom endpoint name.'
    Assert-Contract (
        [regex]::Matches(
            $foundrySource,
            'name: ''pep-\$\{foundryAccount\.outputs\.name\}-account'''
        ).Count -eq 2 -and
        [regex]::Matches(
            $foundrySource,
            '\? ''pep-\$\{foundryAccount\.outputs\.name\}-account'''
        ).Count -eq 2 -and
        [regex]::Matches($foundrySource, 'privateLinkServiceId: foundryAccount.outputs.resourceId').Count -eq 2 -and
        [regex]::Matches($foundrySource, 'groupIds: \[').Count -eq 2
    ) 'The Foundry account endpoint connection target and generated connection name must remain unchanged.'

    foreach ($moduleName in @('cosmosDb', 'keyVault')) {
        $modulePath = Join-Path $repositoryRoot "infra\bicep\modules\ai-foundry\foundry\modules\$moduleName.bicep"
        $moduleSource = Get-Content -LiteralPath $modulePath -Raw
        Assert-Contract (
            $moduleSource.Contains("!empty(privateEndpointName)") -and
            $moduleSource.Contains("name: privateEndpointName")
        ) "$moduleName must omit the AVM endpoint name unless an override is supplied."
    }

    Assert-Contract ($template.outputs.Count -eq 64) 'The deployment output contract must remain unchanged.'
    Write-Host "Private endpoint names contract passed: $script:checks checks (offline, not deployed parity)." -ForegroundColor Green
}
finally {
    Remove-Item -LiteralPath $compiledFile -Force -ErrorAction SilentlyContinue
}
