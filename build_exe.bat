@echo off
setlocal
cd /d "%~dp0"

echo.
echo  Grok Game Helper - Build the Windows app
echo  ----------------------------------------
echo  This makes GrokGameHelper.exe with no black console window.
echo.

if not exist ".venv\Scripts\python.exe" (
  echo Please double-click setup.bat first.
  echo.
  pause
  exit /b 1
)

echo Getting the build tools ready...
".venv\Scripts\python.exe" -m pip install pyinstaller
if errorlevel 1 (
  echo Could not install the build tools.
  pause
  exit /b 1
)

echo Drawing the app icon...
".venv\Scripts\python.exe" -c "from grok_game_helper.icon import generate_icon; from grok_game_helper.paths import source_root; generate_icon(source_root() / 'assets' / 'grok_game_helper.ico')"
if errorlevel 1 (
  echo Could not draw the app icon.
  pause
  exit /b 1
)

echo Building GrokGameHelper.exe...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean grok_game_helper.spec
if errorlevel 1 (
  echo The build did not finish.
  pause
  exit /b 1
)

if not exist "dist\GrokGameHelper.exe" (
  echo The app file was not created.
  pause
  exit /b 1
)

copy /Y "dist\GrokGameHelper.exe" "GrokGameHelper.exe" >nul
echo.
echo  Done. GrokGameHelper.exe is in this folder.
echo  Double-click it to start. No black window should appear.
echo.

choice /C YN /M "Create a Desktop shortcut"
if errorlevel 2 goto :done
if errorlevel 1 (
  powershell -NoProfile -Command "$desktop = [Environment]::GetFolderPath('Desktop'); $s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $desktop 'Grok Game Helper.lnk')); $s.TargetPath = (Resolve-Path 'GrokGameHelper.exe').Path; $s.WorkingDirectory = (Get-Location).Path; $s.IconLocation = (Resolve-Path 'GrokGameHelper.exe').Path; $s.Save()"
  if errorlevel 1 (
    echo Could not create the Desktop shortcut.
  ) else (
    echo Desktop shortcut created.
  )
)

:done
echo.
pause
