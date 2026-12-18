@echo off
setlocal
set "ROOT=%~dp0"

if not exist "%ROOT%backend\app\main.py" (
  echo [ERROR] This is not the BrainMagic Development project folder.
  echo         Expected backend\app\main.py under: %ROOT%
  pause
  exit /b 1
)
if not exist "%ROOT%scripts\Start_BrainMagic_Development_Safe.ps1" (
  echo [ERROR] The safe PowerShell startup helper is missing.
  pause
  exit /b 1
)

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%ROOT%scripts\Start_BrainMagic_Development_Safe.ps1"
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" (
  echo.
  echo Development startup did not complete. Read the error above.
)
echo.
pause
exit /b %RESULT%
