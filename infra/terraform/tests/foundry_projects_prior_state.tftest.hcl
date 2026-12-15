# The provider is mocked for every run. No Azure resource is created or deleted.
mock_provider "azapi" {
  mock_data "azapi_resource" {
    defaults = { exists = false, output = null }
  }
  mock_data "azapi_resource_list" {
    defaults = { output = { value = [] } }
  }
  mock_resource "azapi_resource" {
    defaults = {
      id     = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/test-account/projects/sales"
      output = { properties = { internalId = "00000000000000000000000000000001", endpoints = {} } }
    }
  }
}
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
mock_provider "random" {}
mock_provider "modtm" {}
mock_provider "time" {}

run "create_mock_prior_state" {
  command   = apply
  state_key = "retention"
  module {
    source = "./tests/fixtures/foundry-prior-state"
  }
}

run "omission_preserves_prior_state" {
  command   = plan
  state_key = "retention"
  variables {
    subscriptionId              = "00000000-0000-0000-0000-000000000001"
    tenantId                    = "00000000-0000-0000-0000-000000000002"
    principalId                 = "00000000-0000-0000-0000-000000000003"
    environmentName             = "contract"
    resourceGroupName           = "rg-contract"
    location                    = "swedencentral"
    aiFoundryAccountName        = "test-account"
    aiFoundryProjectName        = "primary"
    deployAAfAgentSvc           = false
    additionalAiFoundryProjects = []
  }
  override_data {
    target = data.azapi_resource.additional_foundry_parent[0]
    values = { exists = true, output = { properties = { provisioningState = "Succeeded" } } }
  }
  override_data {
    target = data.azapi_resource_list.additional_foundry_inventory[0]
    values = {
      output = {
        value = [{
          name       = "sales"
          id         = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/test-account/projects/sales"
          tags       = { "agent-lz-managed" = "additional-foundry-project" }
          properties = { provisioningState = "Succeeded", displayName = "Sales", description = "Sales project" }
        }]
      }
    }
  }
  assert {
    condition     = contains(keys(azapi_resource.additional_foundry_projects), "sales")
    error_message = "The existing project must remain managed after it is omitted."
  }
}

run "omission_retains_agent_service_dependencies" {
  command   = plan
  state_key = "retention"
  variables {
    subscriptionId       = "00000000-0000-0000-0000-000000000001"
    tenantId             = "00000000-0000-0000-0000-000000000002"
    principalId          = "00000000-0000-0000-0000-000000000003"
    environmentName      = "contract"
    resourceGroupName    = "rg-contract"
    location             = "swedencentral"
    aiFoundryAccountName = "test-account"
    aiFoundryProjectName = "primary"
    deployAAfAgentSvc    = true
  }
  override_data {
    target = data.azapi_resource.additional_foundry_parent[0]
    values = { exists = true, output = { properties = { provisioningState = "Succeeded" } } }
  }
  override_data {
    target = data.azapi_resource_list.additional_foundry_inventory[0]
    values = {
      output = {
        value = [{
          name       = "sales"
          id         = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/test-account/projects/sales"
          tags       = { "agent-lz-managed" = "additional-foundry-project" }
          properties = { provisioningState = "Succeeded", displayName = "Sales", description = "Sales project" }
        }]
      }
    }
  }
  assert {
    condition = (
      length(azapi_resource.additional_project_cosmos_connection) == 1 &&
      length(azapi_resource.additional_project_storage_connection) == 1 &&
      length(azapi_resource.additional_project_search_connection) == 1 &&
      length(azapi_resource.additional_project_capability_host) == 1 &&
      length(azurerm_role_assignment.additional_foundry_control) == 4 &&
      length(azurerm_role_assignment.additional_foundry_workspace_storage) == 1 &&
      length(azapi_resource.additional_foundry_memory) == 1
    )
    error_message = "The retained project must remain in the Agent Service connections, host and platform grant plans."
  }
}

run "incomplete_inventory_fails_with_prior_state" {
  command   = plan
  state_key = "retention"
  variables {
    subscriptionId       = "00000000-0000-0000-0000-000000000001"
    tenantId             = "00000000-0000-0000-0000-000000000002"
    principalId          = "00000000-0000-0000-0000-000000000003"
    environmentName      = "contract"
    resourceGroupName    = "rg-contract"
    location             = "swedencentral"
    aiFoundryAccountName = "test-account"
    aiFoundryProjectName = "primary"
    deployAAfAgentSvc    = false
  }
  override_data {
    target = data.azapi_resource.additional_foundry_parent[0]
    values = { exists = true, output = { properties = { provisioningState = "Succeeded" } } }
  }
  override_data {
    target = data.azapi_resource_list.additional_foundry_inventory[0]
    values = { output = { value = null } }
  }
  expect_failures = [terraform_data.additional_foundry_inventory_contract]
}

run "invalid_input_fails_with_prior_state" {
  command   = plan
  state_key = "retention"
  variables {
    subscriptionId              = "00000000-0000-0000-0000-000000000001"
    tenantId                    = "00000000-0000-0000-0000-000000000002"
    principalId                 = "00000000-0000-0000-0000-000000000003"
    environmentName             = "contract"
    resourceGroupName           = "rg-contract"
    location                    = "swedencentral"
    aiFoundryAccountName        = "test-account"
    aiFoundryProjectName        = "primary"
    deployAAfAgentSvc           = false
    additionalAiFoundryProjects = [{ name = "sales", unexpected = "value" }]
  }
  expect_failures = [var.additionalAiFoundryProjects]
}

run "cleanup_mock_state" {
  command   = apply
  state_key = "retention"
  module {
    source = "./tests/fixtures/foundry-prior-state"
  }
  variables {
    keep_project = false
  }
}
