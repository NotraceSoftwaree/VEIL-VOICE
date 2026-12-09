@echo off
setlocal
cd /d "%~dp0"
title VEIL VOICE - INSTALL
if not exist "VEIL_TOOL.ps1" (
  echo.
  echo [ERROR] Missing VEIL_TOOL.ps1.
  echo EXTRACT THE ENTIRE ZIP ARCHIVE first. Do not launch from WinRAR.
  echo Right-click ZIP - Extract All - open VEIL_VOICE - RUN_VEIL.bat
  echo.
  pause
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0VEIL_TOOL.ps1" -Mode install
if errorlevel 1 (
  echo.
  echo [ERROR] See message above.
  pause
  exit /b 1
)
echo.
pause
exit /b 0
