$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonExe = Join-Path $projectRoot '.venv-ai/Scripts/python.exe'
$runDirectory = Join-Path $projectRoot '.runtime'
$cfg = Get-Content -LiteralPath (Join-Path $runDirectory 'runtime.json') -Raw | ConvertFrom-Json
if ($cfg.MODEL_BASE_URL) { $env:MODEL_BASE_URL = $cfg.MODEL_BASE_URL }
$env:COURSE_DIAGNOSTIC_URL = if ($cfg.COURSE_DIAGNOSTIC_URL) { $cfg.COURSE_DIAGNOSTIC_URL } else { 'http://127.0.0.1:11504' }
$env:OTEL_SERVICE_NAME = 'yunlan-diagnosis'
$env:OTEL_EXPORTER_OTLP_ENDPOINT = "http://$($cfg.INFRA_HOST):4318"
$env:OTEL_EXPORTER_OTLP_PROTOCOL = 'http/protobuf'
$env:OTEL_METRICS_EXPORTER = 'none'
$env:OTEL_LOGS_EXPORTER = 'none'
$pidFile = Join-Path $runDirectory 'agent.pid'
if (Test-Path -LiteralPath $pidFile) {
    $oldPidValue = [int](Get-Content -LiteralPath $pidFile)
    $existing = Get-CimInstance Win32_Process -Filter "ProcessId=$oldPidValue"
    if ($existing) {
        if (!$existing.CommandLine.Contains('agent.app:app') -and !$existing.CommandLine.Contains('opentelemetry-instrument')) { throw 'Saved agent PID belongs to another process; inspect it before starting.' }
        & (Join-Path $PSScriptRoot 'wait-http.ps1') -Url 'http://127.0.0.1:11521/health'
        Write-Output 'Diagnosis service already running on port 11521.'; return
    }
}
$launchArgs = @('-m','uvicorn','agent.app:app','--host','127.0.0.1','--port','11521')
$launcher = $pythonExe
$instrument = Join-Path $projectRoot '.venv-ai/Scripts/opentelemetry-instrument.exe'
if (Test-Path -LiteralPath $instrument) { $launcher = $instrument; $launchArgs = @($pythonExe) + $launchArgs }
$process = Start-Process -FilePath $launcher -ArgumentList $launchArgs -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runDirectory 'agent.stdout.log') -RedirectStandardError (Join-Path $runDirectory 'agent.stderr.log') -PassThru
Set-Content -LiteralPath $pidFile -Value $process.Id
& (Join-Path $PSScriptRoot 'wait-http.ps1') -Url 'http://127.0.0.1:11521/health'
$listener = Get-NetTCPConnection -LocalPort 11521 -State Listen | Select-Object -First 1
$serverProcess = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
if ($serverProcess.CommandLine -and $serverProcess.CommandLine.Contains('agent.app:app')) { Set-Content -LiteralPath $pidFile -Value $serverProcess.ProcessId }
Write-Output "Diagnosis service started with PID $($process.Id), http://127.0.0.1:11521/docs"
