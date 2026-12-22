$DemoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$LogDir = Join-Path $DemoRoot "verification\runtime_logs"
foreach ($item in @(@{Name="backend_8002"; Port=8002}, @{Name="frontend_3002"; Port=3002})) {
    $pidFile = Join-Path $LogDir "$($item.Name).pid"
    if (Test-Path $pidFile) {
        $targetPid = [int](Get-Content $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
        if ($targetPid -gt 0) {
            $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$targetPid" -ErrorAction SilentlyContinue
            if ($proc -and ($proc.CommandLine -like "*8002*" -or $proc.CommandLine -like "*3002*" -or $proc.CommandLine -like "*RealEstate_V3_Client_Demo*")) {
                Stop-Process -Id $targetPid -Force -ErrorAction SilentlyContinue
                Write-Output "STOPPED $($item.Name) PID=$targetPid"
            }
        }
        Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
    }
}
