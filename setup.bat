@echo off
setlocal
cd /d "%~dp0"

echo.
echo  Grok Game Helper - Setup
echo  ------------------------
echo  This will prepare the helper on this PC.
echo.

where py >nul 2>nul
if %ERRORLEVEL%==0 (
  set "PY=py -3"
) else (
  where python >nul 2>nul
  if %ERRORLEVEL%==0 (
    set "PY=python"
  ) else (
    echo Python was not found.
    echo Please install Python 3.10 or newer from https://www.python.org/downloads/
    echo During install, check "Add python.exe to PATH".
    echo.
    pause
    exit /b 1
  )
)

%PY% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
  echo This helper needs Python 3.10 or newer.
  echo Please install a newer Python from https://www.python.org/downloads/
  echo.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating a private Python folder...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo Could not create the Python folder.
    pause
    exit /b 1
  )
)

echo Installing the helper's pieces...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 (
  echo Could not update the installer.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo Setup did not finish. Check your internet connection and try again.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -m pip install -e .
if errorlevel 1 (
  echo Setup did not finish. Check your internet connection and try again.
  pause
  exit /b 1
)

echo Drawing the app icon...
".venv\Scripts\python.exe" -c "from grok_game_helper.icon import ensure_icon; ensure_icon()"
if errorlevel 1 (
  echo Setup did not finish. Check your internet connection and try again.
  pause
  exit /b 1
)

echo.
echo  Setup is finished.
echo  Double-click run.bat to start the helper.
echo  Or double-click build_exe.bat to make GrokGameHelper.exe.
echo.
pause
