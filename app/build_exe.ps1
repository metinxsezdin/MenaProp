# Build MenaProp.exe (2026-12-05).   powershell -ExecutionPolicy Bypass -File app\build_exe.ps1
# Output: <package>\dist\MenaProp\MenaProp.exe (+ _internal\). The exe finds the package folder (run_prop.py, tripo\,
# substance\, designer\) by walking up from its own folder, so keep dist\ inside the MenaProp folder.
# Build tools live in their own environment (%LOCALAPPDATA%\PropPipeline\buildenv): pyinstaller + pywebview.
# The exe carries Python, the app and the pipeline scripts it starts (run_prop, run_hidden); Painter, Blender,
# Designer, ImageMagick and Claude Code must still be installed on the machine.
param([string]$DistPath)      # where MenaProp\ is written; default <package>\dist (setupuild_setup.ps1 builds elsewhere)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
if (-not $DistPath) { $DistPath = Join-Path $root 'dist' }
$envDir = Join-Path $env:LOCALAPPDATA 'PropPipeline\buildenv'
$py = Join-Path $envDir 'Scripts\python.exe'
if (-not (Test-Path $py)) {
    python -m venv $envDir
}
# every build (nothing happens when they are there): PyInstaller + pywebview, and onnxruntime + numpy + Pillow for
# the BEN2 cut-out (app/ben2.py), which runs on this computer. onnxruntime-directml (the GPU through DirectML, falls
# back to the CPU; 1.24.4 is its newest release) and the plain onnxruntime are the same module: never both.
if ((& $py -m pip list --disable-pip-version-check --format=freeze) -match '^onnxruntime==') {
    & $py -m pip uninstall -y -q onnxruntime
}
& $py -m pip install --disable-pip-version-check -q pyinstaller pywebview onnxruntime-directml==1.24.4 numpy==2.4.6 pillow==12.2.0
if ($LASTEXITCODE -ne 0) { throw "pip install failed ($LASTEXITCODE)" }
$work = Join-Path $env:LOCALAPPDATA 'PropPipeline\build'
& $py -m PyInstaller --noconfirm --clean --windowed --name MenaProp `
    --distpath $DistPath --workpath $work --specpath $work `
    --icon (Join-Path $PSScriptRoot 'menaprop.ico') `
    --add-data "$(Join-Path $PSScriptRoot 'index.html');app" `
    --add-data "$(Join-Path $PSScriptRoot 'app.css');app" `
    --add-data "$(Join-Path $PSScriptRoot 'app.js');app" `
    --add-data "$(Join-Path $PSScriptRoot 'viewer.js');app" `
    --add-data "$(Join-Path $PSScriptRoot 'onboard.html');app" `
    --add-data "$(Join-Path $PSScriptRoot 'onboard.css');app" `
    --add-data "$(Join-Path $PSScriptRoot 'onboard.js');app" `
    --add-data "$(Join-Path $PSScriptRoot 'winctl.js');app" `
    --add-data "$(Join-Path $PSScriptRoot 'dropdown.js');app" `
    --add-data "$(Join-Path $PSScriptRoot 'ui.js');app" `
    --add-data "$(Join-Path $PSScriptRoot 'whatsnew.json');app" `
    --add-data "$(Join-Path $PSScriptRoot 'uninstall.html');app" `
    --add-data "$(Join-Path $PSScriptRoot 'menaprop.ico');app" `
    --add-data "$(Join-Path $PSScriptRoot 'logos');app\logos" `
    --add-data "$(Join-Path $PSScriptRoot 'fonts');app/fonts" `
    --add-data "$(Join-Path $PSScriptRoot 'vendor');app\vendor" `
    --paths $PSScriptRoot --paths $root --paths (Join-Path $root 'substance') `
    --hidden-import server --hidden-import tripo_agent --hidden-import chat --hidden-import hunyuan3d --hidden-import higgsfield_mcp --hidden-import unity_agent --hidden-import localllm --hidden-import localjobs --hidden-import riganim --hidden-import character --hidden-import machine --hidden-import installed --hidden-import winctl --hidden-import shared --hidden-import run_prop --hidden-import run_hidden --hidden-import ben2 --hidden-import idmap --hidden-import nomad --hidden-import onnxruntime --hidden-import numpy --hidden-import PIL `
    (Join-Path $PSScriptRoot 'main.py')
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed ($LASTEXITCODE)" }
# MenaProp as an MCP server: a small exe of its own, so a Claude Code that keeps it running does not lock MenaProp.exe
& $py -m PyInstaller --noconfirm --clean --windowed --onefile --name MenaProp-MCP `
    --distpath (Join-Path $DistPath 'MenaProp') --workpath $work --specpath $work `
    --icon (Join-Path $PSScriptRoot 'menaprop.ico') --exclude-module numpy --exclude-module PIL --exclude-module tkinter `
    (Join-Path $PSScriptRoot 'mcp_server.py')
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed for MenaProp-MCP ($LASTEXITCODE)" }
$exe = Join-Path $DistPath 'MenaProp\MenaProp.exe'
"built $exe  ($([math]::Round((Get-ChildItem (Split-Path $exe) -Recurse | Measure-Object Length -Sum).Sum / 1MB, 1)) MB folder)"
