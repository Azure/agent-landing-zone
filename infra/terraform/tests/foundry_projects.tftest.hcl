# Offline provider mocks only. These tests do not create or delete Azure resources.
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
}

run "valid_project_definitions" {
  command = plan
  variables {
    additionalAiFoundryProjects = [
      { name = "sales-ops", displayName = "Sales Operations" },
      { name = "research" }
    ]
  }
  assert {
    condition     = length(azapi_resource.additional_foundry_projects) == 2
    error_message = "Two valid additional projects must be managed."
  }
}

run "valid_maximum_length_name" {
  command = plan
  variables {
    additionalAiFoundryProjects = [{ name = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }]
  }
  assert {
    condition     = length(azapi_resource.additional_foundry_projects) == 1
    error_message = "A 64-character project name must be accepted."
  }
}

run "configured_project_metadata" {
  command = plan
  variables {
    aiFoundryAccountName        = "test-account"
    deployAAfAgentSvc           = false
    additionalAiFoundryProjects = [{ name = "sales" }, { name = "research" }]
  }
  override_resource {
    target          = azapi_resource.additional_foundry_projects["sales"]
    override_during = plan
    values = {
      id       = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/test-account/projects/sales"
      identity = { principal_id = "00000000-0000-0000-0000-000000000011" }
    }
  }
  override_resource {
    target          = azapi_resource.additional_foundry_projects["research"]
    override_during = plan
    values = {
      id       = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/test-account/projects/research"
      identity = { principal_id = "00000000-0000-0000-0000-000000000012" }
    }
  }
  assert {
    condition = (
      length(output.DEPLOYMENT_METADATA.resources.foundryProject.additionalProjects) == 2 &&
      alltrue([
        for project in output.DEPLOYMENT_METADATA.resources.foundryProject.additionalProjects :
        toset(keys(project)) == toset(["name", "resourceId", "endpoint", "principalId"]) &&
        project.resourceId == "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/test-account/projects/${project.name}" &&
        project.endpoint == "https://test-account.services.ai.azure.com/api/projects/${project.name}" &&
        project.principalId == (project.name == "sales" ? "00000000-0000-0000-0000-000000000011" : "00000000-0000-0000-0000-000000000012")
      ])
    )
    error_message = "Deployment metadata must expose the current projects with their own resource IDs, endpoints and identities."
  }
}

run "omitted_owned_project_is_retained" {
  command = plan
  variables {
    additionalAiFoundryProjects = []
    aiFoundryAccountName        = "test-account"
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
    error_message = "An omitted owned project must stay in the managed resource set."
  }
  assert {
    condition     = length(output.DEPLOYMENT_METADATA.resources.foundryProject.additionalProjects) == 0
    error_message = "The output must include only the current configuration."
  }
}

run "account_qualified_inventory_name_is_retained" {
  command = plan
  variables {
    additionalAiFoundryProjects = []
    aiFoundryAccountName        = "test-account"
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
          name       = "test-account/sales"
          id         = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/test-account/projects/sales"
          tags       = { "agent-lz-managed" = "additional-foundry-project" }
          properties = { provisioningState = "Succeeded", displayName = "Sales", description = "Sales project" }
        }]
      }
    }
  }
  assert {
    condition     = contains(keys(azapi_resource.additional_foundry_projects), "sales")
    error_message = "Account-qualified project inventory names must retain their child project."
  }
}

run "unowned_project_collision" {
  command = plan
  variables {
    additionalAiFoundryProjects = [{ name = "sales" }]
    aiFoundryAccountName        = "test-account"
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
          tags       = {}
          properties = { provisioningState = "Succeeded" }
        }]
      }
    }
  }
  expect_failures = [terraform_data.additional_foundry_inventory_contract]
}

