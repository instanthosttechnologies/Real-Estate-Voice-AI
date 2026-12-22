$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$LogDir = Join-Path $Root "verification\acceptance_logs"
foreach ($item in @(@{N="be_18002";P=18002},@{N="fe_13002";P=13002})) {
    $pf = Join-Path $LogDir "$($item.N).pid"
    if (Test-Path $pf) {
        $tp = [int](Get-Content $pf -ErrorAction SilentlyContinue | Select-Object -First 1)
        $pr = Get-CimInstance Win32_Process -Filter "ProcessId=$tp" -ErrorAction SilentlyContinue
        if ($pr -and ($pr.CommandLine -like "*$($item.P)*")) { Stop-Process -Id $tp -Force -ErrorAction SilentlyContinue; Write-Output "STOPPED $($item.N) PID=$tp" }
        Remove-Item $pf -Force -ErrorAction SilentlyContinue
    }
    Get-NetTCPConnection -State Listen -LocalPort $item.P -ErrorAction SilentlyContinue | ForEach-Object {
        $pr = Get-CimInstance Win32_Process -Filter "ProcessId=$($_.OwningProcess)" -ErrorAction SilentlyContinue
        if ($pr -and ($pr.CommandLine -like "*$($item.P)*")) { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue; Write-Output "STOPPED_LISTENER $($item.P) PID=$($_.OwningProcess)" }
    }
}
