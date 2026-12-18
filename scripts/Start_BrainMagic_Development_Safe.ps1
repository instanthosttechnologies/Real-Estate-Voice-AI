$ErrorActionPreference = "Stop"
$root = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$expectedRoot = "D:\Brain Magic\RealEstate_Agentic_Voice_AI_Development"
$mutex = $null
$mutexHeld = $false

function Stop-WithError([string]$Message) {
    throw $Message
}

function Get-PortListeners([int]$Port) {
    $connections = @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue |
        Sort-Object LocalAddress, OwningProcess -Unique)
    return ,$connections
}

function Get-ProcessMetadata([int]$ProcessId) {
    $item = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $ProcessId) -ErrorAction SilentlyContinue
    if (-not $item) {
        return $null
    }
    $runtime = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if (-not $runtime) {
        return $null
    }
    return [pscustomobject]@{
        ProcessId = [int]$item.ProcessId
        ExecutablePath = [string]$item.ExecutablePath
        CommandLine = [string]$item.CommandLine
        StartTicks = [long]$runtime.StartTime.ToUniversalTime().Ticks
    }
}

function Test-IsDescendant([int]$ProcessId, [int]$AncestorProcessId) {
    $currentId = $ProcessId
    for ($depth = 0; $depth -lt 12; $depth++) {
        $current = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $currentId) -ErrorAction SilentlyContinue
        if (-not $current -or [int]$current.ParentProcessId -le 0) {
            return $false
        }
        if ([int]$current.ParentProcessId -eq $AncestorProcessId) {
            return $true
        }
        $currentId = [int]$current.ParentProcessId
    }
    return $false
}

function Get-Health([string]$Url) {
    try {
        return Invoke-RestMethod -Uri $Url -TimeoutSec 4
    }
    catch {
        return $null
    }
}

function Test-BackendHealth {
    $health = Get-Health "http://127.0.0.1:8001/health"
    return (
        $null -ne $health -and
        $health.status -eq "healthy" -and
        $health.environment -eq "development" -and
        $health.mock_voice_enabled -eq $false -and
        $health.database_backend -eq "sqlite" -and
        $health.development_database_verified -eq $true -and
        $health.development_project_verified -eq $true -and
        $health.development_configuration_verified -eq $true -and
        $health.development_voice_profile -eq "approved_live" -and
        $health.approved_live_voice_profile_verified -eq $true -and
        $health.real_email_enabled -eq $true -and
        $health.aws_access_disabled -eq $false
    )
}

function Test-FrontendHealth {
    try {
        $response = Invoke-WebRequest -Uri "http://localhost:3001/" -UseBasicParsing -TimeoutSec 8
        if ($response.StatusCode -ne 200) {
            return $false
        }
        $apiUrlFound = $false
        $webSocketUrlFound = $false
        $scriptPaths = [regex]::Matches($response.Content, 'src="([^"]+\.js)"') |
            ForEach-Object { $_.Groups[1].Value } |
            Select-Object -First 12
        foreach ($scriptPath in $scriptPaths) {
            try {
                $scriptResponse = Invoke-WebRequest `
                    -Uri ("http://localhost:3001" + $scriptPath) `
                    -UseBasicParsing -TimeoutSec 8
                if ($scriptResponse.Content.Contains("http://localhost:8001/api/v1") -or $scriptResponse.Content.Contains("http://127.0.0.1:8001/api/v1")) {
                    $apiUrlFound = $true
                }
                if ($scriptResponse.Content.Contains("ws://localhost:8001/api/v1/ws/voice") -or $scriptResponse.Content.Contains("ws://127.0.0.1:8001/api/v1/ws/voice")) {
                    $webSocketUrlFound = $true
                }
                if ($apiUrlFound -and $webSocketUrlFound) {
                    return $true
                }
            }
            catch {
            }
        }
        return $false
    }
    catch {
        return $false
    }
}

