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
    add_cmds = [c for c in recorded_cmds if 'add' in c]
    assert len(add_cmds) == 2
    assert 'profile=private' in add_cmds[0] and 'protocol=TCP' in add_cmds[0] and 'localport=8008' in add_cmds[0]
    assert 'profile=private' in add_cmds[1] and 'protocol=UDP' in add_cmds[1] and 'localport=8890' in add_cmds[1]
    assert all('profile=public' not in c and 'profile=any' not in c for c in add_cmds)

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

    # 3. Redacted server diagnostics + read-only household stats (clean install = 0 children, 0 devices)
    summary = server_preflight.read_server_runtime_summary(state_dir)
    assert summary['provisioned'] is True
    assert summary['children'] == 0 and summary['devices'] == 0 and summary['online_devices'] == 0
    mgr.last_error = 'Authorization: Bearer secret_token_123456789012345678901234567890'
    diag = server_tray.build_server_diagnostics(state_dir, 8008, mgr)
    assert 'secret_token_123456789012345678901234567890' not in diag
    assert 'Install State' in diag
    assert 'Server Health' in diag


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


def test_phase7_root_cause_regressions_pipe_deadlock_health_clean_init_and_browser_tls(tmp_path, monkeypatch):
    import asyncio
    import sqlite3
    import subprocess
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from backend import serve
    from backend.app import security as app_security

    # 1. Architectural invariant: server_tray.py NEVER launches child server with subprocess.PIPE
    tray_src = (ROOT / 'backend' / 'scripts' / 'server_tray.py').read_text(encoding='utf-8')
    assert 'subprocess.PIPE' not in tray_src

    # 2. Rotating runtime log file creation & rotation + redacted tail
    log_state = tmp_path / 'log-state'
    p1, fh1 = server_tray._open_server_runtime_log(log_state, max_bytes=128)
    fh1.write(b'Authorization: Bearer secret_leak_abcdefghijklmnopqrstuvwxyz0123456789\n' * 4)
    fh1.close()
    assert p1.is_file() and p1.stat().st_size >= 128
    p2, fh2 = server_tray._open_server_runtime_log(log_state, max_bytes=128)
    fh2.write(b'fresh rotated line\n')
    fh2.close()
    assert p2 == p1
    assert (log_state / 'logs' / 'server-runtime.log.1').is_file()
    tail = server_tray._read_redacted_log_tail(log_state / 'logs' / 'server-runtime.log.1')
    assert 'secret_leak_abcdefghijklmnopqrstuvwxyz0123456789' not in tail

    # 3. Clean production init has 0 children & 0 devices (no Demo child), and upgrade preserves real data
    clean_dir = tmp_path / 'clean-prod'
    info = setup_server.ensure_household_server(
        state_dir=clean_dir,
        hosts=['localhost', '127.0.0.1', '192.168.64.3'],
        port=8008,
        password_provider=lambda: 'CleanProdPass#2026',
    )
    with sqlite3.connect(clean_dir / 'ogk.db') as con:
        assert con.execute('SELECT COUNT(*) FROM v1_accounts').fetchone()[0] == 1
        assert con.execute('SELECT COUNT(*) FROM v1_children').fetchone()[0] == 0
        assert con.execute('SELECT COUNT(*) FROM v1_devices').fetchone()[0] == 0
        # Add a real child row and verify re-running setup (upgrade) preserves it untouched.
        parent_id = con.execute('SELECT id FROM v1_accounts LIMIT 1').fetchone()[0]
        con.execute(
            "INSERT INTO v1_children (id, parent_id, name) VALUES (?, ?, ?)",
            ('11111111-1111-4111-8111-111111111111', parent_id, 'real-encrypted-child'),
        )
        con.commit()

    setup_server.ensure_household_server(
        state_dir=clean_dir,
        hosts=['localhost', '127.0.0.1', '192.168.64.3'],
        port=8008,
        password_provider=lambda: (_ for _ in ()).throw(AssertionError('Must not prompt on upgrade')),
    )
    with sqlite3.connect(clean_dir / 'ogk.db') as con:
        rows = con.execute('SELECT id FROM v1_children').fetchall()
        assert rows == [('11111111-1111-4111-8111-111111111111',)]

    # 4. Genuine application-level health check distinguishes unresponsive hung listener from healthy server
    cert_path = Path(info['cert_path'])
    key_path = Path(info['key_path'])
    hung_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    hung_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    hung_sock.bind(('127.0.0.1', 0))
    hung_sock.listen(5)
    hung_port = hung_sock.getsockname()[1]
    try:
        # TCP accepts in kernel backlog, but nobody reads TLS ClientHello -> must fail honestly!
        ok, detail = server_tray.probe_server_health(hung_port, cert_path, timeout_seconds=0.6)
        assert ok is False
        assert detail
    finally:
        hung_sock.close()

    # ManagedServerProcess.check_health() marks live PID unresponsive when probe fails, healthy when it passes
    mgr = server_tray.ManagedServerProcess(state_dir=clean_dir, port=8008)
    mgr.info = info
    mgr._proc = SimpleNamespace(poll=lambda: None)
    unresp = mgr.check_health(probe_fn=lambda *a, **kw: (False, 'timed out'))
    assert unresp['state'] == 'unresponsive'
    assert mgr.status_label() == 'unresponsive'
    assert mgr.is_running() is True and mgr.is_healthy() is False

    healthy = mgr.check_health(probe_fn=lambda *a, **kw: (True, 'HTTP 200 ok'))
    assert healthy['state'] == 'healthy'
    assert mgr.status_label() == 'healthy'
    assert mgr.is_healthy() is True
    mgr._proc = None

    # 5. TLSConfig selects SelectorEventLoop on Windows and disables ANSI colors / keeps bounded keep-alive
    cfg = serve.configuration(cert_path, key_path, port=8008)
    assert cfg.use_colors is False
    assert cfg.timeout_keep_alive == 15
    monkeypatch.setattr(serve.sys, 'platform', 'win32')
    assert cfg.get_loop_factory() is asyncio.SelectorEventLoop

    # 6. RFC 5280 browser-compliant certificate extensions & thumbprint trust verification
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    cn = cert.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)[0].value
    assert cn == 'OpenGuard Kids Family Server'
    ku = cert.extensions.get_extension_for_oid(x509.ExtensionOID.KEY_USAGE).value
    assert ku.digital_signature is True and ku.key_cert_sign is True
    eku = cert.extensions.get_extension_for_oid(x509.ExtensionOID.EXTENDED_KEY_USAGE).value
    assert x509.oid.ExtendedKeyUsageOID.SERVER_AUTH in eku
    assert cert.extensions.get_extension_for_oid(x509.ExtensionOID.SUBJECT_KEY_IDENTIFIER) is not None
    assert cert.extensions.get_extension_for_oid(x509.ExtensionOID.AUTHORITY_KEY_IDENTIFIER) is not None

    sha1_hex = cert.fingerprint(hashes.SHA1()).hex()
    assert server_preflight.check_server_cert_trusted_windows(
        cert_path,
        run_cmd=lambda cmd, **kw: SimpleNamespace(returncode=0, stdout=f'Cert Hash(sha1): {sha1_hex}\n', stderr=''),
        is_windows_override=True,
    ) == 'trusted'
    assert server_preflight.check_server_cert_trusted_windows(
        cert_path,
        run_cmd=lambda cmd, **kw: SimpleNamespace(returncode=1, stdout='', stderr='not found'),
        is_windows_override=True,
    ) == 'not_trusted'
    with pytest.raises(RuntimeError, match='90 giây'):
        server_preflight.install_server_cert_current_user_windows(
            cert_path,
            explicit_consent=True,
            run_cmd=lambda cmd, **kw: (_ for _ in ()).throw(subprocess.TimeoutExpired(cmd, 90)),
            is_windows_override=True,
        )

    # 7. Public network profile surfaces actionable Vietnamese guidance without opening Public firewall
    rep_pub = server_preflight.run_server_preflight(
        state_dir=clean_dir,
        port=8008,
        port_checker=lambda p: server_preflight.PortCheckResult(p, True, 'ok'),
        udp_checker=lambda p: True,
        adapter_provider=lambda: [server_preflight.NetworkAdapterInfo('Ethernet', '192.168.64.3', False)],
        firewall_checker=lambda p: 'allowed',
        public_network_checker=lambda: True,
    )
    assert any('Public' in w and 'Private' in w for w in rep_pub.warnings)

    # 8. core_provisioned() cache resets cleanly & HEAD /parent/ returns 200 on provisioned v1 server
    from fastapi.testclient import TestClient
    from backend.app.main import app as main_app
    monkeypatch.setattr(app_security, 'core_provisioned', lambda: True)
    with TestClient(main_app) as tc:
        r_head = tc.head('/parent/')
        assert r_head.status_code == 200, f'probe_server_health target HEAD /parent/ returned {r_head.status_code}'
    app_security.reset_core_provisioned_cache()
    assert app_security._CORE_PROVISIONED_CACHE_KEY is None

    # 9. Windows psutil.net_if_addrs() broadcast=None fallback derives subnet broadcast (e.g. 192.168.64.255)
    import psutil
    from shared import lan_discovery_v1
    monkeypatch.setattr(
        psutil,
        'net_if_addrs',
        lambda: {
            'Ethernet': [SimpleNamespace(family=socket.AF_INET, address='192.168.64.2', netmask='255.255.255.0', broadcast=None)],
            'Loopback': [SimpleNamespace(family=socket.AF_INET, address='127.0.0.1', netmask='255.0.0.0', broadcast=None)],
        },
    )
    bcast_targets = lan_discovery_v1._default_broadcast_targets(8890)
    assert ('192.168.64.255', 8890) in bcast_targets
    assert ('127.255.255.255', 8890) not in bcast_targets


