$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
  throw 'Python 3.10+ is required. Install Python and the Python launcher, then run .\start.ps1 again.'
}
if (-not (Test-Path '.venv\Scripts\python.exe')) { py -3 -m venv .venv }
& .venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed.' }
if (-not (Test-Path 'frontend\node_modules')) { Push-Location frontend; npm install; if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed.' }; Pop-Location }
Push-Location frontend
npm run build
if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' }
Pop-Location
Write-Host 'P15 dashboard: http://127.0.0.1:8000'
& .venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
