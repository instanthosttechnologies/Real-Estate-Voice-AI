@echo off
setlocal
set "ROOT=%~dp0"
set "SCRIPT=%ROOT%scripts\Start_V4_Isolated_Acceptance.ps1"

if not exist "%SCRIPT%" (
  echo [ERROR] Missing startup helper: "%SCRIPT%"
  pause
  exit /b 1
)

echo Stopping Brainmagic V4 English ^& Hindi Development...
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" -Action Stop
set "RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RESULT%
