import * as const from './constants.bicep'

@export()
type namingOptions = {
  resourceToken: string?
  resourceNamingMode: ('legacy' | 'caf')?
  cafWorkloadName: string?
  cafEnvironmentName: string?
  cafRegionName: string?
  cafInstance: string?
  aiFoundryAccountName: string?
  aiFoundryProjectName: string?
}

@export()
@sealed()
type additionalFoundryProject = {
  @minLength(2)
  @maxLength(64)
  name: string
  displayName: string?
  description: string?
}

func validAdditionalFoundryProjectName(name string) bool =>
  length(name) >= 2 && length(name) <= 64
    ? contains('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789', substring(name, 0, 1)) && empty(filter(range(0, length(name)), i => !contains('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-', substring(name, i, 1))))
    : false

@export()
func validateAdditionalFoundryProjects(projects additionalFoundryProject[], primary string, enabled bool) object =>
  !empty(projects) && !enabled
    ? fail('additionalAiFoundryProjects requires an enabled Foundry account and primary project.')
    : !empty(filter(projects, project => !validAdditionalFoundryProjectName(project.name)))
      ? fail('additionalAiFoundryProjects names must be 2-64 ASCII letters, digits, periods, underscores or hyphens, starting with a letter or digit.')
      : !empty(filter(projects, project => (contains(project, 'displayName') && project.?displayName == null) || (contains(project, 'description') && project.?description == null)))
        ? fail('additionalAiFoundryProjects displayName and description must be strings when provided.')
        : length(union(map(projects, project => toLower(project.name)), map(projects, project => toLower(project.name)))) != length(projects) || contains(map(projects, project => toLower(project.name)), toLower(primary))
          ? fail('additionalAiFoundryProjects names must be unique and must not match the primary project name, ignoring case.')
          : {
              valid: true
            }

var cafRegionAbbreviations = {
  eastus: 'eus'
  eastus2: 'eus2'
  centralus: 'cus'
  northcentralus: 'ncus'
  southcentralus: 'scus'
  westcentralus: 'wcus'
  westus: 'wus'
  westus2: 'wus2'
  westus3: 'wus3'
  canadacentral: 'cnc'
  canadaeast: 'cne'
  brazilsouth: 'brs'
  brazilsoutheast: 'brse'
  mexicocentral: 'mxc'
  northeurope: 'neu'
  westeurope: 'weu'
  uksouth: 'uks'
  ukwest: 'ukw'
  francecentral: 'frc'
  francesouth: 'frs'
  germanywestcentral: 'gwc'
  switzerlandnorth: 'chn'
  switzerlandwest: 'chw'
  norwayeast: 'noe'
  swedencentral: 'sdc'
  polandcentral: 'plc'
  italynorth: 'itn'
  spaincentral: 'spc'
  uaenorth: 'uan'
  qatarcentral: 'qac'
  israelcentral: 'ilc'
  southafricanorth: 'san'
  australiaeast: 'aue'
  australiasoutheast: 'ause'
  southeastasia: 'sea'
  eastasia: 'ea'
  centralindia: 'inc'
  southindia: 'ins'
  westindia: 'inw'
  japaneast: 'jpe'
  japanwest: 'jpw'
  koreacentral: 'krc'
  koreasouth: 'krs'
}

// Keep truncation identical to the existing generated-name contract.
@export()
func cafTrim(candidate string, maxLength int) string =>
  endsWith(take(candidate, maxLength), '-') ? take(candidate, maxLength - 1) : take(candidate, maxLength)

func cafRegion(region string) string =>
  contains(cafRegionAbbreviations, region) ? cafRegionAbbreviations[region] : take(region, 5)

@export()
func cafNameStem(subscriptionId string, environmentName string, location string, options namingOptions) string =>
  '${toLower(empty(options.?cafWorkloadName) ? substring(uniqueString(subscriptionId, environmentName, location), 0, 6) : options.cafWorkloadName!)}-${toLower(empty(options.?cafEnvironmentName) ? environmentName : options.cafEnvironmentName!)}-${cafRegion(toLower(replace(empty(options.?cafRegionName) ? location : options.cafRegionName!, ' ', '')))}-${toLower(empty(options.?cafInstance) ? '001' : options.cafInstance!)}'

func token(subscriptionId string, environmentName string, location string, options namingOptions) string =>
  options.?resourceToken ?? toLower(uniqueString(subscriptionId, environmentName, location))

func effectiveName(override string, legacy string, caf string, mode string) string =>
  !empty(override) && !(mode == 'caf' && override == legacy) ? override : (mode == 'caf' ? caf : legacy)

func legacyAccountName(resourceToken string) string => '${const.abbrs.ai.aiFoundry}${resourceToken}'

func legacyProjectName(resourceToken string) string => '${const.abbrs.ai.aiFoundryProject}${resourceToken}'

func validCapabilityHostName(name string) bool =>
  empty(name) ? true : length(name) <= 255 && contains('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789', substring(name, 0, 1)) && empty(filter(range(0, length(name)), i => !contains('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-', substring(name, i, 1))))

@export()
func validateCapabilityHostNames(account string, project string, enabled bool, injected bool) object =>
  !validCapabilityHostName(account)
    ? fail('aiFoundryAccountCapabilityHostName must be 1-255 ASCII letters, digits, hyphens or underscores, starting with a letter or digit.')
    : !validCapabilityHostName(project)
      ? fail('aiFoundryProjectCapabilityHostName must be 1-255 ASCII letters, digits, hyphens or underscores, starting with a letter or digit.')
      : !empty(account) && injected
        ? fail('aiFoundryAccountCapabilityHostName cannot be set with agent-subnet injection. The account host is service-managed. Remove the override.')
        : !empty(account) && !enabled
          ? fail('aiFoundryAccountCapabilityHostName requires enabled Foundry, project and Agent Service capabilities.')
          : !empty(project) && !enabled
            ? fail('aiFoundryProjectCapabilityHostName requires enabled Foundry, project and Agent Service capabilities.')
            : {
                account: account
                project: project
                valid: true
              }

@export()
func foundryParentNames(subscriptionId string, environmentName string, location string, options namingOptions) object => {
  aiFoundryAccountName: effectiveName(
    options.?aiFoundryAccountName ?? '',
    legacyAccountName(token(subscriptionId, environmentName, location, options)),
    cafTrim('aif-${cafNameStem(subscriptionId, environmentName, location, options)}', 64),
    options.?resourceNamingMode ?? 'caf'
  )
  aiFoundryProjectName: effectiveName(
    options.?aiFoundryProjectName ?? '',
    legacyProjectName(token(subscriptionId, environmentName, location, options)),
    cafTrim('aifp-${cafNameStem(subscriptionId, environmentName, location, options)}', 64),
    options.?resourceNamingMode ?? 'caf'
  )
}
