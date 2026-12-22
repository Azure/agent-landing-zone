// Gateway-only deployment-stack template (ADR-0050). It contains the native
// Azure AI Gateway, its own child configuration and, under network isolation,
// its own private endpoint, its DNS zone group, and (unless an existing zone is
// supplied or Azure Policy manages private DNS) its own private DNS zone and
// VNet link, and, with telemetry, its own Application Insights component on the
// workload Log Analytics workspace. Role assignments are
// deployed by role-assignments.bicep outside this stack so that stack cleanup
// never deletes them.
targetScope = 'resourceGroup'

@description('Name of the workload-owned native Azure AI Gateway.')
@minLength(3)
@maxLength(24)
param name string

@description('Azure region for the Gateway.')
param location string

@description('Deployment tags applied to the Gateway.')
param tags object = {}

@description('Optional existing subnet delegated to Microsoft.App/environments for private Gateway-to-backend connectivity. Never created or changed.')
param backendSubnetId string = ''

@description('Private ingress: existing private-endpoint subnet. Non-empty disables public network access and creates a Gateway-owned private endpoint. The subnet is never created or changed.')
param privateEndpointSubnetId string = ''

@description('Name of the Gateway-owned private endpoint.')
param privateEndpointName string = ''

@description('Gateway-owned privatelink.<cluster>.ai.gateway.azure.com zone to create, read from the Gateway privateLinkResources requiredZoneNames. Empty creates no zone (Azure Policy manages private DNS).')
param privateDnsZoneName string = ''

@description('Virtual network linked to the Gateway-owned private DNS zone.')
param privateDnsZoneVnetId string = ''

@description('Existing Gateway private DNS zone for the endpoint DNS zone group. When set, no zone or VNet link is created.')
param existingPrivateDnsZoneResourceId string = ''

@description('Create the endpoint DNS zone group. False when Azure Policy manages private DNS.')
param manageDnsZoneGroup bool = true

@description('Publish the Foundry provider, models and aliases. The first stack pass creates only the Gateway so that its backend role assignment exists before the provider is registered.')
param publishModels bool = false

@description('Resource ID of the Foundry account that owns the model deployments.')
param foundryAccountId string = ''

@description('Endpoint of the Foundry account.')
param foundryEndpoint string = ''

@description('Chat deployment published through the Gateway: name, modelName, modelVersion.')
param chatModel object = {}

@description('Embedding deployment published through the Gateway: name, modelName, modelVersion.')
param embeddingModel object = {}

@description('Optional per-caller limits for the workload aliases. Zero disables a limit.')
param policyLimits object = {
  requestLimitCount: 0
  requestLimitPeriod: 'minute'
  tokenLimitCount: 0
  tokenLimitPeriod: 'minute'
}

@description('Workload Log Analytics workspace for Gateway telemetry. Non-empty creates the Gateway-owned <name>-insights component with OTLP ingestion; the lifecycle then connects the Gateway exporter.')
param telemetryWorkspaceId string = ''

var privateIngress = !empty(privateEndpointSubnetId)
var createPrivateDnsZone = privateIngress && empty(existingPrivateDnsZoneResourceId) && !empty(privateDnsZoneName)
var privateDnsZoneId = !empty(existingPrivateDnsZoneResourceId) ? existingPrivateDnsZoneResourceId : (createPrivateDnsZone ? gatewayPrivateDnsZone.id : '')
var normalizedFoundryEndpoint = endsWith(foundryEndpoint, '/') ? foundryEndpoint : '${foundryEndpoint}/'
var aliasPolicies = concat(
  policyLimits.requestLimitCount > 0 ? [{
    type: 'requestRateLimit'
    count: policyLimits.requestLimitCount
    period: policyLimits.requestLimitPeriod
    counterKey: ['identity']
  }] : [],
  policyLimits.tokenLimitCount > 0 ? [{
    type: 'tokenLimit'
    count: policyLimits.tokenLimitCount
    period: policyLimits.tokenLimitPeriod
    counterKey: ['identity']
  }] : []
)

#disable-next-line BCP081
resource aiGateway 'Microsoft.ApiManagement/aigateways@2026-11-01' = {
  name: name
  location: location
  identity: {
    type: 'SystemAssigned'
  }
  tags: tags
  properties: union({ publicNetworkAccess: privateIngress ? 'Disabled' : 'Enabled' }, empty(backendSubnetId) ? {} : { backend: { subnet: { id: backendSubnetId } } })
}

#disable-next-line BCP081
resource defaultWorkspace 'Microsoft.ApiManagement/aigateways/workspaces@2026-11-01' existing = {
  parent: aiGateway
  name: 'default'
}

#disable-next-line BCP081
resource foundryProvider 'Microsoft.ApiManagement/aigateways/workspaces/modelProviders@2026-11-01' = if (publishModels) {
  parent: defaultWorkspace
  name: 'foundry-models'
  properties: {
    modelProviderType: 'Foundry'
    displayName: 'Foundry models'
    description: 'Managed-identity Foundry provider for Agent Landing Zone model deployments.'
    foundry: {
      endpoint: {
        url: normalizedFoundryEndpoint
      }
      resourceIds: [
        foundryAccountId
      ]
    }
    authentication: {
      managedIdentity: {
        resource: 'https://cognitiveservices.azure.com/'
      }
    }
  }
}

