@echo off
setlocal
if "%BACKEND_PORT%"=="" set "BACKEND_PORT=8002"
if "%FRONTEND_PORT%"=="" set "FRONTEND_PORT=3002"
rem Production override: set BACKEND_PORT=8105 and FRONTEND_PORT=3105
echo [VERIFY] Checking Backend (http://127.0.0.1:%BACKEND_PORT%/api/v1/health) and Frontend (http://localhost:%FRONTEND_PORT%/)...
powershell -NoProfile -Command "$b = (Invoke-WebRequest -Uri 'http://127.0.0.1:%BACKEND_PORT%/api/v1/health' -UseBasicParsing -TimeoutSec 10).StatusCode; $c = (Invoke-WebRequest -Uri 'http://localhost:%FRONTEND_PORT%/' -UseBasicParsing -TimeoutSec 15).StatusCode; $a = (Invoke-WebRequest -Uri 'http://localhost:%FRONTEND_PORT%/admin/login' -UseBasicParsing -TimeoutSec 10).StatusCode; $s = (Invoke-WebRequest -Uri 'http://localhost:%FRONTEND_PORT%/super-owner/login' -UseBasicParsing -TimeoutSec 10).StatusCode; Write-Output ('Backend=' + $b + ' Customer=' + $c + ' Admin=' + $a + ' SuperOwner=' + $s); if ($b -ne 200 -or $c -ne 200 -or $a -ne 200 -or $s -ne 200) { exit 1 }"
exit /b %ERRORLEVEL%
