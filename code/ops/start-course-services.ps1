param([string[]]$Services = @('jzo2o-foundations','jzo2o-customer','jzo2o-gateway'))
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$javaExe = 'F:\_JavaProject\ruoyi\jdkDownload\jdk-11.0.27_windows-x64_bin\jdk-11.0.27\bin\java.exe'
$allowed = @('jzo2o-foundations','jzo2o-customer','jzo2o-gateway','jzo2o-publics')
$runtimePath=Join-Path $projectRoot '.runtime/runtime.json'
$courseRuntime=if(Test-Path -LiteralPath $runtimePath){Get-Content -LiteralPath $runtimePath -Raw|ConvertFrom-Json}else{$null}
foreach ($serviceName in $Services) {
    if ($serviceName -notin $allowed) { throw 'Unknown course service' }
    $jarPath = Join-Path $projectRoot "jzo2o-code/$serviceName/target/$serviceName.jar"
    $pidFile = Join-Path $projectRoot ".runtime/$serviceName.pid"
    if (Test-Path -LiteralPath $pidFile) {
        $oldProcessValue = [int](Get-Content -LiteralPath $pidFile)
        $oldProcess=Get-CimInstance Win32_Process -Filter "ProcessId=$oldProcessValue"
        if ($oldProcess) {
            if(!$oldProcess.CommandLine -or !$oldProcess.CommandLine.Contains("$serviceName.jar")){throw "Saved PID does not belong to $serviceName; inspect before starting."}
            Write-Output "$serviceName already running"; continue
        }
    }
    $ossSavedEnvironment=@{}
    $arguments = @('-Xms64m','-Xmx320m','-Dfile.encoding=UTF-8','-XX:ActiveProcessorCount=2','-jar',$jarPath,'--spring.cloud.nacos.discovery.ip=127.0.0.1','--server.address=127.0.0.1','--logging.level.com.jzo2o=info','--server.undertow.accesslog.enabled=false')
    if($serviceName -eq 'jzo2o-foundations'){
        $arguments+='--spring.config.additional-location=file:.runtime/foundations-local.properties'
    }else{$arguments+='--xxl-job.enable=false'}
    if($serviceName -eq 'jzo2o-customer'){
        foreach($p in $courseRuntime.PSObject.Properties){[Environment]::SetEnvironmentVariable($p.Name,[string]$p.Value,'Process')}
        $arguments+=@('--spring.rabbitmq.host=${INFRA_HOST}','--spring.rabbitmq.username=${FULFILLMENT_MQ_USER}','--spring.rabbitmq.password=${FULFILLMENT_MQ_PASSWORD}','--spring.rabbitmq.virtual-host=/yunlan-fulfillment','--jzo2o.es.host=${INFRA_HOST}','--jzo2o.es.port=9200')
    }
    if($serviceName -eq 'jzo2o-publics' -and (Test-Path -LiteralPath (Join-Path $projectRoot '.runtime/oss-local.yml'))){
        $ossPython='C:/Users/Lyj15/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
        $ossParser="import sys,json;sys.path.insert(0,sys.argv[2]);import yaml;print(json.dumps(yaml.safe_load(open(sys.argv[1],encoding='utf-8-sig'))['ali']['oss']))"
        $ossOptions=(& $ossPython -c $ossParser (Join-Path $projectRoot '.runtime/oss-local.yml') (Join-Path $projectRoot '.venv-ops/Lib/site-packages')) | ConvertFrom-Json
        if($LASTEXITCODE -ne 0){throw 'Unable to parse local OSS configuration'}
        # Command-line placeholders take precedence over Nacos. Secrets stay in the child environment.
        foreach($entry in @(@('enable','enable'),@('endpoint','endpoint'),@('bucketName','bucket-name'),@('accessKeyId','access-key-id'),@('accessKeySecret','access-key-secret'),@('regionalTransport','regional-transport'),@('previewBaseUrl','preview-base-url'),@('previewTtlSeconds','preview-ttl-seconds'))){
            $optionValue=$ossOptions.($entry[0])
            if($null -ne $optionValue){
                $envName='YUNLAN_OSS_'+$entry[0].ToUpperInvariant()
                $ossSavedEnvironment[$envName]=[Environment]::GetEnvironmentVariable($envName,'Process')
                [Environment]::SetEnvironmentVariable($envName,[string]$optionValue,'Process')
                $arguments+=('--ali.oss.'+$entry[1]+'=${'+$envName+'}')
            }
        }
    }
    if($courseRuntime.COURSE_REDIS_HOST){
        $env:YUNLAN_COURSE_REDIS_PASSWORD=[string]$courseRuntime.COURSE_REDIS_PASSWORD
        $arguments+=@("--spring.redis.host=$($courseRuntime.COURSE_REDIS_HOST)","--spring.redis.port=$($courseRuntime.COURSE_REDIS_PORT)",'--spring.redis.password=${YUNLAN_COURSE_REDIS_PASSWORD}')
    }
    try {
        $process = Start-Process -FilePath $javaExe -ArgumentList $arguments -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $projectRoot ".runtime/$serviceName.stdout.log") -RedirectStandardError (Join-Path $projectRoot ".runtime/$serviceName.stderr.log") -PassThru
    } finally { foreach($name in $ossSavedEnvironment.Keys){ [Environment]::SetEnvironmentVariable($name,$ossSavedEnvironment[$name],'Process') } }
    Set-Content -LiteralPath $pidFile -Value $process.Id
    $servicePort=@{'jzo2o-foundations'=11509;'jzo2o-customer'=11502;'jzo2o-publics'=11503;'jzo2o-gateway'=11500}[$serviceName]
    $readyTimer=[Diagnostics.Stopwatch]::StartNew()
    while(!(Get-NetTCPConnection -LocalPort $servicePort -State Listen -ErrorAction SilentlyContinue)){
        if($process.HasExited){throw "$serviceName exited during startup; inspect .runtime/$serviceName.stderr.log"}
        if($readyTimer.Elapsed.TotalSeconds -gt 90){throw "$serviceName did not listen on port $servicePort within 90 seconds"}
        Start-Sleep -Milliseconds 500
    }
    Write-Output "$serviceName started: $($process.Id)"
}
