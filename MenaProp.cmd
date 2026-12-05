@echo off
rem Opens the MenaProp app. Prefers the built app (dist\MenaProp\MenaProp.exe: own window, no Python needed; build it
rem with app\build_exe.ps1, or unpack a release zip made by app\make_release.ps1). Without it, runs the app from
rem source with Python (console window stays open).
rem First start on a machine: install.ps1 finds Painter and Blender once and writes %LOCALAPPDATA%\PropPipeline\config.json.
if not exist "%LOCALAPPDATA%\PropPipeline\config.json" powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
cd /d "%~dp0"
if exist "%~dp0dist\MenaProp\MenaProp.exe" (
  start "" "%~dp0dist\MenaProp\MenaProp.exe"
  exit /b 0
)
if not exist "%~dp0app\server.py" (
  echo MenaProp.exe was not found in "%~dp0dist\MenaProp\".
  echo Unpack the whole release zip again, or build the app with app\build_exe.ps1.
  pause
  exit /b 1
)
title MenaProp
python -I "%~dp0app\server.py"
if errorlevel 1 pause
