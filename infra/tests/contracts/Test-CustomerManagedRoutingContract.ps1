# Compiled ARM contract, not a live deployment or an ARM evaluator.
[CmdletBinding()]
param([string]$MainFile = (Join-Path $PSScriptRoot '..\..\bicep\main.bicep'))

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'ScopedResourceGroupNormalization.ps1')
$compiled = Join-Path ([IO.Path]::GetTempPath()) "customer-managed-routing-$([guid]::NewGuid()).json"
try {
    & az bicep build --file (Resolve-Path -LiteralPath $MainFile).Path --outfile $compiled
    if ($LASTEXITCODE -ne 0) { throw 'Bicep compilation failed.' }
    $template = Get-Content -LiteralPath $compiled -Raw | ConvertFrom-Json -AsHashtable -Depth 100
    $variables = $template.variables
    $resources = $template.resources

    # The bounded inverse verifies the exact six-input exception on the
    # missing-egress guard and the route table, preserving historical checks.
    $null = Invoke-ScopedProjection $template (Get-CustomerManagedRoutingProjection)

    $expected = @{
        '_hasExternalEgress' = "[not(empty(coalesce(parameters('hubIntegrationEgressNextHopIp'), '')))]"
        '_hasExistingRouteTable' = "[not(empty(coalesce(parameters('hubIntegrationExistingRouteTableResourceId'), '')))]"
        '_createDefaultRoute' = "[and(variables('_createRouteTable'), or(parameters('deployAzureFirewall'), variables('_hasExternalEgress')))]"
        '_effectiveRouteTableId' = "[if(variables('_hasExistingRouteTable'), parameters('hubIntegrationExistingRouteTableResourceId'), if(variables('_createRouteTable'), resourceId(variables('_networkResourceGroupName'), 'Microsoft.Network/routeTables', format('{0}{1}', variables('_1.abbrs').networking.routeTable, parameters('resourceToken'))), ''))]"
    }
    foreach ($name in $expected.Keys) {
        Assert-ScopedValue $variables[$name] $expected[$name] "/variables/$name"
    }
    Assert-ScopedValue $resources.routeTable.condition "[variables('_createRouteTable')]" '/resources/routeTable/condition'
    Assert-ScopedValue $resources.defaultRoute.condition "[variables('_createDefaultRoute')]" '/resources/defaultRoute/condition'
    Assert-ScopedValue $resources.virtualNetwork.condition "[and(variables('_acaVnetIntegration'), not(parameters('useExistingVNet')))]" '/resources/virtualNetwork/condition'
    Assert-ScopedValue $resources.virtualNetworkSubnets.condition "[and(and(and(and(variables('_networkIsolation'), parameters('useExistingVNet')), parameters('deploySubnets')), parameters('deployNsgs')), not(empty(variables('selectedSubnetDefinitions'))))]" '/resources/virtualNetworkSubnets/condition'
    Assert-ScopedValue $resources.networkLayoutValidation.condition "[variables('_acaVnetIntegration')]" '/resources/networkLayoutValidation/condition'
    Assert-ScopedValue $resources.firewall.properties.parameters.azureFirewallSku.value "[variables('_validatedAzureFirewallSku')]" '/resources/firewall/parameters/azureFirewallSku'
    Assert-ScopedValue $resources.firewall.properties.template.resources.azureFirewall.condition "[and(parameters('deployAzureFirewall'), parameters('networkIsolation'))]" '/resources/firewall/azureFirewall/condition'
    foreach ($name in 'routeTable', 'defaultRoute') {
        Assert-ScopedValue $resources[$name].properties.mode 'Incremental' "/resources/$name/mode"
    }
    Write-Host 'Customer-managed routing contract passed: exact egress exception, unchanged ownership gates and incremental routing deployments.'
}
finally {
    Remove-Item -LiteralPath $compiled -Force -ErrorAction SilentlyContinue
}
