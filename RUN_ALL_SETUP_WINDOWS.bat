@echo off
setlocal
set "ROOT=%~dp0"
call "%ROOT%SETUP_WINDOWS.bat" || exit /b 1
call "%ROOT%INITIALIZE_DATABASE.bat" || exit /b 1
call "%ROOT%LOAD_DATASETS_SEQUENTIAL.bat" || exit /b 1
call "%ROOT%START_WINDOWS.bat" || exit /b 1
timeout /t 10 /nobreak >nul
call "%ROOT%VERIFY_DEPLOYMENT.bat" || exit /b 1
echo [OK] Full deployment setup and verification complete.
exit /b 0
