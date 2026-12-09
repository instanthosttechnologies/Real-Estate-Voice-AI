# Troubleshooting Guide

## 1. Startup Fails with Port Conflict (8001 or 3001)
- **Symptom:** `Port 8001 is occupied by an unverified process. It was not stopped.`
- **Fix:** Run `scripts\Stop_BrainMagic_Development_Safe.ps1` if a prior Development session is lingering, or identify the process holding the port (`Get-NetTCPConnection -LocalPort 8001,3001`) before stopping only the stale dev process.

## 2. Startup Fails with Excel SHA-256 or Database Error
- **Symptom:** `Master Excel SHA-256 mismatch` or `persistent Development SQLite database is missing`.
- **Fix:** Ensure `BrainMagic_RealEstate_Updated.xlsx` is unmodified (SHA-256 `b30cc7d2a59ed9b4a67ee66ca7b2263458c142d72059630b297e158706ea8272`) and `%LOCALAPPDATA%\BrainMagic\RealEstateVoiceAI\Development\brainmagic_development.sqlite3` exists and passes `PRAGMA integrity_check`.

## 3. AWS Nova Sonic / Profile Preflight Failure
- **Symptom:** `AWS profile preflight failed` or WebSocket voice fails to connect.
- **Fix:** Verify `AWS_PROFILE=realestate-nova` and `AWS_REGION=ap-northeast-1` are configured in `%USERPROFILE%\.aws\config` and `credentials`, and that no stale `AWS_ACCESS_KEY_ID`/`AWS_SESSION_TOKEN` env vars are set in the shell.

## 4. Admin Dashboard Shows Error or 401/403
- **Fix:** Ensure you are logged in with an authorized Admin role (`admin`/`super_owner`) and not a customer token. Expired tokens trigger automatic refresh via `frontend/src/lib/api.ts`; if refresh fails, sign in again at `/admin/login`.

## 5. Pytest Fails on Windows Sandbox with `PermissionError` in `Temp`
- **Fix:** Set `$env:TMP` and `$env:TEMP` to a writable scratch directory and run `.\.venv_nova_sdk\Scripts\pytest.exe` with sandbox bypass if needed.
