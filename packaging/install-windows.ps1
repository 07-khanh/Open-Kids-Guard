<#
.SYNOPSIS
Guided Windows 10/11 x64 installer and lock-safe updater for OGK-Agent.

.DESCRIPTION
Removes manual file-copying, icacls, JSON editing, and SCM CLI steps for
routine parent installation and upgrades while strictly preserving:
- Explicit Administrator elevation and consent (no silent install).
- Pre-flight source bundle self-check BEFORE touching any installed files.
- Protected NTFS ACLs on C:\Program Files\OGK-Agent (SYSTEM + Administrators
  Full Control, Users Read & Execute; children cannot modify binaries) and
  zero modification of %ProgramData%\OGK-Agent during upgrades.
- Safe lock handling on upgrade: stops OGKAgentService, verifies SERVICE_STOPPED
  and zero remaining OGK-Agent processes, probes every existing file with an
  exclusive write handle (detecting EventLog/svchost locks on servicemanager.pyd),
  and NEVER partially overwrites _internal\ or force-kills OS services.
- When an external OS process retains a lock on servicemanager.pyd / _internal\*,
  supports either:
    (a) -UseVersionedRelease: installs into an immutable subdirectory
        C:\Program Files\OGK-Agent\releases\<sha8>-<timestamp>\, verifies
        self-check, atomically switches OGKAgentService to the new release,
        prunes unlocked old releases, and restarts cleanly; OR
    (b) Default explicit reboot-safe path: prompts the administrator to
        restart Windows (optionally switching Automatic -> Manual startup via
        -PrepareRebootOnLock) so reboot frees the OS lock cleanly.
- Safe SCM recovery options (restart on unhandled crash only; clean exit on
  visibility-failure stop is never defeated by a restart loop).
