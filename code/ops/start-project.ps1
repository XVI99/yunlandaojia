param([switch]$EnableFaultInjection,[switch]$WithoutModel,[switch]$WithCourseServices,[switch]$WithClients,[switch]$WithObservability,[switch]$UseTransformers)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
& (Join-Path $PSScriptRoot 'start-trade.ps1')
& (Join-Path $PSScriptRoot 'start-orders.ps1')
foreach ($name in @('fulfillment','model','agent')) {
    if ($name -eq 'model' -and $WithoutModel) { continue }
    $trackedName=if($name -eq 'model' -and !$UseTransformers){'vllm'}else{$name}
    $pidFile = Join-Path $projectRoot ".runtime/$trackedName.pid"
    if (Test-Path -LiteralPath $pidFile) {
        $savedProcessId = [int](Get-Content -LiteralPath $pidFile)
        $savedProcess=Get-CimInstance Win32_Process -Filter "ProcessId=$savedProcessId"
        if ($savedProcess) {
            $marker=switch($trackedName){'fulfillment'{'jzo2o-fulfillment.jar'} 'agent'{'agent.app:app'} 'model'{'model.serve:app'} 'vllm'{'model/start-vllm.sh'}}
            if(!$savedProcess.CommandLine -or !$savedProcess.CommandLine.Contains($marker)){throw "Saved PID does not belong to $trackedName; inspect the process before starting."}
            Write-Output "$name is already running"; continue
        }
    }
    if ($name -eq 'fulfillment') { & (Join-Path $PSScriptRoot 'start-fulfillment.ps1') -EnableFaultInjection:$EnableFaultInjection }
    elseif ($name -eq 'agent') { & (Join-Path $PSScriptRoot 'start-agent.ps1') }
    else {
        $path=Join-Path $projectRoot '.runtime/runtime.json';$config=Get-Content -LiteralPath $path -Raw|ConvertFrom-Json
        $url=if($UseTransformers){'http://127.0.0.1:11523/v1'}else{'http://127.0.0.1:11524/v1'}
        $config|Add-Member -NotePropertyName MODEL_BASE_URL -NotePropertyValue $url -Force
        $config|ConvertTo-Json -Depth 8|Set-Content -LiteralPath $path
        if($UseTransformers){& (Join-Path $PSScriptRoot 'start-model.ps1')}else{& (Join-Path $PSScriptRoot 'start-vllm.ps1')}
    }
}
if ($WithCourseServices) {
    $marketPidFile=Join-Path $projectRoot '.runtime/jzo2o-market.pid'
    $marketRunning=$false
    if(Test-Path -LiteralPath $marketPidFile){
        $marketProcess=Get-CimInstance Win32_Process -Filter "ProcessId=$([int](Get-Content -LiteralPath $marketPidFile))"
        if($marketProcess){
            if(!$marketProcess.CommandLine -or !$marketProcess.CommandLine.Contains('jzo2o-market.jar')){throw 'Saved market PID belongs to another process.'}
            $marketRunning=$true
        }
    }
    if(!$marketRunning){& (Join-Path $PSScriptRoot 'start-market.ps1')}
    & (Join-Path $PSScriptRoot 'start-course-services.ps1')
}
if ($WithClients) { & (Join-Path $PSScriptRoot 'start-clients.ps1') }
if ($WithObservability) {
    if (!$env:YUNLAN_VM_PASSWORD) {throw 'Set YUNLAN_VM_PASSWORD in the current process for the authenticated metrics tunnel.'}
    & (Join-Path $PSScriptRoot 'start-telemetry-tunnel.ps1')
    & (Join-Path $PSScriptRoot 'start-log-collector.ps1')
}
Write-Output '诊断工作台：http://127.0.0.1:11521/；运行 ops/open-console.ps1 可复制访问密钥并打开页面。'