function Test-RecordedService([string]$Name, [int]$Port, [string]$ExpectedCommandPart, [string]$ExpectedExecutable) {
    $listeners = Get-PortListeners $Port
    if ($listeners.Count -eq 0) {
        return $false
    }
    if ($listeners.Count -ne 1 -or $listeners[0].LocalAddress -ne "127.0.0.1") {
        Stop-WithError ("Port {0} is occupied by a listener that is not the expected loopback service. No process was stopped." -f $Port)
    }

    $listenerPid = [int]$listeners[0].OwningProcess
    $record = $manifest.$Name
    $processInfo = Get-ProcessMetadata $listenerPid
    if (-not $processInfo) {
        Stop-WithError ("Listener PID {0} disappeared while checking port {1}. No process was stopped." -f $listenerPid, $Port)
    }
    $record = $manifest.$Name
    $recordedListenerMatches = $record -and
        $listenerPid -eq [int]$record.ListenerProcessId -and
        $processInfo.StartTicks -eq [long]$record.ListenerStartTicks -and
        $processInfo.ExecutablePath -ieq [string]$record.ListenerExecutablePath -and
        $processInfo.CommandLine -ceq [string]$record.ListenerCommandLine
    if (
        $processInfo.ExecutablePath -ine $ExpectedExecutable -or
        ($processInfo.CommandLine -notmatch [regex]::Escape($ExpectedCommandPart) -and -not $recordedListenerMatches)
    ) {
        Stop-WithError ("Port {0} is occupied by a process that does not match the Development service. PID {1} was not stopped." -f $Port, $listenerPid)
    }

    if ($record -and (
        $record.ConfigurationFingerprint -ne $configurationFingerprint -or
        $listenerPid -ne [int]$record.ListenerProcessId -or
        $processInfo.StartTicks -ne [long]$record.ListenerStartTicks -or
        $processInfo.ExecutablePath -ine [string]$record.ListenerExecutablePath -or
        $processInfo.CommandLine -cne [string]$record.ListenerCommandLine
    )) {
        Stop-WithError ("Port {0} is occupied by a process that does not match its saved Development configuration. PID {1} was not stopped." -f $Port, $listenerPid)
    }
    if ($record) {
        $launcherInfo = Get-ProcessMetadata ([int]$record.LauncherProcessId)
        if (
            -not $launcherInfo -or
            $launcherInfo.StartTicks -ne [long]$record.LauncherStartTicks -or
            $launcherInfo.ExecutablePath -ine [string]$record.LauncherExecutablePath -or
            $launcherInfo.CommandLine -cne [string]$record.LauncherCommandLine -or
            ($listenerPid -ne [int]$record.LauncherProcessId -and
                -not (Test-IsDescendant $listenerPid ([int]$record.LauncherProcessId))
            )
        ) {
            Stop-WithError ("Port {0} listener no longer matches the recorded Development process tree. PID {1} was not stopped." -f $Port, $listenerPid)
        }
    }

    if ($Name -eq "Backend" -and -not (Test-BackendHealth)) {
        Stop-WithError "The recorded backend is not healthy with the required SQLite and safety settings. It was left running."
    }
    if ($Name -eq "Frontend" -and -not (Test-FrontendHealth)) {
        Stop-WithError "The recorded frontend is not healthy on port 3001. It was left running."
    }
    if (-not $record) {
        $manifest.ConfigurationFingerprint = $configurationFingerprint
        $manifest[$Name] = @{
            LauncherProcessId = $processInfo.ProcessId
            LauncherStartTicks = $processInfo.StartTicks
            LauncherExecutablePath = $processInfo.ExecutablePath
            LauncherCommandLine = $processInfo.CommandLine
            ListenerProcessId = $processInfo.ProcessId
            ListenerStartTicks = $processInfo.StartTicks
            ListenerExecutablePath = $processInfo.ExecutablePath
            ListenerCommandLine = $processInfo.CommandLine
            ConfigurationFingerprint = $configurationFingerprint
            StartedByLauncher = $false
        }
        Save-Manifest
    }
    Write-Host ("[OK] Reusing healthy Development {0} (listener PID {1}) on port {2}." -f $Name.ToLowerInvariant(), $listenerPid, $Port)
    return $true
}

function Save-Manifest {
    $manifestPath = Join-Path $dataDirectory "development_services.json"
    $temporaryPath = $manifestPath + ".tmp"
    $manifest | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $temporaryPath -Encoding UTF8
    Move-Item -LiteralPath $temporaryPath -Destination $manifestPath -Force
}

