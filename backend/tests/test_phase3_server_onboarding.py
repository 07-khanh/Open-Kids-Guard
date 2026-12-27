"""Phase 3 regression tests: 5-step Server Setup Wizard, Server System Tray Controller,
safe network/port/firewall pre-flight checks, interrupted setup recovery, and
standalone Windows Server packaging invariants."""
from __future__ import annotations

import json
import re
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent.design_tokens import COLORS
from backend import server_entry
from backend.scripts import server_gui, server_preflight, server_tray, setup_server

ROOT = Path(__file__).resolve().parents[2]


def test_server_state_inspection_interrupted_setup_recovery_and_existing_preservation(tmp_path):
    state_dir = tmp_path / 'srv-lifecycle'
    assert setup_server.inspect_server_state(state_dir)['state'] == 'fresh'

    # 1. Full first-run setup -> 'ready'
    info1 = setup_server.ensure_household_server(
        state_dir=state_dir,
        hosts=['localhost', '127.0.0.1', '192.168.77.10'],
        port=8008,
        password_provider=lambda: 'ServerPhase3Secret#2026',
    )
    assert setup_server.inspect_server_state(state_dir)['state'] == 'ready'
    secrets_before = (state_dir / 'secrets.json').read_text(encoding='utf-8')

    # 2. Simulate interrupted first-time setup where TLS generation didn't finish (empty tls/ left over)
    for f in (state_dir / 'tls').iterdir():
        f.unlink()
    assert setup_server.inspect_server_state(state_dir)['state'] == 'incomplete_tls'

    # Re-running ensure_household_server preserves existing secrets & DB and completes TLS!
    info2 = setup_server.ensure_household_server(
        state_dir=state_dir,
        hosts=['localhost', '127.0.0.1', '192.168.77.10'],
        port=8008,
        password_provider=lambda: (_ for _ in ()).throw(AssertionError('Must not re-prompt for existing DB')),
    )
    assert setup_server.inspect_server_state(state_dir)['state'] == 'ready'
    assert (state_dir / 'secrets.json').read_text(encoding='utf-8') == secrets_before
    assert Path(info2['cert_path']).is_file()

    # 3. Missing secrets.json with existing DB -> 'corrupt_missing_secrets' (fail closed)
    (state_dir / 'secrets.json').unlink()
    assert setup_server.inspect_server_state(state_dir)['state'] == 'corrupt_missing_secrets'
    with pytest.raises(FileExistsError):
        setup_server.ensure_household_server(state_dir=state_dir, password_provider=lambda: 'ShouldNotRun123!')


