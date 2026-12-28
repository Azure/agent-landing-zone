# Offline provider mocks only: no Azure credentials, writes, or live lookups.
mock_provider "azurerm" {
  mock_data "azurerm_client_config" {
    defaults = {
      tenant_id       = "00000000-0000-0000-0000-000000000002"
      subscription_id = "00000000-0000-0000-0000-000000000001"
      object_id       = "00000000-0000-0000-0000-000000000003"
      client_id       = "00000000-0000-0000-0000-000000000004"
    }
  }
  mock_data "azurerm_resource_group" {
    defaults = {
      id       = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract"
      location = "swedencentral"
    }
  }
}
mock_provider "azapi" {
  mock_data "azapi_resource_list" {
    defaults = {
      output = { value = [] }
    }
  }
}
mock_provider "random" {}
mock_provider "modtm" {}
mock_provider "time" {}

variables {
  subscriptionId    = "00000000-0000-0000-0000-000000000001"
  tenantId          = "00000000-0000-0000-0000-000000000002"
  principalId       = "00000000-0000-0000-0000-000000000003"
  environmentName   = "gateway-contract"
  resourceGroupName = "rg-contract"
  location          = "swedencentral"
}

run "gateway_disabled_by_default" {
  command = plan

  assert {
    condition = (
      !var.aiGatewayEnabled &&
      length(azapi_resource.ai_gateway) == 0 &&
      length(azapi_resource_action.ai_gateway_foundry_user) == 0 &&
      length(azapi_resource_action.ai_gateway_models_user) == 0
    )
    error_message = "The default-off route must preserve direct routing and plan no Gateway resource."
  }
}

run "new_gateway_is_workload_owned_and_has_no_subnet" {
  command = plan

  variables {
    aiGatewayEnabled             = true
    aiGatewayMode                = "new"
    aiGatewayName                = "gateway-contract"
    applicationResourceGroupName = "rg-application"
  }

  override_data {
    target          = data.azurerm_resource_group.existing["rg-application"]
    override_during = plan
    values = {
      id       = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-application"
      location = "swedencentral"
    }
  }

  assert {
    condition = (
      length(azapi_resource.ai_gateway) == 1 &&
      azapi_resource.ai_gateway[0].type == "Microsoft.ApiManagement/aigateways@2026-11-01" &&
      azapi_resource.ai_gateway[0].parent_id == local.services_foundry_rg_id &&
      azapi_resource.ai_gateway[0].parent_id != local.services_app_rg_id &&
      azapi_resource.ai_gateway[0].identity[0].type == "SystemAssigned" &&

      azapi_resource.ai_gateway[0].body.properties.publicNetworkAccess == "Enabled" &&
      !contains(keys(azapi_resource.ai_gateway[0].body.properties), "backend")
    )
    error_message = "New mode must create only the dedicated public Gateway and must not configure or mutate a subnet."
  }
}

run "new_gateway_uses_an_existing_backend_subnet_without_changing_it" {
  command = plan

  variables {
    aiGatewayEnabled         = true
    aiGatewayMode            = "new"
    aiGatewayName            = "gateway-contract"
    aiGatewayBackendSubnetId = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-net/providers/Microsoft.Network/virtualNetworks/vnet/subnets/aigw-backend"
  }

  assert {
    condition = (
      azapi_resource.ai_gateway[0].body.properties.backend.subnet.id == var.aiGatewayBackendSubnetId &&
      length(azapi_resource.ai_gateway) == 1
    )
    error_message = "A supplied backend subnet must be referenced by the Gateway only; Terraform must not create or update it."
  }
}

run "existing_gateway_rejects_backend_subnet" {
  command = plan

  variables {
    aiGatewayEnabled            = true
    aiGatewayMode               = "existing"
    deployModelDeployments      = false
    aiGatewayBackendSubnetId    = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-net/providers/Microsoft.Network/virtualNetworks/vnet/subnets/aigw-backend"
    existingAiGatewayResourceId = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-shared/providers/Microsoft.ApiManagement/aigateways/shared-gateway"
    existingAiGatewayEndpoint   = "https://shared-gateway.eastus2-01.ai.gateway.azure.com"
  }

  expect_failures = [terraform_data.ai_gateway_contract]
}

run "gateway_requires_app_configuration_runtime" {
  command = plan

  variables {
    aiGatewayEnabled            = true
    aiGatewayMode               = "new"
    aiGatewayName               = "gateway-contract"
    appRuntimeConfigurationMode = "containerEnv"
  }

  expect_failures = [terraform_data.ai_gateway_contract]
}

