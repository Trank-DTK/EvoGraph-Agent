$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$ips = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object {
    $_.InterfaceAlias -like 'vEthernet (WSL*' -and $_.AddressState -eq 'Preferred'
})
if ($ips.Count -ne 1) { throw 'Start Nexent first. Expected a single WSL adapter IPv4 address.' }
$address = $ips[0].IPAddress
Write-Host "Nexent MCP URL = http://$($address):8002/mcp"
Push-Location -LiteralPath $root
try {
    & '.\.venv\Scripts\python.exe' -m mcp_server.public --domain fixture --host $address
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
