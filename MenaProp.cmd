@echo off
title MenaProp worker
rem Opens Claude Code in this folder as the MenaProp worker. It takes the jobs you add in the Prop Panel (claude.ai)
rem and checks the queue every few minutes. Keep this window open while you use the panel.
if not exist "%LOCALAPPDATA%\PropPipeline\config.json" powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
cd /d "%~dp0"
claude "/loop 3m Process the queued MenaProp panel jobs following CLAUDE_RUNBOOK.md. If nothing is queued, answer in one short line."
