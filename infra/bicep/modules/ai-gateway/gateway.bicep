// Gateway-only deployment-stack template (ADR-0050). It contains the native
// Azure AI Gateway and its own child configuration only. Role assignments are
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
  properties: union({ publicNetworkAccess: 'Enabled' }, empty(backendSubnetId) ? {} : { backend: { subnet: { id: backendSubnetId } } })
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

output resourceId string = aiGateway.id
output principalId string = aiGateway.identity.principalId
output endpoint string = 'https://${aiGateway.properties.frontend.defaultHostname}'
