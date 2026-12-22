$beOk = $false; $beBody = ""
for ($i=0; $i -lt 25; $i++) {
    try { $r = Invoke-WebRequest "http://127.0.0.1:18002/api/v1/health" -UseBasicParsing -TimeoutSec 3; if ($r.StatusCode -eq 200) { $beOk = $true; $beBody = $r.Content; break } } catch { Start-Sleep -Milliseconds 500 }
}
$feOk = $false; $feCode = "ERR"
try { $rf = Invoke-WebRequest "http://localhost:13002/" -UseBasicParsing -TimeoutSec 8; $feCode = [string]$rf.StatusCode; if ($rf.StatusCode -eq 200) { $feOk = $true } } catch {}
Write-Output "ACCEPTANCE_BE_18002=$(if($beOk){'200'}else{'FAIL'}) BODY=$beBody"
Write-Output "ACCEPTANCE_FE_13002=$feCode"
if (-not $beOk -or -not $feOk) { exit 1 }
exit 0
