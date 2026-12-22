$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Py = "D:\Brain Magic\RealEstate_Agentic_Voice_AI_English_Demo\.venv\Scripts\python.exe"
$BeDir = Join-Path $Root "backend"
$FeDir = Join-Path $Root "frontend"
$LogDir = Join-Path $Root "verification\acceptance_logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

foreach ($port in @(18002, 13002)) {
    $c = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
    if ($c) { Write-Output "[ERROR] Port $port occupied by PID $($c[0].OwningProcess)"; exit 1 }
}

$NextCli = Join-Path $FeDir "node_modules\next\dist\bin\next"
$be = Start-Process -FilePath $Py -ArgumentList "-u","-m","uvicorn","app.main:app","--host","127.0.0.1","--port","18002","--log-level","info" -WorkingDirectory $BeDir -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $LogDir "be_18002.out.log") -RedirectStandardError (Join-Path $LogDir "be_18002.err.log")
$be.Id | Set-Content (Join-Path $LogDir "be_18002.pid") -Encoding ASCII

$env:NEXT_PUBLIC_API_URL = "http://127.0.0.1:18002/api/v1"
$env:NEXT_PUBLIC_WS_URL = "ws://127.0.0.1:18002/api/v1/ws/voice"
$fe = Start-Process -FilePath "node.exe" -ArgumentList "`"$NextCli`"","start","--hostname","127.0.0.1","--port","13002" -WorkingDirectory $FeDir -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $LogDir "fe_13002.out.log") -RedirectStandardError (Join-Path $LogDir "fe_13002.err.log")
$fe.Id | Set-Content (Join-Path $LogDir "fe_13002.pid") -Encoding ASCII
Write-Output "STARTED_ACCEPTANCE_BE_PID=$($be.Id) FE_PID=$($fe.Id)"
Start-Sleep -Seconds 3
& (Join-Path $Root "VERIFY_FINAL_ACCEPTANCE_18002_13002.ps1")
