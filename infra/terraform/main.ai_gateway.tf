# Native Azure AI Gateway (issue #1023, ADR-0050). New mode creates one
# workload-owned Gateway with its Foundry provider, models and aliases.
# Existing mode references an administrator-owned Gateway read-only. Under
# network isolation a new Gateway disables public access and owns its private
# endpoint, its DNS zone group and, unless an existing zone is supplied or Azure
# Policy manages private DNS, its private DNS zone and VNet link.
locals {
  ai_gateway_chat_deployment_candidates = [
    for deployment in local.services_gateway_model_deployments : deployment
    if contains(["CHAT_DEPLOYMENT_NAME", "GPT_MODEL"], deployment.canonical_name)
  ]
  ai_gateway_embedding_deployment_candidates = [
    for deployment in local.services_gateway_model_deployments : deployment
    if contains(["EMBEDDING_DEPLOYMENT_NAME", "EMBEDDING_MODEL"], deployment.canonical_name)
  ]
  ai_gateway_chat_deployment      = try(one(local.ai_gateway_chat_deployment_candidates), null)
  ai_gateway_embedding_deployment = try(one(local.ai_gateway_embedding_deployment_candidates), null)
  ai_gateway_backend_subnet_id = var.aiGatewayBackendSubnetId != "" ? var.aiGatewayBackendSubnetId : (
    var.networkIsolation && var.deploySubnets && var.deployAiGatewaySubnet ? local.subnet_ids.aiGateway : ""
  )
  ai_gateway_new_ready = (
    var.aiGatewayEnabled &&
    var.aiGatewayMode == "new" &&
    (
      !var.networkIsolation ||
      var.aiGatewayBackendSubnetId != "" ||
      (var.deploySubnets && var.deployAiGatewaySubnet)
    ) &&
    var.deployAiFoundry &&
    var.deployModelDeployments &&
    local.ai_gateway_chat_deployment != null &&
    local.ai_gateway_embedding_deployment != null
  )
  # Only policy shapes verified against the deployed Gateway are offered.
  ai_gateway_policy_set = concat(
    var.aiGatewayPolicyLimits.requestLimitCount > 0 ? [{
      type       = "requestRateLimit"
      count      = var.aiGatewayPolicyLimits.requestLimitCount
      period     = var.aiGatewayPolicyLimits.requestLimitPeriod
      counterKey = ["identity"]
    }] : [],
    var.aiGatewayPolicyLimits.tokenLimitCount > 0 ? [{
      type       = "tokenLimit"
      count      = var.aiGatewayPolicyLimits.tokenLimitCount
      period     = var.aiGatewayPolicyLimits.tokenLimitPeriod
      counterKey = ["identity"]
    }] : [],
  )
  # Orchestrator and MCP identities call the Gateway (AI Gateway Models User).
  ai_gateway_private           = local.ai_gateway_new_ready && var.networkIsolation
  ai_gateway_private_dns_byo   = var.existingPrivateDnsZoneAiGatewayResourceId != ""
  ai_gateway_private_dns_zone  = local.ai_gateway_private && !local.ai_gateway_private_dns_byo && !var.policyManagedPrivateDns
  ai_gateway_private_dns_group = local.ai_gateway_private && !var.policyManagedPrivateDns
  # Telemetry goes to the workload Log Analytics workspace through a Gateway-owned
  # OTLP component; the shared lifecycle connects the exporter after apply.
  ai_gateway_telemetry = local.ai_gateway_new_ready && var.aiGatewayTelemetryEnabled && local.effective_observability.has_law
  ai_gateway_caller_principals = local.ai_gateway_new_ready ? {
    for service in ["orchestrator", "mcp"] : service => local.compute_context.app_identities[service].principal_id
    if contains(keys(local.compute_context.app_identities), service)
  } : {}
}

