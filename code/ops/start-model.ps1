$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$adapterPath = Join-Path $projectRoot 'model-output/lora/adapter/adapter_config.json'
if (!(Test-Path -LiteralPath $adapterPath)) { throw 'LoRA adapter is missing. Run model/train_lora.py first.' }
$pythonExe = Join-Path $projectRoot '.venv-ai/Scripts/python.exe'
$runDirectory = Join-Path $projectRoot '.runtime'
$pidFile = Join-Path $runDirectory 'model.pid'
if (Test-Path -LiteralPath $pidFile) {
    $existingProcessId = [int](Get-Content -LiteralPath $pidFile)
    if (Get-Process -Id $existingProcessId -ErrorAction SilentlyContinue) { throw 'Local model is already running.' }
}
$env:HF_HUB_OFFLINE = '1'
$env:TOKENIZERS_PARALLELISM = 'false'
$process = Start-Process -FilePath $pythonExe -ArgumentList @('-m','uvicorn','model.serve:app','--host','127.0.0.1','--port','11523') -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runDirectory 'model.stdout.log') -RedirectStandardError (Join-Path $runDirectory 'model.stderr.log') -PassThru
Set-Content -LiteralPath (Join-Path $runDirectory 'model.pid') -Value $process.Id
& (Join-Path $PSScriptRoot 'wait-http.ps1') -Url 'http://127.0.0.1:11523/health'
Write-Output "Local LoRA inference started with PID $($process.Id), http://127.0.0.1:11523/health"
