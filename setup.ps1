# setup.ps1 — Inicializace vývojového prostředí MachineViz
# Spusť jednou po klonování repozitáře nebo kdykoli chceš prostředí obnovit.
#
# Použití:
#   .\setup.ps1
#
# Co dělá:
#   1. Ověří existenci .venv, pokud neexistuje — vytvoří
#   2. Nainstaluje / aktualizuje závislosti z requirements.txt
#   3. Ověří, že pytest je dostupný v .venv

param(
    [switch]$Reinstall   # Přidej -Reinstall pro smazání a přestavbu venv
)

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$VenvPath = Join-Path $ProjectRoot ".venv"
$VenvPython = Join-Path $VenvPath "Scripts\python.exe"
$VenvPip = Join-Path $VenvPath "Scripts\pip.exe"
$VenvPytest = Join-Path $VenvPath "Scripts\pytest.exe"

Write-Host ""
Write-Host "=== MachineViz — setup prostředí ===" -ForegroundColor Cyan
Write-Host ""

# --- Reinstall ---
if ($Reinstall -and (Test-Path $VenvPath)) {
    Write-Host "[1/3] Mazám stávající .venv (parametr -Reinstall)..." -ForegroundColor Yellow
    Remove-Item -Recurse -Force $VenvPath
}

# --- Vytvoření venv ---
if (-not (Test-Path $VenvPath)) {
    Write-Host "[1/3] Vytvářím virtuální prostředí .venv..." -ForegroundColor Yellow
    python -m venv $VenvPath
    if ($LASTEXITCODE -ne 0) {
        Write-Host "CHYBA: Nepodařilo se vytvořit venv. Zkontroluj, zda je Python dostupný." -ForegroundColor Red
        exit 1
    }
    Write-Host "      .venv vytvořen." -ForegroundColor Green
} else {
    Write-Host "[1/3] .venv již existuje, přeskakuji vytváření." -ForegroundColor DarkGray
}

# --- Instalace závislostí ---
Write-Host "[2/3] Instaluji závislosti z requirements.txt..." -ForegroundColor Yellow
& $VenvPip install -r (Join-Path $ProjectRoot "requirements.txt") --quiet
if ($LASTEXITCODE -ne 0) {
    Write-Host "CHYBA: Instalace závislostí selhala." -ForegroundColor Red
    exit 1
}
Write-Host "      Závislosti nainstalovány." -ForegroundColor Green

# --- Ověření ---
Write-Host "[3/3] Ověřuji prostředí..." -ForegroundColor Yellow

$PythonVersion = & $VenvPython --version
Write-Host "      Python:  $PythonVersion" -ForegroundColor Green

if (Test-Path $VenvPytest) {
    $PytestVersion = & $VenvPytest --version
    Write-Host "      pytest:  $PytestVersion" -ForegroundColor Green
} else {
    Write-Host "VAROVÁNÍ: pytest nebyl nalezen v .venv" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "=== Prostředí je připraveno ===" -ForegroundColor Cyan
Write-Host ""
Write-Host "Aktivace prostředí (volitelné pro terminál):" -ForegroundColor DarkGray
Write-Host "    .\.venv\Scripts\Activate.ps1" -ForegroundColor White
Write-Host ""
Write-Host "Spuštění serveru:" -ForegroundColor DarkGray
Write-Host "    .\.venv\Scripts\uvicorn.exe backend.main:app --reload --port 8000" -ForegroundColor White
Write-Host ""
Write-Host "Spuštění testů:" -ForegroundColor DarkGray
Write-Host "    .\.venv\Scripts\pytest.exe tests/ -v" -ForegroundColor White
Write-Host ""
