param([switch]$ReadOnly)
$projectRoot = Split-Path -Parent $PSScriptRoot
$config = Get-Content -LiteralPath (Join-Path $projectRoot '.runtime/runtime.json') -Raw | ConvertFrom-Json
$key = if ($ReadOnly) { $config.AI_READER_KEY } else { $config.AI_OPERATOR_KEY }
Set-Clipboard -Value $key
Start-Process 'http://127.0.0.1:11521/'
Write-Output '访问密钥已复制到剪贴板，请粘贴到工作台的访问密钥输入框。'