def test_preflight_port_conflict_multi_adapter_loopback_san_mismatch_and_private_firewall(tmp_path):
    state_dir = tmp_path / 'srv-preflight'
    setup_server.ensure_household_server(
        state_dir=state_dir,
        hosts=['localhost', '127.0.0.1', '192.168.10.20'],
        port=8008,
        password_provider=lambda: 'PreflightPass#2026',
    )

    # 1. Real port conflict detection without killing the holding socket
    holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    holder.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    holder.bind(('0.0.0.0', 0))
    holder.listen(1)
    busy_port = holder.getsockname()[1]
    try:
        res = server_preflight.check_port_available(busy_port)
        assert res.available is False
        assert res.suggested_port is not None and res.suggested_port != busy_port
        # Holding socket must remain open and untouched
        assert holder.fileno() != -1
    finally:
        holder.close()

    # 2. Multiple adapters + SAN mismatch + missing Windows Firewall -> actionable warnings
    rep = server_preflight.run_server_preflight(
        state_dir=state_dir,
        port=8008,
        port_checker=lambda p: server_preflight.PortCheckResult(p, True, 'ok'),
        udp_checker=lambda p: True,
        adapter_provider=lambda: [
            server_preflight.NetworkAdapterInfo('Wi-Fi', '192.168.10.99', False),
            server_preflight.NetworkAdapterInfo('Ethernet', '10.0.0.5', False),
            server_preflight.NetworkAdapterInfo('Loopback', '127.0.0.1', True),
        ],
        firewall_checker=lambda p: 'missing',
    )
    assert rep.loopback_only is False
    assert '192.168.10.99' in rep.san_mismatch
    assert any('card mạng LAN' in w for w in rep.warnings)
    assert any('Tường lửa Windows' in w for w in rep.warnings)
    assert any('DHCP' in w for w in rep.warnings)

    # 3. Loopback-only connectivity warning
    rep_lo = server_preflight.run_server_preflight(
        state_dir=state_dir,
        port=8008,
        port_checker=lambda p: server_preflight.PortCheckResult(p, True, 'ok'),
        udp_checker=lambda p: False,
        adapter_provider=lambda: [server_preflight.NetworkAdapterInfo('Loopback', '127.0.0.1', True)],
        firewall_checker=lambda p: 'not_applicable',
    )
    assert rep_lo.loopback_only is True
    assert rep_lo.discovery_port_available is False
    assert any('Không phát hiện địa chỉ mạng LAN' in w for w in rep_lo.warnings)

    # 4. Least-privileged Private-only Windows Firewall configuration requires explicit consent
    with pytest.raises(PermissionError):
        server_preflight.configure_windows_firewall_rule(8008, explicit_consent=False, is_windows_override=True)

    recorded_cmds = []
    def fake_netsh(cmd, **kw):
        recorded_cmds.append(cmd)
        return SimpleNamespace(returncode=0, stdout='Ok.', stderr='')

    fw_res = server_preflight.configure_windows_firewall_rule(
        8008, explicit_consent=True, run_cmd=fake_netsh, is_windows_override=True,
    )
    assert fw_res['applied'] is True and fw_res['profile'] == 'private'
    add_cmd = [c for c in recorded_cmds if 'add' in c][0]
    assert 'profile=private' in add_cmd
    assert 'protocol=TCP' in add_cmd
    assert 'localport=8008' in add_cmd
    assert 'profile=public' not in add_cmd and 'profile=any' not in add_cmd

    # 5. Parent browser cert trust uses least-privileged CurrentUser\Root and fails closed without consent
    cert_path = state_dir / 'tls' / 'cert.pem'
    with pytest.raises(PermissionError):
        server_gui.install_server_cert_current_user_windows(cert_path, explicit_consent=False, is_windows_override=True)
    cert_cmds = []
    cert_res = server_gui.install_server_cert_current_user_windows(
        cert_path, explicit_consent=True,
        run_cmd=lambda c, **kw: (cert_cmds.append(c), SimpleNamespace(returncode=0, stdout='', stderr=''))[1],
        is_windows_override=True,
    )
    assert cert_res['installed'] is True and cert_res['store'] == 'CurrentUser\\Root'
    assert '-user' in cert_cmds[0] and 'Root' in cert_cmds[0]


def test_server_self_check_offline_and_managed_lifecycle_port_conflict_and_diagnostics(tmp_path):
    # 1. Offline bundle self-check verifies modules, web assets, Argon2id, PSL
    report = server_entry.run_server_self_check(check_tk=False)
    assert report['argon2'] == 'ok'
    assert report['psl'] == 'ok'
    assert set(report['assets_verified']) == {'assets', 'child_app', 'parent_app'}
    assert report['modules_loaded'] >= 20

    # 2. ManagedServerProcess refuses to start on an occupied port without killing the occupant
    state_dir = tmp_path / 'srv-mgr'
    setup_server.ensure_household_server(
        state_dir=state_dir, hosts=['localhost', '127.0.0.1'], port=8008,
        password_provider=lambda: 'ManagedSrvPass#2026',
    )
    holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    holder.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    holder.bind(('0.0.0.0', 0))
    holder.listen(1)
    busy_port = holder.getsockname()[1]
    try:
        mgr = server_tray.ManagedServerProcess(state_dir=state_dir, port=busy_port)
        ok, msg = mgr.start(wait_ready_seconds=1.0)
        assert ok is False
        assert 'không tự tắt' in msg.lower() or str(busy_port) in msg
        assert mgr.is_running() is False
    finally:
        holder.close()

    # 3. Redacted server diagnostics + read-only household stats
    summary = server_preflight.read_server_runtime_summary(state_dir)
    assert summary['provisioned'] is True and summary['children'] >= 1
    mgr.last_error = 'Authorization: Bearer secret_token_123456789012345678901234567890'
    diag = server_tray.build_server_diagnostics(state_dir, 8008, mgr)
    assert 'secret_token_123456789012345678901234567890' not in diag
    assert 'Install State' in diag


