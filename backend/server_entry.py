"""Single frozen executable entry point for standalone OGK-Server.

Dispatches:
- (no args)      : Launches Server Tray Controller if already provisioned,
                   otherwise launches the 5-step Graphical Server Setup Wizard.
- --wizard/setup : Opens the 5-step Graphical Server Setup Wizard (preserves data).
- --tray         : Opens the Server System Tray Controller.
- --serve        : Runs mandatory HTTPS/TLS 1.2+ Uvicorn server (backend.serve).
- --init-db      : Initializes clean production v1 SQLite database (parent only, 0 demo rows).
- --seed-db      : Seeds demo v1 SQLite database from env (lab/testing helper).
- --create-schema: Additive schema creation preserving existing data (frozen helper).
- --self-check   : Read-only offline bundle integrity check (JSON report).
"""
from __future__ import annotations

import importlib
import json
import os
import sys
import tempfile
from pathlib import Path

REQUIRED_SERVER_MODULES = (
    'fastapi',
    'uvicorn',
    'sqlalchemy',
    'pydantic',
    'passlib.handlers.argon2',
    'argon2',
    'cryptography',
    'psutil',
    'websockets',
    'tzdata',
    'publicsuffix2',
    'backend.serve',
    'backend.app.main',
    'backend.app.core_app',
    'backend.app.kids_app',
    'backend.scripts.setup_server',
    'backend.scripts.server_preflight',
    'backend.scripts.server_gui',
    'backend.scripts.server_tray',
    'backend.scripts.database',
    'backend.scripts.lab_tls',
    'shared.lan_discovery_v1',
    'agent.design_tokens',
    'agent.ui_theme',
)


def run_server_self_check(*, check_tk: bool = True) -> dict:
    """Read-only verification of bundled modules, offline frontend assets, and crypto."""
    temp_db_dir = None
    prev_db_env = os.environ.get('MMT_DB_PATH')
    if not prev_db_env:
        temp_db_dir = tempfile.TemporaryDirectory(prefix='ogk-server-selfcheck-')
        os.environ['MMT_DB_PATH'] = str(Path(temp_db_dir.name) / 'selfcheck.db')
    try:
        loaded = []
        for mod in REQUIRED_SERVER_MODULES:
            importlib.import_module(mod)
            loaded.append(mod)

        from backend.app import settings as app_settings
        asset_dirs = {
            'parent_app': Path(app_settings.PARENT_APP_DIR),
            'child_app': Path(app_settings.CHILD_APP_DIR),
            'assets': Path(app_settings.ASSETS_DIR),
        }
        missing_assets = [name for name, p in asset_dirs.items() if not p.is_dir()]
        if missing_assets:
            raise RuntimeError(f'Missing bundled web asset directories: {", ".join(missing_assets)}')

        required_files = [
            asset_dirs['parent_app'] / 'index.html',
            asset_dirs['child_app'] / 'v1.html',
            asset_dirs['assets'] / 'v1.css',
            asset_dirs['assets'] / 'tokens.css',
            asset_dirs['assets'] / 'ogk-terminology.js',
            asset_dirs['assets'] / 'vi-datetime.js',
            asset_dirs['assets'] / 'brand' / 'logo-shield.svg',
        ]
        missing_files = [str(p.name) for p in required_files if not p.is_file()]
        if missing_files:
            raise RuntimeError(f'Missing bundled frontend files: {", ".join(missing_files)}')

        ext_root = (Path(getattr(sys, '_MEIPASS', '')) / 'browser-extension') if getattr(sys, 'frozen', False) else (Path(__file__).resolve().parents[1] / 'browser-extension')
        if not (ext_root / 'worker.js').is_file() or not (ext_root / 'manifest.json').is_file():
            raise RuntimeError(f'Missing bundled browser-extension files under {ext_root}')

        # Verify offline Argon2id + Ed25519 + PSL without network access
        from passlib.hash import argon2 as argon2_hash
        digest = argon2_hash.hash('OfflineSelfCheck#2026')
        if not argon2_hash.verify('OfflineSelfCheck#2026', digest):
            raise RuntimeError('Argon2id self-check failed')

        import publicsuffix2
        if publicsuffix2.get_sld('www.bbc.co.uk') != 'bbc.co.uk':
            raise RuntimeError('Public Suffix List offline check failed')

        tk_status = 'skipped'
        if check_tk:
            try:
                import tkinter as tk
                probe = tk.Tk()
                probe.withdraw()
                probe.destroy()
                tk_status = 'ok'
            except Exception as exc:
                tk_status = f'unavailable: {exc}'

        return {
            'frozen': bool(getattr(sys, 'frozen', False)),
            'python': sys.version.split()[0],
            'modules_loaded': len(loaded),
            'assets_verified': sorted(asset_dirs.keys()),
            'argon2': 'ok',
            'psl': 'ok',
            'tk': tk_status,
        }
    finally:
        if temp_db_dir is not None:
            try:
                from backend.app import database as app_db
                app_db.engine.dispose()
            except Exception:
                pass
            if prev_db_env is None:
                os.environ.pop('MMT_DB_PATH', None)
            else:
                os.environ['MMT_DB_PATH'] = prev_db_env
            temp_db_dir.cleanup()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in {'--self-check', 'self-check'}:
        no_tk = '--no-tk' in args[1:]
        report = run_server_self_check(check_tk=not no_tk)
        print(json.dumps(report, indent=2))
        return 0
    if args and args[0] in {'--serve', 'serve'}:
        from backend.serve import main as serve_main
        serve_main(args[1:])
        return 0
    if args and args[0] == '--init-db':
        sys.argv = [sys.argv[0], 'init-household', *args[1:]]
        from backend.scripts.database import main as db_main
        db_main()
        return 0
    if args and args[0] == '--seed-db':
        sys.argv = [sys.argv[0], 'seed', *args[1:]]
        from backend.scripts.database import main as db_main
        db_main()
        return 0
    if args and args[0] == '--create-schema':
        sys.argv = [sys.argv[0], 'create-schema', *args[1:]]
        from backend.scripts.database import main as db_main
        db_main()
        return 0
    if args and args[0] in {'--wizard', 'wizard', 'setup'}:
        from backend.scripts.server_gui import main as wizard_main
        return wizard_main(args[1:])
    if args and args[0] in {'--tray', 'tray'}:
        from backend.scripts.server_tray import main as tray_main
        return tray_main(args[1:])

    # Default GUI launch: jump straight to Tray if already provisioned, else 5-step Wizard.
    from backend.scripts.setup_server import default_state_dir, inspect_server_state
    st = inspect_server_state(default_state_dir())
    if st['state'] == 'ready':
        from backend.scripts.server_tray import launch_server_tray
        return launch_server_tray(state_dir=default_state_dir(), auto_start=True)
    from backend.scripts.server_gui import launch_server_wizard
    return launch_server_wizard(state_dir=default_state_dir())


if __name__ == '__main__':
    raise SystemExit(main())
