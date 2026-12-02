param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('kv', 'moe-gpu', 'moe-ram', 'moe-cache')]
    [string]$Mode,
    [Parameter(Mandatory = $true)]
    [string]$Server,
    [Parameter(Mandatory = $true)]
    [string]$Model,
    [Parameter(Mandatory = $true)]
    [string]$Gpu,
    [int]$OffloadLayers = 24,
    [int]$ExpertCacheMiB = 4096,
    [int]$Threads = 6,
    [string]$Log,
    [string]$Trace
)
$ErrorActionPreference = 'Stop'
if ($OffloadLayers -lt 1 -or $ExpertCacheMiB -lt 1 -or $Threads -lt 1) {
    throw 'OffloadLayers, ExpertCacheMiB and Threads must be positive.'
}
$serverPath = (Resolve-Path -LiteralPath $Server).Path
$modelPath = (Resolve-Path -LiteralPath $Model).Path
$previousGpu = $env:CUDA_VISIBLE_DEVICES
$previousOrder = $env:CUDA_DEVICE_ORDER
$previousTrace = $env:LLAMA_MOE_CACHE_TRACE
try {
    $env:CUDA_DEVICE_ORDER = 'PCI_BUS_ID'
    $env:CUDA_VISIBLE_DEVICES = $Gpu
    $env:LLAMA_MOE_CACHE_TRACE = $null
    $arguments = @(
        '-m', $modelPath, '--host', '127.0.0.1', '--fit', 'off',
        '-ngl', 'all', '-np', '1', '-t', "$Threads", '-tb', "$Threads",
        '--cache-reuse', '0', '--cache-ram', '0'
    )
    if ($Mode -eq 'kv') {
        $arguments += @('--port', '8081', '-c', '16384')
    } else {
        $arguments += @('--port', '8082', '-c', '2048')
        if ($Mode -ne 'moe-gpu') {
            $arguments += @('--n-cpu-moe', "$OffloadLayers")
            $cache = if ($Mode -eq 'moe-cache') { "$ExpertCacheMiB" } else { '0' }
            $arguments += @('--moe-cache-mib', $cache, '--moe-cache-cpu-share', '0')
        }
        if ($Mode -eq 'moe-cache' -and ($Log -or $Trace)) {
            $arguments += @('-lv', '4')
        }
        if ($Mode -eq 'moe-cache' -and $Trace) {
            $env:LLAMA_MOE_CACHE_TRACE = $Trace
        }
    }
    if ($Log) {
        # llama.cpp diagnostics go to stderr. Keep the stream visible and save it.
        $ErrorActionPreference = 'Continue'
        & $serverPath @arguments 2>&1 | Tee-Object -FilePath $Log
    } else {
        & $serverPath @arguments
    }
    if ($LASTEXITCODE -ne 0) { throw "llama-server exit code $LASTEXITCODE" }
} finally {
    $env:CUDA_VISIBLE_DEVICES = $previousGpu
    $env:CUDA_DEVICE_ORDER = $previousOrder
    $env:LLAMA_MOE_CACHE_TRACE = $previousTrace
}
