@echo off
setlocal
set "ROOT=%~dp0"
set "SCRIPT=%ROOT%scripts\Start_V4_Isolated_Acceptance.ps1"

if not exist "%SCRIPT%" (
  echo [ERROR] Missing startup helper: "%SCRIPT%"
  pause
  exit /b 1
)

echo ========================================
echo BRAINMAGIC REAL ESTATE VOICE AI
echo V4 - ENGLISH ^& HINDI (LIVE MODE)
echo ========================================
echo Starting backend (AWS Nova Sonic, real OTP email, isolated DB) and frontend...
echo Note: No paid voice session starts until you click Start Conversation.
echo.

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" -Action Start -Mode Live
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" (
  echo.
  echo [ERROR] V4 startup did not complete. Read the error above.
  pause
  exit /b %RESULT%
)

echo.
echo [OK] V4 is running. Use Stop_BrainMagic_V4_English_Hindi.bat to stop.
echo.
pause
exit /b 0
