@echo off
rem MenaProp: first run does the one-time setup on this machine, then starts the local panel and opens it in the browser.
rem Keep this window open while you use the panel; close it to stop.
if not exist "%LOCALAPPDATA%\PropPipeline\config.json" powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
python "%~dp0panel\local_server.py"
if errorlevel 1 pause
