$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$node = "$env:APPDATA\nvm\v22.19.0"
if (Test-Path $node) { $env:PATH = "$node;" + $env:PATH }

$env:GROUP_INSIGHT_HOST = "127.0.0.1"
if (-not $env:GROUP_INSIGHT_PORT) { $env:GROUP_INSIGHT_PORT = "8010" }
if (-not $env:GROUP_INSIGHT_TOKEN) { $env:GROUP_INSIGHT_TOKEN = "dev-local-token" }
$env:GROUP_INSIGHT_SCHEDULER = "1"

$python = Join-Path $root "services\backend\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "缺少后端虚拟环境：$python" }

Write-Host "API http://127.0.0.1:$($env:GROUP_INSIGHT_PORT)  页面 http://127.0.0.1:5173"
Start-Process -FilePath $python -ArgumentList @("-m","uvicorn","app.main:app","--host","127.0.0.1","--port",$env:GROUP_INSIGHT_PORT,"--no-access-log") -WorkingDirectory (Join-Path $root "services\backend")
Push-Location (Join-Path $root "apps\desktop")
try { pnpm exec vite --host 127.0.0.1 --port 5173 }
finally { Pop-Location }
