locals {
  account_capability_host_override   = var.aiFoundryAccountCapabilityHostName == null ? "" : var.aiFoundryAccountCapabilityHostName
  project_capability_host_override   = var.aiFoundryProjectCapabilityHostName == null ? "" : var.aiFoundryProjectCapabilityHostName
  account_capability_host_enabled    = local.services_project && local.services_agent_service && !local.foundry_agent_network_injection
  project_capability_host_enabled    = local.services_project && local.services_agent_service
  capability_host_inventory_required = local.account_capability_host_enabled || local.project_capability_host_enabled
  account_capability_host_name       = local.account_capability_host_override != "" ? local.account_capability_host_override : "chagent${replace(local.resource_names.aiFoundryAccountName, "-", "")}"
  project_capability_host_name       = local.project_capability_host_override != "" ? local.project_capability_host_override : "chagent${replace(local.resource_names.aiFoundryProjectName, "-", "")}"
  # Resolve the selected IDs from native names, not managed resource outputs:
  # reads must not wait for an account/project update or create a graph cycle.
  capability_account_parent_id = "/subscriptions/${var.subscriptionId}/resourceGroups/${var.resourceGroupName}/providers/Microsoft.CognitiveServices/accounts/${local.resource_names.aiFoundryAccountName}"
  capability_project_parent_id = "${local.capability_account_parent_id}/projects/${local.resource_names.aiFoundryProjectName}"
}

data "azapi_resource" "capability_account_parent" {
  count                  = local.capability_host_inventory_required ? 1 : 0
  type                   = "Microsoft.CognitiveServices/accounts@2025-06-01"
  resource_id            = local.capability_account_parent_id
  ignore_not_found       = true
  response_export_values = ["properties.provisioningState"]
}

data "azapi_resource" "capability_project_parent" {
  count                  = local.project_capability_host_enabled ? 1 : 0
  type                   = "Microsoft.CognitiveServices/accounts/projects@2025-07-01-preview"
  resource_id            = local.capability_project_parent_id
  ignore_not_found       = true
  response_export_values = ["properties.provisioningState"]
}

data "azapi_resource_list" "account_capability_host_inventory" {
  count                  = local.account_capability_host_enabled ? (data.azapi_resource.capability_account_parent[0].exists ? 1 : 0) : 0
  type                   = "Microsoft.CognitiveServices/accounts/capabilityHosts@2025-07-01-preview"
  parent_id              = local.capability_account_parent_id
  response_export_values = ["value", "nextLink"]
}

data "azapi_resource_list" "project_capability_host_inventory" {
  count                  = local.project_capability_host_enabled ? (data.azapi_resource.capability_project_parent[0].exists ? 1 : 0) : 0
  type                   = "Microsoft.CognitiveServices/accounts/projects/capabilityHosts@2025-07-01-preview"
  parent_id              = local.capability_project_parent_id
  response_export_values = ["value", "nextLink"]
}

locals {
  account_capability_host_inventory_valid = !local.account_capability_host_enabled ? true : (
    !data.azapi_resource.capability_account_parent[0].exists ? true : try(
      data.azapi_resource.capability_account_parent[0].output.properties.provisioningState == "Succeeded" &&
      try(data.azapi_resource_list.account_capability_host_inventory[0].output.nextLink, null) == null &&
      can(tolist(data.azapi_resource_list.account_capability_host_inventory[0].output.value)) &&
      length(data.azapi_resource_list.account_capability_host_inventory[0].output.value) <= 1 &&
      alltrue([
        for host in data.azapi_resource_list.account_capability_host_inventory[0].output.value :
        host.name == local.account_capability_host_name &&
        lower(host.id) == lower("${local.capability_account_parent_id}/capabilityHosts/${host.name}") &&
        host.properties.provisioningState == "Succeeded"
      ]),
      false
    )
  )
  project_capability_host_inventory_valid = !local.project_capability_host_enabled ? true : try(
    (
      !data.azapi_resource.capability_account_parent[0].exists ? true :
      data.azapi_resource.capability_account_parent[0].output.properties.provisioningState == "Succeeded"
    ) &&
    (
      !data.azapi_resource.capability_project_parent[0].exists ? true :
      data.azapi_resource.capability_account_parent[0].exists &&
      data.azapi_resource.capability_project_parent[0].output.properties.provisioningState == "Succeeded" &&
      try(data.azapi_resource_list.project_capability_host_inventory[0].output.nextLink, null) == null &&
      can(tolist(data.azapi_resource_list.project_capability_host_inventory[0].output.value)) &&
      length(data.azapi_resource_list.project_capability_host_inventory[0].output.value) <= 1 &&
      alltrue([
        for host in data.azapi_resource_list.project_capability_host_inventory[0].output.value :
        host.name == local.project_capability_host_name &&
        lower(host.id) == lower("${local.capability_project_parent_id}/capabilityHosts/${host.name}") &&
        host.properties.provisioningState == "Succeeded"
      ])
    ),
    false
  )
  capability_host_intent = local.capability_host_inventory_required ? one(values(module.capability_host_creation_intent)).decision : {
    account = true
    project = true
  }
}

module "capability_host_creation_intent" {
  source = "./modules/capability-host-intent"
  # Unknown instance keys reject the plan, rather than deferring protection
  # until an apply that could already have destroyed the original host.
  for_each = local.capability_host_inventory_required ? toset([
    local.account_capability_host_inventory_valid && local.project_capability_host_inventory_valid ? "verified" : "rejected"
  ]) : toset([])
  decision = {
    account = local.account_capability_host_inventory_valid
    project = local.project_capability_host_inventory_valid
  }
}
