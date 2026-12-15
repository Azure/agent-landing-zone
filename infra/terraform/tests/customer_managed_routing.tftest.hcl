# Plan-only contracts. Mock provider reads never access Azure.
mock_provider "azurerm" {
  mock_resource "azurerm_resource_group" {
    defaults = {
      id       = "/subscriptions/00000000-0000-0000-0000-000000000002/resourceGroups/rg-network-contract"
      location = "eastus2"
    }
  }
  mock_data "azurerm_resource_group" {
    defaults = {
      id       = "/subscriptions/00000000-0000-0000-0000-000000000002/resourceGroups/rg-network-contract"
      location = "eastus2"
    }
  }
  mock_data "azurerm_client_config" {
    defaults = {
      tenant_id       = "00000000-0000-0000-0000-000000000001"
      subscription_id = "00000000-0000-0000-0000-000000000002"
      object_id       = "00000000-0000-0000-0000-000000000003"
    }
  }
}
mock_provider "azapi" {
  mock_data "azapi_resource" {
    defaults = {
      exists = false
      output = null
    }
  }
}
mock_provider "modtm" {}
mock_provider "random" {}
mock_provider "time" {}

variables {
  subscriptionId         = "00000000-0000-0000-0000-000000000002"
  tenantId               = "00000000-0000-0000-0000-000000000001"
  principalId            = "00000000-0000-0000-0000-000000000003"
  environmentName        = "network-contract"
  resourceGroupName      = "rg-network-contract"
  location               = "eastus2"
  networkIsolation       = true
  useExistingVNet        = true
  existingVnetResourceId = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/rg-shared/providers/Microsoft.Network/virtualNetworks/shared"
  deploySubnets          = false
  deployAzureFirewall    = false
  deployJumpbox          = false
  deployBastion          = false
  deployNatGateway       = false
  deployAcrTaskAgentPool = false
}

override_data {
  target = data.azapi_resource.network_existing_subnet["agent"]
  values = {
    output = {
      properties = {
        delegations      = [{ properties = { serviceName = "Microsoft.App/environments" } }]
        serviceEndpoints = [{ service = "Microsoft.CognitiveServices" }]
      }
    }
  }
}

override_data {
  target = data.azapi_resource.network_existing_subnet["acaEnvironment"]
  values = {
    output = {
      properties = {
        delegations      = [{ properties = { serviceName = "Microsoft.App/environments" } }]
        serviceEndpoints = [{ service = "Microsoft.AzureCosmosDB" }]
      }
    }
  }
}

override_data {
  target = data.azapi_resource.network_existing_subnet["pe"]
  values = {
    output = { properties = { serviceEndpoints = [{ service = "Microsoft.AzureCosmosDB" }] } }
  }
}

override_data {
  target = data.azapi_resource.network_existing_subnet["applicationPe"]
  values = {
    output = { properties = { serviceEndpoints = [{ service = "Microsoft.AzureCosmosDB" }] } }
  }
}

run "customer_owns_existing_subnet_routing" {
  command = plan
  assert {
    condition = (
      length(module.network_route_table) == 0 && length(azapi_resource.network_default_route) == 0 &&
      length(module.network_firewall) == 0 && length(module.network_subnet) == 0 &&
      local.network_context.route_table_id == ""
    )
    error_message = "The customer-managed mode must not create a firewall, route table, default route or subnet association."
  }
  assert {
    condition = (
      length(azapi_resource.network_private_endpoint) > 0 && local.public_access.public_network_access == "Disabled" &&
      toset(keys(terraform_data.network_existing_subnet_contract)) == toset(["agent", "acaEnvironment", "pe", "applicationPe"])
    )
    error_message = "Customer-managed routing must preserve isolation, private endpoints and existing-subnet validation."
  }
}

run "customer_routing_keeps_subnet_service_endpoint_validation" {
  command = plan
  override_data {
    target = data.azapi_resource.network_existing_subnet["pe"]
    values = {
      output = { properties = { serviceEndpoints = [] } }
    }
  }
  plan_options {
    target = [terraform_data.network_existing_subnet_contract["pe"]]
  }
  expect_failures = [terraform_data.network_existing_subnet_contract["pe"]]
}

run "managed_subnets_still_require_explicit_egress" {
  command = plan
  variables {
    deploySubnets = true
  }
  plan_options {
    target = [terraform_data.network_contract]
  }
  expect_failures = [terraform_data.network_contract]
}

run "new_vnet_still_requires_explicit_egress" {
  command = plan
  variables {
    useExistingVNet        = false
    existingVnetResourceId = ""
  }
  plan_options {
    target = [terraform_data.network_contract]
  }
  expect_failures = [terraform_data.network_contract]
}

run "explicit_next_hop_keeps_owned_route_without_owning_subnets" {
  command = plan
  variables {
    hubIntegrationEgressNextHopIp = "10.0.0.4"
  }
  assert {
    condition = (
      length(module.network_route_table) == 1 && length(azapi_resource.network_default_route) == 1 &&
      azapi_resource.network_default_route[0].body.properties.nextHopIpAddress == var.hubIntegrationEgressNextHopIp &&
      length(module.network_subnet) == 0 && length(module.network_firewall) == 0
    )
    error_message = "An explicit next hop keeps the existing locally managed route without mutating BYO subnets."
  }
}

run "explicit_route_table_remains_external" {
  command = plan
  variables {
    hubIntegrationExistingRouteTableResourceId = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/rg-shared/providers/Microsoft.Network/routeTables/customer"
  }
  assert {
    condition = (
      length(module.network_route_table) == 0 && length(azapi_resource.network_default_route) == 0 &&
      local.network_context.route_table_id == var.hubIntegrationExistingRouteTableResourceId &&
      length(module.network_subnet) == 0
    )
    error_message = "An explicit table remains external and the deployment does not mutate BYO subnets."
  }
}

run "reject_both_explicit_routing_inputs" {
  command = plan
  variables {
    hubIntegrationEgressNextHopIp              = "10.0.0.4"
    hubIntegrationExistingRouteTableResourceId = "/subscriptions/00000000-0000-0000-0000-000000000004/resourceGroups/rg-shared/providers/Microsoft.Network/routeTables/customer"
  }
  plan_options {
    target = [terraform_data.root_contract]
  }
  expect_failures = [terraform_data.root_contract]
}
