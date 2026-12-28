@description('NSG for native Azure AI Gateway outbound VNet integration.')
param name string
param location string

resource nsg 'Microsoft.Network/networkSecurityGroups@2024-07-01' = {
  name: name
  location: location
  properties: {
    securityRules: [
      {
        name: 'AllowFoundryHttpsOutbound'
        properties: {
          description: 'Allow the native AI Gateway to reach private Foundry endpoints over HTTPS.'
          priority: 100
          direction: 'Outbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourcePortRange: '*'
          destinationPortRange: '443'
          sourceAddressPrefix: '*'
          destinationAddressPrefix: 'VirtualNetwork'
        }
      }
    ]
  }
}

output id string = nsg.id
