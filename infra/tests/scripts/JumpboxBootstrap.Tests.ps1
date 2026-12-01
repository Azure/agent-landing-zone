$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$installer = Join-Path $repoRoot 'scripts\infra\install.ps1'
$tokens = $null
$parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($installer, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count) { throw ($parseErrors | Out-String) }

# Exercise the real checkout/auth/init/component statements, not the machine
# installer. Every external command in this slice is replaced below.
$statements = @($ast.EndBlock.Statements)
$start = @($statements | Where-Object { $_.Extent.Text -ceq 'write-host "Cloning Agent Landing Zone repo"' })
$end = @($statements | Where-Object { $_.Extent.Text -ceq 'write-host "Installation completed successfully!"' })
if ($start.Count -ne 1 -or $end.Count -ne 1) { throw 'Unable to isolate jumpbox environment setup safely.' }
$setup = [scriptblock]::Create(($statements | Where-Object {
    $_.Extent.StartOffset -ge $start[0].Extent.StartOffset -and
    $_.Extent.EndOffset -lt $end[0].Extent.StartOffset
} | ForEach-Object { $_.Extent.Text }) -join "`n")
$releasedManifest = Get-Content (Join-Path $repoRoot 'manifest.json') -Raw

function Test-Setup {
    param([string]$Failure = '', [switch]$LowBudget, [switch]$Override, [switch]$SingleExtra, [switch]$CaseVariantTag)
    $clones = [System.Collections.Generic.List[object]]::new()
    $nativeCalls = [System.Collections.Generic.List[object]]::new()
    $envCalls = [System.Collections.Generic.List[string]]::new()
    $copies = [System.Collections.Generic.List[string]]::new()
    $manifestReads = [System.Collections.Generic.List[string]]::new()
    $release = 'v99.1.2'
    $azureTenantID = 'fixture-tenant'
    $azureSubscriptionID = 'fixture-subscription'
    $AzureResourceGroupName = 'fixture-foundry'
    $azureLocation = 'swedencentral'
    $AzdEnvName = 'fixture'
    $resourceToken = 'fixture'
    $useUAI = 'false'
    $azdExe = 'Invoke-MockedAzd'
    $expectedManifest = $releasedManifest | ConvertFrom-Json
    $ExtraRepoUrls = $expectedManifest.components.repo -join ','
    $ExtraRepoTags = $expectedManifest.components.tag -join ','
    $ExtraRepoNames = $expectedManifest.components.name -join ','
    if ($Override) {
        $ExtraRepoTags = (@('v99.2.0') + @($expectedManifest.components.tag | Select-Object -Skip 1)) -join ','
    }
    if ($CaseVariantTag) {
        $ExtraRepoTags = (@($expectedManifest.components[0].tag.ToUpperInvariant()) + @($expectedManifest.components.tag | Select-Object -Skip 1)) -join ','
    }
    if ($SingleExtra) {
        $ExtraRepoUrls = 'https://github.com/fixture/custom.git'
        $ExtraRepoTags = 'v1.2.3'
        $ExtraRepoNames = 'custom'
    }
    function mkdir { param($Path, $ea) }
    function Set-Location { param($Path) }
    function Test-Path { param($Path) return $true }
    function Get-Content {
        param($Path)
        $manifestReads.Add($Path)
        if ($Path -cne 'C:\github\ai-lz\manifest.json') { throw "Unexpected manifest: $Path" }
        return $releasedManifest
    }
    function Copy-Item { param($Path, $Destination, [switch]$Recurse, [switch]$Force) $copies.Add($Destination) }
    function git { }
    function az { $script:LASTEXITCODE = 0 }
    function Invoke-MockedAzd { $envCalls.Add(($args -join ' ')) }
    function Test-BudgetAtLeast { param($Seconds) return -not $LowBudget }
    function Get-RemainingBudgetSec { if ($LowBudget) { return 100 } return 4000 }
    function Invoke-GitCloneWithTimeout {
        param($Url, $Tag, $Destination, $TimeoutSec)
        $clones.Add(@{ Url = $Url; Tag = $Tag; Destination = $Destination; Timeout = $TimeoutSec })
        $script:LASTEXITCODE = if ($Failure -eq 'clone') { 23 } else { 0 }
    }
    function Invoke-NativeWithTimeout {
        param($FilePath, $Arguments, $WorkingDirectory, $TimeoutSec, $Label)
        $nativeCalls.Add(@{ Arguments = $Arguments; Directory = $WorkingDirectory; Timeout = $TimeoutSec; Label = $Label })
        if ($Failure -eq $Label) { return 23 }
        return 0
    }

    $caught = $null
    try { & $setup }
    catch { $caught = $_ }
    if ($Failure) {
        if (-not $caught -or $caught.Exception.Message -notmatch 'exit=23') {
            throw "Core failure '$Failure' was not propagated: $caught"
        }
        if ($clones.Count -ne 1 -or $envCalls.Count -ne 0 -or $copies.Count -ne 0) {
            throw "Core failure '$Failure' continued initialization."
        }
        return
    }
    if ($caught) { throw $caught }
    if ($clones[0].Url -cne 'https://github.com/Azure/agent-landing-zone.git' -or
        $clones[0].Tag -cne $release -or $clones[0].Destination -cne 'C:\github\ai-lz') {
        throw 'Main checkout must use the requested umbrella release in the existing location.'
    }
    if ($nativeCalls.Count -ne 2 -or $nativeCalls[0].Timeout -ne 180 -or
        $nativeCalls[1].Timeout -ne 300 -or $nativeCalls[1].Directory -cne 'C:\github\ai-lz' -or
        ($nativeCalls[1].Arguments -join ' ') -cne 'init -e fixture --subscription fixture-subscription --location swedencentral') {
        throw 'azd auth/init lost its bounded execution or repository context.'
    }
    if ($manifestReads.Count -ne 1 -or
        'env set DEPLOY_SOFTWARE false' -notin $envCalls -or
        'env set AZURE_RESOURCE_GROUP fixture-foundry' -notin $envCalls) {
        throw 'Checkout manifest and reusable azd environment were not initialized.'
    }
    $expectedClones = 1
    if (-not $LowBudget) {
        $expectedClones += $expectedManifest.components.Count
        if ($Override -or $SingleExtra -or $CaseVariantTag) { $expectedClones++ }
        for ($i = 0; $i -lt $expectedManifest.components.Count; $i++) {
            $component = $expectedManifest.components[$i]
            $clone = $clones[$i + 1]
            if ($clone.Url -cne $component.repo -or $clone.Tag -cne $component.tag -or
                $clone.Destination -cne "C:\github\$($component.name)" -or $clone.Timeout -ne 900) {
                throw 'Component checkout differs from the cloned repository manifest.'
            }
        }
    }
    if ($clones.Count -ne $expectedClones -or $copies.Count -ne ($expectedClones - 1)) {
        throw 'Components were cloned twice or skipped, or azd context was not copied.'
    }
    if ($Override -and $clones[-1].Tag -cne 'v99.2.0') { throw 'Local component override was discarded.' }
    if ($CaseVariantTag -and $clones[-1].Tag -cne $expectedManifest.components[0].tag.ToUpperInvariant()) {
        throw 'A case-sensitive Git tag override was discarded.'
    }
    if ($SingleExtra -and ($clones[-1].Tag -cne 'v1.2.3' -or $clones[-1].Destination -cne 'C:\github\custom')) {
        throw 'Single additional repository was not preserved.'
    }
}

$originalPath = $env:PATH
$originalSkip = $env:AZD_SKIP_FIRST_RUN
try {
    Test-Setup
    Test-Setup -Override
    Test-Setup -SingleExtra
    Test-Setup -CaseVariantTag
    Test-Setup -LowBudget
    foreach ($failure in @('clone', 'azd-auth-login', 'azd-init')) { Test-Setup -Failure $failure }
    Write-Host 'Jumpbox bootstrap tests passed: checkout/init, manifest components, deduplication, overrides, budget and fatal core failures.'
}
finally {
    $env:PATH = $originalPath
    $env:AZD_SKIP_FIRST_RUN = $originalSkip
}
