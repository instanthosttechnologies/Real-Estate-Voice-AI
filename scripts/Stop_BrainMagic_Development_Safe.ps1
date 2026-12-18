$ErrorActionPreference = "Stop"
$root = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$dataDirectory = Join-Path $env:LOCALAPPDATA "BrainMagic\RealEstateVoiceAI\Development"
$manifestPath = Join-Path $dataDirectory "development_services.json"
$mutex = $null
$mutexHeld = $false

function Get-PortListeners([int]$Port) {
    $connections = @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue |
        Sort-Object LocalAddress, OwningProcess -Unique)
    return ,$connections
}

function Get-ProcessMetadata([int]$ProcessId) {
    $item = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $ProcessId) -ErrorAction SilentlyContinue
    $runtime = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if (-not $item -or -not $runtime) {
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

function Assert-MatchesRecord($Record, [string]$Prefix) {
    $idProperty = $Record.PSObject.Properties[$Prefix + "ProcessId"]
    $startProperty = $Record.PSObject.Properties[$Prefix + "StartTicks"]
    $executableProperty = $Record.PSObject.Properties[$Prefix + "ExecutablePath"]
    $commandProperty = $Record.PSObject.Properties[$Prefix + "CommandLine"]
    if (-not $idProperty -or -not $startProperty -or -not $executableProperty -or -not $commandProperty) {
        throw "The recorded process identity is incomplete. No process was stopped."
    }
    $id = [int]$idProperty.Value
    $actual = Get-ProcessMetadata $id
    if (-not $actual) {
        return $null
    }
    if (
        $actual.StartTicks -ne [long]$startProperty.Value -or
        $actual.ExecutablePath -ine [string]$executableProperty.Value -or
        $actual.CommandLine -cne [string]$commandProperty.Value
    ) {
        throw ("PID {0} no longer matches the recorded Development {1} process. It was not stopped." -f $id, $Prefix.ToLowerInvariant())
    }
    return $actual
}

function Stop-RecordedService([string]$Name, [int]$Port) {
    $record = $manifest.$Name
    if (-not $record) {
        Write-Host ("[INFO] No safe-launch {0} process is recorded." -f $Name.ToLowerInvariant())
        return
    }
    if ($record.StartedByLauncher -ne $true) {
        Write-Host ("[INFO] Reused {0} service was not started by this launcher; leaving PID {1} running." -f $Name.ToLowerInvariant(), $record.ProcessId)
        return
    }

    $launcherId = [int]$record.LauncherProcessId
    $listenerId = [int]$record.ListenerProcessId
    $launcher = Assert-MatchesRecord $record "Launcher"
    $listener = if ($listenerId -eq $launcherId) { $launcher } else { Assert-MatchesRecord $record "Listener" }
    if (-not $launcher -and -not $listener) {
        Write-Host ("[INFO] Recorded {0} process is already stopped." -f $Name.ToLowerInvariant())
        $manifest[$Name] = $null
        return
    }
    if ($launcher -and $listener -and $listenerId -ne $launcherId -and
        -not (Test-IsDescendant $listenerId $launcherId)) {
        throw ("Listener PID {0} is not a descendant of recorded launcher PID {1}; neither was stopped." -f $listenerId, $launcherId)
    }

    $listeners = Get-PortListeners $Port
    if ($listeners.Count -gt 0) {
        if ($listeners.Count -ne 1 -or [int]$listeners[0].OwningProcess -ne $listenerId) {
            throw ("Port {0} is no longer owned only by recorded listener PID {1}. No process was stopped." -f $Port, $listenerId)
        }
        if ($listeners[0].LocalAddress -ne "127.0.0.1") {
            throw ("PID {0} is not bound to the expected loopback address. It was not stopped." -f $listenerId)
        }
    }

    $processIds = @($listenerId, $launcherId) | Select-Object -Unique
    foreach ($processId in $processIds) {
        if (Get-Process -Id $processId -ErrorAction SilentlyContinue) {
            Stop-Process -Id $processId -ErrorAction Stop
            try {
                Wait-Process -Id $processId -Timeout 15 -ErrorAction Stop
            }
            catch {
                if (Get-Process -Id $processId -ErrorAction SilentlyContinue) {
                    throw ("PID {0} did not exit; no other processes were targeted." -f $processId)
                }
            }
        }
    }
    if ((Get-PortListeners $Port).Count -gt 0) {
        throw ("Port {0} remains occupied after stopping only the recorded Development PIDs. Any remaining process was left untouched." -f $Port)
    }
    Write-Host ("[OK] Stopped recorded Development {0} launch PID {1} and listener PID {2} only." -f $Name.ToLowerInvariant(), $launcherId, $listenerId)
    $manifest[$Name] = $null
}

try {
    $mutex = New-Object System.Threading.Mutex -ArgumentList @($false, "Local\BrainMagicDevelopmentSafeLauncher")
    $mutexHeld = $mutex.WaitOne(0)
    if (-not $mutexHeld) {
        throw "Safe Development startup is in progress. Stop was not attempted; try again shortly."
    }
    if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        Write-Host "[INFO] No safe-launch ownership record exists. Nothing was stopped."
        exit 0
    }
    $storedManifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
    if (-not $storedManifest) {
        Write-Host "[INFO] Ownership record is empty. Nothing was stopped."
        exit 0
    }
    if ([string]$storedManifest.ProjectRoot -ine $root) {
        throw "The process ownership record belongs to another project path. Nothing was stopped."
    }
    $manifest = [ordered]@{
        ProjectRoot = $storedManifest.ProjectRoot
        ConfigurationFingerprint = $storedManifest.ConfigurationFingerprint
        Backend = $storedManifest.Backend
        Frontend = $storedManifest.Frontend
    }

    Stop-RecordedService "Frontend" 3001
    Stop-RecordedService "Backend" 8001
    $temporaryPath = $manifestPath + ".tmp"
    $manifest | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $temporaryPath -Encoding UTF8
    Move-Item -LiteralPath $temporaryPath -Destination $manifestPath -Force
    Write-Host "[OK] Safe Development stop complete."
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