#>
[CmdletBinding()]
param(
    [ValidateSet('Auto', 'Install', 'Update')]
    [string]$Mode = 'Auto',
    [string]$Source = 'dist\OGK-Agent',
    [string]$InstallRoot = 'C:\Program Files\OGK-Agent',
    [string]$ServiceName = 'OGKAgentService',
    [string]$TrustDir = '',
    [switch]$UseVersionedRelease,
    [switch]$PrepareRebootOnLock,
    [switch]$SkipWizard,
    [switch]$NoStart,
    [switch]$SkipTkCheck,
    [int]$StopTimeoutSeconds = 30,
    [int]$ProcessExitTimeoutSeconds = 20,
    [int]$StartTimeoutSeconds = 20,
    [int]$SelfCheckTimeoutSeconds = 60
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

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
    if ($a -eq $b) { return $true }
    $aPrefix = if ($a.EndsWith('\')) { $a } else { $a + '\' }
    $bPrefix = if ($b.EndsWith('\')) { $b } else { $b + '\' }
    return $a.StartsWith($bPrefix) -or $b.StartsWith($aPrefix)
}

function Invoke-BundleSelfCheck {
    param(
        [Parameter(Mandatory = $true)][string]$ExePath,
        [Parameter(Mandatory = $true)][string]$Label
    )
    $checkArgs = @('self-check')
    if ($SkipTkCheck) { $checkArgs += '--no-tk' }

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
            throw "$Label bundle self-check timed out after ${SelfCheckTimeoutSeconds}s: $ExePath"
        }
        $stdout = $stdoutTask.GetAwaiter().GetResult()
        $stderr = $stderrTask.GetAwaiter().GetResult()
        if ($proc.ExitCode -ne 0) {
            throw "$Label bundle self-check failed (exit $($proc.ExitCode)): $stderr $stdout"
        }
        Write-Host "$Label bundle self-check passed."
    } finally {
        $proc.Dispose()
    }
}

function Set-InstallDirectoryAcls {
    param([Parameter(Mandatory = $true)][string]$TargetDir)
    # SYSTEM and Administrators: Full Control; Users: Read & Execute only (inherited).
    # Standard child accounts cannot overwrite OGK-Agent.exe, _internal\*, or parent dir.
    Write-Host "Applying protected NTFS ACLs on $TargetDir..."
    & icacls.exe $TargetDir /inheritance:r /grant:r 'SYSTEM:(OI)(CI)F' 'Administrators:(OI)(CI)F' 'Users:(OI)(CI)RX'
    if ($LASTEXITCODE -ne 0) {
        throw "icacls failed on $TargetDir with exit code $LASTEXITCODE"
    }
}

function Set-SafeScmRecovery {
    param([Parameter(Mandatory = $true)][string]$Name)
    # Configure restart ONLY for unhandled crashes (no failureflag=1), so clean
    # exit on visibility-failure stop is never defeated by an SCM restart loop.
    & sc.exe failure $Name reset= 86400 actions= restart/5000/restart/15000//0 | Out-Null
    & sc.exe failureflag $Name 0 | Out-Null
}

function Find-LockedFiles {
    param([Parameter(Mandatory = $true)][string]$Directory)
    $locked = New-Object System.Collections.Generic.List[object]
    if (-not (Test-Path -LiteralPath $Directory -PathType Container)) {
        return $locked
    }
    $files = @(Get-ChildItem -LiteralPath $Directory -Recurse -File -ErrorAction Stop)
    foreach ($file in $files) {
        $stream = $null
        try {
            $stream = [System.IO.File]::Open(
                $file.FullName,
                [System.IO.FileMode]::Open,
                [System.IO.FileAccess]::ReadWrite,
                [System.IO.FileShare]::None
            )
        } catch {
            $locked.Add([pscustomobject]@{
                Path   = $file.FullName
                Reason = $_.Exception.Message
            })
        } finally {
            if ($null -ne $stream) { $stream.Dispose() }
        }
    }
    return $locked
}

function Get-ServiceManagerModuleDiagnostic {
    $prev = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        return ((& tasklist.exe /m servicemanager.pyd 2>&1 | ForEach-Object { $_.ToString() }) -join [Environment]::NewLine)
    } catch {
        return "tasklist diagnostic failed: $($_.Exception.Message)"
    } finally {
        $ErrorActionPreference = $prev
    }
}

function Stop-AgentServiceAndProcesses {
    param([Parameter(Mandatory = $true)][string]$Name)
    $svc = Get-Service -Name $Name -ErrorAction SilentlyContinue
    if ($null -ne $svc) {
        $svc.Refresh()
        if ($svc.Status -eq [System.ServiceProcess.ServiceControllerStatus]::StartPending) {
            $svc.WaitForStatus(
                [System.ServiceProcess.ServiceControllerStatus]::Running,
                [TimeSpan]::FromSeconds($StopTimeoutSeconds)
            )
            $svc.Refresh()
        }
        if ($svc.Status -ne [System.ServiceProcess.ServiceControllerStatus]::Stopped) {
            if ($svc.Status -ne [System.ServiceProcess.ServiceControllerStatus]::StopPending) {
                Write-Host "Stopping $Name..."
                $svc.Stop()
            }
            $svc.WaitForStatus(
                [System.ServiceProcess.ServiceControllerStatus]::Stopped,
                [TimeSpan]::FromSeconds($StopTimeoutSeconds)
            )
        }
        Write-Host "Verified $Name is SERVICE_STOPPED."
    }

    $deadline = (Get-Date).AddSeconds($ProcessExitTimeoutSeconds)
    while ($true) {
        $remaining = @(Get-Process -Name 'OGK-Agent' -ErrorAction SilentlyContinue)
        if ($remaining.Count -eq 0) { break }
        if ((Get-Date) -ge $deadline) {
            $pids = ($remaining | ForEach-Object { $_.Id }) -join ', '
            throw "OGK-Agent process(es) still running after ${ProcessExitTimeoutSeconds}s (PIDs: $pids). Aborting before modifying files."
        }
        Start-Sleep -Milliseconds 250
    }
    Write-Host 'Confirmed zero remaining OGK-Agent processes.'
}

# 1. Explicit Administrator check (never silent UAC bypass).
if (-not (Test-IsAdministrator)) {
    [Console]::Error.WriteLine('ERROR: This installer requires an elevated Administrator PowerShell window.')
    [Console]::Error.WriteLine('Right-click PowerShell -> "Run as administrator", verify the script, then run it again.')
    exit 1
}

$resolvedSource = $Source
if (-not [System.IO.Path]::IsPathRooted($resolvedSource)) {
    $zipSibling = Join-Path $PSScriptRoot 'OGK-Agent'
    $repoCandidate = Join-Path (Split-Path $PSScriptRoot -Parent) $resolvedSource
    if ($resolvedSource -eq 'dist\OGK-Agent' -and (Test-Path -LiteralPath (Join-Path $zipSibling 'OGK-Agent.exe') -PathType Leaf)) {
        $resolvedSource = $zipSibling
    } elseif (Test-Path -LiteralPath (Join-Path $repoCandidate 'OGK-Agent.exe') -PathType Leaf) {
        $resolvedSource = $repoCandidate
    }
}
$sourceFull = Get-NormalizedDirPath -Path $resolvedSource
$rootFull = Get-NormalizedDirPath -Path $InstallRoot
$sourceExe = Join-Path $sourceFull 'OGK-Agent.exe'

if (-not (Test-Path -LiteralPath $sourceExe -PathType Leaf)) {
    throw "Source bundle executable not found: $sourceExe. Build with packaging\build-windows.ps1 first."
}

$programDataDir = if ([string]::IsNullOrWhiteSpace($env:ProgramData)) { 'C:\ProgramData' } else { $env:ProgramData }
$agentProgramData = Join-Path $programDataDir 'OGK-Agent'
if (Test-PathOverlap -PathA $rootFull -PathB $programDataDir) {
    throw "Refusing to install binaries inside ProgramData ($programDataDir)."
}
if (Test-PathOverlap -PathA $sourceFull -PathB $rootFull) {
    throw "Source ($sourceFull) and InstallRoot ($rootFull) must not overlap."
}
if (Test-PathOverlap -PathA (Get-Location).Path -PathB $rootFull) {
    throw "Current working directory is inside $rootFull; change directory outside before installing/updating."
}

# 2. Verify NEW source bundle BEFORE touching any installed files or stopping services.
Invoke-BundleSelfCheck -ExePath $sourceExe -Label 'source'
$sourceExeHash = (Get-FileHash -LiteralPath $sourceExe -Algorithm SHA256).Hash

$existingService = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
$existingInstall = Test-Path -LiteralPath (Join-Path $rootFull 'OGK-Agent.exe') -PathType Leaf
$effectiveMode = $Mode
if ($effectiveMode -eq 'Auto') {
    $effectiveMode = if ($null -ne $existingService -or $existingInstall) { 'Update' } else { 'Install' }
}

Write-Host "Mode:               $effectiveMode"
Write-Host "Source bundle:      $sourceFull (SHA-256: $sourceExeHash)"
Write-Host "Install root:       $rootFull"
Write-Host "Preserved state:    $agentProgramData (untouched by file copy)"

if ($effectiveMode -eq 'Install') {
    if (-not (Test-Path -LiteralPath $rootFull -PathType Container)) {
        New-Item -ItemType Directory -Path $rootFull -Force | Out-Null
    }
    Set-InstallDirectoryAcls -TargetDir $rootFull
    & robocopy.exe $sourceFull $rootFull /MIR /R:0 /W:0 /COPY:DAT /DCOPY:DA /NP
    if ($LASTEXITCODE -ge 8) {
        throw "robocopy failed during fresh install (exit code $LASTEXITCODE)."
    }
    $installedExe = Join-Path $rootFull 'OGK-Agent.exe'
    $installedHash = (Get-FileHash -LiteralPath $installedExe -Algorithm SHA256).Hash
    if ($installedHash -ne $sourceExeHash) {
        throw "Installed OGK-Agent.exe hash mismatch ($installedHash != $sourceExeHash)."
    }
    Invoke-BundleSelfCheck -ExePath $installedExe -Label 'installed'
    Write-Host "Fresh installation verified at $rootFull."

    if (-not $SkipWizard) {
        Write-Host 'Launching guided parent setup wizard (OGK-Agent.exe setup)...'
        $wizardArgs = @('setup')
        if (-not [string]::IsNullOrWhiteSpace($TrustDir)) {
            $wizardArgs += @('--trust-dir', $TrustDir)
        }
        & $installedExe @wizardArgs
        exit $LASTEXITCODE
    }
    Write-Host 'Skipped setup wizard (-SkipWizard). Run "C:\Program Files\OGK-Agent\OGK-Agent.exe" setup to complete enrollment.'
    exit 0
}

# --- Update path (lock-safe, never partially overwrites _internal\) ---
$originalStartup = 'Automatic'
if ($null -ne $existingService) {
    $cim = Get-CimInstance -ClassName Win32_Service -Filter "Name='$ServiceName'" -ErrorAction Stop
    $originalStartup = switch ($cim.StartMode) {
        'Auto'     { 'Automatic' }
        'Manual'   { 'Manual' }
        'Disabled' { 'Disabled' }
        default    { 'Automatic' }
    }
}

Stop-AgentServiceAndProcesses -Name $ServiceName

$targetDir = $rootFull
$lockedFiles = @(Find-LockedFiles -Directory $rootFull)

if ($lockedFiles.Count -gt 0) {
    Write-Host ''
    Write-Warning "Detected $($lockedFiles.Count) locked file(s) under $rootFull (commonly servicemanager.pyd mapped by Windows Event Log / Event Viewer)."
    foreach ($item in $lockedFiles) {
        Write-Warning "  LOCKED: $($item.Path) -- $($item.Reason)"
    }
    Write-Host 'Supplemental diagnostic (tasklist /m servicemanager.pyd):'
    Write-Host (Get-ServiceManagerModuleDiagnostic)

    if (-not $UseVersionedRelease) {
        if ($PrepareRebootOnLock -and $originalStartup -eq 'Automatic' -and $null -ne $existingService) {
            Write-Host "Switching $ServiceName startup to Manual (-PrepareRebootOnLock) so reboot does not re-lock servicemanager.pyd..."
            Set-Service -Name $ServiceName -StartupType Manual -ErrorAction Stop
        }
        [Console]::Error.WriteLine('')
        [Console]::Error.WriteLine('ABORTED SAFELY BEFORE COPYING (zero files overwritten; OS services untouched).')
        [Console]::Error.WriteLine('Choose one of two safe administrator paths:')
        [Console]::Error.WriteLine('  Option A (recommended without reboot): re-run with -UseVersionedRelease to install into a fresh immutable release folder and repoint OGKAgentService.')
        [Console]::Error.WriteLine('  Option B (in-place update after reboot): run with -PrepareRebootOnLock, restart Windows as administrator, then re-run install-windows.ps1 from a fresh elevated PowerShell.')
        exit 2
    }

    # Immutable versioned release directory avoids partial _internal\ overwrite completely.
    $releasesRoot = Join-Path $rootFull 'releases'
    $releaseId = '{0}-{1}' -f $sourceExeHash.Substring(0, 8).ToLowerInvariant(), (Get-Date -Format 'yyyyMMdd-HHmmss')
    $targetDir = Join-Path $releasesRoot $releaseId
    New-Item -ItemType Directory -Path $targetDir -Force | Out-Null
    Set-InstallDirectoryAcls -TargetDir $releasesRoot
    Write-Host "Installing into immutable versioned release directory: $targetDir"
}

& robocopy.exe $sourceFull $targetDir /MIR /R:0 /W:0 /COPY:DAT /DCOPY:DA /NP
if ($LASTEXITCODE -ge 8) {
    throw "robocopy failed (exit code $LASTEXITCODE). Service will NOT be started."
}

$destExe = Join-Path $targetDir 'OGK-Agent.exe'
$destHash = (Get-FileHash -LiteralPath $destExe -Algorithm SHA256).Hash
if ($destHash -ne $sourceExeHash) {
    throw "Installed OGK-Agent.exe SHA-256 mismatch ($destHash != $sourceExeHash). Service will NOT be started."
}
Invoke-BundleSelfCheck -ExePath $destExe -Label 'installed'

if ($null -ne $existingService) {
    if ($targetDir -ne $rootFull) {
        Write-Host "Repointing $ServiceName to new immutable release executable: $destExe"
        & $destExe --startup auto update
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to update $ServiceName to $destExe (exit code $LASTEXITCODE)."
        }
        # Best-effort cleanup of older UNLOCKED release folders only.
        $releasesRoot = Join-Path $rootFull 'releases'
        if (Test-Path -LiteralPath $releasesRoot -PathType Container) {
            foreach ($old in @(Get-ChildItem -LiteralPath $releasesRoot -Directory)) {
                if ($old.FullName -eq $targetDir) { continue }
                if (@(Find-LockedFiles -Directory $old.FullName).Count -eq 0) {
                    Remove-Item -LiteralPath $old.FullName -Recurse -Force -ErrorAction SilentlyContinue
                }
            }
        }
    }
    Set-SafeScmRecovery -Name $ServiceName
    if ($originalStartup -ne 'Disabled') {
        Set-Service -Name $ServiceName -StartupType $originalStartup -ErrorAction Stop
    }
    if (-not $NoStart -and $originalStartup -ne 'Disabled') {
        Write-Host "Starting $ServiceName..."
        $existingService.Refresh()
        $existingService.Start()
        $existingService.WaitForStatus(
            [System.ServiceProcess.ServiceControllerStatus]::Running,
            [TimeSpan]::FromSeconds($StartTimeoutSeconds)
        )
        Write-Host "Update complete: $ServiceName is Running from $destExe; $agentProgramData preserved."
    } else {
        Write-Host "Update verified at $destExe; $ServiceName left Stopped (-NoStart)."
    }
} else {
    Write-Host "Update verified at $destExe (no existing SCM service registered yet)."
}
exit 0
