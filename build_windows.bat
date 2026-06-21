@echo off
setlocal enabledelayedexpansion
title Build ereader.exe
echo ===============================================
echo   Building ereader.exe for Windows
echo ===============================================
echo.

where python >/dev/null 2>&1
if errorlevel 1 (
  echo [ERROR] Python was not found on your PATH.
  echo.
  echo  1^) Install Python 3.11 or 3.12 from:
  echo       https://www.python.org/downloads/windows/
  echo  2^) On the first installer screen, TICK "Add python.exe to PATH".
  echo  3^) Re-run this file.
  echo.
  pause
  exit /b 1
)

echo Using Python:
python --version
echo.

if not exist .build-venv (
  echo Creating an isolated build environment...
  python -m venv .build-venv
)
call .build-venv\Scripts\activate.bat

echo.
echo Installing dependencies ^(first run downloads ~100-150 MB^)...
python -m pip install --upgrade pip >/dev/null
python -m pip install -r requirements-win.txt
if errorlevel 1 (
  echo.
  echo [ERROR] Dependency install failed ^(see messages above^).
  echo If a package failed to build, try the x64 Python build instead of ARM64
  echo - see WINDOWS_BUILD.md, section "Snapdragon / ARM64".
  pause
  exit /b 1
)

echo.
echo Compiling the executable ^(this takes a few minutes^)...
pyinstaller --noconfirm --clean ereader.spec
if errorlevel 1 (
  echo.
  echo [ERROR] Build failed ^(see messages above^).
  pause
  exit /b 1
)

echo.
echo ===============================================
echo   DONE.
echo   Your app:  %CD%\dist\ereader.exe
echo   Double-click ereader.exe to start reading.
echo ===============================================
echo.
pause
