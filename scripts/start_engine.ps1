param([switch]$Register)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$ips = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object {
    $_.InterfaceAlias -like 'vEthernet (WSL*' -and $_.AddressState -eq 'Preferred'
})
if ($ips.Count -ne 1) { throw 'Start Nexent first. Expected a single WSL adapter IPv4 address.' }
Push-Location -LiteralPath $root
try {
    $address = $ips[0].IPAddress
    if ($Register) {
        & '.\.venv\Scripts\python.exe' -B -m scripts.engine_agent $address
    } else {
        & '.\.venv\Scripts\python.exe' -B -m mcp_server.engine_locator --host $address
    }
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
