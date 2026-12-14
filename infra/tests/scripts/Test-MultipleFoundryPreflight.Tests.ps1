<#
.SYNOPSIS
    Exercises both preprovision wrappers with and without additional projects.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) { $python = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $python) { throw 'Python is required for the preprovision wrapper regression tests.' }

Push-Location $root
try {
    $testFile = Join-Path (Join-Path $root 'tests') 'test_infra_provider_hooks.py'
    & $python.Source -m pytest $testFile -q -k 'project-bypass or single-bypass'
    if ($LASTEXITCODE -ne 0) { throw 'Additional Foundry preprovision wrapper regression tests failed.' }
}
finally {
    Pop-Location
}
