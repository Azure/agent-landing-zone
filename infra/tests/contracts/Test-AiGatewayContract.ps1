<#
.SYNOPSIS
    Verifies the offline native AI Gateway infrastructure contract.
.DESCRIPTION
    Compiles the real Bicep templates and checks the default-off route, the
    Gateway-only deployment-stack template, role assignments kept outside the
    stack, the read-only backend subnet reference, and the lifecycle hook's
    stack settings (ADR-0050). This is not deployed Azure validation.
#>
[CmdletBinding()]
param(
    [string]$MainFile = (Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) 'bicep/main.bicep')
)

$ErrorActionPreference = 'Stop'
$work = Join-Path ([IO.Path]::GetTempPath()) "ai-gateway-contract-$([guid]::NewGuid().ToString('N'))"
$checks = 0

function Assert-Equal($Name, $Actual, $Expected) {
    $actualJson = ConvertTo-Json -InputObject $Actual -Compress -Depth 100
    $expectedJson = ConvertTo-Json -InputObject $Expected -Compress -Depth 100
    if ($actualJson -cne $expectedJson) {
        throw "$Name -- expected $expectedJson, got $actualJson"
    }
    $script:checks++
}

function Assert-True($Name, [bool]$Condition) {
    Assert-Equal $Name $Condition $true
}

function Build-Template([string]$File, [string]$Name) {
    $out = Join-Path $work "$Name.json"
    & az bicep build --file $File --outfile $out --only-show-errors
    if ($LASTEXITCODE -ne 0) { throw "Bicep compilation failed for $File." }
    return Get-Content -LiteralPath $out -Raw | ConvertFrom-Json -AsHashtable -Depth 100
}

function Get-NestedResources($Resources) {
    foreach ($resource in @($Resources)) {
        $resource
        if ($resource.type -ceq 'Microsoft.Resources/deployments') {
            Get-NestedResources $resource.properties.template.resources.Values
        }
    }
}

