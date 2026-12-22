@echo off
setlocal
set "ROOT=%~dp0"

if "%BACKEND_PYTHON%"=="" set "BACKEND_PYTHON=%ROOT%.venv\Scripts\python.exe"

if not exist "%BACKEND_PYTHON%" (
    echo [ERROR] Python environment missing.
    exit /b 1
)

if "%DATABASE_FILE%"=="" (
    echo [ERROR] Set DATABASE_FILE to an approved new SQLite database path.
    exit /b 1
)

"%BACKEND_PYTHON%" "%ROOT%scripts\initialize_fresh_sqlite.py" --database "%DATABASE_FILE%"
exit /b %ERRORLEVEL%
