@echo off
rem Opens the MenaProp app. Prefers the built app (dist\MenaProp\MenaProp.exe: own window, no Python needed; build it
rem with app\build_exe.ps1). Without it, runs the app from source with Python (console window stays open).
if not exist "%LOCALAPPDATA%\PropPipeline\config.json" powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
cd /d "%~dp0"
if exist "%~dp0dist\MenaProp\MenaProp.exe" (
  start "" "%~dp0dist\MenaProp\MenaProp.exe"
  exit /b 0
)
title MenaProp
python -I "%~dp0app\server.py"
if errorlevel 1 pause