try {
    if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
        throw 'Azure CLI Bicep is required.'
    }
    $env:PYTHONIOENCODING = 'utf-8'
    $null = New-Item -ItemType Directory -Path $work
    $bicepRoot = Split-Path -Parent $MainFile
    $root = Split-Path -Parent (Split-Path -Parent $bicepRoot)
    $moduleRoot = Join-Path $bicepRoot 'modules/ai-gateway'

    $template = Build-Template $MainFile 'main'
    Assert-Equal 'AI Gateway opt-in type' $template.parameters.aiGatewayEnabled.type 'bool'
    Assert-Equal 'AI Gateway opt-in default' $template.parameters.aiGatewayEnabled.defaultValue $false
    Assert-Equal 'AI Gateway ownership modes' $template.parameters.aiGatewayMode.allowedValues @('new', 'existing')
    Assert-Equal 'AI Gateway mode defaults to new' $template.parameters.aiGatewayMode.defaultValue 'new'
    Assert-Equal 'Backend subnet is optional' $template.parameters.aiGatewayBackendSubnetId.defaultValue ''
    $policyDefaults = [ordered]@{
        requestLimitCount  = 0
        requestLimitPeriod = 'minute'
        tokenLimitCount    = 0
        tokenLimitPeriod   = 'minute'
    }
    Assert-Equal 'Policy limits default to no policies' $template.parameters.aiGatewayPolicyLimits.defaultValue $policyDefaults

    $seed = (Get-Content -LiteralPath (Join-Path $root 'main.parameters.json') -Raw | ConvertFrom-Json -AsHashtable -Depth 100).parameters
    Assert-Equal 'Parameter seed defaults Gateway off' $seed.aiGatewayEnabled @{ value = '${AI_GATEWAY_ENABLED=false}' }
    Assert-Equal 'Parameter seed exposes the backend subnet' $seed.aiGatewayBackendSubnetId @{ value = '${AI_GATEWAY_BACKEND_SUBNET_ID=}' }
    Assert-Equal 'Parameter seed defaults policy limits to no policies' $seed.aiGatewayPolicyLimits.value $policyDefaults

    $mainResources = @(Get-NestedResources $template.resources.Values)
    Assert-True 'Foundation never deploys a Gateway; the Gateway-only stack owns it' (
        @($mainResources | Where-Object { $_.type -like 'Microsoft.ApiManagement/aigateways*' }).Count -eq 0
    )
    Assert-True 'No APIM service resource is declared' (
        @($mainResources | Where-Object { $_.type -ceq 'Microsoft.ApiManagement/service' }).Count -eq 0
    )
    $bicepSource = Get-Content -LiteralPath $MainFile -Raw
    Assert-True 'Gateway runtime settings are published only from post-provision verification' (
        -not ($bicepSource -match "name: 'AI_GATEWAY_(ENABLED|ENDPOINT)'")
    )
    Assert-True 'Bicep publishes declared model aliases when the Gateway is enabled' (
        $bicepSource -match "(?s)name: 'CHAT_DEPLOYMENT_NAME'\s+value: _gatewayChatModel\.name\s+label: 'agent-lz'" -and
        $bicepSource -match "(?s)name: 'EMBEDDING_DEPLOYMENT_NAME'\s+value: _gatewayEmbeddingModel\.name\s+label: 'agent-lz'"
    )

    $stack = Build-Template (Join-Path $moduleRoot 'gateway.bicep') 'gateway'
    $stackResources = @($stack.resources.Values)
    $privateIngressTypes = @(
        'Microsoft.Network/privateEndpoints',
        'Microsoft.Network/privateEndpoints/privateDnsZoneGroups',
        'Microsoft.Network/privateDnsZones',
        'Microsoft.Network/privateDnsZones/virtualNetworkLinks'
    )
    Assert-True 'Stack template declares only Gateway, Gateway-owned private ingress and telemetry resource types' (
        @($stackResources | Where-Object {
            $_.type -notlike 'Microsoft.ApiManagement/aigateways*' -and $_.type -notin $privateIngressTypes -and
            $_.type -ne 'Microsoft.Insights/components'
        }).Count -eq 0
    )
    $telemetry = @($stackResources | Where-Object { $_.type -eq 'Microsoft.Insights/components' })
    Assert-True 'Telemetry component is Gateway-named, OTLP-enabled and created only with a workload workspace' (
        $telemetry.Count -eq 1 -and $telemetry[0].condition -match 'telemetryWorkspaceId' -and
        "$($telemetry[0].name)" -match '-insights' -and
        ($telemetry[0].properties | ConvertTo-Json -Depth 10 -Compress) -match 'AzureMonitorWorkspaceIngestionMode'
    )
    Assert-True 'Private ingress resources exist only when a private-endpoint subnet is supplied' (
        @($stackResources | Where-Object { $_.type -in $privateIngressTypes -and $_.condition -notmatch 'privateIngress|createPrivateDnsZone' }).Count -eq 0
    )
    Assert-True 'Private ingress disables Gateway public network access' (
        @($stackResources | Where-Object { $_.type -eq 'Microsoft.ApiManagement/aigateways' -and "$($_.properties)" -match "privateIngress" }).Count -eq 1
    )
    Assert-True 'Private endpoint targets the Gateway group' (
        (Get-Content -Raw (Join-Path $moduleRoot 'gateway.bicep')) -match "groupIds: \[\s+'Gateway'\s+\]"
    )
    $gateway = @($stackResources | Where-Object { $_.type -ceq 'Microsoft.ApiManagement/aigateways' })
    Assert-Equal 'Stack template declares one Gateway' $gateway.Count 1
    Assert-Equal 'Gateway uses a system-assigned identity' $gateway[0].identity.type 'SystemAssigned'
    Assert-True 'Backend subnet is only referenced when supplied' (
        ($gateway[0].properties -is [string]) -and $gateway[0].properties -match "empty\(parameters\('backendSubnetId'\)\)"
    )
    $providers = @($stackResources | Where-Object { $_.type -ceq 'Microsoft.ApiManagement/aigateways/workspaces/modelProviders' })
    $models = @($stackResources | Where-Object { $_.type -ceq 'Microsoft.ApiManagement/aigateways/workspaces/modelProviders/models' })
    $aliases = @($stackResources | Where-Object { $_.type -ceq 'Microsoft.ApiManagement/aigateways/workspaces/aliases' })
    Assert-Equal 'One Foundry provider' $providers.Count 1
    Assert-Equal 'Separate chat and embedding models' $models.Count 2
    Assert-Equal 'One alias per model' $aliases.Count 2
    Assert-True 'Models are published only in the second stack pass' (
        @($providers + $models + $aliases | Where-Object { $_.condition -notmatch "parameters\('publishModels'\)" }).Count -eq 0
    )
    Assert-Equal 'Provider is managed-identity Foundry' $providers[0].properties.modelProviderType 'Foundry'
    Assert-Equal 'Provider backend audience is Cognitive Services' $providers[0].properties.authentication.managedIdentity.resource 'https://cognitiveservices.azure.com/'
    $chat = $models | Where-Object { $_.properties.supportedEndpoints -contains '/openai/v1/chat/completions' }
    $embedding = $models | Where-Object { $_.properties.supportedEndpoints -contains '/openai/v1/embeddings' }
    Assert-Equal 'Chat model endpoints are explicitly constrained' $chat.properties.supportedEndpoints @('/openai/v1/chat/completions', '/openai/v1/responses')
    Assert-Equal 'Embedding model exposes only embeddings' $embedding.properties.supportedEndpoints @('/openai/v1/embeddings')
    $stackSource = Get-Content -LiteralPath (Join-Path $moduleRoot 'gateway.bicep') -Raw
    Assert-True 'Per-alias policies are opt-in, verified shapes keyed to caller identity' (
        $stackSource -match 'requestLimitCount > 0' -and
        $stackSource -match 'tokenLimitCount > 0' -and
        $stackSource -match "counterKey: \['identity'\]" -and
        $stackSource -notmatch 'costLimit' -and
        $stackSource -notmatch 'telemetryExporters'
    )

    $roles = Build-Template (Join-Path $moduleRoot 'role-assignments.bicep') 'roles'
    $roleResources = @(Get-NestedResources $roles.resources.Values | Where-Object { $_.type -cne 'Microsoft.Resources/deployments' -and -not $_.existing })
    Assert-True 'Roles template declares only role assignments' (
        $roleResources.Count -ge 2 -and
        @($roleResources | Where-Object { $_.type -cne 'Microsoft.Authorization/roleAssignments' }).Count -eq 0
    )

    $lifecycle = Get-Content -LiteralPath (Join-Path $root 'config/deployment/ai_gateway_lifecycle.py') -Raw
    Assert-True 'Stack deletes only unmanaged Gateway resources without deny settings' (
        $lifecycle -match '"--action-on-unmanage", "deleteResources", "--deny-settings-mode", "none"'
    )
    Assert-True 'Roles deploy outside the stack in incremental mode' (
        $lifecycle -match '"deployment", "group", "create"' -and $lifecycle -notmatch '--mode", "Complete'
    )
    Assert-True 'Lifecycle never deletes role assignments or resources by tag' (
        $lifecycle -notmatch '"role", "assignment", "delete"' -and
        $lifecycle -notmatch '"resource", "delete"' -and
        $lifecycle -notmatch 'agent-lz-managed'
    )

    Write-Host "AI Gateway infrastructure contract: $checks checks passed."
}
finally {
    if (Test-Path -LiteralPath $work) {
        Remove-Item -LiteralPath $work -Recurse -Force
    }
}
