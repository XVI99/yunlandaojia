$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$config = Get-Content -LiteralPath (Join-Path $projectRoot '.runtime/runtime.json') -Raw | ConvertFrom-Json
foreach ($property in $config.PSObject.Properties) { [Environment]::SetEnvironmentVariable($property.Name,[string]$property.Value,'Process') }
$pidPath = Join-Path $projectRoot '.runtime/jzo2o-orders-manager.pid'
if (Test-Path -LiteralPath $pidPath) {
    $savedId = [int](Get-Content -LiteralPath $pidPath)
    $saved = Get-CimInstance Win32_Process -Filter "ProcessId=$savedId"
    if ($saved) {
        if (!$saved.CommandLine.Contains('jzo2o-orders-manager.jar')) { throw 'Saved PID belongs to another process.' }
        Write-Output "OrdersManagerApplication already running (PID $savedId)."; return
    }
}
$javaExe = 'F:/_JavaProject/ruoyi/jdkDownload/jdk-11.0.27_windows-x64_bin/jdk-11.0.27/bin/java.exe'
$jar = Join-Path $projectRoot 'jzo2o-code/jzo2o-orders/jzo2o-orders-manager/target/jzo2o-orders-manager.jar'
$arguments = @('-Xms96m','-Xmx512m','-Dfile.encoding=UTF-8','-XX:ActiveProcessorCount=2','-jar',$jar,'--spring.config.additional-location=file:.runtime/orders-local.properties','--spring.main.allow-bean-definition-overriding=true','--spring.main.allow-circular-references=true')
$process = Start-Process -FilePath $javaExe -ArgumentList $arguments -WindowStyle Hidden -WorkingDirectory $projectRoot -RedirectStandardOutput (Join-Path $projectRoot '.runtime/jzo2o-orders-manager.stdout.log') -RedirectStandardError (Join-Path $projectRoot '.runtime/jzo2o-orders-manager.stderr.log') -PassThru
Set-Content -LiteralPath $pidPath -Value $process.Id
& (Join-Path $PSScriptRoot 'wait-http.ps1') -Url 'http://127.0.0.1:11504/actuator/health'
Write-Output "OrdersManagerApplication started with PID $($process.Id), port 11504."
