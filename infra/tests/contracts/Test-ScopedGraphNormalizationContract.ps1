<#
.SYNOPSIS
    Rejects unreviewed mutations before historical resource fingerprints run.
.DESCRIPTION
    Uses exact compiled before/after deltas, not replacement fingerprints.
    Actual split scopes and same-RG projections are tested separately by
    Test-ResourceGroupScopesContract.ps1; this gate protects their compatibility
    adapter from swallowing unrelated resource, security or output drift.
#>
[CmdletBinding()]
param([string]$MainFile = (Join-Path $PSScriptRoot '..\..\bicep\main.bicep'))

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'ScopedResourceGroupNormalization.ps1')
$compiled = Join-Path $PSScriptRoot ".scoped-normalization-$([guid]::NewGuid().ToString('N')).json"
try {
    & az bicep build --file $MainFile --outfile $compiled
    if ($LASTEXITCODE -ne 0) { throw 'Actual foundation compilation failed.' }
    $json = Get-Content $compiled -Raw
    $actual = $json | ConvertFrom-Json -AsHashtable -Depth 100
    $actualBefore = ConvertTo-Json -InputObject $actual -Depth 100 -Compress
    $native = Get-NativePlatformProjection
    $peRule = $native.changes.resources.changes.privateEndpoints.changes.properties.changes.parameters.changes.endpoints.changes.value
    $dnsRule = $native.changes.variables.changes._dnsZonesList
    # The native delta prepends one gated DTS entry. Every legacy endpoint
    # and DNS branch must remain byte-identical, not merely retain its count.
    if (-not $peRule.before.StartsWith('[concat(') -or
        -not $peRule.after.EndsWith($peRule.before.Substring('[concat('.Length))) {
        throw 'SCOPED: native PE projection rewrites a legacy endpoint.'
    }
    $dnsPrefix = "[if(variables('_deployPrivateDnsZones'), concat("
    if (-not $dnsRule.before.StartsWith($dnsPrefix) -or
        -not $dnsRule.after.EndsWith($dnsRule.before.Substring($dnsPrefix.Length))) {
        throw 'SCOPED: native DNS projection rewrites a legacy zone.'
    }
    # Pin the complete native empty-list branch and nonempty-list passthrough,
    # rather than normalizing all occurrences of Standard/GlobalStandard.
    # This is bounded compiled-expression evidence, not live ARM evaluation.
    $embeddingRule = (Get-EmbeddingDefaultProjection).changes.resources.changes.aiFoundry.changes.properties.changes.parameters.changes.aiModelDeployments
    $selection = (ConvertTo-PreDeploymentMetadataGraph (ConvertTo-PreModelDeploymentsOptionalGraph (ConvertTo-PrePrivateMonitoringTraceRbacGraph (ConvertTo-PreArmLiteralSafetyGraph (ConvertTo-PreContainerAppIngressEndpointGraph $actual))))).resources.aiFoundry.properties.parameters.aiModelDeployments
    Assert-ScopedValue $selection $embeddingRule.after '/embedding/nativeListSelection'
    Assert-ScopedValue $embeddingRule.after `
        ($embeddingRule.before.Replace("'Standard', 'capacity', 10", "'GlobalStandard', 'capacity', 10")) `
        '/embedding/onlyApprovedSkuDelta'
    if ([regex]::Matches($embeddingRule.before, "'Standard', 'capacity', 10").Count -ne 1) {
        throw 'SCOPED: embedding SKU projection is not a single exact fallback delta.'
    }
    if ($actual.parameters.modelDeploymentList.Contains('defaultValue')) {
        throw 'SCOPED: direct Bicep model list must remain required; explicit [] selects the native fallback.'
    }
    $foundryMutations = @(
        @{ Name = 'additional project default changed'; Change = { param($t) $t.parameters.additionalAiFoundryProjects.defaultValue = @(@{ name = 'unexpected' }) } },
        @{ Name = 'additional project metadata changed'; Change = { param($t) $t.outputs.DEPLOYMENT_METADATA.value.resources.foundryProject.additionalProjects = @() } },
        @{ Name = 'additional project host connection removed'; Change = { param($t) $t.resources.aiFoundry.properties.template.resources.aiFoundryAvm.properties.template.resources.additionalFoundryProjects.properties.parameters.storageAccountConnection = @{ value = $null } } },
        @{ Name = 'additional project serialization removed'; Change = { param($t) $t.resources.aiFoundry.properties.template.resources.aiFoundryAvm.properties.template.resources.additionalFoundryProjects.copy.batchSize = 2 } }
    )
    foreach ($mutation in $foundryMutations) {
        $candidate = $json | ConvertFrom-Json -AsHashtable -Depth 100
        & $mutation.Change $candidate
        $rejected = $false
        try { $null = ConvertTo-PreMultipleFoundryProjectsGraph $candidate }
        catch { $rejected = $_.Exception.Message -like 'SCOPED:*' }
        if (-not $rejected) { throw "SCOPED: additional Foundry projection accepted $($mutation.Name)." }
    }
    $legacy = ConvertTo-HistoricalFoundationGraph (ConvertTo-LegacyResourceGroupGraph $actual) $MainFile
    Assert-ScopedValue $legacy.resources.aiFoundry.properties.parameters.aiModelDeployments `
        $embeddingRule.before '/embedding/historicalFallbackStillStandard'
    if ((ConvertTo-Json -InputObject $actual -Depth 100 -Compress) -cne $actualBefore) {
        throw 'Projection mutated the actual deployment graph.'
    }
    $historicalJson = ConvertTo-Json -InputObject $legacy -Depth 100 -Compress
    if ($legacy.resources.Contains('networkLayoutValidation') -or
        $legacy.outputs.Contains('AZURE_NETWORK_RESOURCE_GROUP') -or
        $legacy.resources.natGateway.type -cne 'Microsoft.Network/natGateways') {
        throw 'Projection did not restore historical membership and direct resource representation.'
    }

    $mutations = @(
        @{ Name = 'capability host length widened'; Change = { param($t) $t.parameters.aiFoundryAccountCapabilityHostName.maxLength = 256 } },
        @{ Name = 'capability host guard bypassed'; Change = { param($t) $t.variables._capabilityHostNames = @{ account = ''; project = ''; valid = $true } } },
        @{ Name = 'capability host override ignored'; Change = { param($t) $t.resources.aiFoundry.properties.parameters.aiFoundryConfiguration.value.accountCapabilityHostName = 'ignored' } },
        @{ Name = 'Foundry generated parent changes'; Change = { param($t) $t.variables._foundryParentNames = @{ aiFoundryAccountName = 'other'; aiFoundryProjectName = 'other' } } },
        @{ Name = 'jumpbox uses provenance pin'; Change = { param($t) $t.variables._jumpboxRelease = "[variables('_manifest').infra.source.tag]" } },
        @{ Name = 'jumpbox installer follows main'; Change = { param($t) $t.variables._fileUris[0] = 'https://raw.githubusercontent.com/Azure/agent-landing-zone/main/scripts/infra/install.ps1' } },
        @{ Name = 'jumpbox checkout uses different release'; Change = { param($t) $t.resources.cse.properties.parameters.commandToExecute.value = $t.resources.cse.properties.parameters.commandToExecute.value.Replace("variables('_jumpboxRelease')", "'v0.0.0'") } },
        @{ Name = 'metadata extra secret field'; Change = { param($t) $t.outputs.DEPLOYMENT_METADATA.value.connectionString = 'prohibited' } },
        @{ Name = 'metadata disabled slot lost'; Change = { param($t) $null = $t.outputs.DEPLOYMENT_METADATA.value.resources.Remove('appConfig') } },
        @{ Name = 'metadata wrong provider'; Change = { param($t) $t.outputs.DEPLOYMENT_METADATA.value.context.provider = 'terraform' } },
        @{ Name = 'metadata wrong application default'; Change = { param($t) $t.parameters.applicationId.defaultValue = 'another-app' } },
        @{ Name = 'metadata application replaced by label'; Change = { param($t) $t.outputs.DEPLOYMENT_METADATA.value.context.applicationId = "[parameters('appConfigLabel')]" } },
        @{ Name = 'metadata model default drift'; Change = { param($t) $t.variables._deploymentMetadataModels = $t.variables._deploymentMetadataModels.Replace("'capacity', 10", "'capacity', 100") } },
        @{ Name = 'model deployments default disabled'; Change = { param($t) $t.parameters.deployModelDeployments.defaultValue = $false } },
        @{ Name = 'model deployments AppConfig canonical gate dropped'; Change = { param($t) ($t.variables.copy | Where-Object name -CEQ '_configuredModelDeploymentNamesSettings').count = "[length(parameters('modelDeploymentList'))]" } },
        @{ Name = 'Gateway enabled by default'; Change = { param($t) $t.parameters.aiGatewayEnabled.defaultValue = $true } },
        @{ Name = 'Gateway private backend subnet guard bypassed'; Change = { param($t) $t.asserts.aiGatewayPrivateIngressRequiresBackendSubnet = '[true()]' } },
        @{ Name = 'Gateway alias publication bypassed'; Change = { param($t) $t.variables._gatewayModelDeploymentNamesSettings = '[createArray()]' } },
        @{ Name = 'Non-Gateway model label changed'; Change = { param($t) ($t.variables.copy | Where-Object name -CEQ '_configuredModelDeploymentNamesSettings').input.label = 'agent-lz' } },
        @{ Name = 'Gateway caller role GUID drift'; Change = { param($t) $t.variables['_1._3'].AiGatewayModelsUser.guid = '00000000-0000-0000-0000-000000000000' } },
        @{ Name = 'Gateway role catalog missing from firewall'; Change = { param($t) $null = $t.resources.firewall.properties.template.variables['_1._3'].Remove('AiGatewayModelsUser') } },
        @{ Name = 'model deployments AppConfig JSON gate dropped'; Change = { param($t) ($t.variables.copy | Where-Object name -CEQ '_modelDeploymentSettings').count = "[length(parameters('modelDeploymentList'))]" } },
        @{ Name = 'AzureAutomation DNS zone dot typo restored'; Change = { param($t) $t.variables._dnsZoneAzureAutomationId = $t.variables._dnsZoneAzureAutomationId.Replace('privatelink.agentsvc.azure-automation.net', 'privatelink.agentsvc.azure.automation.net') } },
        @{ Name = 'trace evaluation reader enabled by default'; Change = { param($t) $t.parameters.grantProjectTraceEvaluationReader.defaultValue = $true } },
        @{ Name = 'protected trace content reader enabled by default'; Change = { param($t) $t.parameters.grantProjectProtectedTraceContentReader.defaultValue = $true } },
        @{ Name = 'LogAnalyticsDataReader role GUID drift'; Change = { param($t) $t.variables._logAnalyticsDataReaderRoleId = '00000000-0000-0000-0000-000000000000' } },
        @{ Name = 'PrivilegedMonitoringDataReader role GUID drift'; Change = { param($t) $t.variables._privilegedMonitoringDataReaderRoleId = '00000000-0000-0000-0000-000000000000' } },
        @{ Name = 'protected trace ABAC table name widened'; Change = { param($t) $t.resources.assignProjectTraceEvaluationRoles.properties.template.variables.protectedTraceCondition = $t.resources.assignProjectTraceEvaluationRoles.properties.template.variables.protectedTraceCondition.Replace("'AppGenAIContent'", "'AppTraces'") } },
        @{ Name = 'protected trace ABAC protectionLevel dropped'; Change = { param($t) $t.resources.assignProjectTraceEvaluationRoles.properties.template.variables.protectedTraceCondition = "@Resource[Microsoft.OperationalInsights/workspaces/tables:name] StringEquals 'AppGenAIContent'" } },
        @{ Name = 'AMPLS private endpoint attached AppInsights DNS zone'; Change = { param($t) $t.resources.privateEndpointPrivateLinkScope.properties.parameters.privateDnsZoneGroup = "[createObject('value', createObject('name', 'privateLinkDnsZoneGroup', 'privateDnsZoneGroupConfigs', createArray(createObject('name', 'appinsightsARecord', 'privateDnsZoneResourceId', 'unexpected'))))]" } },
        @{ Name = 'metadata old policy echo restored'; Change = { param($t) $t.outputs.OBSERVABILITY_MIXED_WORKSPACES_ALLOWED = @{ type = 'bool'; value = $true } } },
        @{ Name = 'MCP vector capability default enabled'; Change = { param($t) $t.parameters.enableCosmosVectorSearch.defaultValue = $true } },
        @{ Name = 'MCP existing capabilities discarded'; Change = { param($t) $t.resources.cosmosDBAccount.properties.parameters.capabilities.value = @('EnableServerless', 'EnableNoSQLVectorSearch') } },
        @{ Name = 'MCP vector policy dropped'; Change = { param($t) $c = $t.resources.cosmosSqlDatabase.properties.template.resources.sqlContainers.properties; $c.resource = $c.resource.Replace("createObject('vectorEmbeddingPolicy', parameters('containers')[copyIndex()].vectorEmbeddingPolicy)", 'createObject()') } },
        @{ Name = 'MCP vectors stored on an undeclared path'; Change = { param($t) $c = $t.resources.cosmosSqlDatabase.properties.template.resources.sqlContainers.properties; $c.resource = $c.resource.Replace("'vectorEmbeddingPolicy', parameters('containers')[copyIndex()].vectorEmbeddingPolicy", "'vectorEmbeddingPolicy', '/different'") } },
        @{ Name = 'native scheduler enabled by default'; Change = { param($t) $t.parameters.deployDurableTaskScheduler.defaultValue = $true } },
        @{ Name = 'native scheduler moved to Foundry'; Change = { param($t) $t.resources.durableTask.resourceGroup = "[variables('_foundryResourceGroupName')]" } },
        @{ Name = 'native scheduler isolation gate lost'; Change = { param($t) $t.resources.durableTask.properties.parameters.networkIsolation.value = $false } },
        @{ Name = 'native scheduler public access widened'; Change = { param($t) $t.resources.durableTask.properties.template.resources.scheduler.properties.publicNetworkAccess = 'Enabled' } },
        @{ Name = 'native scheduler public IP allowlist injected'; Change = { param($t) $t.resources.durableTask.properties.template.resources.scheduler.properties.ipAllowlist = @('*') } },
        @{ Name = 'native module extra resource'; Change = { param($t) $t.resources.durableTask.properties.template.resources.unexpected = @{ type = 'Microsoft.Storage/storageAccounts'; name = 'unexpected' } } },
        @{ Name = 'native grants broadened to scheduler'; Change = { param($t) $t.resources.durableTaskRoles.properties.parameters.roleAssignments.value[0].resourceId = "[reference('durableTask').outputs.backend.value.resourceId]" } },
        @{ Name = 'native grants broadened to ingestion'; Change = { param($t) $t.resources.durableTaskRoles.condition = $t.resources.durableTaskRoles.condition.Replace("createArray('frontend', 'orchestrator')", "createArray('frontend', 'orchestrator', 'dataingest')") } },
        @{ Name = 'native role GUID drift'; Change = { param($t) $t.variables['_1._3'].DurableTaskDataContributor.guid = '00000000-0000-0000-0000-000000000000' } },
        @{ Name = 'native endpoint guessed'; Change = { param($t) $t.resources.durableTask.properties.template.outputs.backend.value.endpoint = 'https://guessed.durabletask.io' } },
        @{ Name = 'native handoff selector lost'; Change = { param($t) $t.outputs.HOSTED_AGENT_DEPLOYMENT.value.durableTask = "[reference('durableTask').outputs.backend.value]" } },
        @{ Name = 'native PE isolation gate lost'; Change = { param($t) $t.resources.privateEndpoints.properties.parameters.endpoints.value = $peRule.after.Replace("and(variables('_networkIsolation'), parameters('deployDurableTaskScheduler'))", "parameters('deployDurableTaskScheduler')") } },
        @{ Name = 'native PE group drift'; Change = { param($t) $t.resources.privateEndpoints.properties.parameters.endpoints.value = $peRule.after.Replace("createArray('scheduler')", "createArray('account')") } },
        @{ Name = 'native DNS policy ownership lost'; Change = { param($t) $t.resources.privateEndpoints.properties.parameters.endpoints.value = $peRule.after.Replace("if(parameters('policyManagedPrivateDns'), null(),", "if(false(), null(),") } },
        @{ Name = 'native DNS reuse gate lost'; Change = { param($t) $t.variables._dnsZonesList = $dnsRule.after.Replace("empty(parameters('existingPrivateDnsZoneDurableTaskResourceId'))", "true()") } },
        @{ Name = 'native DNS zone drift'; Change = { param($t) $t.variables._dnsZonesList = $dnsRule.after.Replace('privatelink.durabletask.io', 'privatelink.example.invalid') } },
        @{ Name = 'native ingress forwarding lost'; Change = { param($t) $t.resources.containerApps.properties.parameters.disableIngress.value = $false } },
        @{ Name = 'embedding fallback SKU restored'; Change = { param($t) $t.resources.aiFoundry.properties.parameters.aiModelDeployments = $selection.Replace("'GlobalStandard', 'capacity', 10", "'Standard', 'capacity', 10") } },
        @{ Name = 'embedding fallback custom SKU drift'; Change = { param($t) $t.resources.aiFoundry.properties.parameters.aiModelDeployments = $selection.Replace("'GlobalStandard', 'capacity', 10", "'DataZoneStandard', 'capacity', 10") } },
        @{ Name = 'embedding fallback model drift'; Change = { param($t) $t.resources.aiFoundry.properties.parameters.aiModelDeployments = $selection.Replace("'text-embedding-3-large'", "'text-embedding-3-small'") } },
        @{ Name = 'embedding fallback version drift'; Change = { param($t) $t.resources.aiFoundry.properties.parameters.aiModelDeployments = $selection.Replace("'version', '1'", "'version', '2'") } },
        @{ Name = 'embedding fallback capacity drift'; Change = { param($t) $t.resources.aiFoundry.properties.parameters.aiModelDeployments = $selection.Replace("'capacity', 10", "'capacity', 100") } },
        @{ Name = 'chat fallback SKU drift'; Change = { param($t) $t.resources.aiFoundry.properties.parameters.aiModelDeployments = $selection.Replace("'GlobalStandard', 'capacity', 40", "'Standard', 'capacity', 40") } },
        @{ Name = 'explicit custom SKU list rewritten'; Change = { param($t) $t.resources.aiFoundry.properties.parameters.aiModelDeployments = $selection.Replace("createObject('value', parameters('modelDeploymentList'))", "createObject('value', createArray(createObject('sku', createObject('name', 'GlobalStandard'))))") } },
        @{ Name = 'application Cosmos default restored'; Change = { param($t) $t.parameters.deployCosmosDb.defaultValue = $true } },
        @{ Name = 'disabled Cosmos creates an identity'; Change = { param($t) $t.resources.cosmosUAI.condition = "[variables('_useUAI')]" } },
        @{ Name = 'phantom Cosmos database bootstrap'; Change = { param($t) ($t.variables._containerRuntimeEnv | Where-Object name -CEQ 'DATABASE_NAME').value = "[variables('resourceNames').dbDatabaseName]" } },
        @{ Name = 'phantom Cosmos container settings'; Change = { param($t) ($t.variables.copy | Where-Object name -CEQ '_databaseContainerNamesSettings').count = "[length(parameters('databaseContainersList'))]" } },
        @{ Name = 'phantom Cosmos App Configuration name'; Change = { param($t) $t.resources.appConfigPopulate.properties.parameters.keyValues.value = $t.resources.appConfigPopulate.properties.parameters.keyValues.value.Replace("if(parameters('deployCosmosDb'), variables('resourceNames').dbAccountName, '')", "variables('resourceNames').dbAccountName") } },
        @{ Name = 'egress external policy adoption'; Change = { param($t) $t.resources.firewall.properties.template.outputs.policyResourceId.value = '/external/policy' } },
        @{ Name = 'egress source wildcard'; Change = { param($t) $t.outputs.HOSTED_AGENT_DEPLOYMENT.value.workloadEgress.subnets.containerapp = '*' } },
        @{ Name = 'egress isolation gate removed'; Change = { param($t) $t.outputs.HOSTED_AGENT_DEPLOYMENT.value.workloadEgress.networkIsolation = $true } },
        @{ Name = 'egress extra selector'; Change = { param($t) $t.outputs.HOSTED_AGENT_DEPLOYMENT.value.workloadEgress.subnets.unexpected = '*' } },
        @{ Name = 'shared PE selector restored'; Change = { param($t) $t.variables._separateApplicationPeSubnet = "[not(empty(parameters('applicationPeSubnetName')))]" } },
        @{ Name = 'application creation flag default disabled'; Change = { param($t) $t.parameters.deployApplicationPeSubnet.defaultValue = $false } },
        @{ Name = 'application PE name default empty'; Change = { param($t) $t.parameters.applicationPeSubnetName.defaultValue = '' } },
        @{ Name = 'application PE fallback restored'; Change = { param($t) $t.resources.privateEndpoints.properties.parameters.endpoints.value = $t.resources.privateEndpoints.properties.parameters.endpoints.value.Replace("parameters('applicationPeSubnetName')", "parameters('peSubnetName')") } },
        @{ Name = 'GatewaySubnet removed from generic NSG exclusions'; Change = { param($t) $t.resources.virtualNetworkSubnets.properties.template.variables.invalidNsgSubnets = @('AzureFirewallSubnet', 'AppGatewaySubnet', 'AzureBastionSubnet') } },
        @{ Name = 'AI Gateway outbound HTTPS rule widened'; Change = { param($t) $t.resources.aiGatewayNsg.properties.template.resources.nsg.properties.securityRules[0].properties.destinationPortRange = '*' } },
        @{ Name = 'Power Platform delegation changed'; Change = { param($t) $t.variables.subnetDefinitions[10].delegation = 'Microsoft.Web/serverFarms' } },
        @{ Name = 'Cosmos PE ACL subnet prerequisite lost'; Change = { param($t) $t.variables.subnetDefinitions[1].required = "[parameters('deployAiFoundry')]" } },
        @{ Name = 'Cosmos ACA ACL subnet prerequisite lost'; Change = { param($t) $t.variables.subnetDefinitions[7].required = "[parameters('deployContainerEnv')]" } },
        @{ Name = 'unreviewed subnet definition injected'; Change = { param($t) $t.variables.subnetDefinitions += @{ purpose = 'unexpected'; create = $true } } },
        @{ Name = 'new VNet ownership projection drift'; Change = { param($t) $t.resources.virtualNetwork.properties.parameters.subnets.value = @() } },
        @{ Name = 'subnet map reintroduced conditional module reference'; Change = { param($t) $t.variables.subnets = $t.variables.subnets.Replace("resourceId(variables('_networkResourceGroupName'), 'Microsoft.Network/networkSecurityGroups', format('nsg-{0}-{1}', variables('resourceNames').vnetName, parameters('azureBastionSubnetName')))", "reference('bastionNsg').outputs.id.value") } },
        @{ Name = 'subnet aiGateway NSG lost cross-subscription scope'; Change = { param($t) $t.variables.subnets = $t.variables.subnets.Replace("if(parameters('useExistingVNet'), variables('varExistingVnetSubscriptionId'), subscription().subscriptionId), ", '') } },
        @{ Name = 'BYO route table passthrough dropped'; Change = { param($t) $t.variables._effectiveRouteTableId = "[resourceId(variables('_networkResourceGroupName'), 'Microsoft.Network/routeTables', 'rt-drift')]" } },
        @{ Name = 'BYO NAT gateway passthrough dropped'; Change = { param($t) $t.variables._effectiveNatGatewayId = "[resourceId(variables('_networkResourceGroupName'), 'Microsoft.Network/natGateways', 'ng-drift')]" } },
        @{ Name = 'new VNet lost explicit conditional NSG dependency'; Change = { param($t) $t.resources.virtualNetwork.dependsOn = @($t.resources.virtualNetwork.dependsOn | Where-Object { $_ -cne 'bastionNsg' }) } },
        @{ Name = 'BYO subnets lost explicit conditional NSG dependency'; Change = { param($t) $t.resources.virtualNetworkSubnets.dependsOn = @($t.resources.virtualNetworkSubnets.dependsOn | Where-Object { $_ -cne 'aiGatewayNsg' }) } },
        @{ Name = 'wrong Foundry scope'; Change = { param($t) $t.resources.aiFoundry.resourceGroup = 'wrong-group' } },
        @{ Name = 'wrong network scope'; Change = { param($t) $t.resources.virtualNetwork.resourceGroup = 'wrong-group' } },
        @{ Name = 'grounding Storage moved to app'; Change = { param($t) $t.resources.storageAccount.resourceGroup = '[resourceGroup().name]' } },
        @{ Name = 'default same-RG fallback removed'; Change = { param($t) $t.parameters.applicationResourceGroupName.defaultValue = 'different' } },
        @{ Name = 'Foundry root rebound'; Change = { param($t) $t.variables._foundryResourceGroupName = 'wrong-group' } },
        @{ Name = 'application deployed into Foundry'; Change = { param($t) $t.resources.containerRegistry.resourceGroup = "[variables('_foundryResourceGroupName')]" } },
        @{ Name = 'application module property drift'; Change = { param($t) $t.resources.keyVault.properties.template.resources.vault.properties.enableRbacAuthorization = $false } },
        @{ Name = 'custom application output drift'; Change = { param($t) $t.outputs.AZURE_APP_RESOURCE_GROUP.value = 'wrong-group' } },
        @{ Name = 'nested Foundry PE target drift'; Change = { param($t) $t.resources.aiFoundry.properties.parameters.privateEndpointResourceGroupResourceId.value = '/wrong/target' } },
        @{ Name = 'Foundry PE name override ignored'; Change = { param($t) $t.resources.aiFoundry.properties.template.resources.aiFoundryAvm.properties.template.resources.foundryAccountPrivateEndpointWithoutDns.properties.parameters.name = @{ value = 'ignored' } } },
        @{ Name = 'symbolic existing Search target changed'; Change = { param($t) $t.resources.aiFoundryConnectionSearch.properties.template.resources.existingSearchService.name = 'different' } },
        @{ Name = 'symbolic Search connection dependency changed'; Change = { param($t) $t.resources.aiFoundryConnectionSearch.properties.template.resources.connection.dependsOn = @('aiFoundry') } },
        @{ Name = 'symbolic Search connection target changed'; Change = { param($t) $t.resources.aiFoundryConnectionSearch.properties.template.resources.connection.properties.target = "[reference('aiFoundry').endpoint]" } },
        @{ Name = 'moved NAT SKU drift'; Change = { param($t) $t.resources.natGateway.properties.template.resources.natGateway.sku.name = 'Basic' } },
        @{ Name = 'extra resource inside moved wrapper'; Change = { param($t) $t.resources.natGateway.properties.template.resources.unexpected = @{ type = 'Microsoft.Network/natGateways'; name = 'unexpected' } } },
        @{ Name = 'layout validation disabled'; Change = { param($t) $t.resources.networkLayoutValidation.condition = $false } },
        @{ Name = 'new network output drift'; Change = { param($t) $t.outputs.AZURE_NETWORK_RESOURCE_GROUP.value = 'wrong-group' } },
        @{ Name = 'new AppConfig metadata drift'; Change = { param($t) $t.resources.appConfigPopulate.properties.parameters.keyValues.value += @{ name = 'unexpected'; value = 'drift' } } },
        @{ Name = 'explicit RG role scope regressed'; Change = { param($t) $t.resources.assignTestVmRoles.properties.template.resources.roleAssignment.properties.template.resources.assignment.scope = "[if(empty(parameters('roleAssignments')[copyIndex()].resourceId), '', parameters('roleAssignments')[copyIndex()].resourceId)]" } },
        @{ Name = 'service roles promoted to RG'; Change = { param($t) $t.resources.assignExecutorRoles.properties.template.resources.roleAssignment.properties.template.resources.assignment.scope = '' } },
        @{ Name = 'role assignment GUID drift'; Change = { param($t) $t.resources.assignCrossServiceRoles.properties.template.resources.roleAssignment.properties.template.resources.assignment.name = '[newGuid()]' } },
        @{ Name = 'unrelated existing resource drift'; Change = { param($t) $t.resources.logAnalytics.name = 'unexpected' } },
        @{ Name = 'unrelated resource injection'; Change = { param($t) $t.resources.unexpected = @{ type = 'Microsoft.Storage/storageAccounts'; name = 'drift' } } },
        @{ Name = 'unrelated output injection'; Change = { param($t) $t.outputs.unexpected = @{ type = 'string'; value = 'drift' } } },
        @{ Name = 'compiled manifest spoofing'; Change = { param($t) $t.variables['$fxv#0'].repo = 'https://example.invalid/drift.git' } },
        @{ Name = 'compiled UI source commit drift'; Change = { param($t) $t.variables['$fxv#0'].components[1].commit = '0000000000000000000000000000000000000000' } },
        @{ Name = 'compiled orchestrator source commit drift'; Change = { param($t) $t.variables['$fxv#0'].components[2].commit = '0000000000000000000000000000000000000000' } },
        @{ Name = 'compiled component tag spoofing'; Change = { param($t) $t.variables['$fxv#0'].components[3].tag = 'v99.0.0' } },
        @{ Name = 'compiled MCP commit spoofing'; Change = { param($t) $t.variables['$fxv#0'].components[0].commit = '0000000000000000000000000000000000000000' } }
    )
    foreach ($case in $mutations) {
        $changed = $json | ConvertFrom-Json -AsHashtable -Depth 100
        & $case.Change $changed
        $caught = $false
        try {
            $projected = ConvertTo-HistoricalFoundationGraph (ConvertTo-LegacyResourceGroupGraph $changed) $MainFile
            # Unchanged fields must survive projection so the ORIGINAL graph
            # fingerprints, rather than an exemption, detect their drift.
            if ((ConvertTo-Json -InputObject $projected -Depth 100 -Compress) -cne $historicalJson) {
                throw 'SCOPED: mutation survives projection for original fingerprint rejection.'
            }
        }
        catch {
            if (-not $_.Exception.Message.StartsWith('SCOPED:')) { throw }
            $caught = $true
        }
        if (-not $caught) { throw "Normalizer swallowed $($case.Name)." }
        Write-Host "PASS rejected $($case.Name)"
    }

    # Every deploying value accepted by the subnet adapter gets an independent
    # rejection test. Unlike testing only the final historical hash, this also
    # protects new fields which the adapter intentionally removes. Metadata
    # hashes are the sole non-deploying exception used by the existing engine.
    function Get-SubnetDeltaPaths($Rule, [object[]]$Path = @(), [AllowNull()]$Value) {
        switch ($Rule.kind) {
            { $_ -cin @('added', 'changed') } {
                if (($Path -join '/') -notlike '*/metadata/_generator/templateHash') {
                    ,$Path
                }
            }
            'object' {
                foreach ($key in $Rule.changes.Keys) {
                    $childValue = if ($Value -is [System.Collections.IDictionary]) { $Value[$key] } else { $null }
                    Get-SubnetDeltaPaths $Rule.changes[$key] ($Path + $key) $childValue
                }
            }
            'array' {
                foreach ($key in $Rule.changes.Keys) {
                    $index = [int]$key
                    if ($Rule.Contains('symbolicNames')) {
                        if ($Value -isnot [System.Collections.IDictionary]) {
                            throw 'SCOPED: symbolic resource collection is not an object.'
                        }
                        $deployedSymbols = @(
                            foreach ($symbol in $Rule.symbolicNames) {
                                $resource = $Value[$symbol]
                                if ($resource -isnot [System.Collections.IDictionary] -or
                                    -not ($resource.Contains('existing') -and $resource.existing)) {
                                    $symbol
                                }
                            }
                        )
                        if ($index -ge $deployedSymbols.Count) {
                            throw 'SCOPED: symbolic resource mutation index is out of range.'
                        }
                        $segment = $deployedSymbols[$index]
                        $childValue = $Value[$segment]
                    } else {
                        if ($Value -isnot [array] -or $index -ge $Value.Count) {
                            throw 'SCOPED: array mutation index is out of range.'
                        }
                        $segment = $key
                        $childValue = $Value[$index]
                    }
                    Get-SubnetDeltaPaths $Rule.changes[$key] ($Path + $segment) $childValue
                }
            }
        }
    }
    $subnetPaths = @(Get-SubnetDeltaPaths (Get-CustomerManagedRoutingProjection) @() $actual) +
        @(Get-SubnetDeltaPaths (Get-PrivateMonitoringTraceRbacProjection) @() $actual) +
        @(Get-SubnetDeltaPaths (Get-ModelDeploymentsOptionalProjection) @() $actual) +
        @(Get-SubnetDeltaPaths (Get-SubnetConditionalReferencesProjection) @() $actual) +
        @(Get-SubnetDeltaPaths (Get-ArchitectureSubnetProjection) @() $actual) +
        @(Get-SubnetDeltaPaths (Get-FirewallBasicProjection) @() $actual) +
        @(Get-SubnetDeltaPaths $native @() $actual) +
        @(Get-SubnetDeltaPaths (Get-KnowledgeToolboxProjection) @() $actual)
    if ($subnetPaths.Count -eq 0) { throw 'Subnet normalization has no exact deploying delta assertions.' }
    foreach ($path in $subnetPaths) {
        # Projection paths use the pre-literal-safety copy indexes (10 and 19 removed).
        if ($path.Count -ge 3 -and $path[0] -ceq 'variables' -and $path[1] -ceq 'copy') {
            $original = [int]$path[2]
            $path = @($path)
            $path[2] = [string]$(if ($original -lt 10) { $original } elseif ($original -lt 19) { $original - 1 } else { $original - 2 })
        }
        $changed = $json | ConvertFrom-Json -AsHashtable -Depth 100
        $parent = $changed
        foreach ($segment in $path[0..($path.Count - 2)]) {
            # Assign directly: an if-expression pipeline would unwrap a
            # singleton resources array before its numeric path segment.
            if ($parent -is [array]) { $parent = $parent[[int]$segment] }
            else { $parent = $parent[$segment] }
        }
        $key = $path[-1]
        if ($parent -is [array]) { $key = [int]$key }
        $parent[$key] = 'unreviewed-subnet-mutation'
        $caught = $false
        try { $null = ConvertTo-LegacyResourceGroupGraph $changed }
        catch {
            if (-not $_.Exception.Message.StartsWith('SCOPED:')) { throw }
            $caught = $true
        }
        if (-not $caught) { throw "Subnet normalizer swallowed mutation at /$($path -join '/')." }
    }
    Write-Host "Scoped graph normalization passed: exact projections, immutable actual graph, $($mutations.Count) graph and $($subnetPaths.Count) subnet/Basic/native-delta mutations rejected; original fingerprints unchanged."
}
finally {
    if (Test-Path $compiled) { Remove-Item -LiteralPath $compiled -Force }
}