resource "terraform_data" "ai_gateway_contract" {
  input = var.aiGatewayEnabled

  lifecycle {
    precondition {
      condition = !var.aiGatewayEnabled || (
        local.ai_gateway_chat_deployment != null &&
        local.ai_gateway_embedding_deployment != null
      )
      error_message = "AI Gateway routing requires exactly one declared chat and one embedding deployment alias, even when deployModelDeployments=false."
    }
    precondition {
      condition = var.existingPrivateDnsZoneAiGatewayResourceId == "" || (
        var.aiGatewayEnabled && var.aiGatewayMode == "new" && var.networkIsolation && !var.policyManagedPrivateDns
      )
      error_message = "existingPrivateDnsZoneAiGatewayResourceId applies only to a new Gateway with networkIsolation=true and policyManagedPrivateDns=false; existing Gateways keep their owner-managed private access."
    }
    precondition {
      condition     = !var.aiGatewayEnabled || var.aiGatewayMode != "new" || !var.networkIsolation || local.ai_gateway_backend_subnet_id != ""
      error_message = "A private new AI Gateway requires a validated external backend subnet or the selected managed aiGatewaySubnet."
    }
    precondition {
      condition = !var.aiGatewayEnabled || var.aiGatewayMode != "new" || (
        var.deployAiFoundry &&
        var.deployModelDeployments &&
        local.ai_gateway_chat_deployment != null &&
        local.ai_gateway_embedding_deployment != null
      )
      error_message = "New AI Gateway mode requires deployAiFoundry=true, deployModelDeployments=true, and exactly one chat plus one embedding deployment with supported canonical names."
    }
    precondition {
      condition = (
        var.aiGatewayPolicyLimits.requestLimitCount == 0 &&
        var.aiGatewayPolicyLimits.tokenLimitCount == 0
      ) || (var.aiGatewayEnabled && var.aiGatewayMode == "new")
      error_message = "Configured AI Gateway limits require aiGatewayEnabled=true and aiGatewayMode=new; existing Gateways remain read-only."
    }
    precondition {
      condition     = !var.aiGatewayEnabled || var.appRuntimeConfigurationMode == "appConfig"
      error_message = "AI Gateway routing publishes its endpoint through App Configuration and requires appRuntimeConfigurationMode=appConfig."
    }
    precondition {
      condition     = var.aiGatewayBackendSubnetId == "" || (var.aiGatewayEnabled && var.aiGatewayMode == "new")
      error_message = "aiGatewayBackendSubnetId applies only to an enabled new-mode Gateway; existing Gateways remain read-only."
    }
  }
}

# The only resources Terraform destroys on disable: the state-owned Gateway and
# its own child configuration. Existing Gateways are never imported.
resource "azapi_resource" "ai_gateway" {
  count     = local.ai_gateway_new_ready ? 1 : 0
  type      = "Microsoft.ApiManagement/aigateways@2026-11-01"
  parent_id = local.services_foundry_rg_id
  name      = var.aiGatewayName
  location  = local.effective_locations.main
  tags      = local.tags

  schema_validation_enabled = false

  identity {
    type = "SystemAssigned"
  }

  body = {
    properties = merge(
      { publicNetworkAccess = local.ai_gateway_private ? "Disabled" : "Enabled" },
      local.ai_gateway_backend_subnet_id == "" ? {} : { backend = { subnet = { id = local.ai_gateway_backend_subnet_id } } },
    )
  }
  response_export_values = ["properties.frontend.defaultHostname"]
  depends_on             = [terraform_data.ai_gateway_private_endpoint_feature]
}

# Role assignments are created with PUT-only actions (ADR-0050), so disabling
# the Gateway never deletes them. Azure removes the workspace-scoped caller
# grants together with the Gateway; the Foundry-scoped backend grant can remain
# for the deleted Gateway identity and requires operator cleanup.
resource "azapi_resource_action" "ai_gateway_foundry_user" {
  count       = local.ai_gateway_new_ready ? 1 : 0
  type        = "Microsoft.Authorization/roleAssignments@2022-04-01"
  resource_id = "${local.foundry_context.account_id}/providers/Microsoft.Authorization/roleAssignments/${uuidv5("url", "${local.foundry_context.account_id}/${azapi_resource.ai_gateway[0].id}/${local.identity_roles.AzureAIUser.guid}")}"
  method      = "PUT"
  when        = "apply"
  body = {
    properties = {
      roleDefinitionId = "/subscriptions/${split("/", local.foundry_context.account_id)[2]}/providers/Microsoft.Authorization/roleDefinitions/${local.identity_roles.AzureAIUser.guid}"
      principalId      = azapi_resource.ai_gateway[0].identity[0].principal_id
      principalType    = "ServicePrincipal"
    }
  }
}

