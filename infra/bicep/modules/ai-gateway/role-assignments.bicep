// Gateway-related role assignments, deployed outside the Gateway-only
// deployment stack (ADR-0050). Agent LZ creates them when new mode is enabled
// and never deletes them on disable. Azure removes the workspace-scoped caller
// assignments together with the Gateway; the Foundry-scoped backend assignment
// can remain for the deleted Gateway identity and needs operator cleanup.
targetScope = 'resourceGroup'

@description('Name of the workload-owned native Azure AI Gateway in this resource group.')
param gatewayName string

@description('Principal ID of the Gateway system-assigned identity.')
param gatewayPrincipalId string

@description('Resource ID of the Foundry account used as the Gateway backend.')
param foundryAccountId string

@description('Principal IDs of the Orchestrator and MCP identities that call the Gateway.')
param callerPrincipalIds array = []

@description('Principal type of the callers. Workload identities are service principals.')
@allowed(['ServicePrincipal', 'User', 'Group'])
param callerPrincipalType string = 'ServicePrincipal'

@description('Foundry User role definition GUID.')
param foundryUserRoleGuid string = '53ca6127-db72-4b80-b1b0-d745d6d5456d'

@description('AI Gateway Models User role definition GUID.')
param modelsUserRoleGuid string = 'a6b68e3d-a1f0-4c60-8678-237c050cf4ea'

var foundrySubscriptionId = split(foundryAccountId, '/')[2]
var foundryResourceGroup = split(foundryAccountId, '/')[4]
var modelsUserRoleId = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', modelsUserRoleGuid)

#disable-next-line BCP081
resource aiGateway 'Microsoft.ApiManagement/aigateways@2026-11-01' existing = {
  name: gatewayName
}

#disable-next-line BCP081
resource defaultWorkspace 'Microsoft.ApiManagement/aigateways/workspaces@2026-11-01' existing = {
  parent: aiGateway
  name: 'default'
}

module foundryUserRole './foundry-user-role.bicep' = {
  name: take('aigw-foundry-user-${uniqueString(aiGateway.id, foundryAccountId)}', 64)
  scope: resourceGroup(foundrySubscriptionId, foundryResourceGroup)
  params: {
    foundryAccountName: last(split(foundryAccountId, '/'))
    gatewayPrincipalId: gatewayPrincipalId
    gatewayResourceId: aiGateway.id
    foundryUserRoleGuid: foundryUserRoleGuid
  }
}

resource callerRoles 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for principalId in callerPrincipalIds: {
  scope: defaultWorkspace
  name: guid(defaultWorkspace.id, principalId, modelsUserRoleId)
  properties: {
    principalId: principalId
    principalType: callerPrincipalType
    roleDefinitionId: modelsUserRoleId
  }
}]

output foundryUserRoleAssignmentName string = foundryUserRole.outputs.roleAssignmentName
