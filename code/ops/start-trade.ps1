$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$config = Get-Content -LiteralPath (Join-Path $projectRoot '.runtime/runtime.json') -Raw | ConvertFrom-Json
if (-not (Test-Path -LiteralPath (Join-Path $projectRoot '.runtime/trade-local.properties'))) { throw 'Run python ops/prepare-trade.py first.' }
foreach ($property in $config.PSObject.Properties) { [Environment]::SetEnvironmentVariable($property.Name,[string]$property.Value,'Process') }
$pidPath = Join-Path $projectRoot '.runtime/trade.pid'
if (Test-Path -LiteralPath $pidPath) {
    $savedId = [int](Get-Content -LiteralPath $pidPath)
    $saved = Get-CimInstance Win32_Process -Filter "ProcessId=$savedId"
    if ($saved) {
        if (!$saved.CommandLine.Contains('jzo2o-trade.jar')) { throw 'Saved PID belongs to another process; inspect it.' }
        Write-Output "Payment service is already running (PID $savedId)."; return
    }
}
$javaExe = 'F:/_JavaProject/ruoyi/jdkDownload/jdk-11.0.27_windows-x64_bin/jdk-11.0.27/bin/java.exe'
$jar = Join-Path $projectRoot 'jzo2o-code/jzo2o-trade/target/jzo2o-trade.jar'
$process = Start-Process -FilePath $javaExe -ArgumentList @('-Xms64m','-Xmx256m','-XX:ActiveProcessorCount=2','-Dfile.encoding=UTF-8','-jar',$jar,'--spring.profiles.active=local','--spring.config.additional-location=file:.runtime/trade-local.properties') -WindowStyle Hidden -WorkingDirectory $projectRoot -RedirectStandardOutput (Join-Path $projectRoot '.runtime/trade.stdout.log') -RedirectStandardError (Join-Path $projectRoot '.runtime/trade.stderr.log') -PassThru
Set-Content -LiteralPath $pidPath -Value $process.Id
& (Join-Path $PSScriptRoot 'wait-http.ps1') -Url 'http://127.0.0.1:11505/trade/doc.html'
Write-Output "Supplied TradeApplication started with PID $($process.Id), port 11505."
