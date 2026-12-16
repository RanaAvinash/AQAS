# Start AQAS and open it in the browser. Options: scripts\start.bat --help
$Root = Split-Path -Parent $PSScriptRoot
$Aqas = Join-Path $Root ".venv\Scripts\aqas.exe"
if (-not (Test-Path $Aqas)) {
    Write-Host "AQAS is not installed yet. Run scripts\install.bat first." -ForegroundColor Red
    exit 1
}
& $Aqas @args
exit $LASTEXITCODE