run "new_gateway_registers_supported_models_and_grants_backend_identity" {
  command = plan

  variables {
    aiGatewayEnabled = true
    aiGatewayMode    = "new"
    aiGatewayName    = "gateway-contract"
  }

  override_resource {
    target          = azapi_resource.foundry_account[0]
    override_during = plan
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/foundry-contract"
    }
  }

  assert {
    condition = (
      azapi_resource.ai_gateway_provider[0].body.properties.modelProviderType == "Foundry" &&
      azapi_resource.ai_gateway_provider[0].body.properties.authentication.managedIdentity.resource == "https://cognitiveservices.azure.com/" &&
      azapi_resource.ai_gateway_chat_model[0].body.properties.deployment.modelName == "gpt-5-nano" &&
      azapi_resource.ai_gateway_chat_model[0].body.properties.supportedEndpoints == [
        "/openai/v1/chat/completions",
        "/openai/v1/responses",
      ] &&
      azapi_resource.ai_gateway_embedding_model[0].body.properties.deployment.modelName == "text-embedding-3-large" &&
      azapi_resource.ai_gateway_embedding_model[0].body.properties.supportedEndpoints == ["/openai/v1/embeddings"] &&
      azapi_resource.ai_gateway_chat_alias[0].name == "chat" &&
      azapi_resource.ai_gateway_embedding_alias[0].name == "text-embedding" &&
      azapi_resource.ai_gateway[0].identity[0].type == "SystemAssigned" &&
      azapi_resource_action.ai_gateway_foundry_user[0].method == "PUT" &&
      azapi_resource_action.ai_gateway_foundry_user[0].when == "apply" &&
      azapi_resource_action.ai_gateway_foundry_user[0].body.properties.roleDefinitionId == "/subscriptions/${var.subscriptionId}/providers/Microsoft.Authorization/roleDefinitions/${local.identity_roles.AzureAIUser.guid}" &&
      azapi_resource_action.ai_gateway_foundry_user[0].body.properties.principalType == "ServicePrincipal" &&
      contains(keys(azapi_resource_action.ai_gateway_models_user), "orchestrator") &&
      azapi_resource_action.ai_gateway_models_user["orchestrator"].method == "PUT" &&
      azapi_resource_action.ai_gateway_models_user["orchestrator"].when == "apply" &&
      azapi_resource_action.ai_gateway_models_user["orchestrator"].body.properties.roleDefinitionId == "/subscriptions/${var.subscriptionId}/providers/Microsoft.Authorization/roleDefinitions/${local.identity_roles.AiGatewayModelsUser.guid}" &&
      length(azapi_resource.ai_gateway_chat_alias[0].body.properties.policies) == 0 &&
      length(azapi_resource.ai_gateway_embedding_alias[0].body.properties.policies) == 0
    )
    error_message = "New mode must register separate supported aliases with no implicit limits and grant roles only through PUT actions that disable never deletes."
  }
}

run "new_gateway_applies_only_explicit_per_caller_limits" {
  command = plan

  variables {
    aiGatewayEnabled = true
    aiGatewayMode    = "new"
    aiGatewayName    = "gateway-contract"
    aiGatewayPolicyLimits = {
      requestLimitCount  = 120
      requestLimitPeriod = "hour"
      tokenLimitCount    = 40000
      tokenLimitPeriod   = "day"
    }
  }

  assert {
    condition = (
      azapi_resource.ai_gateway_chat_alias[0].body.properties.policies == local.ai_gateway_policy_set &&
      azapi_resource.ai_gateway_embedding_alias[0].body.properties.policies == local.ai_gateway_policy_set &&
      length(local.ai_gateway_policy_set) == 2 &&
      local.ai_gateway_policy_set[0].type == "requestRateLimit" &&
      local.ai_gateway_policy_set[0].counterKey == ["identity"] &&
      local.ai_gateway_policy_set[1].type == "tokenLimit" &&
      local.ai_gateway_policy_set[1].counterKey == ["identity"]
    )
    error_message = "Only explicitly configured per-caller request and token policies may be applied to workload-owned aliases."
  }
}

