$ErrorActionPreference = "Stop"
$beOk = $false
$beBody = ""
for ($i = 0; $i -lt 20; $i++) {
    try {
        $r = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/v1/health" -UseBasicParsing -TimeoutSec 3
        if ($r.StatusCode -eq 200) { $beOk = $true; $beBody = $r.Content; break }
    } catch { Start-Sleep -Milliseconds 500 }
}
$feCodes = @{}
foreach ($p in @("/", "/customer", "/verify-otp", "/admin/login", "/super-owner/login", "/welcome")) {
    try {
        $r = Invoke-WebRequest -Uri "http://localhost:3002$p" -UseBasicParsing -TimeoutSec 10
        $feCodes[$p] = $r.StatusCode
    } catch {
        $feCodes[$p] = "ERR"
    }
}
Write-Output "BACKEND_8002_HEALTH=$(if ($beOk) {'200'} else {'FAIL'}) BODY=$beBody"
$feCodes.GetEnumerator() | Sort-Object Name | ForEach-Object { Write-Output "FRONTEND_3002$($_.Name)=$($_.Value)" }
if (-not $beOk -or ($feCodes.Values -contains "ERR")) { exit 1 }
exit 0