resource "azapi_resource_action" "ai_gateway_models_user" {
  for_each    = local.ai_gateway_caller_principals
  type        = "Microsoft.Authorization/roleAssignments@2022-04-01"
  resource_id = "${azapi_resource.ai_gateway[0].id}/workspaces/default/providers/Microsoft.Authorization/roleAssignments/${uuidv5("url", "${azapi_resource.ai_gateway[0].id}/workspaces/default/${each.value}/${local.identity_roles.AiGatewayModelsUser.guid}")}"
  method      = "PUT"
  when        = "apply"
  body = {
    properties = {
      roleDefinitionId = "/subscriptions/${var.subscriptionId}/providers/Microsoft.Authorization/roleDefinitions/${local.identity_roles.AiGatewayModelsUser.guid}"
      principalId      = each.value
      principalType    = "ServicePrincipal"
    }
  }
}

locals {
  ai_gateway_workspace_id = (
    local.ai_gateway_new_ready
    ? "${azapi_resource.ai_gateway[0].id}/workspaces/default"
    : ""
  )
}

resource "azapi_resource" "ai_gateway_provider" {
  count     = local.ai_gateway_new_ready ? 1 : 0
  type      = "Microsoft.ApiManagement/aigateways/workspaces/modelProviders@2026-11-01"
  name      = "foundry-models"
  parent_id = local.ai_gateway_workspace_id

  body = {
    properties = {
      modelProviderType = "Foundry"
      displayName       = "Foundry models"
      description       = "Managed-identity Foundry provider for Agent Landing Zone model deployments."
      foundry = {
        endpoint = {
          url = "${trimsuffix(local.foundry_context.account_endpoint, "/")}/"
        }
        resourceIds = [local.foundry_context.account_id]
      }
      authentication = {
        managedIdentity = {
          resource = "https://cognitiveservices.azure.com/"
        }
      }
    }
  }

  schema_validation_enabled = false
  depends_on                = [azapi_resource_action.ai_gateway_foundry_user]
}

resource "azapi_resource" "ai_gateway_chat_model" {
  count     = local.ai_gateway_new_ready ? 1 : 0
  type      = "Microsoft.ApiManagement/aigateways/workspaces/modelProviders/models@2026-11-01"
  name      = local.ai_gateway_chat_deployment.name
  parent_id = azapi_resource.ai_gateway_provider[0].id

  body = {
    properties = {
      displayName = local.ai_gateway_chat_deployment.name
      description = "Foundry chat deployment published through AI Gateway."
      supportedEndpoints = [
        "/openai/v1/chat/completions",
        "/openai/v1/responses",
      ]
      deployment = {
        resourceId   = "${local.foundry_context.account_id}/deployments/${local.ai_gateway_chat_deployment.name}"
        modelName    = local.ai_gateway_chat_deployment.model.name
        modelVersion = local.ai_gateway_chat_deployment.model.version
      }
    }
  }

  schema_validation_enabled = false
  depends_on                = [azapi_resource.model_deployment]
}

resource "azapi_resource" "ai_gateway_embedding_model" {
  count     = local.ai_gateway_new_ready ? 1 : 0
  type      = "Microsoft.ApiManagement/aigateways/workspaces/modelProviders/models@2026-11-01"
  name      = local.ai_gateway_embedding_deployment.name
  parent_id = azapi_resource.ai_gateway_provider[0].id

  body = {
    properties = {
      displayName = local.ai_gateway_embedding_deployment.name
      description = "Foundry embedding deployment published through AI Gateway."
      supportedEndpoints = [
        "/openai/v1/embeddings",
      ]
      deployment = {
        resourceId   = "${local.foundry_context.account_id}/deployments/${local.ai_gateway_embedding_deployment.name}"
        modelName    = local.ai_gateway_embedding_deployment.model.name
        modelVersion = local.ai_gateway_embedding_deployment.model.version
      }
    }
  }

  schema_validation_enabled = false
  depends_on                = [azapi_resource.model_deployment]
}

