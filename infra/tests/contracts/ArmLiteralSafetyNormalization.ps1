# Exact bounded inverse of the ARM literal-safety fix (Bicep 0.42.1):
# - additionalAppConfigurationSettings passthrough moved from variable copy
#   loops to map() so ARM keeps values such as "[]" literal;
# - DEPLOYMENT_METADATA derives Cosmos values from names, because a reference()
#   to the conditional cross-RG deployment fails preflight or the deployment.
# Only these compiled values are restored. Historical fingerprints still verify
# every other resource, variable and output.
function Get-ArmLiteralSafetyProjection {
    $list = "parameters('additionalAppConfigurationSettings')"
    return @{
        containerEnvIndex = 10
        containerEnvAfter = "[map($list, lambda('s', createObject('name', lambdaVariables('s').name, 'value', lambdaVariables('s').value)))]"
        containerEnvBefore = [ordered]@{
            name  = '_additionalContainerEnv'
            count = "[length($list)]"
            input = [ordered]@{
                name  = "[${list}[copyIndex('_additionalContainerEnv')].name]"
                value = "[${list}[copyIndex('_additionalContainerEnv')].value]"
            }
        }
        appConfigIndex = 19
        appConfigAfter = "[map($list, lambda('s', createObject('name', lambdaVariables('s').name, 'value', lambdaVariables('s').value, 'label', coalesce(tryGet(lambdaVariables('s'), 'label'), parameters('appConfigLabel')), 'contentType', coalesce(tryGet(lambdaVariables('s'), 'contentType'), 'text/plain'))))]"
        appConfigBefore = [ordered]@{
            name  = '_normalizedAdditionalAppConfigSettings'
            count = "[length($list)]"
            input = [ordered]@{
                name        = "[${list}[copyIndex('_normalizedAdditionalAppConfigSettings')].name]"
                value       = "[${list}[copyIndex('_normalizedAdditionalAppConfigSettings')].value]"
                label       = "[coalesce(tryGet(${list}[copyIndex('_normalizedAdditionalAppConfigSettings')], 'label'), parameters('appConfigLabel'))]"
                contentType = "[coalesce(tryGet(${list}[copyIndex('_normalizedAdditionalAppConfigSettings')], 'contentType'), 'text/plain')]"
            }
        }
        copyCount = 18
        cosmosAfter = "reference(resourceId(variables('_applicationResourceGroupName'), 'Microsoft.Resources/deployments', 'CosmosDBAccount'), '2022-09-01')"
        cosmosBefore = "reference('cosmosDBAccount')"
        cosmosUses = [ordered]@{ cosmosResource = 3; cosmosDatabases = 1; cosmosContainers = 1 }
        cosmosIdDerived = "[format('/subscriptions/{0}/resourceGroups/{1}/providers/Microsoft.DocumentDB/databaseAccounts/{2}', subscription().subscriptionId, variables('_applicationResourceGroupName'), variables('resourceNames').dbAccountName)]"
        cosmosResourceDerived = "[if(parameters('deployCosmosDb'), createObject('resourceId', variables('_cosmosMetadataResourceId'), 'name', variables('resourceNames').dbAccountName, 'endpoint', format('https://{0}.documents.azure.com:443/', variables('resourceNames').dbAccountName)), null())]"
    }
}

