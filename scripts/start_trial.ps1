param([Parameter(Mandatory=$true)][ValidateSet('reader','proposer')][string]$Role)
$ErrorActionPreference='Stop'
$addresses=@(Get-NetIPAddress -AddressFamily IPv4 | Where-Object {
    $_.InterfaceAlias -like 'vEthernet (WSL*' -and $_.AddressState -eq 'Preferred'
})
if($addresses.Count -ne 1){throw 'Start Nexent first. Expected one WSL adapter.'}
$address=$addresses[0].IPAddress
$port=if($Role -eq 'reader'){8005}else{8004}
Write-Host "Nexent $Role URL = http://$($address):$port/mcp"
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    & '.\.venv\Scripts\python.exe' -m mcp_server.trial $Role --host $address
    exit $LASTEXITCODE
} finally { Pop-Location }