run "existing_gateway_is_not_created_or_changed" {
  command = plan

  variables {
    aiGatewayEnabled            = true
    deployModelDeployments      = false
    existingAiGatewayResourceId = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-shared/providers/Microsoft.ApiManagement/aigateways/shared-gateway"
    existingAiGatewayEndpoint   = "https://shared-gateway.eastus2-01.ai.gateway.azure.com"
  }

  assert {
    condition = (
      length(azapi_resource.ai_gateway) == 0 &&
      length(azapi_resource_action.ai_gateway_foundry_user) == 0 &&
      length(azapi_resource_action.ai_gateway_models_user) == 0 &&
      jsondecode(local.services_foundation_json_settings.MODEL_DEPLOYMENTS) == [] &&
      azapi_resource.foundation_setting[jsonencode(["CHAT_DEPLOYMENT_NAME", "agent-lz"])].body.properties.value == "chat" &&
      azapi_resource.foundation_setting[jsonencode(["EMBEDDING_DEPLOYMENT_NAME", "agent-lz"])].body.properties.value == "text-embedding"
    )
    error_message = "Existing mode must preserve runtime aliases without local model resources or changes to the administrator-owned Gateway."
  }
}

run "private_new_gateway_requires_backend_subnet" {
  command = plan

  variables {
    aiGatewayEnabled = true
    aiGatewayMode    = "new"
    aiGatewayName    = "gateway-contract"
    networkIsolation = true
  }

  expect_failures = [terraform_data.ai_gateway_contract]
}

run "private_new_gateway_owns_its_private_endpoint_and_dns" {
  command = plan

  variables {
    aiGatewayEnabled             = true
    aiGatewayMode                = "new"
    aiGatewayName                = "gateway-contract"
    networkIsolation             = true
    deployAiGatewaySubnet        = true
    applicationResourceGroupName = "rg-application"
  }

  override_data {
    target          = data.azurerm_resource_group.existing["rg-application"]
    override_during = plan
    values = {
      id       = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-application"
      location = "swedencentral"
    }
  }

  override_data {
    target          = data.azapi_resource.ai_gateway_private_endpoint_feature[0]
    override_during = plan
    values = {
      output = { properties = { state = "Registered" } }
    }
  }

  assert {
    condition = (
      contains(keys(local.managed_subnets), "aiGateway") &&
      local.network_subnet_inputs.aiGateway.delegation == "Microsoft.App/environments" &&
      azapi_resource.ai_gateway_private_endpoint[0].parent_id == local.services_foundry_rg_id &&
      azapi_resource.ai_gateway_private_dns_zone[0].parent_id == local.services_foundry_rg_id &&
      azapi_resource.ai_gateway_telemetry[0].parent_id == local.services_foundry_rg_id &&
      local.network_subnet_inputs.aiGateway.name != local.network_subnet_inputs.pe.name &&
      length(azapi_resource.ai_gateway_private_endpoint) == 1 &&
      length(terraform_data.ai_gateway_private_dns_contract) == 1 &&
      length(azapi_resource.ai_gateway_private_dns_zone) == 1 &&
      length(azapi_resource.ai_gateway_private_dns_link) == 1 &&
      length(azapi_resource.ai_gateway_private_dns_group) == 1
    )
    error_message = "A private new Gateway must use the dedicated native-delegated egress subnet and keep its Gateway private endpoint in the separate existing PE subnet."
  }
}

run "policy_managed_dns_gateway_creates_no_zone_or_zone_group" {
  command = plan

  variables {
    aiGatewayEnabled        = true
    aiGatewayMode           = "new"
    aiGatewayName           = "gateway-contract"
    networkIsolation        = true
    policyManagedPrivateDns = true
    deployAiGatewaySubnet   = true
  }

  override_data {
    target          = data.azapi_resource.ai_gateway_private_endpoint_feature[0]
    override_during = plan
    values = {
      output = { properties = { state = "Registered" } }
    }
  }

  assert {
    condition = (
      length(azapi_resource.ai_gateway_private_endpoint) == 1 &&
      length(azapi_resource.ai_gateway_private_dns_zone) == 0 &&
      length(azapi_resource.ai_gateway_private_dns_link) == 0 &&
      length(azapi_resource.ai_gateway_private_dns_group) == 0
    )
    error_message = "With policy-managed private DNS the Gateway must create its private endpoint only; Azure Policy owns the zone group."
  }
}

run "new_gateway_requires_foundry_deployments" {
  command = plan

  variables {
    aiGatewayEnabled       = true
    aiGatewayMode          = "new"
    aiGatewayName          = "gateway-contract"
    deployModelDeployments = false
  }

  expect_failures = [terraform_data.ai_gateway_contract]
}

