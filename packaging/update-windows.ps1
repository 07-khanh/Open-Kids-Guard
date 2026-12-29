<#
.SYNOPSIS
Lock-safe developer updater for an existing installed OGK-Agent Windows bundle.

.DESCRIPTION
Small developer updater (not a first-time installer) that updates an existing
PyInstaller directory bundle at C:\Program Files\OGK-Agent while preserving
%ProgramData%\OGK-Agent (enrollment, DPAPI cache key, database, and rollback
state), destination NTFS ACLs, and the intended Windows service startup setting.

Safety guarantees:
- Requires Windows Administrator privileges and validates source/destination paths.
- Verifies the new source bundle with `OGK-Agent.exe self-check` before stopping
  the service or touching the existing installation.
- Stops OGKAgentService and waits for Stopped status plus zero OGK-Agent processes.
- Probes every existing file under the destination with an exclusive open handle
  before copying (does not rely on `tasklist` alone).
- Aborts cleanly on any lock without killing EventLog or unrelated processes,
  and prints restart recovery steps that account for Automatic service startup.
- Copies with bounded no-retry robocopy (/MIR /R:0 /W:0 /COPY:DAT /DCOPY:DA)
  and never starts a partially updated or unverified bundle.
#>
[CmdletBinding()]
param(
    [string]$Source = 'dist\OGK-Agent',
    [string]$Destination = 'C:\Program Files\OGK-Agent',
    [string]$ServiceName = 'OGKAgentService',
    [ValidateSet('Preserve', 'Automatic', 'Manual')]
    [string]$StartupType = 'Preserve',
    [switch]$NoStart,
    [switch]$PrepareRebootOnLock,
    [switch]$SkipTkCheck,
    [int]$StopTimeoutSeconds = 30,
    [int]$ProcessExitTimeoutSeconds = 20,
    [int]$StartTimeoutSeconds = 20,
    [int]$SelfCheckTimeoutSeconds = 60
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-NormalizedDirPath {
    param([Parameter(Mandatory = $true)][string]$Path)
    $full = [System.IO.Path]::GetFullPath($Path).TrimEnd('\', '/')
    if ($full.Length -eq 2 -and $full[1] -eq ':') {
        return $full + '\'
    }
    return $full
}

function Test-PathOverlap {
    param(
        [Parameter(Mandatory = $true)][string]$PathA,
        [Parameter(Mandatory = $true)][string]$PathB
    )
    $a = (Get-NormalizedDirPath -Path $PathA).ToLowerInvariant()
    $b = (Get-NormalizedDirPath -Path $PathB).ToLowerInvariant()
    if ($a -eq $b) {
        return $true
    }
    $aPrefix = if ($a.EndsWith('\')) { $a } else { $a + '\' }
    $bPrefix = if ($b.EndsWith('\')) { $b } else { $b + '\' }
    return $a.StartsWith($bPrefix) -or $b.StartsWith($aPrefix)
}

function Convert-StartModeToStartupType {
    param([Parameter(Mandatory = $true)][string]$StartMode)
    switch ($StartMode) {
        'Auto'     { return 'Automatic' }
        'Manual'   { return 'Manual' }
        'Disabled' { return 'Disabled' }
        default    { throw "Unsupported service StartMode '$StartMode' for '$ServiceName'." }
    }
}

function Get-ServiceManagerModuleDiagnostic {
    $prevPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $lines = & tasklist.exe /m servicemanager.pyd 2>&1 | ForEach-Object { $_.ToString() }
        return ($lines -join [Environment]::NewLine)
    } catch {
        return "tasklist diagnostic failed: $($_.Exception.Message)"
    } finally {
        $ErrorActionPreference = $prevPreference
    }
}

function Invoke-BundleSelfCheck {
    param(
        [Parameter(Mandatory = $true)][string]$ExePath,
        [Parameter(Mandatory = $true)][string]$Label
    )
    $checkArgs = @('self-check')
    if ($SkipTkCheck) {
        $checkArgs += '--no-tk'
    }

    Write-Host "Verifying $Label bundle: $ExePath $($checkArgs -join ' ')"
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $ExePath
    $psi.Arguments = ($checkArgs -join ' ')
    $psi.WorkingDirectory = Split-Path -Parent $ExePath
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true

    $proc = [System.Diagnostics.Process]::Start($psi)
    if ($null -eq $proc) {
        throw "Failed to launch $Label bundle self-check: $ExePath"
    }
    try {
        $stdoutTask = $proc.StandardOutput.ReadToEndAsync()
        $stderrTask = $proc.StandardError.ReadToEndAsync()
        if (-not $proc.WaitForExit($SelfCheckTimeoutSeconds * 1000)) {
            try { $proc.Kill() } catch {}
            throw "$Label bundle self-check timed out after $SelfCheckTimeoutSeconds seconds: $ExePath"
        }
        $stdout = $stdoutTask.GetAwaiter().GetResult()
        $stderr = $stderrTask.GetAwaiter().GetResult()
        $exitCode = $proc.ExitCode
    } finally {
        $proc.Dispose()
    }

    if ($exitCode -ne 0) {
        if (-not [string]::IsNullOrWhiteSpace($stderr)) {
            [Console]::Error.WriteLine($stderr.Trim())
        }
        throw "$Label bundle self-check failed with exit code $exitCode."
    }

    try {
        $report = $stdout | ConvertFrom-Json
    } catch {
        throw "$Label bundle self-check did not return valid JSON: $($_.Exception.Message)"
    }

    if (-not $report.frozen) {
        throw "$Label bundle self-check reported frozen=$($report.frozen); expected true."
    }
    if ($report.imports.core_modules -lt 30 -or $report.imports.windows_modules -lt 10) {
        throw "$Label bundle self-check reported unexpected module counts (core=$($report.imports.core_modules), windows=$($report.imports.windows_modules))."
    }
    if ($report.bundled_data.category_entries -lt 200) {
        throw "$Label bundle self-check reported too few DNS category entries ($($report.bundled_data.category_entries))."
    }
    if ($report.crypto_tls.ed25519 -ne 'ok' -or $report.crypto_tls.aes_gcm -ne 'ok' -or $report.crypto_tls.pinned_tls_context -ne 'ok') {
        throw "$Label bundle self-check reported crypto/TLS failure."
    }
    if (-not $report.async_dns_ipc.extension_notice_dedup) {
        throw "$Label bundle self-check reported extension_notice_dedup=$($report.async_dns_ipc.extension_notice_dedup); expected true."
    }

    Write-Host (
        '  OK: frozen=True, python={0}, core_modules={1}, windows_modules={2}, dns_categories={3}, extension_notice_dedup={4}' -f
        $report.python,
        $report.imports.core_modules,
        $report.imports.windows_modules,
        $report.bundled_data.category_entries,
        $report.async_dns_ipc.extension_notice_dedup
    )
    return $report
}

function Write-RebootRecoveryGuidance {
    param(
        [Parameter(Mandatory = $true)][string]$IntendedStartup,
        [Parameter(Mandatory = $true)][bool]$PreparedManual,
        [Parameter(Mandatory = $true)][bool]$PartialCopy
    )
    Write-Host ''
    Write-Host '=== Recovery guidance ===' -ForegroundColor Yellow
    if ($PartialCopy) {
        Write-Host 'CRITICAL: The destination bundle may be partially updated.' -ForegroundColor Red
        Write-Host 'Do NOT start the service until the lock is cleared and this updater succeeds.' -ForegroundColor Red
    } else {
        Write-Host 'No destination files were modified; %ProgramData%\OGK-Agent was not touched.'
    }
    Write-Host 'Never kill Windows Event Log (svchost.exe) or unrelated processes.'
    Write-Host '1. If powershell.exe or mmc.exe (Event Viewer) holds a file: close Event Viewer and rerun from a fresh elevated PowerShell window that has not called Get-WinEvent.'
    Write-Host '2. If svchost.exe (Windows Event Log) or another OS process holds a file, reboot before updating:'
    if ($PreparedManual) {
        Write-Host "   - $ServiceName startup has already been set to Manual so Windows will NOT auto-start it on reboot and recreate the lock."
    } elseif ($IntendedStartup -eq 'Automatic') {
        Write-Host "   - IMPORTANT: $ServiceName is currently Automatic. Rebooting directly will auto-start the service on boot and can recreate the same lock (or start a partially updated bundle)."
        Write-Host "   - First switch startup to Manual: Set-Service -Name $ServiceName -StartupType Manual"
    } else {
        Write-Host "   - Confirm $ServiceName startup remains Manual before rebooting."
    }
    Write-Host '   - Reboot Windows (Restart-Computer).'
    Write-Host '   - After reboot, open a fresh elevated PowerShell (do not run Get-WinEvent first) and rerun:'
    if ($IntendedStartup -eq 'Automatic') {
        Write-Host "     powershell -ExecutionPolicy Bypass -File packaging\update-windows.ps1 -StartupType Automatic"
    } else {
        Write-Host "     powershell -ExecutionPolicy Bypass -File packaging\update-windows.ps1 -StartupType $IntendedStartup"
    }
}

# 1. Require Windows + Administrator privileges.
if ($env:OS -ne 'Windows_NT') {
    throw 'packaging/update-windows.ps1 must run on Windows.'
}
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Administrator privileges are required. Re-run from an elevated PowerShell window.'
}

if ($ServiceName -notmatch '^[A-Za-z0-9_.-]+$') {
    throw "Invalid ServiceName '$ServiceName'."
}
if ($StopTimeoutSeconds -lt 1 -or $ProcessExitTimeoutSeconds -lt 1 -or $StartTimeoutSeconds -lt 1 -or $SelfCheckTimeoutSeconds -lt 5) {
    throw 'Timeout parameters must be positive integers.'
}

# 2. Validate source, destination, ProgramData separation, and existing service.
$repoRoot = Split-Path -Parent $PSScriptRoot
if ([System.IO.Path]::IsPathRooted($Source)) {
    $sourceCandidate = $Source
} else {
    $repoSource = Join-Path $repoRoot $Source
    if (Test-Path -LiteralPath $repoSource) {
        $sourceCandidate = $repoSource
    } else {
        $sourceCandidate = Join-Path (Get-Location).Path $Source
    }
}
$sourceFull = Get-NormalizedDirPath -Path $sourceCandidate
$destFull = Get-NormalizedDirPath -Path $Destination

if (-not (Test-Path -LiteralPath $sourceFull -PathType Container)) {
    throw "Source bundle directory not found: $sourceFull"
}
$sourceExe = Join-Path $sourceFull 'OGK-Agent.exe'
$sourceInternal = Join-Path $sourceFull '_internal'
if (-not (Test-Path -LiteralPath $sourceExe -PathType Leaf) -or -not (Test-Path -LiteralPath $sourceInternal -PathType Container)) {
    throw "Source directory is not a complete PyInstaller onedir bundle (missing OGK-Agent.exe or _internal): $sourceFull"
}

if (-not (Test-Path -LiteralPath $destFull -PathType Container)) {
    throw "Destination directory does not exist ($destFull). This script updates an existing installation; it is not a first-time installer."
}

$destRoot = [System.IO.Path]::GetPathRoot($destFull)
if ($destFull.ToLowerInvariant() -eq $destRoot.ToLowerInvariant()) {
    throw "Refusing to target drive root as destination: $destFull"
}
foreach ($protectedRoot in @($env:SystemRoot, $env:ProgramFiles, $env:ProgramData)) {
    if (-not [string]::IsNullOrWhiteSpace($protectedRoot)) {
        if ((Get-NormalizedDirPath -Path $destFull).ToLowerInvariant() -eq (Get-NormalizedDirPath -Path $protectedRoot).ToLowerInvariant()) {
            throw "Refusing to target protected system directory as destination: $destFull"
        }
    }
}

$programDataDir = if ([string]::IsNullOrWhiteSpace($env:ProgramData)) { 'C:\ProgramData' } else { $env:ProgramData }
$agentProgramData = Join-Path $programDataDir 'OGK-Agent'
if (Test-PathOverlap -PathA $destFull -PathB $agentProgramData) {
    throw "Refusing to modify ProgramData path ($agentProgramData). Destination '$destFull' overlaps protected agent state."
}
if (Test-PathOverlap -PathA $destFull -PathB $programDataDir) {
    throw "Refusing to target ProgramData directory: $destFull"
}
if (Test-PathOverlap -PathA $sourceFull -PathB $destFull) {
    throw "Source ($sourceFull) and Destination ($destFull) must not be identical or nested."
}
if (Test-PathOverlap -PathA (Get-Location).Path -PathB $destFull) {
    throw "Current working directory ($((Get-Location).Path)) is inside Destination ($destFull), which would lock the directory. Change directory outside $destFull first."
}

$serviceObj = Get-Service -Name $ServiceName -ErrorAction Stop
$serviceCim = Get-CimInstance -ClassName Win32_Service -Filter "Name='$ServiceName'" -ErrorAction Stop
if ($null -eq $serviceCim) {
    throw "Unable to query Win32_Service configuration for '$ServiceName'."
}
$originalStartup = Convert-StartModeToStartupType -StartMode $serviceCim.StartMode
$targetStartup = if ($StartupType -eq 'Preserve') { $originalStartup } else { $StartupType }
if ($targetStartup -eq 'Disabled' -and -not $NoStart) {
    throw "Service '$ServiceName' is Disabled. Pass -NoStart or -StartupType Automatic|Manual."
}

$sourceExeHash = (Get-FileHash -LiteralPath $sourceExe -Algorithm SHA256).Hash
Write-Host "Source bundle:      $sourceFull"
Write-Host "Source exe SHA-256: $sourceExeHash"
Write-Host "Destination bundle: $destFull"
Write-Host "Preserved state:    $agentProgramData (untouched)"
Write-Host "Windows service:    $ServiceName (status=$($serviceObj.Status), current_startup=$originalStartup, target_startup=$targetStartup)"
if ($StartupType -eq 'Preserve' -and $originalStartup -eq 'Manual') {
    Write-Warning "$ServiceName startup is currently Manual and will be preserved as Manual. Pass -StartupType Automatic if you set it to Manual for reboot recovery."
}

# 3. Verify the NEW source bundle BEFORE changing the running installation.
$null = Invoke-BundleSelfCheck -ExePath $sourceExe -Label 'source'

# 4. Stop the service and wait for service + companion processes to exit.
$serviceObj.Refresh()
if ($serviceObj.Status -eq [System.ServiceProcess.ServiceControllerStatus]::StartPending) {
    Write-Host "$ServiceName is StartPending; waiting before stopping..."
    $serviceObj.WaitForStatus(
        [System.ServiceProcess.ServiceControllerStatus]::Running,
        [TimeSpan]::FromSeconds($StopTimeoutSeconds)
    )
    $serviceObj.Refresh()
}
if ($serviceObj.Status -ne [System.ServiceProcess.ServiceControllerStatus]::Stopped) {
    if ($serviceObj.Status -ne [System.ServiceProcess.ServiceControllerStatus]::StopPending) {
        Write-Host "Stopping $ServiceName..."
        $serviceObj.Stop()
    } else {
        Write-Host "$ServiceName is already stopping; waiting for Stopped status..."
    }
    $serviceObj.WaitForStatus(
        [System.ServiceProcess.ServiceControllerStatus]::Stopped,
        [TimeSpan]::FromSeconds($StopTimeoutSeconds)
    )
}
Write-Host "Service $ServiceName is Stopped."

$deadline = (Get-Date).AddSeconds($ProcessExitTimeoutSeconds)
while ($true) {
    $remaining = @(Get-Process -Name 'OGK-Agent' -ErrorAction SilentlyContinue)
    if ($remaining.Count -eq 0) {
        break
    }
    if ((Get-Date) -ge $deadline) {
        $pids = ($remaining | ForEach-Object { $_.Id }) -join ', '
        [Console]::Error.WriteLine("ERROR: OGK-Agent process(es) still running after ${ProcessExitTimeoutSeconds}s (PIDs: $pids). Aborting without modifying $destFull.")
        exit 2
    }
    Start-Sleep -Milliseconds 250
}
Write-Host 'Confirmed zero OGK-Agent processes remain.'

# 5. Detect locked destination files BEFORE copying (exclusive open on every file).
Write-Host "Probing all existing files under $destFull for exclusive write access..."
$destFiles = @(Get-ChildItem -LiteralPath $destFull -Recurse -File -ErrorAction Stop)
$lockedFiles = New-Object System.Collections.Generic.List[object]
foreach ($file in $destFiles) {
    $stream = $null
    try {
        $stream = [System.IO.File]::Open(
            $file.FullName,
            [System.IO.FileMode]::Open,
            [System.IO.FileAccess]::ReadWrite,
            [System.IO.FileShare]::None
        )
    } catch {
        $lockedFiles.Add([pscustomobject]@{
            Path   = $file.FullName
            Reason = $_.Exception.Message
        })
    } finally {
        if ($null -ne $stream) {
            $stream.Dispose()
        }
    }
}

if ($lockedFiles.Count -gt 0) {
    Write-Host ''
    [Console]::Error.WriteLine("ERROR: Detected $($lockedFiles.Count) locked or unwritable destination file(s). Aborting BEFORE copying.")
    foreach ($item in $lockedFiles) {
        [Console]::Error.WriteLine("  LOCKED: $($item.Path) -- $($item.Reason)")
    }
    Write-Host ''
    Write-Host 'Supplemental diagnostic (tasklist /m servicemanager.pyd -- diagnostic only; does not prove other files are unlocked):'
    Write-Host (Get-ServiceManagerModuleDiagnostic)

    $preparedManual = $false
    if ($PrepareRebootOnLock -and $originalStartup -eq 'Automatic') {
        Write-Host "Setting $ServiceName startup to Manual (-PrepareRebootOnLock) so reboot does not auto-start the service and recreate the lock..."
        Set-Service -Name $ServiceName -StartupType Manual -ErrorAction Stop
        $preparedManual = $true
    }
    Write-RebootRecoveryGuidance -IntendedStartup $targetStartup -PreparedManual $preparedManual -PartialCopy $false
    exit 2
}
Write-Host "Lock probe passed across $($destFiles.Count) existing destination file(s)."

# 6. Mirror bundle with bounded/no-retry robocopy, preserving Inno Setup uninstaller, scripts, releases, ACLs, and ProgramData.
Write-Host "Mirroring bundle with bounded no-retry robocopy (/MIR /R:0 /W:0 /COPY:DAT /DCOPY:DA)..."
& robocopy.exe $sourceFull $destFull /MIR /R:0 /W:0 /COPY:DAT /DCOPY:DA /NP /XF 'unins*.exe' 'unins*.dat' 'active-release.txt' /XD 'scripts' 'releases'
$robocopyExit = $LASTEXITCODE
if ($robocopyExit -ge 8) {
    Write-Host ''
    [Console]::Error.WriteLine("ERROR: robocopy failed with exit code $robocopyExit. Service will NOT be started.")
    Write-Host 'Supplemental diagnostic (tasklist /m servicemanager.pyd -- diagnostic only):'
    Write-Host (Get-ServiceManagerModuleDiagnostic)

    $preparedManual = $false
    if ($PrepareRebootOnLock -and $originalStartup -eq 'Automatic') {
        Write-Host "Setting $ServiceName startup to Manual (-PrepareRebootOnLock) so reboot does not auto-start a partially updated bundle..."
        Set-Service -Name $ServiceName -StartupType Manual -ErrorAction Stop
        $preparedManual = $true
    }
    Write-RebootRecoveryGuidance -IntendedStartup $targetStartup -PreparedManual $preparedManual -PartialCopy $true
    exit 3
}
Write-Host "Robocopy completed cleanly (exit code $robocopyExit)."

# 7. Display preserved destination ACLs and verify installed bundle BEFORE restarting.
Write-Host "Destination ACLs ($destFull):"
& icacls.exe $destFull
if ($LASTEXITCODE -ne 0) {
    [Console]::Error.WriteLine("ERROR: icacls check failed with exit code $LASTEXITCODE. Service will NOT be started.")
    exit 4
}

$destExe = Join-Path $destFull 'OGK-Agent.exe'
if (-not (Test-Path -LiteralPath $destExe -PathType Leaf)) {
    [Console]::Error.WriteLine("ERROR: Installed executable missing after copy: $destExe. Service will NOT be started.")
    exit 4
}
$destExeHash = (Get-FileHash -LiteralPath $destExe -Algorithm SHA256).Hash
if ($destExeHash -ne $sourceExeHash) {
    [Console]::Error.WriteLine("ERROR: Installed OGK-Agent.exe SHA-256 ($destExeHash) does not match source ($sourceExeHash). Service will NOT be started.")
    exit 4
}
try {
    $null = Invoke-BundleSelfCheck -ExePath $destExe -Label 'installed'
} catch {
    [Console]::Error.WriteLine("ERROR: Installed bundle verification failed: $($_.Exception.Message). Service will NOT be started.")
    if ($originalStartup -eq 'Automatic') {
        [Console]::Error.WriteLine("WARNING: Before rebooting, run 'Set-Service -Name $ServiceName -StartupType Manual' so Windows does not auto-start an unverified bundle.")
    }
    exit 4
}
Set-Content -Path (Join-Path $destFull 'active-release.txt') -Value $destExe -Encoding Ascii

# 8. Preserve or restore the intended startup type and optionally restart the service.
if ($targetStartup -ne $originalStartup) {
    Write-Host "Updating $ServiceName startup type: $originalStartup -> $targetStartup..."
    Set-Service -Name $ServiceName -StartupType $targetStartup -ErrorAction Stop
} else {
    Write-Host "Preserved $ServiceName startup type: $targetStartup."
}

if ($NoStart) {
    Write-Host "Update verified and complete. Service $ServiceName left Stopped (-NoStart); $agentProgramData preserved."
    exit 0
}

Write-Host "Starting $ServiceName..."
$serviceObj.Refresh()
$serviceObj.Start()
$serviceObj.WaitForStatus(
    [System.ServiceProcess.ServiceControllerStatus]::Running,
    [TimeSpan]::FromSeconds($StartTimeoutSeconds)
)
Write-Host "Update complete: $ServiceName is Running (startup=$targetStartup); $agentProgramData preserved."
exit 0
