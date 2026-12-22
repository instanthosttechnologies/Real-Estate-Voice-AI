@echo off
setlocal
set "ROOT=%~dp0"
if "%BACKEND_PYTHON%"=="" set "BACKEND_PYTHON=%ROOT%.venv\Scripts\python.exe"
if not exist "%BACKEND_PYTHON%" set "BACKEND_PYTHON=python"
echo [DATA] Running sequential dataset verification and ingestion...
"%BACKEND_PYTHON%" "%ROOT%scripts\load_datasets_sequential.py" --xlsx "%ROOT%datasets\BrainMagic_RealEstate_Updated.xlsx" --report "%ROOT%DATASET_MANIFEST.json"
exit /b %ERRORLEVEL%
