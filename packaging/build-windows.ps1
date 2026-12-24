param([string]$Python = '.venv\Scripts\python.exe')
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
& $Python -c "import sys,struct; assert sys.platform == 'win32' and sys.version_info[:2] == (3,13) and struct.calcsize('P') == 8, 'Requires Windows x64 CPython 3.13'"
if ($LASTEXITCODE -ne 0) { throw 'Unsupported build interpreter' }
& $Python -m pip install -r requirements/windows-agent.txt -r requirements/windows-build.txt
if ($LASTEXITCODE -ne 0) { throw 'Build dependency installation failed' }
& $Python -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency validation failed' }
& $Python design-system/generate.py --check
if ($LASTEXITCODE -ne 0) { throw 'Design system generated assets are stale. Run python design-system/generate.py' }
& $Python -m PyInstaller --noconfirm --clean packaging/windows-agent.spec
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed' }
Get-ChildItem dist/OGK-Agent -Recurse -File | Get-FileHash -Algorithm SHA256 | Export-Csv -NoTypeInformation dist/windows-bundle-sha256.csv
if (Test-Path dist/OGK-Agent-Windows.zip) { Remove-Item dist/OGK-Agent-Windows.zip -Force }
Compress-Archive -Path @('dist/OGK-Agent', 'packaging/CaiDat_MayCon.bat', 'packaging/install-windows.ps1') -DestinationPath dist/OGK-Agent-Windows.zip -CompressionLevel Optimal
$zipHash = (Get-FileHash -Path dist/OGK-Agent-Windows.zip -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -Path dist/OGK-Agent-Windows.zip.sha256 -Value "$zipHash  OGK-Agent-Windows.zip" -Encoding Ascii
Write-Host "Bundle built (OGK-Agent-Windows.zip SHA-256: $zipHash). Perform the Windows acceptance runbook before release."
