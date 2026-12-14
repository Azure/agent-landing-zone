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
  override_during = plan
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
  subscriptionId       = "00000000-0000-0000-0000-000000000001"
  tenantId             = "00000000-0000-0000-0000-000000000002"
  principalId          = "00000000-0000-0000-0000-000000000003"
  environmentName      = "contract"
  resourceGroupName    = "rg-contract"
  location             = "swedencentral"
  aiFoundryAccountName = "test-account"
  aiFoundryProjectName = "primary"
}

run "empty_collection_preserves_primary_binding" {
  command = plan
  override_resource {
    target          = azapi_resource.foundry_project[0]
    override_during = plan
    values = {
      id     = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/test-account/projects/primary"
      output = { properties = { internalId = "00000000000000000000000000000001", endpoints = {} } }
    }
  }
  assert {
    condition = (
      length(azapi_resource.additional_foundry_projects) == 0 &&
      length(output.DEPLOYMENT_METADATA.resources.foundryProject.additionalProjects) == 0 &&
      output.DEPLOYMENT_METADATA.resources.foundryProject.resource.name == "primary"
    )
    error_message = "An omitted additional-project collection must preserve the primary project."
  }
  assert {
    condition = (
      output.AZURE_AI_PROJECT_RESOURCE_ID == "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/test-account/projects/primary" &&
      output.AZURE_AI_PROJECT_RESOURCE_ID == local.services_foundation_plain_settings.AI_FOUNDRY_PROJECT_RESOURCE_ID &&
      output.DEPLOYMENT_METADATA.resources.foundryProject.resource.resourceId == output.AZURE_AI_PROJECT_RESOURCE_ID
    )
    error_message = "The primary resource ID must remain the runtime project binding."
  }
  assert {
    condition = (
      output.AZURE_AI_PROJECT_ENDPOINT == "https://test-account.services.ai.azure.com/api/projects/primary" &&
      output.AZURE_AI_PROJECT_ENDPOINT == local.services_foundation_plain_settings.AI_FOUNDRY_PROJECT_ENDPOINT
    )
    error_message = "The primary endpoint must remain the runtime project binding."
  }
  assert {
    condition     = local.services_foundation_plain_settings.AI_FOUNDRY_PROJECT_NAME == "primary"
    error_message = "The runtime project name must remain the primary project."
  }
  assert {
    condition = toset([
      for key in keys(local.services_foundation_plain_settings) : key if strcontains(key, "AI_FOUNDRY_PROJECT")
    ]) == toset(["AI_FOUNDRY_PROJECT_NAME", "AI_FOUNDRY_PROJECT_ENDPOINT", "AI_FOUNDRY_PROJECT_RESOURCE_ID"])
    error_message = "The empty default must not add another Foundry project runtime setting."
  }
}
