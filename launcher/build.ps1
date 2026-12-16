$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
function CheckExit { if ($LASTEXITCODE -ne 0) { throw "Build failed: $LASTEXITCODE" } }
if (-not (Test-Path -LiteralPath .venv/Scripts/python.exe)) {
    py -3.12 -m venv .venv
    CheckExit
}
& ./.venv/Scripts/python.exe -m pip install -r launcher/requirements-windows.lock
CheckExit
Push-Location frontend
try {
    npm ci
    CheckExit
    $env:VITE_API_URL = '/api'
    npm run build
    CheckExit
} finally { Pop-Location; Remove-Item Env:VITE_API_URL -ErrorAction SilentlyContinue }
& ./.venv/Scripts/python.exe -m PyInstaller --noconfirm --clean --onefile --windowed --name BoM --paths backend --collect-submodules app --collect-all jalaali --hidden-import uvicorn.logging --hidden-import uvicorn.loops.auto --hidden-import uvicorn.protocols.http.auto --hidden-import uvicorn.protocols.http.h11_impl --hidden-import uvicorn.protocols.websockets.auto --hidden-import uvicorn.lifespan.on --add-data 'backend/alembic.ini;backend' --add-data 'backend/migrations;backend/migrations' --add-data 'backend/demo_resources;backend/demo_resources' --add-data 'frontend/dist;frontend/dist' launcher/main.py
CheckExit



Copy-Item -LiteralPath dist/BoM.exe -Destination BoM.exe -Force
(Get-FileHash BoM.exe -Algorithm SHA256).Hash | Set-Content BoM.exe.sha256
$binary = Get-Item BoM.exe
$release = [ordered]@{
    version = (& ./.venv/Scripts/python.exe -c 'from launcher.maintenance import VERSION; print(VERSION)').Trim()
    sha256 = (Get-FileHash $binary.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    url = 'https://raw.githubusercontent.com/artaabbasi/bom/refs/heads/main/BoM.exe'
}
$release | ConvertTo-Json | Set-Content -Encoding utf8 launcher-release.json
