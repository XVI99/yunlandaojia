param([switch]$EnableFaultInjection)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$runtimeConfig = Get-Content -LiteralPath (Join-Path $projectRoot '.runtime/runtime.json') -Raw | ConvertFrom-Json
foreach ($property in $runtimeConfig.PSObject.Properties) { [Environment]::SetEnvironmentVariable($property.Name, [string]$property.Value, 'Process') }
if (-not $runtimeConfig.TRADE_INTERNAL_KEY) { throw 'Run python ops/prepare-trade.py first.' }
$env:FAULTS_ENABLED = $EnableFaultInjection.IsPresent.ToString().ToLowerInvariant()
$javaExe = 'F:\_JavaProject\ruoyi\jdkDownload\jdk-11.0.27_windows-x64_bin\jdk-11.0.27\bin\java.exe'
$jarPath = Join-Path $projectRoot 'jzo2o-code/jzo2o-fulfillment/target/jzo2o-fulfillment.jar'
$runDirectory = Join-Path $projectRoot '.runtime'
$existingPidFile = Join-Path $runDirectory 'fulfillment.pid'
if (Test-Path -LiteralPath $existingPidFile) {
    $existingPidValue = [int](Get-Content -LiteralPath $existingPidFile)
    if (Get-Process -Id $existingPidValue -ErrorAction SilentlyContinue) { throw 'Fulfillment process is already running; inspect before restarting.' }
}
$javaArguments = @('-Xms128m','-Xmx768m')
$otelAgent = Join-Path $runDirectory 'observability/opentelemetry-javaagent.jar'
if (Test-Path -LiteralPath $otelAgent) {
    $javaArguments += @("-javaagent:$otelAgent",'-Dotel.service.name=yunlan-fulfillment',"-Dotel.exporter.otlp.endpoint=http://$($runtimeConfig.INFRA_HOST):4318",'-Dotel.exporter.otlp.protocol=http/protobuf','-Dotel.metrics.exporter=none','-Dotel.logs.exporter=none')
}
$javaArguments += @('-jar', $jarPath)
$process = Start-Process -FilePath $javaExe -ArgumentList $javaArguments -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runDirectory 'fulfillment.stdout.log') -RedirectStandardError (Join-Path $runDirectory 'fulfillment.stderr.log') -PassThru
Set-Content -LiteralPath $existingPidFile -Value $process.Id
& (Join-Path $PSScriptRoot 'wait-http.ps1') -Url 'http://127.0.0.1:11520/actuator/health'
Write-Output "Fulfillment started with PID $($process.Id), http://127.0.0.1:11520/actuator/health"