function ConvertTo-PrePrivateEndpointNamesGraph {
    param([Parameter(Mandatory)] $Template)

    $parameter = [ordered]@{
        type         = 'object'
        defaultValue = [ordered]@{}
        metadata     = [ordered]@{
            description = 'Optional private endpoint names keyed by the stable logical endpoint identifiers.'
        }
    }
    Assert-ScopedValue $Template.parameters.privateEndpointNames $parameter '/parameters/privateEndpointNames'

    $baseVariableKeys = (Get-CapabilityHostNamesProjection).changes.variables.afterKeys
    $privateEndpointVariableKeys = @(
        '_effectivePostgreSqlPrivateEndpointName',
        '_effectiveAmplsPrivateEndpointName',
        '_privateEndpointNamesForContract',
        '_uniquePrivateEndpointNames',
        '_supportedPrivateEndpointNameKeys',
        '_unsupportedPrivateEndpointNameKeys',
        '_uniqueCustomNetworkInterfaceNames'
    )
    $privateEndpointCopyNames = @(
        '_normalizedPrivateEndpointNames',
        '_customNetworkInterfaceNamesForContract',
        '_normalizedCustomNetworkInterfaceNames'
    )
    $expectedKeys = @($baseVariableKeys + $privateEndpointVariableKeys | Sort-Object -CaseSensitive)
    $actualKeys = @($Template.variables.Keys | Sort-Object -CaseSensitive)
    Assert-ScopedValue $actualKeys $expectedKeys '/variables/membership'
    foreach ($key in $privateEndpointVariableKeys) {
        $null = $Template.variables.Remove($key)
    }
    Assert-ScopedValue $Template.asserts.privateEndpointNamesUseSupportedKeys `
        "[empty(variables('_unsupportedPrivateEndpointNameKeys'))]" `
        '/asserts/privateEndpointNamesUseSupportedKeys'
    $null = $Template.asserts.Remove('privateEndpointNamesUseSupportedKeys')

    $copyLoops = @($Template.variables.copy)
    $featureCopyNames = @($copyLoops | Where-Object { $privateEndpointCopyNames -ccontains $_.name } | ForEach-Object name)
    Assert-ScopedValue @($featureCopyNames | Sort-Object -CaseSensitive) `
        @($privateEndpointCopyNames | Sort-Object -CaseSensitive) '/variables/copy/membership'
    $Template.variables.copy = @(
        $copyLoops | Where-Object { $privateEndpointCopyNames -cnotcontains $_.name }
    )

    $endpointRule = (Get-NativePlatformProjection).changes.resources.changes.privateEndpoints.
        changes.properties.changes.parameters.changes.endpoints.changes.value
    $endpointValue = $Template.resources.privateEndpoints.properties.parameters.endpoints.value
    $endpointDigest = Get-PostgreSqlDigest $endpointValue
    if ($endpointDigest -cne '7fdf068a23bfd02de7e5cd220f896a1a8d7b5e9f0a1e7521f6d9aeb39aaf7ded') {
        throw 'SCOPED: unreviewed private endpoint name expression.'
    }
    foreach ($key in @('durableTask', 'storage', 'cosmos', 'search', 'foundrySearch', 'keyVault', 'appConfig', 'containerApps', 'acr', 'speech')) {
        $prefix = "if(empty(tryGet(parameters('privateEndpointNames'), '$key')), "
        $suffix = ", string(tryGet(parameters('privateEndpointNames'), '$key')))"
        if ([regex]::Matches($endpointValue, [regex]::Escape($prefix)).Count -ne 1 -or
            [regex]::Matches($endpointValue, [regex]::Escape($suffix)).Count -ne 1) {
            throw "SCOPED: unreviewed private endpoint name wrapper for '$key'."
        }
        $start = $endpointValue.IndexOf($prefix, [StringComparison]::Ordinal)
        $fallbackStart = $start + $prefix.Length
        $end = $endpointValue.IndexOf($suffix, $fallbackStart, [StringComparison]::Ordinal)
        if ($end -lt $fallbackStart) {
            throw "SCOPED: invalid private endpoint name wrapper for '$key'."
        }
        $endpointValue = $endpointValue.Substring(0, $start) +
            $endpointValue.Substring($fallbackStart, $end - $fallbackStart) +
            $endpointValue.Substring($end + $suffix.Length)
    }
    $postgreSqlEndpointRule = Get-PostgreSqlDelta | Where-Object path -CEQ '/resources/privateEndpoints/properties/parameters/endpoints/value'
    if ((Get-PostgreSqlDigest $endpointValue) -cne $postgreSqlEndpointRule.after) {
        throw 'SCOPED: endpoint name inverse did not preserve the reviewed PostgreSQL delta.'
    }
    $Template.resources.privateEndpoints.properties.parameters.endpoints.value = $endpointValue

    $postgreSqlName = "[if(empty(tryGet(parameters('privateEndpointNames'), 'postgresql')), createObject('value', format('{0}{1}', variables('_1.abbrs').networking.privateEndpoint, variables('resourceNames').postgreSqlServerName)), createObject('value', string(tryGet(parameters('privateEndpointNames'), 'postgresql'))))]"
    Assert-ScopedValue $Template.resources.postgreSqlPrivateEndpoint.properties.parameters.name `
        $postgreSqlName '/resources/postgreSqlPrivateEndpoint/properties/parameters/name'
    $Template.resources.postgreSqlPrivateEndpoint.properties.parameters.name = `
        "[createObject('value', format('{0}{1}', variables('_1.abbrs').networking.privateEndpoint, variables('resourceNames').postgreSqlServerName))]"

    $amplsName = "[if(empty(tryGet(parameters('privateEndpointNames'), 'ampls')), createObject('value', format('{0}{1}{2}', variables('_1.abbrs').networking.privateEndpoint, variables('_1.abbrs').networking.privateLinkScope, parameters('resourceToken'))), createObject('value', string(tryGet(parameters('privateEndpointNames'), 'ampls'))))]"
    Assert-ScopedValue $Template.resources.privateEndpointPrivateLinkScope.properties.parameters.name `
        $amplsName '/resources/privateEndpointPrivateLinkScope/properties/parameters/name'
    $Template.resources.privateEndpointPrivateLinkScope.properties.parameters.name = @{
        value = "[format('{0}{1}{2}', variables('_1.abbrs').networking.privateEndpoint, variables('_1.abbrs').networking.privateLinkScope, parameters('resourceToken'))]"
    }

    $storageName = "[string(coalesce(tryGet(parameters('privateEndpointNames'), 'foundryStorage'), ''))]"
    Assert-ScopedValue $Template.resources.aiFoundryStorageAccount.properties.parameters.privateEndpointName `
        @{ value = $storageName } '/resources/aiFoundryStorageAccount/properties/parameters/privateEndpointName'
    $null = $Template.resources.aiFoundryStorageAccount.properties.parameters.Remove('privateEndpointName')

    Assert-ScopedValue $Template.resources.aiFoundry.properties.parameters.privateEndpointNames `
        @{ value = "[parameters('privateEndpointNames')]" } '/resources/aiFoundry/properties/parameters/privateEndpointNames'
    $null = $Template.resources.aiFoundry.properties.parameters.Remove('privateEndpointNames')

    $foundry = $Template.resources.aiFoundry.properties.template.resources.aiFoundryAvm.properties.template.resources
    $foundryFallback = "format('pep-{0}-account', reference('foundryAccount').outputs.name.value)"
    $foundryName = "[if(empty(tryGet(parameters('privateEndpointNames'), 'foundry')), createObject('value', $foundryFallback), createObject('value', string(tryGet(parameters('privateEndpointNames'), 'foundry'))))]"
    foreach ($symbol in 'foundryAccountPrivateEndpoint', 'foundryAccountPrivateEndpointWithoutDns') {
        $parameters = $foundry[$symbol].properties.parameters
        Assert-ScopedValue $parameters.name $foundryName "/resources/aiFoundry/aiFoundryAvm/$symbol/parameters/name"
        $parameters.name = @{ value = "[$foundryFallback]" }
    }

    return $Template
}

