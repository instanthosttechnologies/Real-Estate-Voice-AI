@echo off
setlocal
set "ROOT=%~dp0"
echo [SETUP] Brainmagic Real Estate Voice AI V3 - Portable Setup
if not exist "%ROOT%backend\requirements.txt" (
  echo [ERROR] backend\requirements.txt missing.
  exit /b 1
)
if not exist "%ROOT%frontend\package.json" (
  echo [ERROR] frontend\package.json missing.
  exit /b 1
)
if not exist "%ROOT%.venv\Scripts\python.exe" (
  echo [SETUP] Creating Python virtual environment...
  python -m venv "%ROOT%.venv" || exit /b 1
)
echo [SETUP] Installing backend dependencies...
"%ROOT%.venv\Scripts\python.exe" -m pip install --upgrade pip || exit /b 1
"%ROOT%.venv\Scripts\python.exe" -m pip install -r "%ROOT%backend\requirements.txt" || exit /b 1

if not exist "%ROOT%backend\.env" (
    echo [ERROR] Configure backend\.env before setup.
    exit /b 1
)

if not exist "%ROOT%frontend\.env.local" (
    echo [ERROR] Configure frontend\.env.local before setup.
    exit /b 1
)


echo [SETUP] Installing frontend dependencies...
pushd "%ROOT%frontend"
call npm ci || exit /b 1
call npm run build || exit /b 1
popd
if not exist "%ROOT%backend\.env" if exist "%ROOT%backend\.env.example" (
  echo [INFO] Copy backend\.env.example to backend\.env and populate real credentials before starting.
)
if not exist "%ROOT%frontend\.env.local" if exist "%ROOT%frontend\.env.example" (
  echo [INFO] Copy frontend\.env.example to frontend\.env.local and configure API/WS URLs before starting.
)
echo [OK] Setup complete.
exit /b 0
