"""Native types for the public foundation input boundary (camelCase).

This is not a second default catalogue: omitted values use the selected root's
defaults; null name/token/password values remain root-resolved. Contract tests
compare these names and scalar kinds with all current foundation declarations.
Open collection members are retained, never projected into lossy object types.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Literal

InputKind = Literal["string", "bool", "int", "array", "object"]

PRIVATE_ENDPOINT_NAMES_ENV = "AZURE_PRIVATE_ENDPOINT_NAMES"
PRIVATE_ENDPOINT_NAME_KEYS = (
    "postgresql", "durableTask", "storage", "cosmos", "search", "keyVault",
    "appConfig", "containerApps", "acr", "speech", "ampls", "foundrySearch",
    "foundryStorage", "foundry", "foundryCosmos", "foundryKeyVault",
)
_PRIVATE_ENDPOINT_NAME_PATTERN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}[A-Za-z0-9_]$"
)
_NETWORK_INTERFACE_NAME_PATTERN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,78}[A-Za-z0-9_]$|^[A-Za-z0-9]$"
)


def resolve_private_endpoint_names(
    source_value: object, environment: Mapping[str, str],
) -> dict[str, str]:
    """Resolve the optional endpoint-name map from the azd JSON environment."""
    source_name = PRIVATE_ENDPOINT_NAMES_ENV if PRIVATE_ENDPOINT_NAMES_ENV in environment else "privateEndpointNames"
    value: object = environment.get(PRIVATE_ENDPOINT_NAMES_ENV, source_value)
    if value is None:
        value = {}
    if isinstance(value, str):
        if not value.strip():
            value = {}
        else:
            try:
                value = json.loads(value)
            except ValueError:
                raise ValueError(f"{source_name} must be valid JSON encoding an object of endpoint names.") from None
    if not isinstance(value, dict) or any(
        not isinstance(key, str) or not isinstance(name, str) for key, name in value.items()
    ):
        raise ValueError(f"{source_name} must be an object mapping logical endpoint keys to string names.")
    unsupported = sorted(set(value) - set(PRIVATE_ENDPOINT_NAME_KEYS))
    if unsupported:
        raise ValueError(
            f"{source_name} contains unsupported endpoint key(s): {', '.join(unsupported)}. "
            f"Supported keys: {', '.join(PRIVATE_ENDPOINT_NAME_KEYS)}."
        )
    effective_names: dict[str, str] = {}
    for key, name in value.items():
        if not name:
            continue
        if not _PRIVATE_ENDPOINT_NAME_PATTERN.fullmatch(name):
            raise ValueError(
                f"{source_name}.{key} must be empty or a 2-64 character Azure private endpoint "
                "name using ASCII letters, digits, periods, underscores, or hyphens, starting "
                "with a letter or digit and ending with a letter, digit, or underscore."
            )
        nic_name = f"nic-{name}"
        if len(nic_name) > 80 or not _NETWORK_INTERFACE_NAME_PATTERN.fullmatch(nic_name):
            raise ValueError(
                f"{source_name}.{key} produces invalid derived network interface name '{nic_name}'."
            )
        folded_name = name.casefold()
        if folded_name in effective_names:
            raise ValueError(
                f"{source_name}.{key} duplicates the effective endpoint name for "
                f"{effective_names[folded_name]}: '{name}'."
            )
        effective_names[folded_name] = key
    return dict(value)


_GROUPS: dict[InputKind, str] = {
    "bool": """
        networkIsolation policyManagedPrivateDns useExistingVNet
        deployPostgreSql postgreSqlGeoRedundantBackup postgreSqlStorageAutoGrow
        deployAgentSubnet deployPeSubnet deployApplicationPeSubnet
        deployAzureBastionSubnet deployAzureFirewallSubnet deployGatewaySubnet
        deployAzureFirewallManagementSubnet
        deployAppGatewaySubnet deployJumpboxSubnet deployAcaEnvironmentSubnet
        deployDevopsBuildAgentsSubnet deployPowerPlatformSubnet deployAiGatewaySubnet
        deployGroundingWithBing deployAiFoundry deployModelDeployments deployAiFoundrySubnet deployAppConfig
        deployKeyVault deployVmKeyVault deployLogAnalytics enablePrivateLogAnalytics
        deployAppInsights allowMixedObservabilityWorkspaces hubIntegrationCreateHubPeering
        hubIntegrationPeeringAllowGatewayTransit hubIntegrationPeeringUseRemoteGateways
        deploySearchService deploySpeechService deployStorageAccount
        storageAccountAllowSharedKeyAccess deployCosmosDb deployContainerApps
        deployContainerRegistry deployContainerEnv deploySubnets deployNsgs
        deployAzureFirewall enableFirewallDnsProxy deployAcrTaskAgentPool
        prepareHostedAgent grantHostedAgentProjectManager deployHostedAgent deployDurableTaskScheduler
        grantProjectTraceEvaluationReader grantProjectProtectedTraceContentReader
        extendFirewallForJumpboxBootstrap extendFirewallForAcrTaskBuilds
        bastionEnableTunneling enableAcsMediaEgress sideBySideDeploy deploySoftware
        deployAfProject deployAAfAgentSvc aiFoundryDisableLocalAuth enableAgenticRetrieval
        foundryIqIsAdlsGen2 foundryIqFilterAddOnEnabled useUAI useCAppAPIKey
        useZoneRedundancy enableCosmosAnalyticalStorage enableCosmosVectorSearch
        deployJumpbox deployBastion deployNatGateway deployVM
        aiGatewayEnabled
    """,
    "int": "acrTaskAgentPoolCount dbDatabaseThroughput durableTaskSchedulerCapacity postgreSqlStorageSizeGb postgreSqlBackupRetentionDays",
    "array": """
        allowedIpRanges vnetAddressPrefixes additionalAcrTaskBuildFqdns postgreSqlAllowedIpRanges
        bastionAllowedSourceIPs foundryIqIngestionPermissionOptions
        foundryIqSourceDataFields foundryIqSearchFields modelDeploymentList additionalAiFoundryProjects
        containerAppsList workloadProfiles databaseContainersList storageAccountContainersList
        additionalAppConfigurationSettings storageAccountResourceAccessRules cosmosAccountCapabilities
    """,
    "object": "deploymentTags publicIngress hostedAgent privateEndpointNames aiGatewayPolicyLimits",
    "string": """
        environmentName applicationResourceGroupName networkResourceGroupName
        postgreSqlServerName postgreSqlDatabaseName postgreSqlVersion postgreSqlTier
        postgreSqlSkuName postgreSqlHighAvailability postgreSqlAdministratorObjectId
        postgreSqlAdministratorPrincipalName postgreSqlAdministratorPrincipalType
        existingPrivateDnsZonePostgreSqlResourceId
        location cosmosLocation searchServiceLocation speechServiceLocation
        principalId principalType appConfigLabel applicationId deploymentMode privateEndpointLocation
        privateEndpointResourceGroupName existingVnetResourceId agentSubnetName peSubnetName
        applicationPeSubnetName applicationPeSubnetPrefix gatewaySubnetName azureBastionSubnetName
        azureFirewallSubnetName azureFirewallSku azureFirewallManagementSubnetName
        azureFirewallManagementSubnetPrefix azureAppGatewaySubnetName jumpboxSubnetName acaEnvironmentSubnetName
        devopsBuildAgentsSubnetName powerPlatformSubnetName aiGatewaySubnetName powerPlatformSubnetPrefix
        aiGatewaySubnetPrefix dnsZoneLinkSuffix agentSubnetPrefix acaEnvironmentSubnetPrefix
        peSubnetPrefix azureBastionSubnetPrefix azureFirewallSubnetPrefix gatewaySubnetPrefix
        azureAppGatewaySubnetPrefix jumpboxSubnetPrefix devopsBuildAgentsSubnetPrefix
        appRuntimeConfigurationMode speechServiceSku hostedAgentContainerRegistryResourceId
        hostedAgentContainerRegistryEndpoint hostedAgentContainerRegistryRoleAssignmentMode
        acrTaskAgentPoolName acrTaskAgentPoolTier bastionSkuName retrievalBackend foundryIqPattern
        foundryIqApiVersion foundryIqKnowledgeRetrievalBillingPlan knowledgeBaseName
        knowledgeBaseConnectionName foundryIqKnowledgeSourceName foundryIqKnowledgeSourceKind
        foundryIqStorageContainerName foundryIqStorageFolderPath foundryIqContentExtractionMode
        foundryIqAiServicesEndpoint foundryIqIngestionPermissionOptionsJson foundryIqSearchIndexName
        foundryIqSemanticConfigurationName foundryIqBaseFilter foundryIqSecurityFieldName
        foundryIqMaxOutputDocuments aiSearchResourceId aiFoundryStorageAccountResourceId
        aiFoundryStorageSku aiFoundryCosmosDBAccountResourceId keyVaultResourceId resourceToken
        resourceNamingMode cafWorkloadName cafEnvironmentName cafRegionName cafInstance
        aiFoundryAccountName aiFoundryProjectName aiFoundryStorageAccountName aiFoundrySearchServiceName
        aiFoundryAccountCapabilityHostName aiFoundryProjectCapabilityHostName
        aiFoundryCosmosDbName bingSearchName appConfigName appInsightsName containerEnvName
        containerRegistryName dbAccountName dbDatabaseName keyVaultName logAnalyticsWorkspaceName
        searchServiceName speechServiceName storageAccountName vnetName acrDnsSuffix vmName vmUserName
        vmAdminPassword vmSize vmImageSku vmImagePublisher vmImageOffer vmImageVersion
        existingPrivateDnsZoneCogSvcsResourceId existingPrivateDnsZoneOpenAiResourceId
        existingPrivateDnsZoneAiServicesResourceId existingPrivateDnsZoneSearchResourceId
        existingPrivateDnsZoneCosmosResourceId existingPrivateDnsZoneBlobResourceId
        existingPrivateDnsZoneKeyVaultResourceId existingPrivateDnsZoneAppConfigResourceId
        existingPrivateDnsZoneContainerAppsResourceId existingPrivateDnsZoneAcrResourceId
        existingPrivateDnsZoneAzureMonitorResourceId existingPrivateDnsZoneOmsOpsInsightsResourceId
        existingPrivateDnsZoneOdsOpsInsightsResourceId existingPrivateDnsZoneAzureAutomationResourceId
        existingPrivateDnsZoneAppInsightsResourceId existingLogAnalyticsWorkspaceResourceId
        existingApplicationInsightsResourceId existingApplicationInsightsConnectionString
        hubIntegrationEgressNextHopIp hubIntegrationExistingRouteTableResourceId
        hubIntegrationHubVnetResourceId existingBastionResourceId existingNatGatewayResourceId
        existingJumpboxResourceId aiFoundryProjectDisplayName aiFoundryProjectDescription
        storageAccountNetworkAclsBypass
        durableTaskSchedulerName durableTaskHubName durableTaskSchedulerSku
        existingPrivateDnsZoneDurableTaskResourceId
        aiGatewayMode aiGatewayName aiGatewayBackendSubnetId existingAiGatewayResourceId existingAiGatewayEndpoint
    """,
}

INPUT_TYPES: dict[str, InputKind] = {
    name: kind for kind, names in _GROUPS.items() for name in names.split()
}
NULLABLE_BOOLEANS = frozenset({
    "deployJumpbox", "deployBastion", "deployNatGateway", "deployVM",
    "deployAzureFirewallSubnet", "deployAzureFirewallManagementSubnet",
})
