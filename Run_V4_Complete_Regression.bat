@echo off
setlocal
cd /d "%~dp0"
echo ==========================================================
echo   BRAINMAGIC REAL ESTATE VOICE AI V4
echo   SAFE OFFLINE AUTOMATED REGRESSION (ZERO PAID AWS CALLS)
echo ==========================================================
echo.
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Run_V4_Complete_Regression.ps1" -Mode Offline
set EXIT_CODE=%ERRORLEVEL%
echo.
echo Regression finished with exit code: %EXIT_CODE%
echo Reports: %~dp0V4_Verification\Automated_Regression\Test_Reports
echo.
pause
exit /b %EXIT_CODE%
