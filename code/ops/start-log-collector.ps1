$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$pidFile=Join-Path $root '.runtime/log-collector.pid'
if (Test-Path -LiteralPath $pidFile) { $savedPid=[int](Get-Content -LiteralPath $pidFile); if (Get-Process -Id $savedPid -ErrorAction SilentlyContinue) { Write-Output 'Log collector already running'; return } }
$process=Start-Process -FilePath (Join-Path $root '.venv-ops/Scripts/python.exe') -ArgumentList @('ops/log-collector.py') -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $root '.runtime/log-collector.stdout.log') -RedirectStandardError (Join-Path $root '.runtime/log-collector.stderr.log') -PassThru
Set-Content -LiteralPath $pidFile -Value $process.Id
