[CmdletBinding()]
param([string]$MainFile = (Join-Path $PSScriptRoot '..\..\bicep\main.bicep'))

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'ScopedResourceGroupNormalization.ps1')
$repoRoot = (Resolve-Path (Join-Path (Split-Path $MainFile -Parent) '..\..')).Path
$compiled = Join-Path ([System.IO.Path]::GetTempPath()) "jumpbox-contract-$([guid]::NewGuid().ToString('N')).json"
try {
    & az bicep build --file $MainFile --outfile $compiled
    if ($LASTEXITCODE -ne 0) { throw 'Jumpbox contract compilation failed.' }
    $actual = Get-Content $compiled -Raw | ConvertFrom-Json -AsHashtable -Depth 100
    $projection = Get-JumpboxBootstrapProjection
    $null = Invoke-ScopedProjection ($actual | ConvertTo-Json -Depth 100 | ConvertFrom-Json -AsHashtable -Depth 100) $projection
    Assert-ScopedValue $actual.resources.cse.condition `
        "[and(variables('_deployJumpbox'), parameters('deploySoftware'))]" '/cse/featureGate'
    Assert-ScopedValue $actual.resources.cse.properties.parameters.fileUris.value `
        "[variables('_fileUris')]" '/cse/fileUris'
    foreach ($hostName in @('github.com', 'raw.githubusercontent.com')) {
        if ($hostName -notin $actual.resources.firewall.properties.template.variables._firewallEssentialGitHubFqdns) {
            throw "Jumpbox download/clone host missing from firewall: $hostName"
        }
    }

    function Assert-NoRetiredBootstrapReference([string]$Text) {
        if ($Text -match '(?i)bicep-ptn-aiml-landing-zone') {
            throw 'Retired foundation reference in operational source.'
        }
    }
    foreach ($mutation in @(
        'https://raw.githubusercontent.com/Azure/bicep-ptn-aiml-landing-zone/refs/tags/v2.7.3/install.ps1',
        "git clone https://github.com/azure/bicep-ptn-aiml-landing-zone"
    )) {
        $rejected = $false
        try { Assert-NoRetiredBootstrapReference $mutation }
        catch { $rejected = $true }
        if (-not $rejected) { throw 'Runtime reference guard accepted a retired bootstrap dependency.' }
    }
    $files = & git -C $repoRoot ls-files --cached --others --exclude-standard -- infra scripts
    if ($LASTEXITCODE -ne 0) { throw 'Unable to enumerate operational sources.' }
    foreach ($file in $files) {
        if ($file -match '^infra/(tests|terraform/tests)/' -or
            [System.IO.Path]::GetExtension($file) -notin @('.bicep', '.tf', '.json', '.ps1', '.sh')) { continue }
        try { Assert-NoRetiredBootstrapReference (Get-Content (Join-Path $repoRoot $file) -Raw) }
        catch { throw "${file}: $($_.Exception.Message)" }
    }
    Write-Host 'Jumpbox bootstrap contract passed: release pin, CSE gate, GitHub egress and retired runtime reference guard.'
}
finally {
    if (Test-Path $compiled) { Remove-Item -LiteralPath $compiled -Force }
}
