$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$taskConfigPath = Join-Path $projectRoot '.runtime/runtime.json'
$taskConfig = Get-Content -LiteralPath $taskConfigPath -Raw | ConvertFrom-Json
$requiredKeys = @('TRADE_DB_PASSWORD','TRADE_INTERNAL_KEY','COURSE_REDIS_PASSWORD','FULFILLMENT_DB_PASSWORD','REDIS_PASSWORD','FULFILLMENT_MQ_PASSWORD','FULFILLMENT_CLIENT_KEY','FULFILLMENT_ADMIN_KEY','FULFILLMENT_DIAGNOSTIC_KEY','AI_READER_KEY','AI_OPERATOR_KEY')
foreach ($key in $requiredKeys) {
    if (-not $taskConfig.$key) { throw "Missing local configuration key: $key" }
}
$secretKeys = $requiredKeys + @('COURSE_CUSTOMER_JWT_KEY','COURSE_OPERATION_JWT_KEY','TIDB_PASSWORD')
$envLines = @()
foreach ($key in @('INFRA_HOST','REDIS_PORT','COURSE_REDIS_PORT','FULFILLMENT_DB_USER','FULFILLMENT_MQ_USER','TRADE_DB_USER','TRADE_ENTERPRISE_ID')) {
    $value = [string]$taskConfig.$key
    if (-not $value -and $key -eq 'REDIS_PORT') { $value = '6380' }
    if ($value -notmatch '^[a-zA-Z0-9._:@/-]+$') { throw "Invalid or missing non-secret configuration: $key" }
    $envLines += "$key=$value"
}
$secretDirectory = Join-Path $projectRoot '.runtime/compose-secrets'
New-Item -ItemType Directory -Path $secretDirectory -Force | Out-Null
$utf8 = [System.Text.UTF8Encoding]::new($false)
foreach ($key in $secretKeys) {
    [System.IO.File]::WriteAllText((Join-Path $secretDirectory $key), [string]$taskConfig.$key, $utf8)
}
$envLines += @('COMPOSE_FULFILLMENT_PORT=12520','COMPOSE_AGENT_PORT=12521','COMPOSE_MODEL_BASE_URL=http://host.docker.internal:11524/v1')
foreach ($key in @('TIDB_JDBC_URL','TIDB_USER')) {
    $value = [string]$taskConfig.$key
    if ($value) {
        if ($value.Contains("'") -or $value.Contains("`n") -or $value.Contains("`r")) { throw "Unsupported character in configuration: $key" }
        $envLines += "$key='$value'"
    }
}
[System.IO.File]::WriteAllLines((Join-Path $projectRoot '.runtime/compose.env'), $envLines, $utf8)
Write-Output 'Prepared local secret files and .runtime/compose.env; secret values were not printed.'
