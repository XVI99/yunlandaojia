param()
$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
$settings=Join-Path $projectRoot '.runtime/market-local.properties'
if (!(Test-Path -LiteralPath $settings)) { throw 'Run ops/prepare-market.py first.' }
$pidFile=Join-Path $projectRoot '.runtime/jzo2o-market.pid'
if (Test-Path -LiteralPath $pidFile) {
    $marketPid=[int](Get-Content -LiteralPath $pidFile)
    if (Get-Process -Id $marketPid -ErrorAction SilentlyContinue) { throw 'Market is already running; inspect before restarting.' }
}
$javaExe='F:\_JavaProject\ruoyi\jdkDownload\jdk-11.0.27_windows-x64_bin\jdk-11.0.27\bin\java.exe'
$arguments=@('-Xms64m','-Xmx256m','-Dfile.encoding=UTF-8','-XX:ActiveProcessorCount=2','-jar',
    'jzo2o-code/jzo2o-market/target/jzo2o-market.jar','--spring.profiles.active=local',
    '--spring.config.additional-location=file:.runtime/market-local.properties')
$process=Start-Process -FilePath $javaExe -ArgumentList $arguments -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $projectRoot '.runtime/jzo2o-market.stdout.log') -RedirectStandardError (Join-Path $projectRoot '.runtime/jzo2o-market.stderr.log') -PassThru
Set-Content -LiteralPath $pidFile -Value $process.Id
& (Join-Path $PSScriptRoot 'wait-http.ps1') -Url 'http://127.0.0.1:11510/market/doc.html'
Write-Output "MarketApplication started, PID $($process.Id), http://127.0.0.1:11510/market/doc.html"
