param([switch]$WithClients)
$ErrorActionPreference='Stop'
$courseRoot=Split-Path -Parent $PSScriptRoot
& (Join-Path $PSScriptRoot 'start-course-services.ps1') -Services @('jzo2o-foundations','jzo2o-customer','jzo2o-publics')

$marketPidFile=Join-Path $courseRoot '.runtime/jzo2o-market.pid'
$marketRunning=$false
if(Test-Path -LiteralPath $marketPidFile){
    $marketProcess=Get-CimInstance Win32_Process -Filter "ProcessId=$([int](Get-Content -LiteralPath $marketPidFile))"
    if($marketProcess){
        if(!$marketProcess.CommandLine -or !$marketProcess.CommandLine.Contains('jzo2o-market.jar')){
            throw 'Saved market PID belongs to another process; inspect before starting.'
        }
        $marketRunning=$true
    }
}
if($marketRunning){Write-Output 'jzo2o-market already running'}else{& (Join-Path $PSScriptRoot 'start-market.ps1')}
& (Join-Path $PSScriptRoot 'start-trade.ps1')
& (Join-Path $PSScriptRoot 'start-orders.ps1')
& (Join-Path $PSScriptRoot 'start-course-services.ps1') -Services @('jzo2o-gateway')
if($WithClients){& (Join-Path $PSScriptRoot 'start-clients.ps1')}
Write-Output 'Course chapter 1-8 services are running. Gateway: http://127.0.0.1:11500'
