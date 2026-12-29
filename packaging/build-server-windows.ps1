<#
.SYNOPSIS
Build standalone Windows OGK-Server bundle (no Python required on parent PC).

.DESCRIPTION
Packages OGK-Server into dist\OGK-Server\OGK-Server.exe via PyInstaller 6.16.0
(--onedir, upx=False) with all offline web assets, browser-extension/, and
runtime dependencies. Compiles OGK-Server-Setup-<arch>.exe when Inno Setup 6
(ISCC.exe) is available. Explicitly tags CPU architecture (AMD64 vs ARM64) and
NEVER labels an ARM64 build as a verified AMD64 release artifact.
#>
param(
    [string]$Python = '.venv\Scripts\python.exe',
    [string]$AppVersion = '1.0.0',
    [string]$IsccPath = '',
    [switch]$IncludeAgentPackage,
    [switch]$RequireInstaller
)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)

& $Python -c "import sys,struct; assert sys.platform == 'win32' and sys.version_info[:2] == (3,13) and struct.calcsize('P') == 8, 'Requires 64-bit Windows CPython 3.13'"
if ($LASTEXITCODE -ne 0) { throw 'Unsupported build interpreter' }

$hostArch = [string]($env:PROCESSOR_ARCHITEW6432)
if ([string]::IsNullOrWhiteSpace($hostArch)) { $hostArch = [string]($env:PROCESSOR_ARCHITECTURE) }
$osArchRaw = ''
try { $osArchRaw = [string]((Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue).OSArchitecture) } catch {}
$isArm64Host = ($hostArch -match 'ARM64') -or ($osArchRaw -match 'ARM')
if ($isArm64Host) { $hostArch = 'ARM64' }
$archTag = if ($isArm64Host) { 'arm64' } elseif ($hostArch -eq 'AMD64') { 'x64' } else { $hostArch.ToLowerInvariant() }
if ($hostArch -ne 'AMD64') {
    Write-Warning "[WARN-NON-X64] Building on Windows $hostArch (OSArchitecture='$osArchRaw'). This artifact is for smoke testing ONLY and does NOT constitute native AMD64 release verification."
}

& $Python -m pip install -r requirements/backend.txt -r requirements/windows-build.txt
if ($LASTEXITCODE -ne 0) { throw 'Server build dependency installation failed' }
& $Python -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency validation failed' }
& $Python design-system/generate.py --check
if ($LASTEXITCODE -ne 0) { throw 'Design system generated assets are stale. Run python design-system/generate.py' }

& $Python -m PyInstaller --noconfirm --clean packaging/windows-server.spec
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller OGK-Server build failed' }

$serverExe = Join-Path (Get-Location) 'dist\OGK-Server\OGK-Server.exe'
$selfCheckProc = Start-Process -FilePath $serverExe -ArgumentList '--self-check --no-tk' -Wait -PassThru -NoNewWindow
if ($selfCheckProc.ExitCode -ne 0) { throw "OGK-Server.exe offline --self-check failed (exit $($selfCheckProc.ExitCode))" }

$forbiddenDist = @(Get-ChildItem -Path 'dist\OGK-Server' -Recurse -File -ErrorAction SilentlyContinue | Where-Object {
    $_.Name -match '\.(db|db-wal|db-shm|sqlite|sqlite3|log)$' -or
    $_.Name -in @('secrets.json', 'cert.pem', 'key.pem', 'bootstrap.json', 'cache.key', 'service.json')
})
if ($forbiddenDist.Count -gt 0) {
    $badList = ($forbiddenDist | ForEach-Object { $_.FullName }) -join ', '
    throw "Refusing to package runtime/secret files in dist\OGK-Server: $badList"
}

