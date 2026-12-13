param(
    [Parameter(Mandatory)][string]$InstallDirectory,
    [Parameter(Mandatory)][string]$LocalAppData,
    [switch]$DeleteProfiles
)

$ErrorActionPreference = 'Stop'
$dataDirectory = Join-Path ([IO.Path]::GetFullPath($LocalAppData)) 'MinecraftLauncher'
$profilesDirectory = Join-Path $dataDirectory 'profiles'
$profilesPrefix = $profilesDirectory + '\'
$launcherPath = Join-Path ([IO.Path]::GetFullPath($InstallDirectory)) 'MinecraftLauncher.exe'
$updaterPath = Join-Path $dataDirectory 'updates\MinecraftLauncher-Setup.exe'
$webViewPath = [regex]::Escape((Join-Path $dataDirectory 'webview'))
$webViewArgument = '(?:^|\s)"?--user-data-dir="?' + $webViewPath + '(?=\\|"|\s|$)'
$javaNames = @('java.exe', 'javaw.exe')
$helperNames = $javaNames + @('msedgewebview2.exe', 'tar.exe', 'MinecraftLauncher-Setup.tmp', 'setup.tmp')
$sessionId = (Get-Process -Id $PID).SessionId

function Test-LauncherGame($record) {
    if ($record.Name -notin $javaNames -or -not $record.CommandLine) { return $false }
    $gameDirectory = [regex]::Match($record.CommandLine, '(?i)(?:^|\s)--gameDir(?:=|\s+)(?:"(?<dir>[^"]+)"|(?<dir>[^\s"]+))(?=\s|$)')
    if (-not $gameDirectory.Success) { return $false }
    try {
        $path = [IO.Path]::GetFullPath($gameDirectory.Groups['dir'].Value)
        return $path.StartsWith($profilesPrefix, [StringComparison]::OrdinalIgnoreCase)
    } catch {
        return $false
    }
}

function Get-RelatedProcesses($previous) {
    $snapshot = @(Get-CimInstance -ClassName Win32_Process -Filter "SessionId = $sessionId" -OperationTimeoutSec 5)
    $related = @{}
    foreach ($record in $snapshot) {
        $old = $previous[$record.ProcessId]
        if ($record.ExecutablePath -in @($launcherPath, $updaterPath) -or
            ($old -and $old.CreationDate -eq $record.CreationDate) -or
            ($record.Name -eq 'msedgewebview2.exe' -and $record.CommandLine -match $webViewArgument) -or
            (Test-LauncherGame $record)) {
            $related[$record.ProcessId] = $record
        }
    }

    do {
        $count = $related.Count
        foreach ($record in $snapshot) {
            $parent = $related[$record.ParentProcessId]
            if ($parent -and $record.Name -in $helperNames -and $parent.CreationDate -le $record.CreationDate) {
                $related[$record.ProcessId] = $record
            }
        }
    } while ($related.Count -gt $count)
    return $related
}

function Get-LiveProcess($record) {
    $process = Get-Process -Id $record.ProcessId -ErrorAction SilentlyContinue
    if ($process) {
        try {
            $null = $process.Handle
            if ([Math]::Abs(($process.StartTime - $record.CreationDate).TotalMilliseconds) -lt 2) {
                return $process
            }
        } catch {
            if (-not $process.HasExited) { throw }
        }
        $process.Dispose()
    }
}

function Close-ProcessWindows($records, [int]$timeout) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $waiting = @()
    try {
        foreach ($record in $records) {
            $process = Get-LiveProcess $record
            if (-not $process) { continue }
            $signaled = $false
            try {
                $signaled = $process.CloseMainWindow()
            } catch {
                if (-not $process.HasExited) { throw }
            } finally {
                if (-not $signaled) { $process.Dispose() }
            }
            if ($signaled) { $waiting += $process }
        }
        foreach ($process in $waiting) {
            $null = $process.WaitForExit([Math]::Max(0, $timeout - [int]$timer.ElapsedMilliseconds))
        }
    } finally {
        foreach ($process in $waiting) { $process.Dispose() }
    }
}

function Stop-LauncherProcesses {
    $targets = Get-RelatedProcesses @{}
    if ($targets.Count -eq 0) { return }

    if ($targets.Values | Where-Object { $_.Name -in $javaNames }) {
        throw 'Exit Minecraft and wait for the world to finish saving before uninstalling.'
    }
    # Let the launcher veto closing during a file operation. Never terminate a writer.
    Close-ProcessWindows ($targets.Values | Where-Object { $_.ExecutablePath -eq $launcherPath }) 5000
    for ($attempt = 0; $attempt -lt 10; $attempt++) {
        $targets = Get-RelatedProcesses $targets
        if ($targets.Count -eq 0) { return }
        Start-Sleep -Milliseconds 250
    }
    throw 'Launcher processes are still running.'
}

function Remove-LauncherProfiles {
    if (-not [IO.Directory]::Exists($profilesDirectory)) { return }
    foreach ($path in @($dataDirectory, $profilesDirectory)) {
        if ([IO.File]::GetAttributes($path) -band [IO.FileAttributes]::ReparsePoint) {
            throw 'The launcher data directory or profiles directory is a link.'
        }
    }
    # Directory.Delete does not traverse junctions or symlinks inside the directory.
    [IO.Directory]::Delete($profilesDirectory, $true)
}

try {
    Stop-LauncherProcesses
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
if ($DeleteProfiles) {
    try {
        Remove-LauncherProfiles
    } catch {
        [Console]::Error.WriteLine($_.Exception.Message)
        exit 2
    }
}
