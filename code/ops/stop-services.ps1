param([ValidateSet('trade','fulfillment','agent','model','vllm','clients','jzo2o-orders-manager','jzo2o-market','jzo2o-foundations','jzo2o-customer','jzo2o-gateway','jzo2o-publics','all')][string]$Service = 'all')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
if($Service -in @('vllm','all')){& (Join-Path $PSScriptRoot 'stop-vllm.ps1');if($Service -eq 'vllm'){return}}
if($Service -in @('clients','all')){& (Join-Path $PSScriptRoot 'stop-clients.ps1');if($Service -eq 'clients'){return}}
if($Service -eq 'all'){
    foreach($name in @('telemetry-tunnel','log-collector')){
        $file=Join-Path $projectRoot ".runtime/$name.pid"
        if(!(Test-Path -LiteralPath $file)){continue}
        $savedPid=[int](Get-Content -LiteralPath $file);$process=Get-CimInstance Win32_Process -Filter "ProcessId=$savedPid"
        if($process){
            if(!$process.CommandLine -or !$process.CommandLine.Contains("ops/$name.py")){throw "Unexpected $name process"}
            foreach($child in @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$savedPid")){if($child.CommandLine -and $child.CommandLine.Contains("ops/$name.py")){Stop-Process -Id $child.ProcessId -ErrorAction SilentlyContinue}}
            Stop-Process -Id $savedPid -ErrorAction SilentlyContinue
        }
        Remove-Item -LiteralPath $file
    }
}
$servicesToStop = if ($Service -eq 'all') { @('model','agent','jzo2o-orders-manager','fulfillment','trade','jzo2o-market','jzo2o-gateway','jzo2o-customer','jzo2o-foundations','jzo2o-publics') } else { @($Service) }
foreach ($serviceName in $servicesToStop) {
    $pidFile = Join-Path $projectRoot ".runtime/$serviceName.pid"
    if (!(Test-Path -LiteralPath $pidFile)) { continue }
    $processIdValue = [int](Get-Content -LiteralPath $pidFile)
    $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId=$processIdValue"
    if ($processInfo) {
        $expectedMarker = switch ($serviceName) { 'trade' { 'jzo2o-trade.jar' } 'fulfillment' { 'jzo2o-fulfillment.jar' } 'agent' { 'agent.app:app' } 'model' { 'model.serve:app' } default { "$serviceName.jar" } }
        if (!$processInfo.CommandLine -or !$processInfo.CommandLine.Contains($expectedMarker)) { throw "PID $processIdValue does not match the expected $serviceName process." }
        $childProcesses = @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$processIdValue")
        foreach ($childProcess in $childProcesses) {
            if ($childProcess.CommandLine -and $childProcess.CommandLine.Contains($expectedMarker)) { Stop-Process -Id $childProcess.ProcessId -ErrorAction SilentlyContinue }
        }
        Stop-Process -Id $processIdValue -ErrorAction SilentlyContinue
        Wait-Process -Id $processIdValue -Timeout 15 -ErrorAction SilentlyContinue
    }
    Remove-Item -LiteralPath $pidFile
    Write-Output "$serviceName stopped."
}
