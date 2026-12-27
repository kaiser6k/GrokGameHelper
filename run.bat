@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Please double-click setup.bat first.
  echo.
  pause
  exit /b 1
)

echo Starting Grok Game Helper...
set "PYTHONPATH=%~dp0src;%PYTHONPATH%"
".venv\Scripts\python.exe" -m grok_game_helper
if errorlevel 1 (
  echo.
  echo The helper closed because of a problem.
  echo If this keeps happening, run setup.bat again.
  echo.
  pause
)
