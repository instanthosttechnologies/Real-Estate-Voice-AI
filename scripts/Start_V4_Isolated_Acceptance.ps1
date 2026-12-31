param(
    [ValidateSet("Start", "Stop", "Status")]
    [string]$Action = "Start",
    [ValidateSet("Offline", "Live")]
    [string]$Mode = "Offline",
    [switch]$NoBrowser,
    [switch]$SkipRebuild
)

$ErrorActionPreference = "Stop"
$root = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$pythonExe = Join-Path $root ".venv_nova_sdk\Scripts\python.exe"
$nextCli = Join-Path $root "frontend\node_modules\next\dist\bin\next"
$excelPath = Join-Path $root "BrainMagic_RealEstate_Updated.xlsx"
$expectedExcelSha = "2055f59fbc068626bc5fc86f6ba54d455b35ffd3896c1968a4d4fdb4cbfaf162"
$dbPath = Join-Path $env:TEMP "bm_v4_acceptance_isolated.sqlite3"
$otpInbox = Join-Path $env:TEMP "bm_v4_acceptance_mock_otp.json"
$stateFile = Join-Path $env:TEMP "bm_v4_acceptance_pids.json"
$feBuildManifest = Join-Path $root "frontend\.next\bm_v4_build_manifest.json"
$feBuildIdFile = Join-Path $root "frontend\.next\BUILD_ID"
$beOutLog = Join-Path $env:TEMP "bm_v4_be.out.log"
$beErrLog = Join-Path $env:TEMP "bm_v4_be.err.log"
$feOutLog = Join-Path $env:TEMP "bm_v4_fe.out.log"
$feErrLog = Join-Path $env:TEMP "bm_v4_fe.err.log"

function Get-HttpStatus([string]$Url) {
    try {
        $req = [System.Net.HttpWebRequest]::Create($Url)
        $req.Method = "GET"
        $req.Timeout = 2500
        $req.ReadWriteTimeout = 2500
        $req.Proxy = $null
        $resp = $req.GetResponse()
        $code = [int]$resp.StatusCode
        $resp.Close()
        return $code
    } catch [System.Net.WebException] {
        if ($_.Exception.Response) {
            $code = [int]$_.Exception.Response.StatusCode
            $_.Exception.Response.Close()
            return $code
        }
        return 0
    } catch {
        return 0
    }
}

function Get-ListenerPid([int]$Port) {
    $c = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c) { return [int]$c.OwningProcess }
    return 0
}

function Get-ExcludedPortRanges([string]$Family) {
    $ranges = @()
    $out = netsh interface $Family show excludedportrange protocol=tcp 2>$null
    foreach ($line in $out) {
        if ($line -match "^\s*(\d+)\s+(\d+)") {
            $ranges += [pscustomobject]@{ Start = [int]$Matches[1]; End = [int]$Matches[2] }
        }
    }
    return $ranges
}

function Test-PortBindable([int]$Port, $ExcludedRanges) {
    foreach ($r in $ExcludedRanges) {
        if ($Port -ge $r.Start -and $Port -le $r.End) {
            return $false
        }
    }
    if ((Get-ListenerPid $Port) -gt 0) {
        return $false
    }
    try {
        $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
        $listener.Start()
        $listener.Stop()
        return $true
    } catch {
        return $false
    }
}

function Test-OwnedV4Process([int]$TargetPid, [string]$Role) {
    if ($TargetPid -le 0) { return $false }
    try {
        $cim = Get-CimInstance Win32_Process -Filter "ProcessId=$TargetPid" -ErrorAction SilentlyContinue
        if (-not $cim -or -not $cim.CommandLine) { return $false }
        $cmd = [string]$cim.CommandLine
        if ($Role -eq "backend") {
            return ($cmd -match "uvicorn\s+app\.main:app") -and ($cmd -match [regex]::Escape($root) -or $cmd -match "127\.0\.0\.1")
        }
        if ($Role -eq "frontend") {
            return ($cmd -match "next\\dist\\bin\\next|next/dist/bin/next") -and ($cmd -match "start") -and ($cmd -match [regex]::Escape($root))
        }
        return ($cmd -match [regex]::Escape($root))
    } catch {
        return $false
    }
}

