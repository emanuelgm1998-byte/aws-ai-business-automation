$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    if (-not (Test-Path '.venv/Scripts/python.exe')) {
        python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed' }
    }
    & .venv/Scripts/python.exe -m automation_platform demo
    if ($LASTEXITCODE -ne 0) { throw 'Demonstration failed' }
} finally {
    Pop-Location
}