run "invalid_inventory" {
  command = plan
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

run "missing_inventory_response" {
  command = plan
  override_data {
    target = data.azapi_resource.additional_foundry_parent[0]
    values = { exists = true, output = { properties = { provisioningState = "Succeeded" } } }
  }
  override_data {
    target = data.azapi_resource_list.additional_foundry_inventory[0]
    values = { output = null }
  }
  expect_failures = [terraform_data.additional_foundry_inventory_contract]
}

run "foreign_qualified_inventory_is_rejected" {
  command = plan
  variables {
    aiFoundryAccountName = "test-account"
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
          name       = "other-account/sales"
          id         = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/test-account/projects/sales"
          properties = { provisioningState = "Succeeded" }
        }]
      }
    }
  }
  expect_failures = [terraform_data.additional_foundry_inventory_contract]
}

run "duplicate_qualified_inventory_is_rejected" {
  command = plan
  variables {
    aiFoundryAccountName = "test-account"
  }
  override_data {
    target = data.azapi_resource.additional_foundry_parent[0]
    values = { exists = true, output = { properties = { provisioningState = "Succeeded" } } }
  }
  override_data {
    target = data.azapi_resource_list.additional_foundry_inventory[0]
    values = {
      output = {
        value = [
          {
            name       = "sales"
            id         = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/test-account/projects/sales"
            properties = { provisioningState = "Succeeded" }
          },
          {
            name       = "test-account/SALES"
            id         = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/test-account/projects/SALES"
            properties = { provisioningState = "Succeeded" }
          }
        ]
      }
    }
  }
  expect_failures = [terraform_data.additional_foundry_inventory_contract]
}

run "invalid_name" {
  command = plan
  variables {
    additionalAiFoundryProjects = [{ name = "-invalid" }]
  }
  expect_failures = [var.additionalAiFoundryProjects]
}

run "reject_name_too_long" {
  command = plan
  variables {
    additionalAiFoundryProjects = [{ name = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }]
  }
  expect_failures = [var.additionalAiFoundryProjects]
}

run "reject_unknown_field" {
  command = plan
  variables {
    additionalAiFoundryProjects = [{ name = "sales", unexpected = "value" }]
  }
  expect_failures = [var.additionalAiFoundryProjects]
}

run "reject_null_optional_field" {
  command = plan
  variables {
    additionalAiFoundryProjects = [{ name = "sales", displayName = null }]
  }
  expect_failures = [var.additionalAiFoundryProjects]
}

run "reject_numeric_name" {
  command = plan
  variables {
    additionalAiFoundryProjects = [{ name = 123 }]
  }
  expect_failures = [var.additionalAiFoundryProjects]
}

run "reject_boolean_description" {
  command = plan
  variables {
    additionalAiFoundryProjects = [{ name = "sales", description = false }]
  }
  expect_failures = [var.additionalAiFoundryProjects]
}

run "reject_missing_name" {
  command = plan
  variables {
    additionalAiFoundryProjects = [{ displayName = "Sales" }]
  }
  expect_failures = [var.additionalAiFoundryProjects]
}

run "reject_nonarray_collection" {
  command = plan
  variables {
    additionalAiFoundryProjects = { name = "sales" }
  }
  expect_failures = [var.additionalAiFoundryProjects]
}

run "reject_null_collection" {
  command = plan
  variables {
    additionalAiFoundryProjects = null
  }
  expect_failures = [var.additionalAiFoundryProjects]
}

run "reject_additional_project_without_primary" {
  command = plan
  variables {
    deployAfProject             = false
    additionalAiFoundryProjects = [{ name = "sales" }]
  }
  expect_failures = [var.additionalAiFoundryProjects]
}

run "duplicate_names" {
  command = plan
  variables {
    additionalAiFoundryProjects = [{ name = "Sales" }, { name = "sales" }]
  }
  expect_failures = [var.additionalAiFoundryProjects]
}

run "primary_project_collision" {
  command = plan
  variables {
    aiFoundryProjectName        = "primary"
    additionalAiFoundryProjects = [{ name = "PRIMARY" }]
  }
  expect_failures = [var.additionalAiFoundryProjects]
}
