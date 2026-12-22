@echo off
setlocal
set "ROOT=%~dp0"
if "%BACKEND_PORT%"=="" set "BACKEND_PORT=8002"
if "%FRONTEND_PORT%"=="" set "FRONTEND_PORT=3002"
rem Production override: set BACKEND_PORT=8105 and FRONTEND_PORT=3105
if "%BACKEND_PYTHON%"=="" set "BACKEND_PYTHON=%ROOT%.venv\Scripts\python.exe"
if not exist "%BACKEND_PYTHON%" set "BACKEND_PYTHON=python"
echo [START] Starting Backend on 127.0.0.1:%BACKEND_PORT% ...
start "Brainmagic Backend" /D "%ROOT%backend" "%BACKEND_PYTHON%" -m uvicorn app.main:app --host 127.0.0.1 --port %BACKEND_PORT%
echo [START] Starting Frontend on localhost:%FRONTEND_PORT% ...
start "Brainmagic Frontend" /D "%ROOT%frontend" cmd /c "npm run start -- -p %FRONTEND_PORT%"
echo [OK] Services launched. Run VERIFY_DEPLOYMENT.bat to confirm HTTP 200 readiness.
exit /b 0
