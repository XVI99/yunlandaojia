$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
wsl.exe -d Ubuntu-24.04 -- /home/lyj15/.venvs/yunlan-vllm/bin/python /mnt/f/_JavaProject/yunlandaojia/code/model/stop_vllm.py
if ($LASTEXITCODE -ne 0) {throw 'Inspect project vLLM process before continuing.'}
$pidFile=Join-Path $root '.runtime/vllm.pid'
if(Test-Path -LiteralPath $pidFile){Remove-Item -LiteralPath $pidFile}