function ConvertTo-PreArmLiteralSafetyGraph {
    param([Parameter(Mandatory)] $Template)
    $copy = ConvertTo-PreAiGatewayRootGraph $Template
    $copy = ConvertTo-PreCustomerManagedRoutingGraph (ConvertTo-PreMultipleFoundryProjectsGraph $copy)
    $copy = ConvertTo-PrePrivateEndpointNamesGraph $copy
    $copy = Invoke-ScopedProjection $copy (Get-CapabilityHostNamesProjection)
    $rule = Get-ArmLiteralSafetyProjection

    Assert-ScopedValue $copy.variables._additionalContainerEnv $rule.containerEnvAfter '/variables/_additionalContainerEnv'
    Assert-ScopedValue $copy.variables._normalizedAdditionalAppConfigSettings $rule.appConfigAfter '/variables/_normalizedAdditionalAppConfigSettings'
    $loops = [System.Collections.Generic.List[object]]::new()
    foreach ($loop in @($copy.variables.copy)) { $loops.Add($loop) }
    if ($loops.Count -ne $rule.copyCount -or
        @($loops | Where-Object { $_.name -ceq '_additionalContainerEnv' -or $_.name -ceq '_normalizedAdditionalAppConfigSettings' }).Count -ne 0) {
        throw 'SCOPED: ARM literal-safety copy loop membership changed.'
    }
    $loops.Insert($rule.containerEnvIndex, $rule.containerEnvBefore)
    $loops.Insert($rule.appConfigIndex, $rule.appConfigBefore)
    $copy.variables.copy = $loops.ToArray()
    $null = $copy.variables.Remove('_additionalContainerEnv')
    $null = $copy.variables.Remove('_normalizedAdditionalAppConfigSettings')

    $metadata = $copy.outputs.DEPLOYMENT_METADATA.value
    # Cosmos metadata is derived from names. Restore the deployment-output form
    # first, then the shared inverse below restores the historical reference.
    $idRef = "variables('_cosmosMetadataResourceId')"
    $nameRef = "variables('resourceNames').dbAccountName"
    $out = "$($rule.cosmosAfter).outputs"
    Assert-ScopedValue $copy.variables._cosmosMetadataResourceId $rule.cosmosIdDerived '/variables/_cosmosMetadataResourceId'
    Assert-ScopedValue $metadata.resources.cosmos.resource $rule.cosmosResourceDerived '/outputs/DEPLOYMENT_METADATA/cosmosResource'
    Assert-ScopedValue $metadata.dataResources.cosmosContainers "[variables('_deploymentMetadataCosmosBindings')]" '/outputs/DEPLOYMENT_METADATA/cosmosContainers'
    $bindings = [string]$copy.variables._deploymentMetadataCosmosBindings
    $databases = [string]$metadata.dataResources.cosmosDatabases
    if ([regex]::Matches($bindings, [regex]::Escape($idRef)).Count -ne 1 -or
        [regex]::Matches($databases, [regex]::Escape($idRef)).Count -ne 1) {
        throw 'SCOPED: unreviewed derived Cosmos metadata reference.'
    }
    $metadata.resources.cosmos.resource = $rule.cosmosResourceDerived.
        Replace("'resourceId', $idRef", "'resourceId', $out.resourceId.value").
        Replace("'name', $nameRef, 'endpoint', format('https://{0}.documents.azure.com:443/', $nameRef)", "'name', $out.name.value, 'endpoint', $out.endpoint.value")
    $metadata.dataResources.cosmosDatabases = $databases.Replace($idRef, "$out.resourceId.value")
    $metadata.dataResources.cosmosContainers = $bindings.Replace($idRef, "$out.resourceId.value")
    $null = $copy.variables.Remove('_cosmosMetadataResourceId')
    $null = $copy.variables.Remove('_deploymentMetadataCosmosBindings')

    $targets = [ordered]@{
        cosmosResource   = @{ Parent = $metadata.resources.cosmos; Key = 'resource' }
        cosmosDatabases  = @{ Parent = $metadata.dataResources; Key = 'cosmosDatabases' }
        cosmosContainers = @{ Parent = $metadata.dataResources; Key = 'cosmosContainers' }
    }
    foreach ($name in $targets.Keys) {
        $target = $targets[$name]
        $value = [string]$target.Parent[$target.Key]
        if ($value.Contains($rule.cosmosBefore) -or
            [regex]::Matches($value, [regex]::Escape($rule.cosmosAfter)).Count -ne $rule.cosmosUses[$name]) {
            throw "SCOPED: unreviewed Cosmos metadata reference at /outputs/DEPLOYMENT_METADATA/$name."
        }
        $target.Parent[$target.Key] = $value.Replace($rule.cosmosAfter, $rule.cosmosBefore)
    }
    return $copy
}
