param(
    [Parameter(Mandatory = $true)][string]$Profile,
    [ValidateSet('Start', 'Stop', 'StopProduct', 'RestartProduct')][string]$Action = 'Start'
)

& (Join-Path $PSScriptRoot 'runtime/communication_product.ps1') @PSBoundParameters
