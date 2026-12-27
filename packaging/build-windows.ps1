param(
    [string]$Python = '.venv\Scripts\python.exe',
    [string]$AppVersion = '1.0.0',
    [string]$IsccPath = '',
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
    Write-Warning "[WARN-NON-X64] Building OGK-Agent on Windows $hostArch (OSArchitecture='$osArchRaw'). This artifact is for smoke testing ONLY and does NOT constitute native AMD64 release verification."
}

& $Python -m pip install -r requirements/windows-agent.txt -r requirements/windows-build.txt
if ($LASTEXITCODE -ne 0) { throw 'Build dependency installation failed' }
& $Python -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency validation failed' }
& $Python design-system/generate.py --check
if ($LASTEXITCODE -ne 0) { throw 'Design system generated assets are stale. Run python design-system/generate.py' }

& $Python -m PyInstaller --noconfirm --clean packaging/windows-agent.spec
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed' }

$agentExe = Join-Path (Get-Location) 'dist\OGK-Agent\OGK-Agent.exe'
& $agentExe self-check --no-tk
if ($LASTEXITCODE -ne 0) { throw 'OGK-Agent.exe offline self-check failed' }

Get-ChildItem dist/OGK-Agent -Recurse -File | Get-FileHash -Algorithm SHA256 | Export-Csv -NoTypeInformation dist/windows-bundle-sha256.csv
if (Test-Path dist/OGK-Agent-Windows.zip) { Remove-Item dist/OGK-Agent-Windows.zip -Force }
Compress-Archive -Path @('dist/OGK-Agent', 'packaging/CaiDat_MayCon.bat', 'packaging/install-windows.ps1') -DestinationPath dist/OGK-Agent-Windows.zip -CompressionLevel Optimal
$zipHash = (Get-FileHash -Path dist/OGK-Agent-Windows.zip -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -Path dist/OGK-Agent-Windows.zip.sha256 -Value "$zipHash  OGK-Agent-Windows.zip" -Encoding Ascii

# Optionally compile graphical Inno Setup installer (OGK-Agent-Setup-<arch>.exe) if ISCC.exe is installed.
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
    & $resolvedIscc "/DMyAppVersion=$AppVersion" "/DMyArchTag=$archTag" "/DMyArchAllowed=$archAllowed" 'packaging\installer-agent.iss'
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup compilation of installer-agent.iss failed' }
    $installerExeName = "OGK-Agent-Setup-$archTag.exe"
    $installerPath = Join-Path 'dist' $installerExeName
    $installerExeHash = (Get-FileHash -Path $installerPath -Algorithm SHA256).Hash.ToLowerInvariant()
    Set-Content -Path "$installerPath.sha256" -Value "$installerExeHash  $installerExeName" -Encoding Ascii
    Write-Host "Graphical installer built ($installerExeName, SHA-256: $installerExeHash)."
} elseif ($RequireInstaller) {
    throw 'ISCC.exe (Inno Setup 6) not found, and -RequireInstaller was specified.'
} else {
    Write-Warning 'ISCC.exe (Inno Setup 6) not found on this host; skipped OGK-Agent-Setup.exe compilation. Install Inno Setup 6 and re-run to produce the graphical .exe installer.'
}

$buildInfo = [ordered]@{
    component      = 'OGK-Agent'
    version        = $AppVersion
    host_arch      = $hostArch
    arch_tag       = $archTag
    verified_amd64 = ($hostArch -eq 'AMD64')
    zip_file       = 'OGK-Agent-Windows.zip'
    zip_sha256     = $zipHash
    installer_exe  = $installerExeName
    installer_sha256 = $installerExeHash
}
$buildInfo | ConvertTo-Json -Depth 3 | Set-Content -Path 'dist/OGK-Agent-build-info.json' -Encoding Ascii
Write-Host "Bundle built (OGK-Agent-Windows.zip, HostArch=$hostArch, SHA-256: $zipHash). Perform the Windows acceptance runbook before release."
