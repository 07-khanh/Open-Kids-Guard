# Build only on Windows x64 Python 3.13. No enrollment secrets in this bundle.
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

root = Path(SPECPATH).parent
datas = [(str(root / 'agent' / 'dns_data'), 'agent/dns_data')]
ext_root = root / 'browser-extension'
for ext_file in sorted(ext_root.rglob('*')):
    if ext_file.is_file() and 'tests' not in ext_file.relative_to(ext_root).parts and not ext_file.name.startswith('.'):
        rel_parent = ext_file.relative_to(ext_root).parent.as_posix()
        dest_dir = 'extension' if rel_parent == '.' else f'extension/{rel_parent}'
        datas.append((str(ext_file), dest_dir))
binaries = []
hiddenimports = ['agent.windows_service', 'agent.child_tray', 'agent.notice_manager',
                 'agent.setup_wizard', 'agent.health_check', 'agent.error_messages', 'agent.maintenance_gui',
                 'agent.extension_guide', 'shared.lan_discovery_v1', 'agent.design_tokens', 'agent.ui_theme', 'agent.enroll', 'agent.trust', 'agent.local_recovery',
                 'agent.bundle_check', 'agent.startup_diagnostics', 'agent.hwid', 'agent.monitor',
                 'anyio._backends._asyncio', 'httpcore._backends.anyio',
                 'win32timezone', 'pywintypes',
                 'servicemanager', 'win32service', 'win32serviceutil', 'win32ts',
                 'win32profile', 'win32process', 'win32event', 'win32security', 'win32crypt',
                 'win32gui', 'win32api', 'win32con', 'ntsecuritycon', 'uvicorn.logging',
                 'uvicorn.loops.auto', 'uvicorn.loops.asyncio',
                 'uvicorn.protocols.http.auto', 'uvicorn.protocols.http.h11_impl',
                 'uvicorn.protocols.websockets.auto', 'uvicorn.lifespan.on']
for package in ('dns', 'publicsuffix2', 'tzdata', 'websockets', 'cryptography'):
    package_data, package_bins, package_hidden = collect_all(package)
    datas += package_data
    binaries += package_bins
    hiddenimports += package_hidden
a = Analysis([str(root / 'agent' / 'bundle_entry.py')], pathex=[str(root)],
    datas=datas, binaries=binaries, hiddenimports=hiddenimports,
    excludes=['agent.ai_filter', 'agent.kiosk_lock', 'agent.anti_tamper', 'torch', 'transformers'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='OGK-Agent',
    console=True, debug=False, strip=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name='OGK-Agent', strip=False, upx=False)
