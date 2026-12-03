param(
    [string]$EnvPrefix = (Join-Path $PSScriptRoot '..\.conda-env'),
    [string]$Proxy = '',
    [switch]$SkipCreate,
    [switch]$SkipTorch
)

& (Join-Path $PSScriptRoot 'recognition/setup_unisign_env.ps1') @PSBoundParameters
