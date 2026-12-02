param([switch]$WithClients)
$ErrorActionPreference='Stop'
& (Join-Path $PSScriptRoot 'start-course-services.ps1') -Services @('jzo2o-foundations','jzo2o-customer','jzo2o-publics','jzo2o-gateway')
if ($WithClients) { & (Join-Path $PSScriptRoot 'start-clients.ps1') }
Write-Output 'Chapter 11 services ready. Worker: http://127.0.0.1:5176; Agency: http://127.0.0.1:6001; Operation: http://127.0.0.1:3000'
