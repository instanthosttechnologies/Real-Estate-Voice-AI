$ErrorActionPreference = "Stop"
$demoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$venvPy = Join-Path $demoRoot ".venv\Scripts\python.exe"
$backendDir = Join-Path $demoRoot "backend"
$frontendDir = Join-Path $demoRoot "frontend"
$runtimeDir = Join-Path $env:LOCALAPPDATA "BrainMagic\RealEstateVoiceAI\EnglishDemo"
$logDir = Join-Path $runtimeDir "logs"
$dbPath = Join-Path $runtimeDir "brainmagic_english_demo.sqlite3"
$pidFile = Join-Path $runtimeDir "english_demo_pids.json"

if (-not (Test-Path $venvPy)) { throw "English Demo venv not found at $venvPy" }
if (-not (Test-Path (Join-Path $backendDir ".env"))) { throw "Missing backend\.env" }
if (-not (Test-Path (Join-Path $frontendDir ".env.local"))) { throw "Missing frontend\.env.local" }
if (-not (Test-Path $dbPath)) { throw "Missing isolated English Demo database at $dbPath" }
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

# Refuse to disturb ports already owned by unrelated apps
foreach ($port in @(8002, 3002)) {
    $existing = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($existing) {
        Write-Host "[INFO] Port $port is already listening (PID $($existing[0].OwningProcess)). Leaving it running."
    }
}

$pids = @{}
if (-not (Get-NetTCPConnection -LocalPort 8002 -State Listen -ErrorAction SilentlyContinue)) {
    Write-Host "[START] Starting English V3 Demo backend on http://127.0.0.1:8002 ..."
    $bProc = Start-Process -FilePath $venvPy `
        -ArgumentList "-u", "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8002", "--log-level", "info" `
        -WorkingDirectory $backendDir `
        -RedirectStandardOutput (Join-Path $logDir "backend.stdout.log") `
        -RedirectStandardError (Join-Path $logDir "backend.stderr.log") `
        -PassThru -WindowStyle Hidden
    $pids.backend = $bProc.Id
}

if (-not (Get-NetTCPConnection -LocalPort 3002 -State Listen -ErrorAction SilentlyContinue)) {
    Write-Host "[START] Starting English V3 Demo frontend on http://localhost:3002 ..."
    $nextCli = Join-Path $frontendDir "node_modules\next\dist\bin\next"
    $fProc = Start-Process -FilePath "node.exe" `
        -ArgumentList "`"$nextCli`"", "start", "--hostname", "127.0.0.1", "--port", "3002" `
        -WorkingDirectory $frontendDir `
        -RedirectStandardOutput (Join-Path $logDir "frontend.stdout.log") `
        -RedirectStandardError (Join-Path $logDir "frontend.stderr.log") `
        -PassThru -WindowStyle Hidden
    $pids.frontend = $fProc.Id
}

if ($pids.Count -gt 0) {
    $pids | ConvertTo-Json | Set-Content -LiteralPath $pidFile -Encoding UTF8
}

Write-Host "[WAIT] Checking HTTP readiness (up to 60s)..."
$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 2
    $b = try { (Invoke-WebRequest -Uri "http://127.0.0.1:8002/health" -UseBasicParsing -TimeoutSec 3).StatusCode } catch { 0 }
    $f = try { (Invoke-WebRequest -Uri "http://localhost:3002/" -UseBasicParsing -TimeoutSec 3).StatusCode } catch { 0 }
    if ($b -eq 200 -and $f -eq 200) {
        $ready = $true
        break
    }
}
if (-not $ready) {
    throw "English Demo did not reach HTTP 200 readiness within 60 seconds. Check logs in $logDir"
}

Write-Host ""
Write-Host "ENGLISH V3 CLIENT DEMO READY"
Write-Host "Customer URL: http://localhost:3002/"
Write-Host "Backend URL:  http://127.0.0.1:8002/"
