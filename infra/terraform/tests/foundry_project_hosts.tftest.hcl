# Offline provider mocks only.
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
  mock_data "azapi_resource" {
    defaults = { exists = false, output = null }
  }
  mock_data "azapi_resource_list" {
    defaults = { output = { value = [] } }
  }
}
mock_provider "random" {}
mock_provider "modtm" {}
mock_provider "time" {}

variables {
  subscriptionId    = "00000000-0000-0000-0000-000000000001"
  tenantId          = "00000000-0000-0000-0000-000000000002"
  principalId       = "00000000-0000-0000-0000-000000000003"
  environmentName   = "contract"
  resourceGroupName = "rg-contract"
  location          = "swedencentral"
  additionalAiFoundryProjects = [
    { name = "sales" },
    { name = "research" }
  ]
}

run "agent_service_project_hosts" {
  command = plan
  variables {
    deployAAfAgentSvc = true
  }
  assert {
    condition = (
      length(azapi_resource.additional_project_cosmos_connection) == 2 &&
      length(azapi_resource.additional_project_storage_connection) == 2 &&
      length(azapi_resource.additional_project_search_connection) == 2 &&
      length(azapi_resource.additional_project_capability_host) == 2 &&
      length(azapi_resource.account_capability_host) == 1
    )
    error_message = "Each additional project must have three connections and a host, with one account host."
  }
  assert {
    condition = alltrue([
      for key, host in azapi_resource.additional_project_capability_host :
      length(host.body.properties.threadStorageConnections) == 1 &&
      host.body.properties.threadStorageConnections[0] == azapi_resource.additional_project_cosmos_connection[key].name &&
      length(host.body.properties.storageConnections) == 1 &&
      host.body.properties.storageConnections[0] == azapi_resource.additional_project_storage_connection[key].name &&
      length(host.body.properties.vectorStoreConnections) == 1 &&
      host.body.properties.vectorStoreConnections[0] == azapi_resource.additional_project_search_connection[key].name &&
      host.locks == local.foundry_account_locks &&
      tolist(host.retry.error_message_regex) == tolist(local.foundry_conflict_retry.error_message_regex)
    ])
    error_message = "Every project host must reference the shared-resource connections and account lock."
  }
  assert {
    condition = (
      length(azurerm_role_assignment.additional_foundry_control) == 8 &&
      length(azurerm_role_assignment.additional_foundry_workspace_storage) == 2 &&
      length(azapi_resource.additional_foundry_memory) == 2
    )
    error_message = "Each additional project identity must receive the six platform grants."
  }
  assert {
    condition = alltrue([
      for resource in concat(
        values(azapi_resource.additional_foundry_projects),
        values(azapi_resource.additional_project_cosmos_connection),
        values(azapi_resource.additional_project_storage_connection),
        values(azapi_resource.additional_project_search_connection)
      ) :
      resource.locks == local.foundry_account_locks &&
      tolist(resource.retry.error_message_regex) == tolist(local.foundry_conflict_retry.error_message_regex)
    ])
    error_message = "Additional projects and their connections must use the Foundry account lock and conflict retry policy."
  }
}

run "agent_subnet_uses_service_managed_account_host" {
  command = plan
  variables {
    deployAAfAgentSvc     = true
    networkIsolation      = true
    deployAiFoundrySubnet = true
  }
  assert {
    condition = (
      length(azapi_resource.account_capability_host) == 0 &&
      length(azapi_resource.additional_project_capability_host) == 2
    )
    error_message = "Agent subnet injection must keep project hosts but not create an account host."
  }
}

