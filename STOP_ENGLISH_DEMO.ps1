$ErrorActionPreference = "Continue"
$runtimeDir = Join-Path $env:LOCALAPPDATA "BrainMagic\RealEstateVoiceAI\EnglishDemo"
$pidFile = Join-Path $runtimeDir "english_demo_pids.json"
$demoMarker = "RealEstate_Agentic_Voice_AI_English_Demo"

# Stop only processes belonging to English Demo (ports 8002/3002 with matching command line or recorded PID)
$recordedPids = @()
if (Test-Path -LiteralPath $pidFile) {
    try {
        $obj = Get-Content -LiteralPath $pidFile -Raw | ConvertFrom-Json
        if ($obj.backend) { $recordedPids += [int]$obj.backend }
        if ($obj.frontend) { $recordedPids += [int]$obj.frontend }
    } catch {}
}

foreach ($port in @(8002, 3002)) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        $procId = [int]$c.OwningProcess
        $cim = Get-CimInstance Win32_Process -Filter "ProcessId=$procId" -ErrorAction SilentlyContinue
        if ($recordedPids -contains $procId -or ($cim -and $cim.CommandLine -like "*$demoMarker*")) {
            Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
            Write-Host "[STOP] Stopped English Demo PID $procId (port $port)"
        } else {
            Write-Host "[SKIP] PID $procId on port $port does not belong to English Demo; leaving untouched."
        }
    }
}

foreach ($pidVal in $recordedPids) {
    $cim = Get-CimInstance Win32_Process -Filter "ProcessId=$pidVal" -ErrorAction SilentlyContinue
    if ($cim -and $cim.CommandLine -like "*$demoMarker*") {
        Stop-Process -Id $pidVal -Force -ErrorAction SilentlyContinue
    }
}
if (Test-Path -LiteralPath $pidFile) {
    Remove-Item -Force -ErrorAction SilentlyContinue $pidFile
}
Write-Host "[OK] English Demo shutdown complete."
