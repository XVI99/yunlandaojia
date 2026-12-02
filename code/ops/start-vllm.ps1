param([switch]$Quantized,[switch]$Balanced)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$runDirectory = Join-Path $projectRoot '.runtime'
if (Get-NetTCPConnection -LocalPort 11524 -State Listen -ErrorAction SilentlyContinue) { throw 'Port 11524 already in use; inspect the existing model service.' }
# WSL can retain a skewed clock after the host resumes; trace queries require comparable timestamps.
$linuxEpoch = [long](& wsl.exe -d Ubuntu-24.04 -- date +%s)
if($LASTEXITCODE -ne 0){throw 'Cannot read the WSL clock.'}
$hostEpoch = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
if([Math]::Abs($hostEpoch-$linuxEpoch) -gt 5){
    & wsl.exe -d Ubuntu-24.04 -u root -- date -u -s "@$hostEpoch" > $null
    if($LASTEXITCODE -ne 0){throw 'WSL clock differs from the host; synchronize it before starting telemetry.'}
    Write-Output 'Synchronized WSL clock with Windows for trace timestamps.'
}
$mode=if($Balanced){'awq-balanced'}elseif($Quantized){'awq'}else{'lora'}
$process = Start-Process -FilePath 'wsl.exe' -ArgumentList @('-d','Ubuntu-24.04','--','bash','/mnt/f/_JavaProject/yunlandaojia/code/model/start-vllm.sh',$mode) -WindowStyle Hidden -WorkingDirectory $projectRoot -RedirectStandardOutput (Join-Path $runDirectory 'vllm.stdout.log') -RedirectStandardError (Join-Path $runDirectory 'vllm.stderr.log') -PassThru
Set-Content -LiteralPath (Join-Path $runDirectory 'vllm.pid') -Value $process.Id
& (Join-Path $PSScriptRoot 'wait-http.ps1') -Url 'http://127.0.0.1:11524/health' -TimeoutSeconds 180