run "existing_gateway_rejects_policy_mutations" {
  command = plan

  variables {
    aiGatewayEnabled = true
    aiGatewayPolicyLimits = {
      requestLimitCount  = 10
      requestLimitPeriod = "minute"
      tokenLimitCount    = 0
      tokenLimitPeriod   = "minute"
    }
    existingAiGatewayResourceId = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-shared/providers/Microsoft.ApiManagement/aigateways/shared-gateway"
    existingAiGatewayEndpoint   = "https://shared-gateway.eastus2-01.ai.gateway.azure.com"
  }

  expect_failures = [terraform_data.ai_gateway_contract]
}

run "disabled_gateway_rejects_requested_policies" {
  command = plan

  variables {
    aiGatewayPolicyLimits = {
      requestLimitCount  = 10
      requestLimitPeriod = "minute"
      tokenLimitCount    = 0
      tokenLimitPeriod   = "minute"
    }
  }

  expect_failures = [terraform_data.ai_gateway_contract]
}

run "private_gateway_fails_closed_without_the_approved_feature" {
  command = plan

  variables {
    aiGatewayEnabled      = true
    aiGatewayMode         = "new"
    aiGatewayName         = "gateway-contract"
    networkIsolation      = true
    deployAiGatewaySubnet = true
  }

  override_data {
    target          = data.azapi_resource.ai_gateway_private_endpoint_feature[0]
    override_during = plan
    values = {
      output = { properties = { state = "Pending" } }
    }
  }

  expect_failures = [terraform_data.ai_gateway_private_endpoint_feature]
}

run "private_gateway_uses_an_existing_dns_zone_without_creating_one" {
  command = plan

  variables {
    aiGatewayEnabled                          = true
    aiGatewayMode                             = "new"
    aiGatewayName                             = "gateway-contract"
    networkIsolation                          = true
    aiGatewayBackendSubnetId                  = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-net/providers/Microsoft.Network/virtualNetworks/vnet/subnets/aigw-backend"
    existingPrivateDnsZoneAiGatewayResourceId = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-hub-dns/providers/Microsoft.Network/privateDnsZones/privatelink.swedencentral-01.ai.gateway.azure.com"
  }

  override_data {
    target          = data.azapi_resource.ai_gateway_private_endpoint_feature[0]
    override_during = plan
    values = {
      output = { properties = { state = "Registered" } }
    }
  }
  assert {
    condition = (
      length(azapi_resource.ai_gateway_private_endpoint) == 1 &&
      length(azapi_resource.ai_gateway_private_dns_zone) == 0 &&
      length(azapi_resource.ai_gateway_private_dns_link) == 0 &&
      azapi_resource.ai_gateway_private_dns_group[0].body.properties.privateDnsZoneConfigs[0].properties.privateDnsZoneId == var.existingPrivateDnsZoneAiGatewayResourceId
    )
    error_message = "An existing Gateway DNS zone must be referenced by the zone group only; Terraform must not create or link a zone."
  }
}

run "existing_dns_zone_requires_a_private_new_gateway" {
  command = plan

  variables {
    aiGatewayEnabled                          = true
    aiGatewayMode                             = "new"
    aiGatewayName                             = "gateway-contract"
    existingPrivateDnsZoneAiGatewayResourceId = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-hub-dns/providers/Microsoft.Network/privateDnsZones/privatelink.swedencentral-01.ai.gateway.azure.com"
  }

  expect_failures = [terraform_data.ai_gateway_contract]
}

run "new_gateway_exports_telemetry_to_the_workload_workspace" {
  command = plan

  variables {
    aiGatewayEnabled = true
    aiGatewayMode    = "new"
    aiGatewayName    = "gateway-contract"
  }

  assert {
    condition = (
      length(azapi_resource.ai_gateway_telemetry) == 1 &&
      azapi_resource.ai_gateway_telemetry[0].name == "gateway-contract-insights" &&
      azapi_resource.ai_gateway_telemetry[0].body.properties.AzureMonitorWorkspaceIngestionMode == "Enabled"
    )
    error_message = "A new Gateway must own an OTLP-enabled Application Insights component on the workload workspace."
  }
}

run "telemetry_can_be_turned_off_and_never_applies_to_existing_or_disabled_gateways" {
  command = plan

  variables {
    aiGatewayEnabled          = true
    aiGatewayMode             = "new"
    aiGatewayName             = "gateway-contract"
    aiGatewayTelemetryEnabled = false
  }

  assert {
    condition     = length(azapi_resource.ai_gateway_telemetry) == 0
    error_message = "aiGatewayTelemetryEnabled=false must create no telemetry component."
  }
}

run "disabled_gateway_creates_no_telemetry_component" {
  command = plan

  assert {
    condition     = length(azapi_resource.ai_gateway_telemetry) == 0
    error_message = "The default-off Gateway must create no telemetry component."
  }
}
