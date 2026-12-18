@echo off
setlocal
set "ROOT=%~dp0"

if not exist "%ROOT%scripts\Stop_BrainMagic_Development_Safe.ps1" (
  echo [ERROR] The safe PowerShell stop helper is missing.
  pause
  exit /b 1
)

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%ROOT%scripts\Stop_BrainMagic_Development_Safe.ps1"
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" (
  echo.
  echo Development stop did not complete. Read the error above.
)
echo.
pause
exit /b %RESULT%
