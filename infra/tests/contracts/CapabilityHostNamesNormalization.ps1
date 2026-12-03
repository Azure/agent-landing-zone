# Exact inverse of the reviewed #969 native naming/host-input delta.
# Existing historical fingerprints and all other graph checks stay unchanged.
function Get-CapabilityHostNamesProjection {
    $fixture = Get-Content (Join-Path $PSScriptRoot 'fixtures\capability-host-names-normalization.json') -Raw |
        ConvertFrom-Json -AsHashtable -Depth 100
    return $fixture.projection
}
