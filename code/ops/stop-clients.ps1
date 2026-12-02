$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
foreach($name in @('operation','agency','consumer','worker')){
    $file=Join-Path $root ".runtime/client-$name.pid"
    if(!(Test-Path -LiteralPath $file)){continue}
    $savedPid=[int](Get-Content -LiteralPath $file)
    $process=Get-CimInstance Win32_Process -Filter "ProcessId=$savedPid"
    if($process){
        if(!$process.CommandLine -or ($process.CommandLine -notmatch 'vite/bin/vite.js|scripts/uni.cjs')){throw "Unexpected process for $name PID $savedPid"}
        Stop-Process -Id $savedPid -ErrorAction SilentlyContinue
    }
    Remove-Item -LiteralPath $file
    Write-Output "$name client stopped"
}
