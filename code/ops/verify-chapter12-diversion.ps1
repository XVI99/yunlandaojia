$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
$config=Get-Content -LiteralPath (Join-Path $projectRoot '.runtime/runtime.json') -Raw | ConvertFrom-Json
foreach($p in $config.PSObject.Properties){[Environment]::SetEnvironmentVariable($p.Name,[string]$p.Value,'Process')}
$javaExe='F:/_JavaProject/ruoyi/jdkDownload/jdk-11.0.27_windows-x64_bin/jdk-11.0.27/bin/java.exe'
$jar=Join-Path $projectRoot 'jzo2o-code/jzo2o-orders/jzo2o-orders-manager/target/jzo2o-orders-manager.jar'
$testClasses=Join-Path $projectRoot 'jzo2o-code/jzo2o-orders/jzo2o-orders-manager/target/test-classes'
Push-Location $projectRoot
try {
 & $javaExe -Xms64m -Xmx384m -XX:ActiveProcessorCount=2 '-Dfile.encoding=UTF-8' "-Dloader.path=$testClasses" '-Dloader.main=com.jzo2o.orders.manager.service.impl.Chapter12DiversionProbe' -cp $jar org.springframework.boot.loader.PropertiesLauncher '--xxl-job.enable=false' '--app.orders-jobs.enabled=false' '--spring.main.web-application-type=none' '--logging.level.io.seata=warn' '--logging.level.com.jzo2o=info'
 if($LASTEXITCODE -ne 0){throw 'Chapter12 live diversion probe failed'}
} finally { Pop-Location }
