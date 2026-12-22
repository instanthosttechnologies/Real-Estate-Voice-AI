$ErrorActionPreference = "Stop"
$b = try { (Invoke-WebRequest -Uri "http://127.0.0.1:8002/health" -UseBasicParsing -TimeoutSec 5).StatusCode } catch { 0 }
$homeCode = try { (Invoke-WebRequest -Uri "http://localhost:3002/" -UseBasicParsing -TimeoutSec 10).StatusCode } catch { 0 }
$cust = try { (Invoke-WebRequest -Uri "http://localhost:3002/customer" -UseBasicParsing -TimeoutSec 10).StatusCode } catch { 0 }
$admin = try { (Invoke-WebRequest -Uri "http://localhost:3002/admin/login" -UseBasicParsing -TimeoutSec 10).StatusCode } catch { 0 }
$so = try { (Invoke-WebRequest -Uri "http://localhost:3002/super-owner/login" -UseBasicParsing -TimeoutSec 10).StatusCode } catch { 0 }
Write-Host "Backend=$b Home=$homeCode Customer=$cust Admin=$admin SuperOwner=$so"
if ($b -ne 200 -or $homeCode -ne 200 -or $cust -ne 200 -or $admin -ne 200 -or $so -ne 200) {
    exit 1
}
Write-Host "ENGLISH_DEMO_VERIFY_OK"
