$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (!$env:YUNLAN_VM_PASSWORD) { throw 'Set YUNLAN_VM_PASSWORD for the local lab SSH tunnel.' }
$pidFile = Join-Path $root '.runtime/telemetry-tunnel.pid'
if (Test-Path -LiteralPath $pidFile) {
    $savedPid = [int](Get-Content -LiteralPath $pidFile)
    $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId=$savedPid"
    if ($processInfo -and $processInfo.CommandLine.Contains('ops/telemetry-tunnel.py')) {
        foreach ($child in @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$savedPid")) { if ($child.CommandLine -and $child.CommandLine.Contains('ops/telemetry-tunnel.py')) { Stop-Process -Id $child.ProcessId -ErrorAction SilentlyContinue } }
        Stop-Process -Id $savedPid -ErrorAction SilentlyContinue
    }
}
$process = Start-Process -FilePath (Join-Path $root '.venv-ops/Scripts/python.exe') -ArgumentList @('ops/telemetry-tunnel.py') -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $root '.runtime/telemetry-tunnel.stdout.log') -RedirectStandardError (Join-Path $root '.runtime/telemetry-tunnel.stderr.log') -PassThru
Set-Content -LiteralPath $pidFile -Value $process.Id
