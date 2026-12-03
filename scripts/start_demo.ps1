param(
    [ValidateSet('csl', 'libras')][string]$Language = 'csl',
    [ValidateRange(0, 32)][int]$Camera = 0,
    [string]$Video,
    [switch]$Manual,
    [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot),
    [switch]$NoLaunch
)

& (Join-Path $PSScriptRoot 'runtime/start_demo.ps1') @PSBoundParameters
