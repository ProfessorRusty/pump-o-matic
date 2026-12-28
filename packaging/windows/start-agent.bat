@echo off
rem Starts the pump-o-matic agent from this folder.
rem Stop it with Ctrl+C (then answer Y). Closing the window with the X can leave the plug on.
cd /d "%~dp0"
if not exist ".venv\Scripts\pumpomatic-agent.exe" (
  echo The agent is not installed yet. See AGENT_SETUP_WINDOWS.md, step 2.
  pause
  exit /b 1
)
title pump-o-matic agent
".venv\Scripts\pumpomatic-agent.exe"
echo.
echo The agent has stopped.
pause
