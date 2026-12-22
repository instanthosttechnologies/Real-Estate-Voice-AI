$DemoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $DemoRoot "STOP_CLIENT_DEMO_8002_3002.ps1")
Start-Sleep -Seconds 2
& (Join-Path $DemoRoot "START_CLIENT_DEMO_8002_3002.ps1")
