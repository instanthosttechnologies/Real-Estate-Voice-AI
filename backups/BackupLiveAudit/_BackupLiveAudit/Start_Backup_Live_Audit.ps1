$ErrorActionPreference = "Stop"
$AuditRoot = "D:\Brain Magic\_BackupLiveAudit"
$AppRoot = Join-Path $AuditRoot "app"
$RuntimeRoot = Join-Path $AuditRoot "runtime"
$BackendDir = Join-Path $AppRoot "backend"
$FrontendDir = Join-Path $AppRoot "frontend"
$AuditDb = Join-Path $RuntimeRoot "brainmagic_audit.sqlite3"
$LogsDir = Join-Path $RuntimeRoot "logs"
$OtpInboxDir = Join-Path $RuntimeRoot "otp_inbox"
$ManifestPath = Join-Path $RuntimeRoot "audit_processes.json"
$PythonExe = "D:\Brain Magic\RealEstate_Agentic_Voice_AI\.venv_nova_sdk\Scripts\python.exe"

if (-not (Test-Path -LiteralPath (Join-Path $BackendDir "app\main.py"))) {
    throw "Audit backend source missing under $BackendDir"
}
if (-not (Test-Path -LiteralPath $AuditDb)) {
    throw "Audit SQLite database missing at $AuditDb"
}
if (-not (Test-Path -LiteralPath $PythonExe)) {
    throw "Python executable missing at $PythonExe"
}

New-Item -ItemType Directory -Force -Path $LogsDir, $OtpInboxDir | Out-Null

# Verify audit SQLite integrity read-only before launch
$integrity = & $PythonExe -c "import sqlite3; c=sqlite3.connect(r'file:$AuditDb?mode=ro', uri=True); print(c.execute('PRAGMA integrity_check').fetchone()[0]); c.close()"
if ($integrity.Trim() -ne "ok") {
    throw "Audit SQLite integrity check failed: $integrity"
}
Write-Host "[OK] Audit SQLite integrity verified: ok"

foreach ($port in @(8000, 3000)) {
    $busy = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
    if ($busy) {
        throw "Port $port is already in use. Stop the existing listener or run Stop_Backup_Live_Audit.ps1 first."
    }
}

$env:PYTHONPATH = $BackendDir
$env:BRAINMAGIC_EXPECTED_PROJECT_ROOT = $AppRoot
$env:BRAINMAGIC_EXPECTED_DATABASE_PATH = $AuditDb
$env:DATABASE_URL = "sqlite:///D:/Brain Magic/_BackupLiveAudit/runtime/brainmagic_audit.sqlite3"
$env:PORT = "8000"
$env:BACKEND_PORT = "8000"
$env:FRONTEND_PORT = "3000"
$env:OTP_REAL_EMAIL_ENABLED = "False"
$env:MOCK_OTP_DELIVERY = "True"
$env:MOCK_OTP_FILE = Join-Path $OtpInboxDir "audit_otp_inbox.json"

$beOut = Join-Path $LogsDir "backend.stdout.log"
$beErr = Join-Path $LogsDir "backend.stderr.log"
$feOut = Join-Path $LogsDir "frontend.stdout.log"
$feErr = Join-Path $LogsDir "frontend.stderr.log"

Write-Host "[START] Starting isolated audit backend on 127.0.0.1:8000..."
$beProc = Start-Process -FilePath $PythonExe `
    -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000") `
    -WorkingDirectory $BackendDir `
    -RedirectStandardOutput $beOut `
    -RedirectStandardError $beErr `
    -PassThru -WindowStyle Hidden

Write-Host "[START] Starting isolated audit frontend on 127.0.0.1:3000..."
$feProc = Start-Process -FilePath "npm.cmd" `
    -ArgumentList @("run", "dev", "--", "--port", "3000", "--hostname", "127.0.0.1") `
    -WorkingDirectory $FrontendDir `
    -RedirectStandardOutput $feOut `
    -RedirectStandardError $feErr `
    -PassThru -WindowStyle Hidden

$deadline = (Get-Date).AddSeconds(90)
$beReady = $false
$feReady = $false
while ((Get-Date) -lt $deadline) {
    if (-not $beReady) {
        try {
            $h = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" -TimeoutSec 3
            if ($h.status -eq "healthy") { $beReady = $true }
        } catch {}
    }
    if (-not $feReady) {
        try {
            $r = Invoke-WebRequest -Uri "http://localhost:3000" -UseBasicParsing -TimeoutSec 3
            if ($r.StatusCode -eq 200) { $feReady = $true }
        } catch {}
    }
    if ($beReady -and $feReady) { break }
    Start-Sleep -Seconds 2
}

if (-not ($beReady -and $feReady)) {
    throw "Audit services did not become healthy in time (backend=$beReady, frontend=$feReady). Check logs in $LogsDir."
}

$beListener = (Get-NetTCPConnection -State Listen -LocalPort 8000 -ErrorAction SilentlyContinue | Select-Object -First 1).OwningProcess
$feListener = (Get-NetTCPConnection -State Listen -LocalPort 3000 -ErrorAction SilentlyContinue | Select-Object -First 1).OwningProcess

$manifest = [ordered]@{
    AuditRoot = $AuditRoot
    AppRoot = $AppRoot
    AuditDatabase = $AuditDb
    Backend = @{ LauncherPid = $beProc.Id; ListenerPid = $beListener; Port = 8000 }
    Frontend = @{ LauncherPid = $feProc.Id; ListenerPid = $feListener; Port = 3000 }
    StartedAtUtc = (Get-Date).ToUniversalTime().ToString("o")
}
$manifest | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $ManifestPath -Encoding UTF8

Write-Host "[OK] Audit backend healthy on http://127.0.0.1:8000 (PID $beListener)"
Write-Host "[OK] Audit frontend healthy on http://localhost:3000 (PID $feListener)"
