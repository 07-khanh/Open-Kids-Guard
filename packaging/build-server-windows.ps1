<#
.SYNOPSIS
Build standalone Windows OGK-Server bundle (no Python required on parent PC).

.DESCRIPTION
Packages OGK-Server into dist\OGK-Server\OGK-Server.exe via PyInstaller 6.16.0
(--onedir, upx=False) with all offline web assets and runtime dependencies.
Explicitly tags the target CPU architecture (AMD64 vs ARM64) and NEVER labels
an ARM64 build as a verified AMD64 release artifact.
#>
param(
    [string]$Python = '.venv\Scripts\python.exe',
    [switch]$IncludeAgentPackage
)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)

& $Python -c "import sys,struct; assert sys.platform == 'win32' and sys.version_info[:2] == (3,13) and struct.calcsize('P') == 8, 'Requires 64-bit Windows CPython 3.13'"
if ($LASTEXITCODE -ne 0) { throw 'Unsupported build interpreter' }

$hostArch = [string]($env:PROCESSOR_ARCHITEW6432)
if ([string]::IsNullOrWhiteSpace($hostArch)) { $hostArch = [string]($env:PROCESSOR_ARCHITECTURE) }
$archTag = if ($hostArch -eq 'AMD64') { 'x64' } elseif ($hostArch -eq 'ARM64') { 'arm64' } else { $hostArch.ToLowerInvariant() }
if ($hostArch -ne 'AMD64') {
    Write-Warning "[WARN-NON-X64] Building on Windows $hostArch. This artifact is for $hostArch smoke testing ONLY and does NOT constitute native AMD64 release verification."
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
& $serverExe --self-check --no-tk
if ($LASTEXITCODE -ne 0) { throw 'OGK-Server.exe offline --self-check failed' }

if ($IncludeAgentPackage -and (Test-Path 'dist\OGK-Agent-Windows.zip')) {
    $pkgDir = 'dist\OGK-Server\packages'
    New-Item -ItemType Directory -Path $pkgDir -Force | Out-Null
    Copy-Item 'dist\OGK-Agent-Windows.zip' (Join-Path $pkgDir 'OGK-Agent-Windows.zip') -Force
    Write-Host 'Bundled staged dist\OGK-Agent-Windows.zip into dist\OGK-Server\packages\.'
}

Get-ChildItem dist/OGK-Server -Recurse -File | Get-FileHash -Algorithm SHA256 | Export-Csv -NoTypeInformation "dist/windows-server-$archTag-sha256.csv"
$zipName = "OGK-Server-Windows-$archTag.zip"
$zipPath = Join-Path 'dist' $zipName
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
Compress-Archive -Path @('dist/OGK-Server') -DestinationPath $zipPath -CompressionLevel Optimal
$zipHash = (Get-FileHash -Path $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -Path "$zipPath.sha256" -Value "$zipHash  $zipName" -Encoding Ascii
Write-Host "Standalone server bundle built ($zipName, HostArch=$hostArch, SHA-256: $zipHash)."