function Save-ProcessRecord([string]$Name, [int]$LauncherProcessId, [int]$Port) {
    $launcherInfo = Get-ProcessMetadata $LauncherProcessId
    if (-not $launcherInfo) {
        Stop-WithError ("Could not identify newly started {0} process PID {1}." -f $Name, $LauncherProcessId)
    }
    $manifest[$Name] = @{
        LauncherProcessId = $launcherInfo.ProcessId
        LauncherStartTicks = $launcherInfo.StartTicks
        LauncherExecutablePath = $launcherInfo.ExecutablePath
        LauncherCommandLine = $launcherInfo.CommandLine
        ListenerProcessId = $launcherInfo.ProcessId
        ListenerStartTicks = $launcherInfo.StartTicks
        ListenerExecutablePath = $launcherInfo.ExecutablePath
        ListenerCommandLine = $launcherInfo.CommandLine
        ConfigurationFingerprint = $configurationFingerprint
        StartedByLauncher = $true
    }
    Save-Manifest

    $listenerInfo = $null
    for ($attempt = 0; $attempt -lt 40 -and -not $listenerInfo; $attempt++) {
        Start-Sleep -Milliseconds 250
        $listeners = Get-PortListeners $Port
        if ($listeners.Count -gt 1) {
            Stop-WithError ("Multiple processes appeared on port {0}; no unrelated process was stopped." -f $Port)
        }
        if ($listeners.Count -eq 1) {
            $candidatePid = [int]$listeners[0].OwningProcess
            if ($candidatePid -eq $LauncherProcessId -or
                (Test-IsDescendant $candidatePid $LauncherProcessId)) {
                $listenerInfo = Get-ProcessMetadata $candidatePid
            }
            else {
                Stop-WithError ("Port {0} was claimed by an unrelated PID {1} during startup. No process was stopped." -f $Port, $candidatePid)
            }
        }
    }
    if (-not $listenerInfo) {
        Stop-WithError ("New {0} process did not bind port {1} within 10 seconds." -f $Name, $Port)
    }
    $manifest[$Name] = @{
        LauncherProcessId = $launcherInfo.ProcessId
        LauncherStartTicks = $launcherInfo.StartTicks
        LauncherExecutablePath = $launcherInfo.ExecutablePath
        LauncherCommandLine = $launcherInfo.CommandLine
        ListenerProcessId = $listenerInfo.ProcessId
        ListenerStartTicks = $listenerInfo.StartTicks
        ListenerExecutablePath = $listenerInfo.ExecutablePath
        ListenerCommandLine = $listenerInfo.CommandLine
        ConfigurationFingerprint = $configurationFingerprint
        StartedByLauncher = $true
    }
    Save-Manifest
}

function Assert-Database {
    $validator = Join-Path $root "scripts\validate_development_startup.py"
    if (-not (Test-Path -LiteralPath $databasePath -PathType Leaf)) {
        Stop-WithError ("The persistent Development SQLite database is missing: {0}. Restore it from its backup; startup will not silently create an empty database." -f $databasePath)
    }
    $result = & $pythonExe $validator --database $databasePath --database-only
    if ($LASTEXITCODE -ne 0) {
        Stop-WithError "The persistent SQLite database failed validation. No database changes were made."
    }
    Write-Host "[OK] Persistent Development SQLite integrity and schema verified."
}

