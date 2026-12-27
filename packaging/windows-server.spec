# Build on Windows CPython 3.13 (native AMD64 required for x64 release builds;
# ARM64 builds are smoke-test artifacts only). Zero secrets embedded in bundle.
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

root = Path(SPECPATH).parent
datas = [
    (str(root / 'parent-app'), 'parent-app'),
    (str(root / 'child-app'), 'child-app'),
    (str(root / 'backend' / 'app' / 'assets'), 'backend/app/assets'),
    (str(root / 'agent' / 'dns_data'), 'agent/dns_data'),
]
ext_root = root / 'browser-extension'
for ext_file in sorted(ext_root.rglob('*')):
    if ext_file.is_file() and 'tests' not in ext_file.relative_to(ext_root).parts and not ext_file.name.startswith('.'):
        rel_parent = ext_file.relative_to(ext_root).parent.as_posix()
        dest_dir = 'browser-extension' if rel_parent == '.' else f'browser-extension/{rel_parent}'
        datas.append((str(ext_file), dest_dir))
binaries = []
hiddenimports = [
    'backend.serve',
    'backend.app.main',
    'backend.app.core_app',
    'backend.app.kids_app',
    'backend.app.bootstrap',
    'backend.app.settings',
    'backend.scripts.setup_server',
    'backend.scripts.server_preflight',
    'backend.scripts.server_gui',
    'backend.scripts.server_tray',
    'backend.scripts.database',
    'backend.scripts.lab_tls',
    'shared.lan_discovery_v1',
    'agent.design_tokens',
    'agent.ui_theme',
    'agent.startup_diagnostics',
    'passlib.handlers.argon2',
    'argon2',
    'argon2._ffi',
    'anyio._backends._asyncio',
    'httpcore._backends.anyio',
    'uvicorn.logging',
    'uvicorn.loops.auto',
    'uvicorn.loops.asyncio',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.http.h11_impl',
    'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan.on',
    'win32gui',
    'win32api',
    'win32con',
]

for package in ('argon2', 'passlib', 'publicsuffix2', 'tzdata', 'websockets', 'cryptography', 'dns'):
    package_data, package_bins, package_hidden = collect_all(package)
    datas += package_data
    binaries += package_bins
    hiddenimports += package_hidden

a = Analysis(
    [str(root / 'backend' / 'server_entry.py')],
    pathex=[str(root)],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=['agent.ai_filter', 'agent.kiosk_lock', 'agent.anti_tamper', 'torch', 'transformers', 'pytest'],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='OGK-Server',
    console=False,
    debug=False,
    strip=False,
    upx=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name='OGK-Server',
    strip=False,
    upx=False,
)
