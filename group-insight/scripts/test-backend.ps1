$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "services\backend\.venv\Scripts\python.exe"
Push-Location (Join-Path $root "services\backend")
try { & $python -m pytest tests -q }
finally { Pop-Location }
