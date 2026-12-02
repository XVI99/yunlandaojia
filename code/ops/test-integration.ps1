$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$previousDockerHost = $env:DOCKER_HOST
try {
    if (-not $env:DOCKER_HOST) {
        $endpoint = & docker context inspect --format '{{.Endpoints.docker.Host}}'
        if ($LASTEXITCODE -ne 0 -or -not $endpoint) { throw 'Cannot determine current Docker endpoint.' }
        $env:DOCKER_HOST = $endpoint.Trim()
    }
    & docker version --format '{{.Server.Version}}'
    if ($LASTEXITCODE -ne 0) { throw 'Docker engine is unavailable; integration tests were not run.' }
    Push-Location $projectRoot
    try {
        & .\mvn-jdk11.cmd -s .mvn/settings.xml -f jzo2o-code/jzo2o-fulfillment/pom.xml -Pintegration verify -B -ntp
        if ($LASTEXITCODE -ne 0) { throw 'Integration verification failed; inspect target/failsafe-reports.' }
    } finally { Pop-Location }
} finally {
    if ($null -eq $previousDockerHost) { Remove-Item Env:DOCKER_HOST -ErrorAction SilentlyContinue }
    else { $env:DOCKER_HOST = $previousDockerHost }
}