try {
    $mutex = New-Object System.Threading.Mutex -ArgumentList @($false, "Local\BrainMagicDevelopmentSafeLauncher")
    $mutexHeld = $mutex.WaitOne(0)
    if (-not $mutexHeld) {
        Stop-WithError "Another safe Development startup is already running. Wait for it to finish."
    }

    if ($root.TrimEnd("\") -ine $expectedRoot) {
        Stop-WithError ("Launcher is in an unexpected folder: {0}" -f $root)
    }
    foreach ($requiredPath in @("backend\app\main.py", "frontend\package.json", "frontend\node_modules\next\dist\bin\next")) {
        if (-not (Test-Path -LiteralPath (Join-Path $root $requiredPath))) {
            Stop-WithError ("Required Development project file is missing: {0}" -f $requiredPath)
        }
    }

    $pythonExe = Join-Path $root ".venv_nova_sdk\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        Stop-WithError "The Development Python environment is missing at .venv_nova_sdk\Scripts\python.exe."
    }
    $nodeCommand = Get-Command node.exe -ErrorAction SilentlyContinue
    if (-not $nodeCommand) {
        Stop-WithError "Node.js is unavailable. Install Node.js or add node.exe to PATH."
    }
    $npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if (-not $npmCommand) {
        Stop-WithError "npm.cmd is unavailable. Repair the Node.js installation/PATH."
    }
    $nodeExe = $nodeCommand.Source
    $frontendCli = Join-Path $root "frontend\node_modules\next\dist\bin\next"

    $dataDirectory = Join-Path $env:LOCALAPPDATA "BrainMagic\RealEstateVoiceAI\Development"
    $databasePath = Join-Path $dataDirectory "brainmagic_development.sqlite3"
    $inboxPath = Join-Path $dataDirectory "development_otp_inbox.json"
    $backendLog = Join-Path $dataDirectory "backend.stdout.log"
    $backendErrorLog = Join-Path $dataDirectory "backend.stderr.log"
    $frontendLog = Join-Path $dataDirectory "frontend.stdout.log"
    $frontendErrorLog = Join-Path $dataDirectory "frontend.stderr.log"
    $manifestPath = Join-Path $dataDirectory "development_services.json"

    if (-not (Test-Path -LiteralPath $dataDirectory -PathType Container)) {
        Stop-WithError ("Development data directory is missing: {0}. Restore the database and backup directory before launching." -f $dataDirectory)
    }
    Assert-Database

    $configuration = [ordered]@{
        ProjectRoot = $root
        DatabasePath = [System.IO.Path]::GetFullPath($databasePath)
        BackendPort = 8001
        FrontendPort = 3001
        Environment = "development"
        DevelopmentOnlyAutoLogin = $false
        UseMockVoice = $false
        LiveTestApproved = $true
        DryRunTestMode = $false
        MockOtpDelivery = $false
        OtpRealEmailEnabled = $true
        DemoDatasetMode = $true
        IllustrativeDemoImages = $true
        DevelopmentUnverifiedPropertyPreview = $false
        AwsAccessDisabled = $false
        AwsProfile = "realestate-nova"
        AwsRegion = "ap-northeast-1"
    }
    $configurationJson = $configuration | ConvertTo-Json -Compress
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $configurationFingerprint = [System.BitConverter]::ToString(
            $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($configurationJson))
        ).Replace("-", "")
    }
    finally {
        $sha.Dispose()
    }

    if (Test-Path -LiteralPath $manifestPath -PathType Leaf) {
        try {
            $storedManifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
        }
        catch {
            Stop-WithError "The Development service ownership record is unreadable. It was not replaced."
        }
        if ($storedManifest.ProjectRoot -ine $root) {
            Stop-WithError "The service record belongs to a different project path. No process was stopped."
        }
        $manifest = [ordered]@{
            Version = $storedManifest.Version
            ProjectRoot = $storedManifest.ProjectRoot
            ConfigurationFingerprint = $storedManifest.ConfigurationFingerprint
            Backend = $storedManifest.Backend
            Frontend = $storedManifest.Frontend
        }
    }
    else {
        $manifest = [ordered]@{ Version = 1; ProjectRoot = $root; Backend = $null; Frontend = $null }
    }
    $manifest.ProjectRoot = $root

    $backendRuntimeExe = (& $pythonExe -c "import sys; print(sys._base_executable)").Trim()
    if ($LASTEXITCODE -ne 0 -or -not $backendRuntimeExe) {
        Stop-WithError "Could not identify the Python runtime for the Development environment."
    }
    $backendRunning = Test-RecordedService "Backend" 8001 "-m uvicorn app.main:app --host 127.0.0.1 --port 8001" ([string]$backendRuntimeExe)
    $frontendRunning = Test-RecordedService "Frontend" 3001 $frontendCli ([string]$nodeExe)

    if (-not $backendRunning -and (Get-PortListeners 8001).Count -ne 0) {
        Stop-WithError "Port 8001 is occupied by an unverified process. It was not stopped."
    }
    if (-not $frontendRunning -and (Get-PortListeners 3001).Count -ne 0) {
        Stop-WithError "Port 3001 is occupied by an unverified process. It was not stopped."
    }
    $manifest.ConfigurationFingerprint = $configurationFingerprint
    Save-Manifest

    if (-not $backendRunning) {
        $sqliteUrl = "sqlite:///" + $databasePath.Replace("\", "/")
        $env:DATABASE_URL = $sqliteUrl
        $env:BRAINMAGIC_EXPECTED_DATABASE_PATH = [System.IO.Path]::GetFullPath($databasePath)
        $env:BRAINMAGIC_EXPECTED_PROJECT_ROOT = $root
        $env:ENVIRONMENT = "development"
        $env:DEVELOPMENT_ONLY_AUTO_LOGIN = "False"
        $env:USE_MOCK_VOICE = "False"
        $env:LIVE_TEST_APPROVED = "True"
        $env:DRY_RUN_TEST_MODE = "False"
        $env:MOCK_OTP_DELIVERY = "False"
        $env:OTP_REAL_EMAIL_ENABLED = "True"
        $env:DEMO_DATASET_MODE = "True"
        $env:ILLUSTRATIVE_DEMO_IMAGES = "True"
        $env:DEVELOPMENT_UNVERIFIED_PROPERTY_PREVIEW = "False"
        $env:DISABLE_AWS_ACCESS = "False"
        $env:LOCAL_VOICE_TEST_MODE = "False"
        $env:MOCK_OTP_FILE = $inboxPath
        $env:AWS_EC2_METADATA_DISABLED = "true"
        $env:AWS_PROFILE = "realestate-nova"
        $env:AWS_DEFAULT_PROFILE = "realestate-nova"
        $env:AWS_REGION = "ap-northeast-1"
        $env:AWS_CONFIG_FILE = Join-Path $env:USERPROFILE ".aws\config"
        $env:AWS_SHARED_CREDENTIALS_FILE = Join-Path $env:USERPROFILE ".aws\credentials"
        $env:BOTO_CONFIG = Join-Path $env:USERPROFILE ".boto"
        foreach ($awsName in @(
            "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
            "AWS_WEB_IDENTITY_TOKEN_FILE",
            "AWS_ROLE_ARN", "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
            "AWS_CONTAINER_CREDENTIALS_FULL_URI", "AWS_CONTAINER_AUTHORIZATION_TOKEN",
            "AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE"
        )) {
            Remove-Item -Path ("Env:\" + $awsName) -ErrorAction SilentlyContinue
        }
        $env:BRAINMAGIC_DEV_LAUNCH_ID = [guid]::NewGuid().ToString("N")

        $validator = Join-Path $root "scripts\validate_development_startup.py"
        Push-Location (Join-Path $root "backend")
        try {
            & $pythonExe $validator --database $databasePath
            if ($LASTEXITCODE -ne 0) {
                Stop-WithError "The Development Python environment/dependencies or safe configuration failed validation."
            }
        }
        finally {
            Pop-Location
        }

        Write-Host "[START] Starting Development backend on 127.0.0.1:8001..."
        $process = Start-Process -FilePath $pythonExe `
            -ArgumentList @("-u", "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8001", "--log-level", "info") `
            -WorkingDirectory (Join-Path $root "backend") `
            -RedirectStandardOutput $backendLog `
            -RedirectStandardError $backendErrorLog `
            -WindowStyle Hidden -PassThru
        Save-ProcessRecord "Backend" $process.Id 8001
        $backendRunning = $true
    }

    if (-not $frontendRunning) {
        $env:NEXT_PUBLIC_API_URL = "http://localhost:8001/api/v1"
        $env:NEXT_PUBLIC_WS_URL = "ws://localhost:8001/api/v1/ws/voice"
        $env:BRAINMAGIC_DEV_LAUNCH_ID = [guid]::NewGuid().ToString("N")
        Write-Host "[START] Starting Development frontend on localhost:3001..."
        $process = Start-Process -FilePath $nodeExe `
            -ArgumentList ('"' + $frontendCli + '" dev --hostname 127.0.0.1 --port 3001') `
            -WorkingDirectory (Join-Path $root "frontend") `
            -RedirectStandardOutput $frontendLog `
            -RedirectStandardError $frontendErrorLog `
            -WindowStyle Hidden -PassThru
        Save-ProcessRecord "Frontend" $process.Id 3001
        $frontendRunning = $true
    }

    Save-Manifest
    Write-Host "[WAIT] Checking actual HTTP readiness (up to 120 seconds)..."
    $backendReady = $false
    $frontendReady = $false
    for ($attempt = 0; $attempt -lt 120; $attempt++) {
        if (-not $backendReady) {
            $backendReady = Test-BackendHealth
        }
        if (-not $frontendReady) {
            $frontendReady = Test-FrontendHealth
        }
        if ($backendReady -and $frontendReady) {
            break
        }
        Start-Sleep -Seconds 1
    }
    if (-not $backendReady) {
        Write-Host ("Backend log: {0}" -f $backendErrorLog)
        Stop-WithError "Backend did not report healthy with the approved SQLite database and safe flags."
    }
    if (-not $frontendReady) {
        Write-Host ("Frontend log: {0}" -f $frontendErrorLog)
        Stop-WithError "Frontend did not return HTTP 200 on localhost:3001."
    }

    Write-Host "[OK] Backend healthy; approved Development SQLite verified."
    Write-Host "[OK] Frontend healthy at http://localhost:3001."
    Write-Host "[OK] Approved live Development profile active; no voice session or OTP was initiated by startup."
    Start-Process "http://localhost:3001"
}
catch {
    Write-Host ("[ERROR] " + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
finally {
    if ($mutexHeld -and $mutex) {
        $mutex.ReleaseMutex()
    }
    if ($mutex) {
        $mutex.Dispose()
    }
}
