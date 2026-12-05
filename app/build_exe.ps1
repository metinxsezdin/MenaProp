# Build MenaProp.exe (2026-12-05).   powershell -ExecutionPolicy Bypass -File app\build_exe.ps1
# Output: <package>\dist\MenaProp\MenaProp.exe (+ _internal\). The exe finds the package folder (run_prop.py, tripo\,
# substance\, designer\) by walking up from its own folder, so keep dist\ inside the MenaProp folder.
# Build tools live in their own environment (%LOCALAPPDATA%\PropPipeline\buildenv): pyinstaller + pywebview.
# The exe carries Python, the app and the pipeline scripts it starts (run_prop, run_hidden); Painter, Blender,
# Designer, ImageMagick and Claude Code must still be installed on the machine.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$envDir = Join-Path $env:LOCALAPPDATA 'PropPipeline\buildenv'
$py = Join-Path $envDir 'Scripts\python.exe'
if (-not (Test-Path $py)) {
    python -m venv $envDir
    & $py -m pip install --disable-pip-version-check -q pyinstaller pywebview
}
$work = Join-Path $env:LOCALAPPDATA 'PropPipeline\build'
& $py -m PyInstaller --noconfirm --clean --windowed --name MenaProp `
    --distpath (Join-Path $root 'dist') --workpath $work --specpath $work `
    --icon (Join-Path $PSScriptRoot 'menaprop.ico') `
    --add-data "$(Join-Path $PSScriptRoot 'index.html');app" `
    --add-data "$(Join-Path $PSScriptRoot 'app.css');app" `
    --add-data "$(Join-Path $PSScriptRoot 'app.js');app" `
    --add-data "$(Join-Path $PSScriptRoot 'viewer.js');app" `
    --add-data "$(Join-Path $PSScriptRoot 'vendor');app\vendor" `
    --paths $PSScriptRoot --paths $root --paths (Join-Path $root 'substance') `
    --hidden-import server --hidden-import tripo_agent --hidden-import chat --hidden-import hunyuan3d --hidden-import higgsfield_mcp --hidden-import unity_agent --hidden-import run_prop --hidden-import run_hidden `
    (Join-Path $PSScriptRoot 'main.py')
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed ($LASTEXITCODE)" }
$exe = Join-Path $root 'dist\MenaProp\MenaProp.exe'
"built $exe  ($([math]::Round((Get-ChildItem (Split-Path $exe) -Recurse | Measure-Object Length -Sum).Sum / 1MB, 1)) MB folder)"
