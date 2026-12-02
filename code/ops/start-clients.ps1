$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$nodeExe='C:/Program Files/nodejs/node.exe'
foreach ($client in @(@('operation','jzo2o-yunying',3000),@('agency','jzo2o-provider-agency',6001),@('consumer','jzo2o-consumer',5175),@('worker','jzo2o-provider-personal',5176))) {
    $name=$client[0];$directory=Join-Path $root "jzo2o-front/$($client[1])";$port=$client[2]
    $pidFile=Join-Path $root ".runtime/client-$name.pid"
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { Write-Output "$name port $port already listening";continue }
    $entry=if($name -in @('consumer','worker')){'scripts/uni.cjs'}else{'node_modules/vite/bin/vite.js'}
    $arguments=@($entry,'--host','127.0.0.1','--port',"$port",'--strictPort')
    $process=Start-Process -FilePath $nodeExe -ArgumentList $arguments -WorkingDirectory $directory -WindowStyle Hidden -RedirectStandardOutput (Join-Path $root ".runtime/client-$name.stdout.log") -RedirectStandardError (Join-Path $root ".runtime/client-$name.stderr.log") -PassThru
    Set-Content -LiteralPath $pidFile -Value $process.Id
    Write-Output "$name started: http://127.0.0.1:$port"
}
