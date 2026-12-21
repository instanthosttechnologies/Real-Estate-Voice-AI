$ErrorActionPreference = "Stop"
$AuditRoot = "D:\Brain Magic\_BackupLiveAudit"
$ManifestPath = Join-Path $AuditRoot "runtime\audit_processes.json"

if (-not (Test-Path -LiteralPath $ManifestPath)) {
    Write-Host "[INFO] No audit process manifest found at $ManifestPath."
    exit 0
}
$manifest = Get-Content -LiteralPath $ManifestPath -Raw | ConvertFrom-Json
if (-not $manifest) {
    Write-Host "[INFO] Audit manifest is empty."
    exit 0
}

foreach ($svcName in @("Frontend", "Backend")) {
    $svc = $manifest.$svcName
    if (-not $svc) { continue }
    $pids = @($svc.ListenerPid, $svc.LauncherPid) | Where-Object { $_ } | Select-Object -Unique
    foreach ($p in $pids) {
        if (Get-Process -Id $p -ErrorAction SilentlyContinue) {
            Stop-Process -Id $p -Force -ErrorAction SilentlyContinue
            Write-Host "[OK] Stopped audit $svcName PID $p"
        }
    }
}
Remove-Item -LiteralPath $ManifestPath -Force -ErrorAction SilentlyContinue
Write-Host "[OK] Isolated backup audit environment stopped cleanly."
