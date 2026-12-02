param([switch]$WithClients)
$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
$config=Get-Content -LiteralPath (Join-Path $projectRoot '.runtime/runtime.json') -Raw | ConvertFrom-Json
foreach($p in $config.PSObject.Properties){[Environment]::SetEnvironmentVariable($p.Name,[string]$p.Value,'Process')}
& (Join-Path $PSScriptRoot 'start-chapter12.ps1')
$serviceName='jzo2o-orders-history';$pidFile=Join-Path $projectRoot ".runtime/$serviceName.pid"
$existing=$null
if(Test-Path -LiteralPath $pidFile){$savedId=[int](Get-Content -LiteralPath $pidFile);$existing=Get-CimInstance Win32_Process -Filter "ProcessId=$savedId"}
if($existing){if(!$existing.CommandLine.Contains("$serviceName.jar")){throw 'Saved PID belongs to another process'};Write-Output "$serviceName already running"}
else {
 $javaExe='F:/_JavaProject/ruoyi/jdkDownload/jdk-11.0.27_windows-x64_bin/jdk-11.0.27/bin/java.exe'
 $jar=Join-Path $projectRoot "jzo2o-code/jzo2o-orders/$serviceName/target/$serviceName.jar"
 $arguments=@('-Xms64m','-Xmx384m','-XX:ActiveProcessorCount=2','-Dfile.encoding=UTF-8','-Duser.timezone=Asia/Shanghai','-jar',$jar,
 '--server.address=127.0.0.1','--spring.cloud.nacos.discovery.ip=127.0.0.1',
 '--spring.datasource.url=jdbc:mysql://${INFRA_HOST}:3306/jzo2o-orders-history?useUnicode=true&characterEncoding=UTF-8&serverTimezone=Asia/Shanghai','--spring.datasource.username=${COURSE_HISTORY_DB_USER}','--spring.datasource.password=${COURSE_HISTORY_DB_PASSWORD}',
 '--spring.redis.host=${INFRA_HOST}','--spring.redis.port=${REDIS_PORT}','--spring.redis.password=${REDIS_PASSWORD}','--spring.redis.database=8',
 '--spring.rabbitmq.host=${INFRA_HOST}','--spring.rabbitmq.username=${FULFILLMENT_MQ_USER}','--spring.rabbitmq.password=${FULFILLMENT_MQ_PASSWORD}','--spring.rabbitmq.virtual-host=/yunlan-fulfillment','--seata.enabled=false',
 '--xxl-job.enable=true','--xxl-job.admin.address=${ORDER_JOB_ADMIN_ADDRESSES}','--xxl-job.access-token=${ORDER_JOB_TOKEN}','--xxl-job.executor.app-name=jzo2o-orders-history','--xxl-job.executor.ip=192.168.101.1','--xxl-job.executor.port=11538','--xxl-job.executor.log-path=.runtime/xxl-history','--xxl-job.executor.log-retention-days=7','--logging.level.com.jzo2o=info','--logging.level.com.alibaba.nacos=warn','--server.undertow.accesslog.enabled=false')
 $p=Start-Process -FilePath $javaExe -ArgumentList $arguments -WindowStyle Hidden -WorkingDirectory $projectRoot -RedirectStandardOutput (Join-Path $projectRoot ".runtime/$serviceName.stdout.log") -RedirectStandardError (Join-Path $projectRoot ".runtime/$serviceName.stderr.log") -PassThru
 Set-Content -LiteralPath $pidFile -Value $p.Id
 $timer=[Diagnostics.Stopwatch]::StartNew()
 while(!(Get-NetTCPConnection -LocalPort 11508 -State Listen -ErrorAction SilentlyContinue)){
  if($p.HasExited){throw "$serviceName exited; inspect its .runtime log"};if($timer.Elapsed.TotalSeconds -gt 120){throw 'History service startup timed out'};Start-Sleep -Milliseconds 500
 }
 Write-Output "$serviceName started: $($p.Id), port 11508"
}
& (Join-Path $PSScriptRoot 'start-agent.ps1')
if($WithClients){& (Join-Path $PSScriptRoot 'start-clients.ps1')}