def test_server_gui_and_tray_tokens_packaging_invariants_and_tk_render(tmp_path):
    # 1. Zero hardcoded hex colors & all COLORS keys valid in server_gui.py and server_tray.py
    for rel in ('backend/scripts/server_gui.py', 'backend/scripts/server_tray.py'):
        src = (ROOT / rel).read_text(encoding='utf-8')
        assert re.findall(r'#[0-9A-Fa-f]{6}\b', src) == [], f'Hardcoded hex found in {rel}'
        keys = set(re.findall(r"COLORS\['([^']+)'\]", src))
        assert not (keys - set(COLORS.keys())), f'Invalid COLORS keys in {rel}: {keys - set(COLORS.keys())}'

    # 2. Standalone Windows Server packaging spec & build script invariants
    spec = (ROOT / 'packaging' / 'windows-server.spec').read_text(encoding='utf-8')
    assert 'upx=False' in spec
    assert "'parent-app'" in spec and "'child-app'" in spec and "'backend/app/assets'" in spec
    assert 'backend/server_entry.py' in spec or "'server_entry.py'" in spec
    assert '/Users/' not in spec and 'C:\\Users\\' not in spec

    build_ps1 = (ROOT / 'packaging' / 'build-server-windows.ps1').read_text(encoding='utf-8')
    assert '[WARN-NON-X64]' in build_ps1
    assert '--self-check --no-tk' in build_ps1
    assert 'design-system/generate.py --check' in build_ps1
    assert 'OGK-Server-Windows-$archTag.zip' in build_ps1

    # 3. Smoke-render all 5 Server Wizard steps and Server Tray window in an isolated Tk subprocess
    import subprocess
    import sys

    state_dir = tmp_path / 'tk-server-state'
    setup_server.ensure_household_server(
        state_dir=state_dir, hosts=['localhost', '127.0.0.1'], port=8008,
        password_provider=lambda: 'TkServerPreview#2026',
    )
    script = (
        'import sys, tkinter as tk\n'
        'from pathlib import Path\n'
        'try:\n'
        '    p = tk.Tk(); p.withdraw(); p.destroy()\n'
        'except tk.TclError as exc:\n'
        '    print("SKIP_TK:", exc); sys.exit(42)\n'
        'from backend.scripts import server_gui, server_tray\n'
        'orig = tk.Tk.mainloop\n'
        'rendered = []\n'
        'def smoke(self, n=0):\n'
        '    self.update_idletasks(); self.update(); rendered.append((self.title(), self.winfo_width(), self.winfo_height())); self.destroy()\n'
        'tk.Tk.mainloop = smoke\n'
        f'state_dir = Path({str(state_dir)!r})\n'
        'for step in (1, 2, 3, 4, 5):\n'
        '    server_gui.launch_server_wizard(state_dir=state_dir, port=8008, initial_step=step, preview_mode=True)\n'
        'server_tray.launch_server_tray(state_dir=state_dir, port=8008, auto_start=False, preview_mode=True)\n'
        'assert len(rendered) == 6, rendered\n'
    )
    proc = subprocess.run([sys.executable, '-c', script], cwd=str(ROOT), capture_output=True, text=True, timeout=25)
    if proc.returncode == 42:
        pytest.skip(f'Tk display unavailable on this host: {proc.stdout.strip()}')
    assert proc.returncode == 0, f'Tk smoke failed: {proc.stderr}\n{proc.stdout}'