resource "azapi_resource" "ai_gateway_chat_alias" {
  count     = local.ai_gateway_new_ready ? 1 : 0
  type      = "Microsoft.ApiManagement/aigateways/workspaces/aliases@2026-11-01"
  name      = local.ai_gateway_chat_deployment.name
  parent_id = local.ai_gateway_workspace_id

  body = {
    properties = {
      backendModels = [
        { resourceId = azapi_resource.ai_gateway_chat_model[0].id },
      ]
      policies = local.ai_gateway_policy_set
    }
  }

  schema_validation_enabled = false
}

resource "azapi_resource" "ai_gateway_embedding_alias" {
  count     = local.ai_gateway_new_ready ? 1 : 0
  type      = "Microsoft.ApiManagement/aigateways/workspaces/aliases@2026-11-01"
  name      = local.ai_gateway_embedding_deployment.name
  parent_id = local.ai_gateway_workspace_id

  body = {
    properties = {
      backendModels = [
        { resourceId = azapi_resource.ai_gateway_embedding_model[0].id },
      ]
      policies = local.ai_gateway_policy_set
    }
  }

  schema_validation_enabled = false
}

# Private ingress (networkIsolation=true). These Gateway-owned resources sit
# beside the Gateway in the Foundry resource group and are destroyed with
# it; the private-endpoint subnet and VNet are referenced, never changed.
# Gateway private endpoints are a preview gated by an approved subscription
# feature. Terraform never registers it and never falls back to public access.
data "azapi_resource" "ai_gateway_private_endpoint_feature" {
  count                  = local.ai_gateway_private ? 1 : 0
  type                   = "Microsoft.Features/featureProviders/subscriptionFeatureRegistrations@2021-07-01"
  resource_id            = "/subscriptions/${var.subscriptionId}/providers/Microsoft.Features/featureProviders/Microsoft.Network/subscriptionFeatureRegistrations/AllowPrivateEndpoints"
  response_export_values = ["properties.state"]
}

resource "terraform_data" "ai_gateway_private_endpoint_feature" {
  count = local.ai_gateway_private ? 1 : 0
  input = try(data.azapi_resource.ai_gateway_private_endpoint_feature[0].output.properties.state, "NotRegistered")

  lifecycle {
    precondition {
      condition     = try(data.azapi_resource.ai_gateway_private_endpoint_feature[0].output.properties.state, "NotRegistered") == "Registered"
      error_message = "A private AI Gateway requires the Microsoft.Network/AllowPrivateEndpoints feature to be Registered on the subscription. Request AI Gateway private endpoint preview access; Terraform does not register it or fall back to public access."
    }
  }
}

data "azapi_resource" "ai_gateway_private_link" {
  count                  = local.ai_gateway_private ? 1 : 0
  type                   = "Microsoft.ApiManagement/aigateways/privateLinkResources@2026-11-01"
  parent_id              = azapi_resource.ai_gateway[0].id
  name                   = "Gateway"
  response_export_values = ["properties.requiredZoneNames"]
}

resource "terraform_data" "ai_gateway_private_dns_contract" {
  count = local.ai_gateway_private ? 1 : 0
  input = lower(one(data.azapi_resource.ai_gateway_private_link[0].output.properties.requiredZoneNames))

  lifecycle {
    postcondition {
      condition     = can(regex("^privatelink\\.[a-z0-9-]+\\.ai\\.gateway\\.azure\\.com$", self.output))
      error_message = "The AI Gateway must return exactly one privatelink.<cluster>.ai.gateway.azure.com private DNS zone."
    }
    postcondition {
      condition     = !local.ai_gateway_private_dns_byo || lower(element(split("/", var.existingPrivateDnsZoneAiGatewayResourceId), length(split("/", var.existingPrivateDnsZoneAiGatewayResourceId)) - 1)) == self.output
      error_message = "existingPrivateDnsZoneAiGatewayResourceId must be the private DNS zone required by the AI Gateway (requiredZoneNames)."
    }
  }
}