function Get-FrontendSourceHash {
    $feRoot = Join-Path $root "frontend"
    $files = @()
    foreach ($rel in @("package.json", "package-lock.json", "tsconfig.json", "next.config.ts", "next.config.mjs", "next.config.js")) {
        $p = Join-Path $feRoot $rel
        if (Test-Path -LiteralPath $p) { $files += (Get-Item -LiteralPath $p) }
    }
    $srcDir = Join-Path $feRoot "src"
    if (Test-Path -LiteralPath $srcDir) {
        $files += Get-ChildItem -LiteralPath $srcDir -Recurse -File -ErrorAction SilentlyContinue | Sort-Object FullName
    }
    $lines = foreach ($f in ($files | Sort-Object FullName -Unique)) {
        $relPath = $f.FullName.Substring($feRoot.Length).Replace("\", "/")
        $fh = (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLower()
        "${relPath}:${fh}"
    }
    $joined = ($lines -join "`n")
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($joined)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        return ([System.BitConverter]::ToString($sha.ComputeHash($bytes))).Replace("-", "").ToLower()
    } finally {
        $sha.Dispose()
    }
}

function Get-FrontendRebuildReason([int]$TargetBePort, [string]$ApiUrl, [string]$WsUrl, [string]$CurrentSourceHash) {
    if (-not (Test-Path -LiteralPath $feBuildIdFile)) {
        return "missing .next/BUILD_ID"
    }
    if (-not (Test-Path -LiteralPath $feBuildManifest)) {
        return "missing .next/bm_v4_build_manifest.json"
    }
    try {
        $manifest = Get-Content -LiteralPath $feBuildManifest -Raw | ConvertFrom-Json
    } catch {
        return "unreadable .next/bm_v4_build_manifest.json"
    }
    if ([string]$manifest.api_url -ne $ApiUrl) {
        return "NEXT_PUBLIC_API_URL changed ($($manifest.api_url) -> $ApiUrl)"
    }
    if ([string]$manifest.ws_url -ne $WsUrl) {
        return "NEXT_PUBLIC_WS_URL changed ($($manifest.ws_url) -> $WsUrl)"
    }
    if ([int]$manifest.backend_port -ne $TargetBePort) {
        return "backend port changed ($($manifest.backend_port) -> $TargetBePort)"
    }
    if ([string]$manifest.source_hash -ne $CurrentSourceHash) {
        return "frontend source files changed"
    }
    return $null
}

function Read-State {
    if (Test-Path -LiteralPath $stateFile) {
        try { return (Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json) } catch {}
    }
    return $null
}

function Select-AvailablePort([int[]]$Candidates, $ExcludedRanges, [string]$Label) {
    foreach ($p in $Candidates) {
        if (Test-PortBindable $p $ExcludedRanges) {
            return $p
        }
    }
    throw "No available bindable port found for $Label among candidates: $($Candidates -join ', ')"
}

function Show-Status {
    $st = Read-State
    $bePort = if ($st -and $st.BackendPort) { [int]$st.BackendPort } else { 8001 }
    $fePort = if ($st -and $st.FrontendPort) { [int]$st.FrontendPort } else { 3001 }
    $bePid = Get-ListenerPid $bePort
    $fePid = Get-ListenerPid $fePort
    $beHttp = Get-HttpStatus "http://127.0.0.1:$bePort/api/v1/health"
    $feHttp = Get-HttpStatus "http://127.0.0.1:$fePort/"
    Write-Host "========================================"
    Write-Host "V4 APPLICATION STATUS"
    Write-Host "========================================"
    Write-Host ("Backend  ({0}): PID={1} | HTTP={2}" -f $bePort, $bePid, $beHttp)
    Write-Host ("Frontend ({0}): PID={1} | HTTP={2}" -f $fePort, $fePid, $feHttp)
    Write-Host "Customer URL:    http://localhost:$fePort/"
    Write-Host "Admin URL:       http://localhost:$fePort/admin/login"
    Write-Host "Health URL:      http://127.0.0.1:$bePort/api/v1/health"
    Write-Host "Isolated DB:     $dbPath"
    Write-Host "Mock OTP File:   $otpInbox"
    if ($beHttp -eq 200) {
        try {
            $h = (Invoke-WebRequest -Uri "http://127.0.0.1:$bePort/api/v1/health" -UseBasicParsing -TimeoutSec 3).Content
            Write-Host "Health JSON:     $h"
        } catch {}
    }
    Write-Host "========================================"
}

if ($Action -eq "Status") {
    Show-Status
    exit 0
}

if ($Action -eq "Stop") {
    Write-Host "[STOP] Stopping V4 development services..."
    $st = Read-State
    $bePort = if ($st -and $st.BackendPort) { [int]$st.BackendPort } else { 8001 }
    $fePort = if ($st -and $st.FrontendPort) { [int]$st.FrontendPort } else { 3001 }
    if ($st) {
        foreach ($name in @("FrontendPid", "BackendPid")) {
            $id = [int]($st.$name)
            if ($id -gt 0) {
                $proc = Get-Process -Id $id -ErrorAction SilentlyContinue
                if ($proc) {
                    Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
                    Write-Host "[OK] Stopped $name (PID $id)."
                }
            }
        }
        Remove-Item -LiteralPath $stateFile -Force -ErrorAction SilentlyContinue
    }
    foreach ($port in @($fePort, $bePort)) {
        $lpid = Get-ListenerPid $port
        if ($lpid -gt 0) {
            $cim = Get-CimInstance Win32_Process -Filter "ProcessId=$lpid" -ErrorAction SilentlyContinue
            if ($cim -and ($cim.CommandLine -match "RealEstate_Voice_AI_English_Hindi_Development" -or $cim.CommandLine -match "uvicorn app\.main:app.*--port $port")) {
                Stop-Process -Id $lpid -Force -ErrorAction SilentlyContinue
                Write-Host "[OK] Stopped V4 listener on port $port (PID $lpid)."
            } else {
                Write-Host "[WARN] Port $port is held by an unrelated process (PID $lpid). Leaving it untouched."
            }
        }
    }
    Write-Host "[OK] V4 stop complete."
    exit 0
}

# === ACTION: START ===
Write-Host "[1/8] Checking V4 workspace..."
if (-not (Test-Path -LiteralPath (Join-Path $root "backend\app\main.py"))) { throw "Missing backend\app\main.py under $root" }
if (-not (Test-Path -LiteralPath $pythonExe)) { throw "Missing Python venv at $pythonExe" }
if (-not (Get-Command node.exe -ErrorAction SilentlyContinue)) { throw "Node.js is not installed or not in PATH." }
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw "npm is not installed or not in PATH." }
if (-not (Test-Path -LiteralPath $nextCli)) { throw "Missing frontend Next.js build CLI at $nextCli" }

