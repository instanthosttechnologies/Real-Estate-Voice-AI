<#
.SYNOPSIS
    Brainmagic Real Estate Voice AI V4 - Complete Automated Regression Runner.
.DESCRIPTION
    Supports Offline (default, zero paid AWS), LiveSmoke (explicit approval + budget),
    Complete, FailedOnly, and ReportOnly execution modes.
.EXAMPLE
    .\Run_V4_Complete_Regression.ps1 -Mode Offline
.EXAMPLE
    .\Run_V4_Complete_Regression.ps1 -Mode LiveSmoke -AllowPaidAws -BudgetUsd 1.00
#>
param(
    [ValidateSet("Offline", "LiveSmoke", "Complete", "FailedOnly", "ReportOnly")]
    [string]$Mode = "Offline",
    [switch]$AllowPaidAws,
    [double]$BudgetUsd = 0.0,
    [string]$ExternalSummaryJson = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

$PythonExe = Join-Path $ProjectRoot ".venv_nova_sdk\Scripts\python.exe"
$ExcelPath = Join-Path $ProjectRoot "BrainMagic_RealEstate_Updated.xlsx"
$ExpectedSha = "2055F59FBC068626BC5FC86F6BA54D455B35FFD3896C1968A4D4FDB4CBFAF162"
$RunnerPy = Join-Path $ProjectRoot "tools\v4_regression\runner.py"

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "  BRAINMAGIC REAL ESTATE VOICE AI V4 - REGRESSION SUITE" -ForegroundColor Cyan
Write-Host "  Mode: $Mode" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

# 1. Validate workspace & Python
if (-not (Test-Path $PythonExe)) {
    Write-Host "[ERROR] Missing Python environment: $PythonExe" -ForegroundColor Red
    exit 1
}
if (-not (Test-Path $RunnerPy)) {
    Write-Host "[ERROR] Missing regression runner: $RunnerPy" -ForegroundColor Red
    exit 1
}

# 2. Validate Master Excel SHA-256
if (-not (Test-Path $ExcelPath)) {
    Write-Host "[ERROR] Missing Master Excel dataset: $ExcelPath" -ForegroundColor Red
    exit 2
}
$ActualSha = (Get-FileHash -Path $ExcelPath -Algorithm SHA256).Hash.ToUpper()
if ($ActualSha -ne $ExpectedSha) {
    Write-Host "[ERROR] Master Excel SHA-256 mismatch!" -ForegroundColor Red
    Write-Host "  Expected: $ExpectedSha"
    Write-Host "  Actual  : $ActualSha"
    exit 3
}
Write-Host "[OK] Master Excel SHA-256 verified." -ForegroundColor Green

# 3. Live safety gate
if ($Mode -eq "LiveSmoke" -and (-not $AllowPaidAws -or $BudgetUsd -le 0)) {
    Write-Host "[SAFETY BLOCK] LiveSmoke mode requires -AllowPaidAws and -BudgetUsd > 0." -ForegroundColor Yellow
    Write-Host "Example: .\Run_V4_Complete_Regression.ps1 -Mode LiveSmoke -AllowPaidAws -BudgetUsd 1.00" -ForegroundColor Yellow
    exit 4
}

# 4. Run regression runner
$ArgsList = @($RunnerPy, "--mode", $Mode)
if ($AllowPaidAws) { $ArgsList += "--allow-paid-aws" }
if ($BudgetUsd -gt 0) { $ArgsList += @("--budget-usd", $BudgetUsd.ToString()) }
if ($ExternalSummaryJson -and (Test-Path $ExternalSummaryJson)) {
    $ArgsList += @("--external-summary-json", $ExternalSummaryJson)
}

& $PythonExe @ArgsList
$ExitCode = $LASTEXITCODE

if ($ExitCode -eq 0) {
    Write-Host "[OK] Regression completed. Reports: $ProjectRoot\V4_Verification\Automated_Regression\Test_Reports" -ForegroundColor Green
} else {
    Write-Host "[WARN] Regression exited with code $ExitCode" -ForegroundColor Yellow
}
exit $ExitCode
