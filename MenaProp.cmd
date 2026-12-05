@echo off
title MenaProp worker
rem Opens Claude Code in this folder as the MenaProp worker. On start it does the jobs waiting in the Prop Panel,
rem then waits. To run new jobs later, type "isle" (or anything like it) in this window. It does not poll by itself.
if not exist "%LOCALAPPDATA%\PropPipeline\config.json" powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
cd /d "%~dp0"
claude "Process the queued MenaProp panel jobs following CLAUDE_RUNBOOK.md, then wait. If nothing is queued, answer in one short line."