Write-Host "[2/8] Verifying Master Excel SHA-256..."
if (-not (Test-Path -LiteralPath $excelPath)) { throw "Missing Master Excel file: $excelPath" }
$actualSha = (Get-FileHash -LiteralPath $excelPath -Algorithm SHA256).Hash.ToLower()
if ($actualSha -ne $expectedExcelSha) {
    throw "Master Excel SHA-256 mismatch! Expected $expectedExcelSha, got $actualSha."
}
Write-Host "      [OK] Master Excel SHA-256 verified."

Write-Host "[3/8] Verifying isolated acceptance SQLite database..."
$env:DATABASE_URL = "sqlite:///" + $dbPath.Replace("\", "/")
$initPy = @"
import sys, sqlite3
from pathlib import Path
sys.path.insert(0, r'$root\backend')
p = Path(r'$dbPath')
if not p.exists() or p.stat().st_size == 0:
    from app.db.session import sync_engine
    from app.db.base import Base
    import app.models
    Base.metadata.create_all(bind=sync_engine)
c = sqlite3.connect('file:' + p.as_posix() + '?mode=ro', uri=True)
integ = c.execute('PRAGMA integrity_check').fetchone()[0]
tables = len(c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall())
c.close()
assert integ == 'ok', f'SQLite integrity failed: {integ}'
print(f'      [OK] Isolated SQLite integrity={integ}, tables={tables}')
"@
$initPy | & $pythonExe -
if ($LASTEXITCODE -ne 0) { throw "Isolated SQLite database verification failed." }

Write-Host "[4/8] Checking Windows excluded port ranges and selecting bindable ports..."
$excluded = @(Get-ExcludedPortRanges "ipv4") + @(Get-ExcludedPortRanges "ipv6")
$existing = Read-State
$startBe = $true
$startFe = $true
$bePort = 0
$fePort = 0
$beProcId = 0
$feProcId = 0

if ($existing -and $existing.Mode -eq $Mode -and $existing.BackendPort) {
    $ep = [int]$existing.BackendPort
    $elpid = Get-ListenerPid $ep
    if ($elpid -gt 0 -and (Test-OwnedV4Process $elpid "backend") -and (Get-HttpStatus "http://127.0.0.1:$ep/api/v1/health") -eq 200) {
        $bePort = $ep
        $beProcId = $elpid
        $startBe = $false
        Write-Host "      [OK] Reusing healthy V4 backend ($Mode) on port $bePort (PID $beProcId)."
    }
}
if ($existing -and $existing.Mode -eq $Mode -and $existing.FrontendPort) {
    $fp = [int]$existing.FrontendPort
    $flpid = Get-ListenerPid $fp
    if ($flpid -gt 0 -and (Test-OwnedV4Process $flpid "frontend") -and (Get-HttpStatus "http://127.0.0.1:$fp/") -eq 200) {
        $fePort = $fp
        $feProcId = $flpid
        $startFe = $false
        Write-Host "      [OK] Reusing healthy V4 frontend ($Mode) on port $fePort (PID $feProcId)."
    }
}
if ($existing -and $existing.Mode -and $existing.Mode -ne $Mode -and ((Get-ListenerPid ([int]$existing.BackendPort)) -gt 0 -or (Get-ListenerPid ([int]$existing.FrontendPort)) -gt 0)) {
    throw "V4 is currently running in '$($existing.Mode)' mode. Run option 3 (Stop V4 Development) before switching to '$Mode' mode."
}

if ($startBe) {
    $bePort = Select-AvailablePort @(8001, 8201, 8301, 8401, 8501) $excluded "V4 Backend"
    if ($bePort -ne 8001) {
        Write-Host "      [INFO] Preferred port 8001 is reserved/unavailable; selected fallback backend port $bePort."
    } else {
        Write-Host "      [OK] Selected backend port $bePort."
    }
}
if ($startFe) {
    $fePort = Select-AvailablePort @(3001, 3201, 3301, 3401) $excluded "V4 Frontend"
    if ($fePort -ne 3001) {
        Write-Host "      [INFO] Preferred port 3001 is reserved/unavailable; selected fallback frontend port $fePort."
    } else {
        Write-Host "      [OK] Selected frontend port $fePort."
    }
}

$env:BRAINMAGIC_EXPECTED_DATABASE_PATH = $dbPath
$env:BRAINMAGIC_EXPECTED_PROJECT_ROOT = $root
$env:ENVIRONMENT = "development"
$env:DEMO_DATASET_MODE = "True"
$env:ILLUSTRATIVE_DEMO_IMAGES = "True"
$env:DEVELOPMENT_UNVERIFIED_PROPERTY_PREVIEW = "False"
$env:OTP_REAL_EMAIL_ENABLED = "False"
$env:MOCK_OTP_DELIVERY = "True"
$env:MOCK_OTP_FILE = $otpInbox
$env:DRY_RUN_TEST_MODE = "True"
$env:AWS_EC2_METADATA_DISABLED = "true"
$env:MAX_CONCURRENT_LIVE_SESSIONS = "1"
$env:LIVE_TEST_MAX_SESSION_SECONDS = "300"
$env:NEXT_PUBLIC_API_URL = "http://127.0.0.1:$bePort/api/v1"
$env:NEXT_PUBLIC_WS_URL = "ws://127.0.0.1:$bePort/api/v1/ws/voice"

if ($Mode -eq "Live") {
    Write-Host "[5/8] Configuring LIVE AWS Nova Sonic + REAL EMAIL OTP mode (isolated DB, max 1x300s)..."
    $env:AWS_PROFILE = "realestate-nova"
    $env:AWS_REGION = "ap-northeast-1"
    $env:BEDROCK_MODEL_ID = "amazon.nova-2-5-sonic"
    $env:USE_MOCK_VOICE = "False"
    $env:LIVE_TEST_APPROVED = "True"
    $env:DISABLE_AWS_ACCESS = "False"
    $env:OTP_REAL_EMAIL_ENABLED = "True"
    $env:MOCK_OTP_DELIVERY = "False"
} else {
    Write-Host "[5/8] Configuring OFFLINE MOCKED mode (zero AWS cost, mocked OTP, isolated DB)..."
    $env:USE_MOCK_VOICE = "True"
    $env:LIVE_TEST_APPROVED = "False"
    $env:DISABLE_AWS_ACCESS = "True"
    $env:OTP_REAL_EMAIL_ENABLED = "False"
    $env:MOCK_OTP_DELIVERY = "True"
}

$beProc = $null
$feProc = $null
$stateWritten = $false

try {
    if ($startBe) {
        Write-Host "[6/8] Starting V4 backend on 127.0.0.1:$bePort..."
        $beProc = Start-Process -FilePath $pythonExe `
            -ArgumentList @("-u", "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$bePort", "--log-level", "info") `
            -WorkingDirectory (Join-Path $root "backend") `
            -RedirectStandardOutput $beOutLog `
            -RedirectStandardError $beErrLog `
            -WindowStyle Hidden -PassThru
        $beProcId = $beProc.Id
    }

    if ($startFe) {
        $currentSourceHash = Get-FrontendSourceHash
        $rebuildReason = Get-FrontendRebuildReason -TargetBePort $bePort -ApiUrl $env:NEXT_PUBLIC_API_URL -WsUrl $env:NEXT_PUBLIC_WS_URL -CurrentSourceHash $currentSourceHash
        if (-not $SkipRebuild -and $rebuildReason) {
            Write-Host "[7/8] Rebuilding frontend ($rebuildReason)..."
            Push-Location (Join-Path $root "frontend")
            try {
                npm run build | Out-Null
                if ($LASTEXITCODE -ne 0) { throw "Frontend rebuild failed for port $bePort ($rebuildReason)." }
                @{
                    api_url = $env:NEXT_PUBLIC_API_URL
                    ws_url = $env:NEXT_PUBLIC_WS_URL
                    backend_port = $bePort
                    source_hash = $currentSourceHash
                    built_at = (Get-Date).ToString("o")
                } | ConvertTo-Json | Set-Content -LiteralPath $feBuildManifest -Encoding UTF8
            } finally {
                Pop-Location
            }
        } elseif ($rebuildReason) {
            Write-Host "[7/8] [WARN] -SkipRebuild specified despite stale build ($rebuildReason)."
        } else {
            Write-Host "[7/8] [OK] Reusing up-to-date frontend build for API=$($env:NEXT_PUBLIC_API_URL)."
        }
        Write-Host "[7/8] Starting V4 frontend on 127.0.0.1:$fePort (API -> $bePort)..."
        $feProc = Start-Process -FilePath "node.exe" `
            -ArgumentList @("`"$nextCli`"", "start", "--hostname", "127.0.0.1", "--port", "$fePort") `
            -WorkingDirectory (Join-Path $root "frontend") `
            -RedirectStandardOutput $feOutLog `
            -RedirectStandardError $feErrLog `
            -WindowStyle Hidden -PassThru
        $feProcId = $feProc.Id
    }

    Write-Host "[8/8] Waiting for HTTP 200 readiness (up to 60s)..."
    $beReady = $false; $feReady = $false
    for ($i = 0; $i -lt 60; $i++) {
        if ($startBe -and $beProc -and $beProc.HasExited) {
            $tail = if (Test-Path -LiteralPath $beErrLog) { (Get-Content -LiteralPath $beErrLog -Tail 15) -join "`n" } else { "(no log)" }
            throw "Backend exited prematurely. Log:`n$tail"
        }
        if ($startFe -and $feProc -and $feProc.HasExited) {
            $tail = if (Test-Path -LiteralPath $feErrLog) { (Get-Content -LiteralPath $feErrLog -Tail 15) -join "`n" } else { "(no log)" }
            throw "Frontend exited prematurely. Log:`n$tail"
        }
        if (-not $beReady) { $beReady = ((Get-HttpStatus "http://127.0.0.1:$bePort/api/v1/health") -eq 200) }
        if (-not $feReady) { $feReady = ((Get-HttpStatus "http://127.0.0.1:$fePort/") -eq 200) }
        if ($beReady -and $feReady) { break }
        Start-Sleep -Seconds 1
    }

    if (-not $beReady) { throw "Backend did not return HTTP 200 on port $bePort within 60s. Check log: $beErrLog" }
    if (-not $feReady) { throw "Frontend did not return HTTP 200 on port $fePort within 60s. Check log: $feErrLog" }

    @{
        BackendPid = $beProcId
        FrontendPid = $feProcId
        BackendPort = $bePort
        FrontendPort = $fePort
        Mode = $Mode
        ApiUrl = $env:NEXT_PUBLIC_API_URL
        WsUrl = $env:NEXT_PUBLIC_WS_URL
        StartedAt = (Get-Date).ToString("o")
    } | ConvertTo-Json | Set-Content -LiteralPath $stateFile -Encoding UTF8
    $stateWritten = $true
} catch {
    Write-Host "[RECOVERY] Startup failed; cleaning up newly started processes..."
    if ($startFe -and $feProc -and -not $feProc.HasExited) {
        Stop-Process -Id $feProc.Id -Force -ErrorAction SilentlyContinue
        Write-Host "[RECOVERY] Stopped newly started frontend (PID $($feProc.Id))."
    }
    if ($startBe -and $beProc -and -not $beProc.HasExited) {
        Stop-Process -Id $beProc.Id -Force -ErrorAction SilentlyContinue
        Write-Host "[RECOVERY] Stopped newly started backend (PID $($beProc.Id))."
    }
    if ($stateWritten) {
        Remove-Item -LiteralPath $stateFile -Force -ErrorAction SilentlyContinue
    }
    throw
}

Show-Status
if (-not $NoBrowser) {
    Start-Process "http://localhost:$fePort/"
}
Write-Host "[OK] V4 English & Hindi Development ($Mode) is RUNNING on FE=$fePort / BE=$bePort."
