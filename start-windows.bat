@echo off
rem Double-click this file to set up and open Prudex on Windows.
setlocal
cd /d "%~dp0"
title Prudex
if not exist "start.py" (
  echo Please extract the whole Prudex ZIP file first, then open start-windows.bat from the extracted folder.
  pause
  exit /b 1
)
set "PY="
for %%V in (3.12 3.13 3.14) do if not defined PY (
  py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
)
if not defined PY (
  python -c "import sys; sys.exit(sys.version_info < (3, 12))" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo Prudex needs Python 3.12 or newer.
  echo Install it from https://www.python.org/downloads/ and then double-click this file again.
  pause
  exit /b 1
)
%PY% start.py
echo.
pause
