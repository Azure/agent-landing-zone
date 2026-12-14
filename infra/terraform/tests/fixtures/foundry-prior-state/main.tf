terraform {
  required_providers {
    azapi = {
      source  = "Azure/azapi"
      version = "2.13.0"
    }
  }
}

variable "keep_project" {
  type    = bool
  default = true
}

resource "azapi_resource" "additional_foundry_projects" {
  for_each  = var.keep_project ? { sales = true } : {}
  type      = "Microsoft.CognitiveServices/accounts/projects@2025-07-01-preview"
  parent_id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-contract/providers/Microsoft.CognitiveServices/accounts/test-account"
  name      = each.key
  location  = "swedencentral"
  identity {
    type = "SystemAssigned"
  }
  body = {
    properties = {
      displayName = "Sales"
      description = "Sales project"
    }
  }
  response_export_values = ["properties.internalId", "properties.endpoints"]
}
