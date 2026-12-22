$ErrorActionPreference = "Stop"
$DemoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Py = "D:\Brain Magic\RealEstate_Agentic_Voice_AI_English_Demo\.venv\Scripts\python.exe"
$BeDir = Join-Path $DemoRoot "backend"
$FeDir = Join-Path $DemoRoot "frontend"
$LogDir = Join-Path $DemoRoot "verification\runtime_logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

# Refuse if unrelated processes occupy 8002 or 3002
foreach ($port in @(8002, 3002)) {
    $existing = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
    if ($existing) {
        Write-Output "[ERROR] Port $port is already occupied by PID $($existing[0].OwningProcess). Stop it safely first."
        exit 1
    }
}

$NextCli = Join-Path $FeDir "node_modules\next\dist\bin\next"
if (-not (Test-Path $NextCli)) {
    Write-Output "[ERROR] frontend\node_modules missing. Run npm ci && npm run build in frontend first."
    exit 1
}

$beProc = Start-Process -FilePath $Py -ArgumentList "-u","-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8002","--log-level","info" -WorkingDirectory $BeDir -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $LogDir "backend_8002.out.log") -RedirectStandardError (Join-Path $LogDir "backend_8002.err.log")
$beProc.Id | Set-Content -Path (Join-Path $LogDir "backend_8002.pid") -Encoding ASCII

$env:NEXT_PUBLIC_API_URL = "http://127.0.0.1:8002/api/v1"
$env:NEXT_PUBLIC_WS_URL = "ws://127.0.0.1:8002/api/v1/ws/voice"
$feProc = Start-Process -FilePath "node.exe" -ArgumentList "`"$NextCli`"","start","--hostname","127.0.0.1","--port","3002" -WorkingDirectory $FeDir -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $LogDir "frontend_3002.out.log") -RedirectStandardError (Join-Path $LogDir "frontend_3002.err.log")
$feProc.Id | Set-Content -Path (Join-Path $LogDir "frontend_3002.pid") -Encoding ASCII

Write-Output "STARTED_BACKEND_PID=$($beProc.Id) PORT=8002"
Write-Output "STARTED_FRONTEND_PID=$($feProc.Id) PORT=3002"
Start-Sleep -Seconds 3
& (Join-Path $DemoRoot "VERIFY_CLIENT_DEMO_8002_3002.ps1")