def test_phase8b1_cert_fingerprints_and_windows_sha1_helpers(tmp_path):
    """Phase 8B.1 regression: server and agent certificate helpers produce matching
    colon-separated SHA-256 and Windows-grouped SHA-1 thumbprints from public PEMs."""
    from agent import setup_wizard
    from backend.scripts import lab_tls

    tls_dir = tmp_path / 'tls'
    lab_tls.generate(tls_dir, ['localhost', '127.0.0.1', '192.168.64.3'])
    cert_path = tls_dir / 'cert.pem'

    fps = server_preflight.read_cert_fingerprints(cert_path)
    assert len(fps['sha256_colon']) == 95  # 32 bytes hex with colons
    assert len(fps['sha1_colon']) == 59    # 20 bytes hex with colons
    assert len(fps['sha1_grouped'].split(' ')) == 5  # 5 groups of 8 uppercase hex chars
    assert fps['sha1_grouped'] == setup_wizard.read_ca_windows_sha1(cert_path)

    # Missing cert fails closed to empty strings without raising
    empty = server_preflight.read_cert_fingerprints(tmp_path / 'missing.pem')
    assert empty == {'sha256_colon': '', 'sha1_colon': '', 'sha1_grouped': ''}
    assert setup_wizard.read_ca_windows_sha1(tmp_path / 'missing.pem') == ''

