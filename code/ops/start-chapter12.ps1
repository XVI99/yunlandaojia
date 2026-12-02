param([switch]$WithClients)
$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
$config=Get-Content -LiteralPath (Join-Path $projectRoot '.runtime/runtime.json') -Raw | ConvertFrom-Json
foreach($p in $config.PSObject.Properties){[Environment]::SetEnvironmentVariable($p.Name,[string]$p.Value,'Process')}
& (Join-Path $PSScriptRoot 'start-first-eight.ps1')
$javaExe='F:/_JavaProject/ruoyi/jdkDownload/jdk-11.0.27_windows-x64_bin/jdk-11.0.27/bin/java.exe'
foreach($kind in @('seize','dispatch')){
 $serviceName="jzo2o-orders-$kind";$port=if($kind -eq 'seize'){11506}else{11507}
 $pidFile=Join-Path $projectRoot ".runtime/$serviceName.pid"
 if(Test-Path -LiteralPath $pidFile){
  $savedId=[int](Get-Content -LiteralPath $pidFile);$existing=Get-CimInstance Win32_Process -Filter "ProcessId=$savedId"
  if($existing){if(!$existing.CommandLine.Contains("$serviceName.jar")){throw 'Saved PID belongs to another process'};Write-Output "$serviceName already running";continue}
 }
 $jar=Join-Path $projectRoot "jzo2o-code/jzo2o-orders/$serviceName/target/$serviceName.jar"
 $args=@('-Xms64m','-Xmx448m','-XX:ActiveProcessorCount=2','-Dfile.encoding=UTF-8','-Duser.timezone=Asia/Shanghai','-jar',$jar,
 '--server.address=127.0.0.1','--spring.cloud.nacos.discovery.ip=127.0.0.1','--app.course-order-pools=true',
 '--spring.datasource.driver-class-name=com.mysql.cj.jdbc.Driver',
 '--spring.redis.host=${INFRA_HOST}','--spring.redis.port=${REDIS_PORT}','--spring.redis.password=${REDIS_PASSWORD}','--spring.redis.database=8',
 '--spring.rabbitmq.host=${INFRA_HOST}','--spring.rabbitmq.username=${FULFILLMENT_MQ_USER}','--spring.rabbitmq.password=${FULFILLMENT_MQ_PASSWORD}','--spring.rabbitmq.virtual-host=/yunlan-fulfillment',
 '--seata.enabled=true','--seata.enable-auto-data-source-proxy=false','--seata.tx-service-group=yunlan-coupon','--seata.registry.type=file','--seata.config.type=file','--seata.service.vgroup-mapping.yunlan-coupon=default','--seata.service.grouplist.default=${SEATA_SERVER}',
 '--jzo2o.es.host=${INFRA_HOST}','--jzo2o.es.port=9200','--xxl-job.enable=true','--xxl-job.admin.address=${ORDER_JOB_ADMIN_ADDRESSES}','--xxl-job.access-token=${ORDER_JOB_TOKEN}',
 "--xxl-job.executor.app-name=$serviceName",'--xxl-job.executor.ip=192.168.101.1',"--xxl-job.executor.port=$($port+30)","--xxl-job.executor.log-path=.runtime/xxl-$kind",'--xxl-job.executor.log-retention-days=7',
 '--logging.level.com.jzo2o=info','--logging.level.io.seata=warn','--logging.level.org.apache.shardingsphere=warn','--server.undertow.accesslog.enabled=false')
 $process=Start-Process -FilePath $javaExe -ArgumentList $args -WindowStyle Hidden -WorkingDirectory $projectRoot -RedirectStandardOutput (Join-Path $projectRoot ".runtime/$serviceName.stdout.log") -RedirectStandardError (Join-Path $projectRoot ".runtime/$serviceName.stderr.log") -PassThru
 Set-Content -LiteralPath $pidFile -Value $process.Id
 $timer=[Diagnostics.Stopwatch]::StartNew()
 while(!(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)){
  if($process.HasExited){throw "$serviceName exited; inspect its .runtime log"}
  if($timer.Elapsed.TotalSeconds -gt 120){throw "$serviceName startup timed out"};Start-Sleep -Milliseconds 500
 }
 Write-Output "$serviceName started: $($process.Id), port $port"
}
if($WithClients){& (Join-Path $PSScriptRoot 'start-clients.ps1')}
