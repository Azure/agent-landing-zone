# Pure native naming. Shared by the foundation and read-only input preflight.
variable "context" {
  type = object({
    subscriptionId     = string
    environmentName    = string
    location           = string
    resourceToken      = optional(string)
    resourceNamingMode = optional(string, "caf")
    cafWorkloadName    = optional(string, "")
    cafEnvironmentName = optional(string, "")
    cafRegionName      = optional(string, "")
    cafInstance        = optional(string, "001")
    nameOverrides      = optional(map(string), {})
  })
}

locals {
  resource_token = coalesce(var.context.resourceToken, substr(sha256(jsonencode([
    lower(var.context.subscriptionId), var.context.environmentName, lower(var.context.location)
  ])), 0, 13))
  abbreviations = jsondecode(file("${path.module}/../../../shared/abbreviations.json"))
  naming_definitions = {
    aiFoundryAccountName        = { prefix = local.abbreviations.ai.aiFoundry, max = 64, compact = false }
    aiFoundryProjectName        = { prefix = local.abbreviations.ai.aiFoundryProject, max = 64, compact = false }
    aiFoundryStorageAccountName = { prefix = "${local.abbreviations.storage.storageAccount}${local.abbreviations.ai.aiFoundry}", max = 24, compact = true }
    aiFoundrySearchServiceName  = { prefix = "${local.abbreviations.ai.aiSearch}${local.abbreviations.ai.aiFoundry}", max = 60, compact = false }
    aiFoundryCosmosDbName       = { prefix = "${local.abbreviations.databases.cosmosDBDatabase}${local.abbreviations.ai.aiFoundry}", max = 44, compact = false }
    bingSearchName              = { prefix = local.abbreviations.ai.bing, max = 64, compact = false }
    appConfigName               = { prefix = local.abbreviations.configuration.appConfiguration, max = 50, compact = false }
    appInsightsName             = { prefix = local.abbreviations.managementGovernance.applicationInsights, max = 64, compact = false }
    containerEnvName            = { prefix = local.abbreviations.containers.containerAppsEnvironment, max = 32, compact = false }
    containerRegistryName       = { prefix = local.abbreviations.containers.containerRegistry, max = 50, compact = true }
    dbAccountName               = { prefix = local.abbreviations.databases.cosmosDBDatabase, max = 44, compact = false }
    dbDatabaseName              = { prefix = "${local.abbreviations.databases.cosmosDBDatabase}db", max = 63, compact = false }
    keyVaultName                = { prefix = local.abbreviations.security.keyVault, max = 24, compact = false }
    logAnalyticsWorkspaceName   = { prefix = local.abbreviations.managementGovernance.logAnalyticsWorkspace, max = 63, compact = false }
    searchServiceName           = { prefix = local.abbreviations.ai.aiSearch, max = 60, compact = false }
    speechServiceName           = { prefix = local.abbreviations.ai.speechService, max = 64, compact = false }
    storageAccountName          = { prefix = local.abbreviations.storage.storageAccount, max = 24, compact = true }
    vnetName                    = { prefix = local.abbreviations.networking.virtualNetwork, max = 64, compact = false }
    postgreSqlServerName        = { prefix = local.abbreviations.databases.postgreSQLDatabase, max = 63, compact = false }
  }
  caf_region_abbreviations = {
    eastus           = "eus", eastus2 = "eus2", westus = "wus", westus2 = "wus2", westus3 = "wus3"
    centralus        = "cus", northcentralus = "ncus", southcentralus = "scus", westcentralus = "wcus"
    canadacentral    = "cac", canadaeast = "cae", brazilsouth = "brs"
    northeurope      = "neu", westeurope = "weu", uksouth = "uks", ukwest = "ukw"
    francecentral    = "frc", francesouth = "frs", germanywestcentral = "gwc"
    swedencentral    = "swc", switzerlandnorth = "swn", norwayeast = "noe"
    australiaeast    = "aue", australiasoutheast = "ause", southeastasia = "sea", eastasia = "ea"
    japaneast        = "jpe", japanwest = "jpw", koreacentral = "krc", centralindia = "cin"
    southafricanorth = "san", uaenorth = "uan"
  }
  caf_region_input = replace(lower(coalesce(var.context.cafRegionName, var.context.location)), "/[^a-z0-9]/", "")
  caf_parts = [
    coalesce(replace(lower(var.context.cafWorkloadName), "/[^a-z0-9]/", ""), substr(local.resource_token, 0, 6)),
    coalesce(replace(lower(coalesce(var.context.cafEnvironmentName, var.context.environmentName)), "/[^a-z0-9]/", ""), "env"),
    lookup(local.caf_region_abbreviations, local.caf_region_input, substr(local.caf_region_input, 0, 5)),
    coalesce(replace(lower(var.context.cafInstance), "/[^a-z0-9]/", ""), "001")
  ]
  caf_stem = join("-", local.caf_parts)
  generated_name_candidates = {
    for key, spec in local.naming_definitions : key => (
      var.context.resourceNamingMode == "legacy" ?
      "${spec.compact ? replace(spec.prefix, "-", "") : spec.prefix}${local.resource_token}" :
      spec.compact ? "${replace(spec.prefix, "-", "")}${join("", local.caf_parts)}" :
      "${trimsuffix(spec.prefix, "-")}-${local.caf_stem}"
    )
  }
  generated_resource_names = {
    for key, candidate in local.generated_name_candidates : key => (
      length(candidate) <= local.naming_definitions[key].max ? candidate :
      "${trimsuffix(substr(candidate, 0, local.naming_definitions[key].max - 7), "-")}${local.naming_definitions[key].compact ? "" : "-"}${substr(sha256(candidate), 0, 6)}"
    )
  }
  resource_names = {
    for key, generated in local.generated_resource_names : key => coalesce(lookup(var.context.nameOverrides, key, null), generated)
  }
}

output "names" {
  value = local.resource_names
}
output "token" {
  value = local.resource_token
}
output "stem" {
  value = local.caf_stem
}
output "generated" {
  value = local.generated_resource_names
}
output "definitions" {
  value = local.naming_definitions
}
