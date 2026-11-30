# Legt das virtuelle Environment .venv an und installiert spiro3d mit Entwicklungswerkzeugen.
# Aufruf im Projektordner:  .\scripts\setup_venv.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not (Test-Path ".venv")) {
    py -m venv .venv
}
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
& .\.venv\Scripts\python.exe -m pytest -q

Write-Host ""
Write-Host "Fertig. Aktivieren mit:  .\.venv\Scripts\Activate.ps1"
