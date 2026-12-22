targetScope = 'resourceGroup'

param foundryAccountName string
param gatewayPrincipalId string
param gatewayResourceId string
param foundryUserRoleGuid string

resource foundryAccount 'Microsoft.CognitiveServices/accounts@2025-04-01-preview' existing = {
  name: foundryAccountName
}

resource foundryUserRoleAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: foundryAccount
  name: guid(foundryAccount.id, gatewayResourceId, foundryUserRoleGuid)
  properties: {
    principalId: gatewayPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', foundryUserRoleGuid)
  }
}

output roleAssignmentName string = foundryUserRoleAssignment.name