run "agent_service_grants_use_project_and_shared_resource_scopes" {
  command = plan
  variables {
    deployAAfAgentSvc                  = true
    aiFoundryStorageAccountResourceId  = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.Storage/storageAccounts/sharedstorage"
    aiSearchResourceId                 = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.Search/searchServices/sharedsearch"
    aiFoundryCosmosDBAccountResourceId = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.DocumentDB/databaseAccounts/sharedcosmos"
  }
  override_data {
    target = data.azapi_resource.foundry_existing_dependency["storage"]
    values = {
      id     = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.Storage/storageAccounts/sharedstorage"
      output = { properties = { primaryEndpoints = { blob = "https://sharedstorage.blob.core.windows.net/" } } }
    }
  }
  override_data {
    target = data.azapi_resource.foundry_existing_dependency["cosmos"]
    values = {
      id     = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.DocumentDB/databaseAccounts/sharedcosmos"
      output = { properties = { documentEndpoint = "https://sharedcosmos.documents.azure.com/" } }
    }
  }
  override_data {
    target = data.azapi_resource.foundry_existing_dependency["search"]
    values = {
      id     = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.Search/searchServices/sharedsearch"
      output = { name = "sharedsearch", location = "swedencentral" }
    }
  }
  override_resource {
    target          = azapi_resource.additional_foundry_projects["sales"]
    override_during = plan
    values = {
      id       = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/test-account/projects/sales"
      identity = { principal_id = "00000000-0000-0000-0000-000000000011", tenant_id = "00000000-0000-0000-0000-000000000002" }
      output   = { properties = { internalId = "00112233445566778899aabbccddeeff" } }
    }
  }
  override_resource {
    target          = azapi_resource.additional_foundry_projects["research"]
    override_during = plan
    values = {
      id       = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/test-account/projects/research"
      identity = { principal_id = "00000000-0000-0000-0000-000000000012", tenant_id = "00000000-0000-0000-0000-000000000002" }
      output   = { properties = { internalId = "00112233445566778899aabbccddeeee" } }
    }
  }
  assert {
    condition = alltrue([
      for key, grant in azurerm_role_assignment.additional_foundry_control :
      grant.scope == {
        search_index = var.aiSearchResourceId
        search       = var.aiSearchResourceId
        cosmos       = var.aiFoundryCosmosDBAccountResourceId
        storage      = var.aiFoundryStorageAccountResourceId
      }[split(":", key)[1]] &&
      grant.role_definition_id == format("/subscriptions/00000000-0000-0000-0000-000000000001/providers/Microsoft.Authorization/roleDefinitions/%s", {
        search_index = "8ebe5a00-799e-43f5-93ac-243d3dce84a7"
        search       = "7ca78c08-252a-4471-8644-bb5ff32d4ba0"
        cosmos       = "230815da-be43-4aae-9cb4-875f7bd000aa"
        storage      = "ba92f5b4-2d11-453d-a403-e96b0029c9fe"
      }[split(":", key)[1]]) &&
      grant.principal_id == azapi_resource.additional_foundry_projects[split(":", key)[0]].identity[0].principal_id
    ])
    error_message = "Platform roles must be assigned to each project identity at the corresponding shared resource."
  }
  assert {
    condition = alltrue([
      for key, grant in azurerm_role_assignment.additional_foundry_workspace_storage :
      grant.scope == var.aiFoundryStorageAccountResourceId &&
      grant.principal_id == azapi_resource.additional_foundry_projects[key].identity[0].principal_id &&
      grant.condition_version == "2.0" &&
      strcontains(grant.condition, local.additional_foundry_workspace_ids[key]) &&
      strcontains(grant.condition, "*-azureml-agent")
      ]) && alltrue([
      for key, grant in azapi_resource.additional_foundry_memory :
      grant.parent_id == var.aiFoundryCosmosDBAccountResourceId &&
      grant.body.properties.principalId == azapi_resource.additional_foundry_projects[key].identity[0].principal_id &&
      grant.body.properties.scope == "${var.aiFoundryCosmosDBAccountResourceId}/dbs/enterprise_memory"
    ])
    error_message = "Data-plane grants must use the project identity and the intended shared Storage and Cosmos scopes."
  }
}

run "agent_service_disabled" {
  command = plan
  variables {
    deployAAfAgentSvc = false
  }
  assert {
    condition = (
      length(azapi_resource.additional_foundry_projects) == 2 &&
      length(azapi_resource.additional_project_capability_host) == 0 &&
      length(azurerm_role_assignment.additional_foundry_control) == 0
    )
    error_message = "Agent Service disabled must still provision projects, without their hosts or service grants."
  }
}
