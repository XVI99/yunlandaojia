param([Parameter(Mandatory=$true)][string]$Url,[int]$TimeoutSeconds=45)
$timer = [System.Diagnostics.Stopwatch]::StartNew()
while ($timer.Elapsed.TotalSeconds -lt $TimeoutSeconds) {
    try {
        $response = Invoke-WebRequest -Uri $Url -TimeoutSec 2 -UseBasicParsing
        if ($response.StatusCode -eq 200) { return }
    } catch { }
    Start-Sleep -Milliseconds 250
}
throw "Service did not become ready within $TimeoutSeconds seconds: $Url"
