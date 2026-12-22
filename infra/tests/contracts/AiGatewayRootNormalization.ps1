# Exact inverse of the native Gateway delta in the compiled foundation.
# The Gateway stack is tested separately; historical network and resource
# fingerprints still check the rest of the root graph unchanged.
function ConvertTo-PreAiGatewayRootGraph {
    param([Parameter(Mandatory)] $Template)

    $copy = ConvertTo-Json -InputObject $Template -Depth 100 -Compress |
        ConvertFrom-Json -AsHashtable -Depth 100
    $parameters = @{
        aiGatewayEnabled = @{
            type = 'bool'
            defaultValue = $false
            metadata = @{ description = 'Opt in to native Azure AI Gateway model routing. Disabled preserves direct model routing and creates no Gateway.' }
        }
        aiGatewayMode = @{
            type = 'string'
            defaultValue = 'new'
            allowedValues = @('new', 'existing')
            metadata = @{ description = 'Gateway ownership mode. Use new to create a workload-owned Gateway or existing to reference an administrator-owned Gateway.' }
        }
        aiGatewayPolicyLimits = @{
            type = 'object'
            defaultValue = @{
                requestLimitCount = 0
                requestLimitPeriod = 'minute'
                tokenLimitCount = 0
                tokenLimitPeriod = 'minute'
            }
            metadata = @{ description = 'Optional per-caller request and token policies for workload-owned model aliases. Each count defaults to zero (no policy).' }
        }
    }
    $stringParameters = @{
        aiGatewayName = 'Name of a new native Azure AI Gateway. Required only when aiGatewayEnabled is true and aiGatewayMode is new.'
        aiGatewayBackendSubnetId = 'Existing subnet, delegated to Microsoft.App/environments in the Gateway region, for private Gateway-to-backend connectivity in new mode. Required when networkIsolation is true. It is never created or changed.'
        existingAiGatewayResourceId = 'Resource ID of an existing native Azure AI Gateway. Required only when aiGatewayEnabled is true and aiGatewayMode is existing.'
        existingAiGatewayEndpoint = 'HTTPS frontend hostname URL returned by an existing native Azure AI Gateway.'
    }
    foreach ($key in $stringParameters.Keys) {
        $parameters[$key] = @{ type = 'string'; defaultValue = ''; metadata = @{ description = $stringParameters[$key] } }
    }

    $enabled = "parameters('aiGatewayEnabled')"
    $new = "and($enabled, equals(parameters('aiGatewayMode'), 'new'))"
    $limits = "parameters('aiGatewayPolicyLimits')"
    $periods = "createArray('minute', 'hour', 'day')"
    $subnet = "parameters('aiGatewayBackendSubnetId')"
    $canonical = "lambdaVariables('modelDeployment').canonical_name"
    $aliases = "createArray('CHAT_DEPLOYMENT_NAME', 'EMBEDDING_DEPLOYMENT_NAME')"
    $variables = @{
        _aiGatewayNew = "[$new]"
        _gatewayChatModel = "[if($enabled, first(filter(parameters('modelDeploymentList'), lambda('modelDeployment', contains(createArray('CHAT_DEPLOYMENT_NAME', 'GPT_MODEL'), $canonical)))), createObject())]"
        _gatewayEmbeddingModel = "[if($enabled, first(filter(parameters('modelDeploymentList'), lambda('modelDeployment', contains(createArray('EMBEDDING_DEPLOYMENT_NAME', 'EMBEDDING_MODEL'), $canonical)))), createObject())]"
        _gatewayModelDeploymentNamesSettings = "[if($enabled, createArray(createObject('name', 'CHAT_DEPLOYMENT_NAME', 'value', variables('_gatewayChatModel').name, 'label', 'agent-lz', 'contentType', 'text/plain'), createObject('name', 'EMBEDDING_DEPLOYMENT_NAME', 'value', variables('_gatewayEmbeddingModel').name, 'label', 'agent-lz', 'contentType', 'text/plain')), createArray())]"
        _modelDeploymentNamesSettings = "[concat(variables('_configuredModelDeploymentNamesSettings'), variables('_gatewayModelDeploymentNamesSettings'))]"
    }
    $asserts = @{
        aiGatewayPolicyPeriodsAreSupported = "[and(and(and(contains($periods, $limits.requestLimitPeriod), contains($periods, $limits.tokenLimitPeriod)), greaterOrEquals($limits.requestLimitCount, 0)), greaterOrEquals($limits.tokenLimitCount, 0))]"
        aiGatewayExistingModeIsReadOnlyReference = "[or(not(and($enabled, equals(parameters('aiGatewayMode'), 'existing'))), and(not(empty(parameters('existingAiGatewayResourceId'))), startsWith(parameters('existingAiGatewayEndpoint'), 'https://')))]"
        aiGatewayNewModeHasName = "[or(not(variables('_aiGatewayNew')), not(empty(parameters('aiGatewayName'))))]"
        aiGatewayRequiresAppConfigRuntime = "[or(not($enabled), equals(parameters('appRuntimeConfigurationMode'), 'appConfig'))]"
        aiGatewayBackendSubnetRequiresNewMode = "[or(empty($subnet), $new)]"
        aiGatewayLimitsRequireEnabledNewMode = "[or(and(equals($limits.requestLimitCount, 0), equals($limits.tokenLimitCount, 0)), $new)]"
        aiGatewayPrivateIngressRequiresBackendSubnet = "[or(not(and(variables('_aiGatewayNew'), variables('_networkIsolation'))), not(empty($subnet)))]"
    }
    $changes = @{}
    $sections = @{ parameters = $parameters; variables = $variables; asserts = $asserts }
    foreach ($section in $sections.Keys) {
        $values = $sections[$section]
        $fields = @{}
        foreach ($key in $values.Keys) {
            $fields[$key] = @{ kind = 'added'; after = $values[$key] }
        }
        $changes[$section] = @{ kind = 'object'; changes = $fields }
    }

    $list = "filter(if(parameters('deployModelDeployments'), parameters('modelDeploymentList'), createArray()), lambda('modelDeployment', or(not($enabled), not(contains($aliases, $canonical)))))"
    $loopName = '_configuredModelDeploymentNamesSettings'
    $loop = @{
        name = $loopName
        count = "[length($list)]"
        input = @{
            name = "[${list}[copyIndex('$loopName')].canonical_name]"
            value = "[${list}[copyIndex('$loopName')].name]"
            label = "[parameters('appConfigLabel')]"
            contentType = 'text/plain'
        }
    }
    $legacy = (Get-ModelDeploymentsOptionalProjection).changes.variables.changes.copy.changes['15'].after
    $changes.variables.changes.copy = @{
        kind = 'array'
        count = 21
        changes = @{ '17' = @{ kind = 'changed'; before = $legacy; after = $loop } }
    }
    # Bicep inlines the shared role catalog in both the root and firewall module.
    $role = @{ guid = 'a6b68e3d-a1f0-4c60-8678-237c050cf4ea'; key = 'AiGatewayModelsUser' }
    Assert-ScopedValue $copy.variables['_1._3'].AiGatewayModelsUser $role '/variables/_1._3/AiGatewayModelsUser'
    $firewallRoles = $copy.resources.firewall.properties.template.variables['_1._3']
    Assert-ScopedValue $firewallRoles.AiGatewayModelsUser $role '/resources/firewall/properties/template/variables/_1._3/AiGatewayModelsUser'
    $null = $copy.variables['_1._3'].Remove('AiGatewayModelsUser')
    $null = $firewallRoles.Remove('AiGatewayModelsUser')
    return Invoke-ScopedProjection $copy @{ kind = 'object'; changes = $changes }
}
