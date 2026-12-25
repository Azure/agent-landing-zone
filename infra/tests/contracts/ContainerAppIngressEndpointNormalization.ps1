# Exact, bounded inverse of the no-ingress endpoint fix. AVM reports the
# literal 'IngressDisabled' as the FQDN of an app without ingress, which Bicep
# published as an App Configuration endpoint and recorded in deployment
# metadata. Bicep now derives "no ingress" from disable_ingress, matching
# Terraform and live ARM. The fixture pins the complete compiled before/after
# value of each changed property; any other change still reaches the
# historical fingerprints.
function ConvertTo-PreContainerAppIngressEndpointGraph {
    param([Parameter(Mandatory)] $Template)
    $copy = ConvertTo-Json -InputObject $Template -Depth 100 -Compress |
        ConvertFrom-Json -AsHashtable -Depth 100
    $fixture = Get-Content (Join-Path $PSScriptRoot 'fixtures\container-app-ingress-endpoint-normalization.json') -Raw |
        ConvertFrom-Json -AsHashtable -Depth 100
    foreach ($mutation in $fixture.mutations) {
        $parts = $mutation.path.Trim('/').Split('/')
        $parent = $copy
        foreach ($part in $parts[0..($parts.Count - 2)]) {
            $next = $null
            if ($parent -is [System.Collections.IList]) { $next = $parent[[int]$part] }
            elseif ($parent -is [System.Collections.IDictionary] -and $parent.Contains($part)) { $next = $parent[$part] }
            if ($null -eq $next) { throw "SCOPED: missing reviewed value at $($mutation.path)." }
            $parent = $next
        }
        $leaf = $parts[-1]
        $isList = $parent -is [System.Collections.IList]
        if (-not $isList -and -not ($parent -is [System.Collections.IDictionary] -and $parent.Contains($leaf))) {
            throw "SCOPED: missing reviewed value at $($mutation.path)."
        }
        $actual = $null
        if ($isList) { $actual = $parent[[int]$leaf] } else { $actual = $parent[$leaf] }
        Assert-ScopedValue $actual $mutation.after $mutation.path
        if ($isList) { $parent[[int]$leaf] = $mutation.before } else { $parent[$leaf] = $mutation.before }
    }
    return $copy
}
