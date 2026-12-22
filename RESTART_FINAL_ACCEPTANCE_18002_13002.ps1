$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $Root "STOP_FINAL_ACCEPTANCE_18002_13002.ps1")
Start-Sleep -Seconds 2
& (Join-Path $Root "START_FINAL_ACCEPTANCE_18002_13002.ps1")