resource "azapi_resource" "ai_gateway_private_endpoint" {
  count     = local.ai_gateway_private ? 1 : 0
  type      = "Microsoft.Network/privateEndpoints@2024-07-01"
  parent_id = local.services_foundry_rg_id
  name      = "pe-${var.aiGatewayName}"
  location  = local.effective_locations.main
  tags      = local.tags
  body = {
    properties = {
      customNetworkInterfaceName = "nic-pe-${var.aiGatewayName}"
      subnet                     = { id = local.subnet_ids["pe"] }
      privateLinkServiceConnections = [{
        name = "aiGatewayConnection"
        properties = {
          privateLinkServiceId = azapi_resource.ai_gateway[0].id
          groupIds             = ["Gateway"]
        }
      }]
    }
  }
  locks = [local.network_vnet_id]
  retry = {
    error_message_regex = ["AnotherOperationInProgress", "ReferencedResourceNotProvisioned", "InternalServerError"]
  }
  depends_on = [terraform_data.ai_gateway_private_endpoint_feature]
}

resource "azapi_resource" "ai_gateway_private_dns_zone" {
  count     = local.ai_gateway_private_dns_zone ? 1 : 0
  type      = "Microsoft.Network/privateDnsZones@2024-06-01"
  parent_id = local.services_foundry_rg_id
  name      = terraform_data.ai_gateway_private_dns_contract[0].output
  location  = "global"
  tags      = local.tags
  body      = {}
}

resource "azapi_resource" "ai_gateway_private_dns_link" {
  count     = local.ai_gateway_private_dns_zone ? 1 : 0
  type      = "Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01"
  parent_id = azapi_resource.ai_gateway_private_dns_zone[0].id
  name      = "${var.aiGatewayName}-aigw-link"
  location  = "global"
  tags      = local.tags
  body = {
    properties = {
      registrationEnabled = false
      virtualNetwork      = { id = local.network_vnet_id }
    }
  }
}

resource "azapi_resource" "ai_gateway_private_dns_group" {
  count     = local.ai_gateway_private_dns_group ? 1 : 0
  type      = "Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-07-01"
  parent_id = azapi_resource.ai_gateway_private_endpoint[0].id
  name      = "aiGatewayDnsZoneGroup"
  body = {
    properties = {
      privateDnsZoneConfigs = [{
        name = "gateway"
        properties = {
          privateDnsZoneId = local.ai_gateway_private_dns_byo ? var.existingPrivateDnsZoneAiGatewayResourceId : azapi_resource.ai_gateway_private_dns_zone[0].id
        }
      }]
    }
  }
  locks = [local.network_vnet_id]
  # An existing zone is linked only after it matches the Gateway cluster zone.
  depends_on = [terraform_data.ai_gateway_private_dns_contract]
}

# Gateway-owned Application Insights component with OTLP ingestion. Azure then
# creates the OTLP endpoints and their Data Collection Rule in a managed resource
# group. azurerm cannot set AzureMonitorWorkspaceIngestionMode, so azapi sends it.
resource "azapi_resource" "ai_gateway_telemetry" {
  count     = local.ai_gateway_telemetry ? 1 : 0
  type      = "Microsoft.Insights/components@2020-02-02"
  parent_id = local.services_foundry_rg_id
  name      = "${var.aiGatewayName}-insights"
  location  = local.effective_locations.main
  tags      = local.tags
  body = {
    kind = "web"
    properties = {
      Application_Type                   = "web"
      WorkspaceResourceId                = local.effective_observability.law_id
      AzureMonitorWorkspaceIngestionMode = "Enabled"
    }
  }
  schema_validation_enabled = false
}