if ($IncludeAgentPackage) {
    $pkgDir = 'dist\OGK-Server\packages'
    New-Item -ItemType Directory -Path $pkgDir -Force | Out-Null
    if (Test-Path 'dist\OGK-Agent-Windows.zip') {
        Copy-Item 'dist\OGK-Agent-Windows.zip' (Join-Path $pkgDir 'OGK-Agent-Windows.zip') -Force
        Write-Host 'Bundled staged dist\OGK-Agent-Windows.zip into dist\OGK-Server\packages\.'
    }
    foreach ($agentExePkg in @(Get-ChildItem -Path 'dist' -Filter 'OGK-Agent-Setup-*.exe' -File -ErrorAction SilentlyContinue)) {
        Copy-Item $agentExePkg.FullName (Join-Path $pkgDir $agentExePkg.Name) -Force
        Write-Host "Bundled staged $($agentExePkg.Name) into dist\OGK-Server\packages\."
    }
}

Get-ChildItem dist/OGK-Server -Recurse -File | Get-FileHash -Algorithm SHA256 | Export-Csv -NoTypeInformation "dist/windows-server-$archTag-sha256.csv"
$zipName = "OGK-Server-Windows-$archTag.zip"
$zipPath = Join-Path 'dist' $zipName
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
Compress-Archive -Path @('dist/OGK-Server') -DestinationPath $zipPath -CompressionLevel Optimal
$zipHash = (Get-FileHash -Path $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -Path "$zipPath.sha256" -Value "$zipHash  $zipName" -Encoding Ascii

# Optionally compile graphical Inno Setup installer (OGK-Server-Setup-<arch>.exe) if ISCC.exe is installed.
$resolvedIscc = $IsccPath
if ([string]::IsNullOrWhiteSpace($resolvedIscc)) {
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($null -ne $cmd) { $resolvedIscc = $cmd.Source }
}
if ([string]::IsNullOrWhiteSpace($resolvedIscc)) {
    foreach ($cand in @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
        "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe"
    )) {
        if (-not [string]::IsNullOrWhiteSpace($cand) -and (Test-Path -LiteralPath $cand -PathType Leaf)) {
            $resolvedIscc = $cand
            break
        }
    }
}

$installerExeName = ''
$installerExeHash = ''
if (-not [string]::IsNullOrWhiteSpace($resolvedIscc) -and (Test-Path -LiteralPath $resolvedIscc -PathType Leaf)) {
    $archAllowed = if ($archTag -eq 'arm64') { 'arm64' } else { 'x64compatible' }
    Write-Host "Compiling graphical installer via Inno Setup ($resolvedIscc)..."
    & $resolvedIscc "/DMyAppVersion=$AppVersion" "/DMyArchTag=$archTag" "/DMyArchAllowed=$archAllowed" 'packaging\installer-server.iss'
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup compilation of installer-server.iss failed' }
    $installerExeName = "OGK-Server-Setup-$archTag.exe"
    $installerPath = Join-Path 'dist' $installerExeName
    $installerExeHash = (Get-FileHash -Path $installerPath -Algorithm SHA256).Hash.ToLowerInvariant()
    Set-Content -Path "$installerPath.sha256" -Value "$installerExeHash  $installerExeName" -Encoding Ascii
    Write-Host "Graphical installer built ($installerExeName, SHA-256: $installerExeHash)."
} elseif ($RequireInstaller) {
    throw 'ISCC.exe (Inno Setup 6) not found, and -RequireInstaller was specified.'
} else {
    Write-Warning 'ISCC.exe (Inno Setup 6) not found on this host; skipped OGK-Server-Setup.exe compilation. Install Inno Setup 6 and re-run to produce the graphical .exe installer.'
}

$buildInfo = [ordered]@{
    component        = 'OGK-Server'
    version          = $AppVersion
    host_arch        = $hostArch
    arch_tag         = $archTag
    verified_amd64   = ($hostArch -eq 'AMD64')
    zip_file         = $zipName
    zip_sha256       = $zipHash
    installer_exe    = $installerExeName
    installer_sha256 = $installerExeHash
}
$buildInfo | ConvertTo-Json -Depth 3 | Set-Content -Path "dist/OGK-Server-$archTag-build-info.json" -Encoding Ascii
Write-Host "Standalone server bundle built ($zipName, HostArch=$hostArch, SHA-256: $zipHash)."
