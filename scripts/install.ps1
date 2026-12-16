# Install AQAS on Windows: a Python environment in .venv and the built web app.
# Usage: scripts\install.bat [--with-transcription]
# Running it again updates an existing install.
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Venv = Join-Path $Root ".venv"
$Extras = ""

foreach ($arg in $args) {
    switch ($arg) {
        "--with-transcription" { $Extras = "[transcribe]" }
        { $_ -in "-h", "--help" } {
            Write-Host "Usage: scripts\install.bat [--with-transcription]"
            Write-Host "  --with-transcription  also install local Whisper to transcribe recordings"
            exit 0
        }
        default { Write-Host "Unknown option: $arg (try --help)" -ForegroundColor Red; exit 2 }
    }
}

function Fail($message) {
    Write-Host ""
    Write-Host "AQAS could not be installed: $message" -ForegroundColor Red
    exit 1
}

function Test-Python($command, $prefix) {
    try {
        & $command @prefix -c "import sys; sys.exit(sys.version_info < (3, 12))" 2>$null
        return $LASTEXITCODE -eq 0
    } catch { return $false }
}

$Python = $null
foreach ($candidate in @(@("py", @("-3")), @("python", @()), @("python3", @()))) {
    if ((Get-Command $candidate[0] -ErrorAction SilentlyContinue) -and (Test-Python $candidate[0] $candidate[1])) {
        $Python = $candidate
        break
    }
}
if (-not $Python) { Fail "Python 3.12 or newer is needed. Get it from https://www.python.org/downloads/" }

if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Fail "Node.js 20 or newer is needed. Get it from https://nodejs.org/"
}
$NodeMajor = [int]((node --version).TrimStart("v").Split(".")[0])
if ($NodeMajor -lt 20) { Fail "Node.js 20 or newer is needed (found $(node --version)). Get it from https://nodejs.org/" }

Write-Host "==> Setting up Python environment"
$VenvPython = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    & $Python[0] @($Python[1]) -m venv $Venv
    if ($LASTEXITCODE -ne 0) { Fail "could not create the Python environment." }
}
& $VenvPython -m pip install --quiet --upgrade pip
& $VenvPython -m pip install --quiet -e "$(Join-Path $Root 'backend')$Extras"
if ($LASTEXITCODE -ne 0) { Fail "could not install the Python packages." }

Write-Host "==> Building the web app (Node $(node --version))"
Push-Location (Join-Path $Root "frontend")
try {
    npm ci --no-audit --no-fund --loglevel=error
    if ($LASTEXITCODE -ne 0) { Fail "could not install the web app's packages." }
    npm run build --silent
    if ($LASTEXITCODE -ne 0) { Fail "could not build the web app." }
} finally { Pop-Location }

Write-Host ""
Write-Host "AQAS is installed. Start it by double-clicking scripts\start.bat"
if (-not $Extras) {
    Write-Host "To transcribe recordings on this computer later, run: scripts\install.bat --with-transcription"
}
