param([string]$Python="python", [string]$ISCC="$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe")
$ErrorActionPreference="Stop"
Push-Location (Split-Path $PSScriptRoot)
try {
    $version=(Get-Content VERSION -Raw).Trim()
    if ($version -notmatch '^\d+\.\d+\.\d+$') { throw "Invalid VERSION" }
    $work=Join-Path $env:LOCALAPPDATA "JHR\BendBuild"
    & $Python windows/icon.py
    if ($LASTEXITCODE) {throw "Icon generation failed"}
    & $Python -m PyInstaller --noconfirm --distpath "$work/dist" --workpath "$work/temp" windows/JHRBend.spec
    if ($LASTEXITCODE) {throw "Build failed"}
    & $ISCC "/DAppVersion=$version" "/DBundle=$work\dist\JHRBend" "/O$work" windows/setup.iss
    if ($LASTEXITCODE) {throw "Installer build failed"}
    Get-FileHash "$work/JHR-Bend-Setup-$version-x64.exe"
} finally { Pop-Location }
