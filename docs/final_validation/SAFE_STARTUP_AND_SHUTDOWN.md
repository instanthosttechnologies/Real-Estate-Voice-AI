# Safe Startup and Shutdown Guide

## 1. Safe Startup
Run from `D:\Brain Magic\RealEstate_Agentic_Voice_AI_Development`:
```powershell
.\Start_BrainMagic_Development_Safe.bat
```
Or directly via PowerShell:
```powershell
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File ".\scripts\Start_BrainMagic_Development_Safe.ps1"
```

### Pre-Flight Checks Performed Automatically
1. Verifies project root is `D:\Brain Magic\RealEstate_Agentic_Voice_AI_Development`.
2. Verifies `.venv_nova_sdk\Scripts\python.exe`, `node.exe`, `npm.cmd`, and `frontend\node_modules\next\dist\bin\next`.
3. Validates `%LOCALAPPDATA%\BrainMagic\RealEstateVoiceAI\Development\brainmagic_development.sqlite3` read-only (`PRAGMA integrity_check == ok`, required tables present). Never creates or resets a blank DB.
4. `scripts\validate_development_startup.py` verifies `BrainMagic_RealEstate_Updated.xlsx` exists and matches SHA-256 `b30cc7d2a59ed9b4a67ee66ca7b2263458c142d72059630b297e158706ea8272`, confirms `AWS_PROFILE=realestate-nova` / `AWS_REGION=ap-northeast-1`, and rejects hardcoded `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY`/`AWS_SESSION_TOKEN`.
5. Checks ports `8001` (backend) and `3001` (frontend) for conflicts; refuses to stop unrelated processes.
6. Starts Uvicorn (`127.0.0.1:8001`) and Next.js (`127.0.0.1:3001`), polls `/health` and `/` for readiness, and only then opens `http://localhost:3001`.

## 2. Safe Shutdown
```powershell
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File ".\scripts\Stop_BrainMagic_Development_Safe.ps1"
```
Stops only the verified Development launcher/listener PIDs recorded in `%LOCALAPPDATA%\BrainMagic\RealEstateVoiceAI\Development\development_services.json`. Never terminates unrelated processes.