#disable-next-line BCP081
resource chatBackend 'Microsoft.ApiManagement/aigateways/workspaces/modelProviders/models@2026-11-01' = if (publishModels) {
  parent: foundryProvider
  name: publishModels ? chatModel.name : 'unused-chat'
  properties: {
    displayName: publishModels ? chatModel.name : ''
    description: 'Foundry chat deployment published through AI Gateway.'
    supportedEndpoints: [
      '/openai/v1/chat/completions'
      '/openai/v1/responses'
    ]
    deployment: {
      resourceId: '${foundryAccountId}/deployments/${publishModels ? chatModel.name : ''}'
      modelName: publishModels ? chatModel.modelName : ''
      modelVersion: publishModels && !empty(chatModel.modelVersion) ? chatModel.modelVersion : null
    }
  }
}

#disable-next-line BCP081
resource embeddingBackend 'Microsoft.ApiManagement/aigateways/workspaces/modelProviders/models@2026-11-01' = if (publishModels) {
  parent: foundryProvider
  name: publishModels ? embeddingModel.name : 'unused-embedding'
  properties: {
    displayName: publishModels ? embeddingModel.name : ''
    description: 'Foundry embedding deployment published through AI Gateway.'
    supportedEndpoints: [
      '/openai/v1/embeddings'
    ]
    deployment: {
      resourceId: '${foundryAccountId}/deployments/${publishModels ? embeddingModel.name : ''}'
      modelName: publishModels ? embeddingModel.modelName : ''
      modelVersion: publishModels && !empty(embeddingModel.modelVersion) ? embeddingModel.modelVersion : null
    }
  }
}

#disable-next-line BCP081
resource chatAlias 'Microsoft.ApiManagement/aigateways/workspaces/aliases@2026-11-01' = if (publishModels) {
  parent: defaultWorkspace
  name: publishModels ? chatModel.name : 'unused-chat'
  properties: {
    backendModels: [
      { resourceId: chatBackend.id }
    ]
    policies: aliasPolicies
  }
}

#disable-next-line BCP081
resource embeddingAlias 'Microsoft.ApiManagement/aigateways/workspaces/aliases@2026-11-01' = if (publishModels) {
  parent: defaultWorkspace
  name: publishModels ? embeddingModel.name : 'unused-embedding'
  properties: {
    backendModels: [
      { resourceId: embeddingBackend.id }
    ]
    policies: aliasPolicies
  }
}

resource gatewayPrivateEndpoint 'Microsoft.Network/privateEndpoints@2024-07-01' = if (privateIngress) {
  name: privateIngress ? privateEndpointName : 'unused-pe'
  location: location
  tags: tags
  properties: {
    customNetworkInterfaceName: 'nic-${privateEndpointName}'
    subnet: {
      id: privateEndpointSubnetId
    }
    privateLinkServiceConnections: [
      {
        name: 'aiGatewayConnection'
        properties: {
          privateLinkServiceId: aiGateway.id
          groupIds: [
            'Gateway'
          ]
        }
      }
    ]
  }
}

resource gatewayPrivateDnsZone 'Microsoft.Network/privateDnsZones@2024-06-01' = if (createPrivateDnsZone) {
  name: createPrivateDnsZone ? privateDnsZoneName : 'unused.ai.gateway.azure.com'
  location: 'global'
  tags: tags
}

resource gatewayPrivateDnsZoneLink 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01' = if (createPrivateDnsZone && !empty(privateDnsZoneVnetId)) {
  parent: gatewayPrivateDnsZone
  name: '${name}-aigw-link'
  location: 'global'
  tags: tags
  properties: {
    registrationEnabled: false
    virtualNetwork: {
      id: privateDnsZoneVnetId
    }
  }
}

resource gatewayDnsZoneGroup 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-07-01' = if (privateIngress && manageDnsZoneGroup && !empty(privateDnsZoneId)) {
  parent: gatewayPrivateEndpoint
  name: 'aiGatewayDnsZoneGroup'
  properties: {
    privateDnsZoneConfigs: [
      {
        name: 'gateway'
        properties: {
          privateDnsZoneId: privateDnsZoneId
        }
      }
    ]
  }
}

output resourceId string = aiGateway.id
output principalId string = aiGateway.identity.principalId
output endpoint string = 'https://${aiGateway.properties.frontend.defaultHostname}'

// AzureMonitorWorkspaceIngestionMode is not in the Bicep types for this API
// version; union() adds it. Azure then creates the OTLP endpoints and the Data
// Collection Rule in a managed resource group.
resource telemetryInsights 'Microsoft.Insights/components@2020-02-02' = if (!empty(telemetryWorkspaceId)) {
  name: '${name}-insights'
  location: location
  kind: 'web'
  tags: tags
  properties: union({
    Application_Type: 'web'
    WorkspaceResourceId: telemetryWorkspaceId
  }, { AzureMonitorWorkspaceIngestionMode: 'Enabled' })
}
