"""Automated verification for Phase 2 guided setup, trust verification, and safe installer invariants."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from agent import setup_wizard
from backend.scripts import setup_server
from shared.contracts.policy import Policy, sign_policy

ROOT = Path(__file__).resolve().parents[2]


def test_setup_server_provisions_distinct_keys_public_only_trust_and_preserves_existing_db(tmp_path):
    state_dir = tmp_path / 'ogk-server'
    pw = 'HouseholdSecret#2026'
    info1 = setup_server.ensure_household_server(
        state_dir=state_dir,
        hosts=['localhost', '127.0.0.1', '192.168.1.50'],
        port=8008,
        password_provider=lambda: pw,
    )
    assert info1['created_new'] is True
    assert info1['lan_ip'] == '192.168.1.50'
    assert len(info1['certificate_sha256']) == 64
    assert info1['certificate_fingerprint'].count(':') == 31
    assert info1['signing_key_ids'] == ['sign-v1']

    secrets_path = state_dir / 'secrets.json'
    secrets_cfg = json.loads(secrets_path.read_text(encoding='utf-8'))
    assert secrets_cfg['MMT_DATA_KEY'] != secrets_cfg['MMT_SIGNING_KEY']
    if os.name != 'nt':
        assert (secrets_path.stat().st_mode & 0o777) == 0o600

    # public-trust/ must contain ONLY public material, never private keys or passwords.
    public_dir = Path(info1['public_trust_dir'])
    public_files = sorted(p.name for p in public_dir.iterdir())
    assert public_files == ['VERIFICATION.txt', 'cert.pem', 'trust.json']
    combined_public = '\n'.join(p.read_text(encoding='utf-8') for p in public_dir.iterdir())
    assert secrets_cfg['MMT_DATA_KEY'] not in combined_public
    assert secrets_cfg['MMT_SIGNING_KEY'] not in combined_public
    assert pw not in combined_public
    assert 'PRIVATE KEY' not in combined_public
    assert info1['certificate_fingerprint'] in (public_dir / 'VERIFICATION.txt').read_text(encoding='utf-8')

    # Second run reuses existing keys, cert, and database without ever prompting/resetting.
    def fail_if_prompted():
        raise AssertionError('Should not re-seed or prompt on existing installation')

    info2 = setup_server.ensure_household_server(
        state_dir=state_dir,
        hosts=['localhost', '127.0.0.1', '192.168.1.50'],
        port=8008,
        password_provider=fail_if_prompted,
    )
    assert info2['created_new'] is False
    assert info2['certificate_sha256'] == info1['certificate_sha256']
    assert json.loads(secrets_path.read_text(encoding='utf-8')) == secrets_cfg

    # Refuses to generate new keys if an existing database has lost secrets.json.
    secrets_path.unlink()
    with pytest.raises(FileExistsError, match='refusing to generate replacement keys'):
        setup_server.ensure_household_server(state_dir=state_dir, password_provider=fail_if_prompted)


def test_setup_wizard_verifies_cert_pin_match_and_blocks_enrollment_without_explicit_confirmation(tmp_path):
    state_dir = tmp_path / 'server'
    info = setup_server.ensure_household_server(
        state_dir=state_dir,
        hosts=['localhost', '127.0.0.1', '192.168.50.10'],
        port=8008,
        password_provider=lambda: 'StrongParentPass2026',
    )
    public_dir = Path(info['public_trust_dir'])
    ca_path, trust_path = setup_wizard.resolve_trust_folder(public_dir)
    summary = setup_wizard.inspect_trust_material(ca_path, trust_path)
    assert summary.certificate_sha256 == info['certificate_sha256']
    assert summary.certificate_fingerprint == info['certificate_fingerprint']
    assert setup_wizard.suggested_server_url(summary) == 'https://192.168.50.10:8008/api/v1'

    # Tampered trust.json with wrong SPKI pin is rejected before enrollment.
    bad_trust = tmp_path / 'bad-trust.json'
    raw = json.loads(trust_path.read_text(encoding='utf-8'))
    raw['tls_pins'] = ['sha256/' + 'A' * 43 + '=']
    bad_trust.write_text(json.dumps(raw), encoding='utf-8')
    with pytest.raises(ValueError, match='does not match any tls_pins'):
        setup_wizard.inspect_trust_material(ca_path, bad_trust)

    # Enrollment fails closed without explicit admin consent or out-of-band fingerprint confirmation.
    transport_called = []

    def fail_transport(*args, **kwargs):
        transport_called.append(True)
        raise AssertionError('Transport must not be contacted before parent confirmation')

    agent_dir = tmp_path / 'agent-data'
    with pytest.raises(PermissionError, match='Administrator consent'):
        setup_wizard.run_guided_enrollment(
            server_url='https://192.168.50.10:8008/api/v1',
            ca_file=ca_path,
            trust_bundle=trust_path,
            code='ABCD1234',
            dns_upstream='192.168.50.1',
            interface_indexes=[12],
            data_dir=agent_dir,
            consent_confirmed=False,
            fingerprint_confirmed=True,
            transport_factory=fail_transport,
        )
    with pytest.raises(PermissionError, match='verify the server certificate'):
        setup_wizard.run_guided_enrollment(
            server_url='https://192.168.50.10:8008/api/v1',
            ca_file=ca_path,
            trust_bundle=trust_path,
            code='ABCD1234',
            dns_upstream='192.168.50.1',
            interface_indexes=[12],
            data_dir=agent_dir,
            consent_confirmed=True,
            fingerprint_confirmed=False,
            transport_factory=fail_transport,
        )
    assert transport_called == []

    # With explicit consent + fingerprint confirmation, enrollment stages service.json & bootstrap.json
    # without creating LocalSystem DPAPI cache.key or agent.sqlite3.
    import base64
    secrets_cfg = json.loads((state_dir / 'secrets.json').read_text(encoding='utf-8'))
    signing_priv = Ed25519PrivateKey.from_private_bytes(base64.b64decode(secrets_cfg['MMT_SIGNING_KEY']))
    parent_id, child_id, device_id = uuid4(), uuid4(), uuid4()
    now = datetime.now(timezone.utc)
    from agent.domain_filter import defaults_6_11
    policy = Policy(
        policy_id=uuid4(),
        parent_id=parent_id,
        child_id=child_id,
        device_id=device_id,
        policy_version=1,
        key_id='sign-v1',
        issued_at=now,
        expires_at=now + timedelta(days=7),
        timezone='Asia/Ho_Chi_Minh',
        daily_quotas={'weekday_seconds': 5400, 'weekend_seconds': 7200},
        weekly_schedule='1' * 336,
        category_rules=defaults_6_11(),
        nt6_allowlist={'school_portals': ['moet.gov.vn']},
        safesearch=[
            {'provider': 'google', 'query_domains': ['google.com', 'www.google.com'], 'cname': 'forcesafesearch.google.com'},
            {'provider': 'bing', 'query_domains': ['bing.com', 'www.bing.com'], 'cname': 'strict.bing.com'},
        ],
    )
    envelope = sign_policy(policy, signing_priv).model_dump(mode='json')

    class FakeTransport:
        async def request(self, method, path, token=None, json=None):
            if (method, path) == ('POST', 'enroll'):
                return {
                    'device_id': str(device_id),
                    'child_id': str(child_id),
                    'access_token': 'a' * 40,
                    'refresh_token': 'r' * 40,
                }
            if (method, path) == ('GET', 'policy'):
                return envelope
            if (method, path) == ('GET', 'agent/status'):
                return {'device_id': str(device_id), 'child_id': str(child_id), 'server_time': now.isoformat()}
            raise AssertionError(f'Unexpected {method} {path}')

        async def close(self):
            return None

    result = setup_wizard.run_guided_enrollment(
        server_url='https://192.168.50.10:8008/api/v1',
        ca_file=ca_path,
        trust_bundle=trust_path,
        code='ABCD1234',
        dns_upstream='192.168.50.1',
        interface_indexes=[12],
        data_dir=agent_dir,
        consent_confirmed=True,
        fingerprint_confirmed=True,
        entered_prefix=summary.certificate_sha256[:12],
        transport_factory=lambda *a, **kw: FakeTransport(),
    )
    assert result['device_id'] == str(device_id)
    assert result['policy_version'] == 1
    assert (agent_dir / 'service.json').is_file()
    assert (agent_dir / 'bootstrap.json').is_file()
    assert not (agent_dir / 'cache.key').exists()
    assert not (agent_dir / 'agent.sqlite3').exists()


def test_verify_and_cleanup_bootstrap_removes_bootstrap_only_after_localsystem_creates_cache(tmp_path, monkeypatch):
    import sqlite3

    boot = tmp_path / 'bootstrap.json'
    boot.write_text('{}', encoding='utf-8')
    # Before cache.key + provisioned agent.sqlite3 exist, bootstrap.json must remain intact.
    assert setup_wizard.verify_and_cleanup_bootstrap(tmp_path, boot, timeout_seconds=0.05, poll_interval=0.01) is False
    assert boot.is_file()

    (tmp_path / 'cache.key').write_bytes(b'dpapi-wrapped')
    assert setup_wizard.verify_and_cleanup_bootstrap(tmp_path, boot, timeout_seconds=0.05, poll_interval=0.01) is False
    assert boot.is_file()

    # AMD64-M1-001 regression: an empty/unprovisioned agent.sqlite3 created by LocalCache.__init__
    # BEFORE service_cli.provision() commits MUST NOT cause bootstrap.json to be deleted early.
    db_path = tmp_path / 'agent.sqlite3'
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('CREATE TABLE state (key TEXT PRIMARY KEY, value BLOB NOT NULL)')
        conn.commit()
        assert setup_wizard.verify_and_cleanup_bootstrap(tmp_path, boot, timeout_seconds=0.05, poll_interval=0.01) is False
        assert boot.is_file()

        # Partial state (missing clock/counter/tokens) must still preserve bootstrap.json.
        conn.execute("INSERT INTO state VALUES ('policy', X'01')")
        conn.commit()
        assert setup_wizard.verify_and_cleanup_bootstrap(tmp_path, boot, timeout_seconds=0.05, poll_interval=0.01) is False
        assert boot.is_file()

        # Once LocalSystem commits policy, tokens, counter, and clock, cleanup succeeds safely.
        for key in ('tokens', 'counter', 'clock'):
            conn.execute('INSERT INTO state VALUES (?, ?)', (key, b'sealed'))
        conn.commit()
    finally:
        conn.close()

    assert setup_wizard.verify_and_cleanup_bootstrap(tmp_path, boot, timeout_seconds=0.2, poll_interval=0.01) is True
    assert not boot.exists()

    # Concurrent LocalCache WAL race check: polling thread must NOT delete bootstrap.json
    # while LocalCache has created cache.key + agent.sqlite3 but provision() has not committed yet.
    import base64
    import threading
    import time
    from agent.local_cache import LocalCache
    from agent.service_cli import DevelopmentProtection

    race_dir = tmp_path / 'race'
    race_dir.mkdir()
    race_boot = race_dir / 'bootstrap.json'
    race_boot.write_text('{"tokens":{"access_token":"x"}}', encoding='utf-8')
    monkeypatch.setenv('OGK_DEVELOPMENT_KEY', base64.b64encode(b'r' * 32).decode())
    cache = LocalCache(race_dir, DevelopmentProtection(race_dir))
    results = []
    poller = threading.Thread(
        target=lambda: results.append(
            setup_wizard.verify_and_cleanup_bootstrap(race_dir, race_boot, timeout_seconds=2.0, poll_interval=0.01)
        )
    )
    poller.start()
    try:
        time.sleep(0.08)
        assert race_boot.is_file(), 'bootstrap.json deleted before LocalSystem committed provisioned state'
        cache.put_many({'tokens': {'ok': 1}, 'policy': {'v': 1}, 'counter': {'u': 0}, 'clock': {'t': 1}})
        poller.join(timeout=2.0)
    finally:
        cache.close()
    assert results == [True]
    assert not race_boot.exists()


def test_bundle_entry_spec_and_guided_installer_script_invariants():
    entry_src = (ROOT / 'agent' / 'bundle_entry.py').read_text(encoding='utf-8')
    assert "'setup'" in entry_src and 'agent.setup_wizard' in entry_src

    spec_src = (ROOT / 'packaging' / 'windows-agent.spec').read_text(encoding='utf-8')
    assert "'agent.setup_wizard'" in spec_src

    installer = (ROOT / 'packaging' / 'install-windows.ps1').read_text(encoding='utf-8')
    for required in (
        'Test-IsAdministrator',
        'Invoke-BundleSelfCheck',
        'SERVICE_STOPPED',
        "Get-Process -Name 'OGK-Agent'",
        'FileShare]::None',
        'servicemanager.pyd',
        'UseVersionedRelease',
        'PrepareRebootOnLock',
        'Set-InstallDirectoryAcls',
        'Set-SafeScmRecovery',
        'failureflag $Name 0',
        'ProgramData',
    ):
        assert required in installer, f'Missing invariant in install-windows.ps1: {required}'
    # Never silently force-kill svchost / EventLog.
    assert 'Stop-Process' not in installer
    assert 'taskkill' not in installer


def test_bundle_check_and_windows_acceptance_harness_invariants():
    from agent import bundle_check

    report = bundle_check.run_checks(check_tk=False, bind_ephemeral=False)
    assert 'agent.setup_wizard' in bundle_check.CORE_MODULES
    assert report['async_dns_ipc']['dns_in_place_reload'] is True
    assert report['async_dns_ipc']['command_skew_guard'] is True
    assert report['async_dns_ipc']['extension_notice_dedup'] is True

    harness = (ROOT / 'packaging' / 'run-windows-acceptance.ps1').read_text(encoding='utf-8')
    for required in (
        'AMD64',
        'ParseFile',
        'dns_udp_connreset_disabled',
        'ProtectedData]::Unprotect',
        'blocked_50',
        'forcesafesearch',
        'strict',
        'tongdai111.vn',
        'backend.scripts.retention',
        'summary.md',
    ):
        assert required in harness, f'Missing invariant in run-windows-acceptance.ps1: {required}'
    # Harness must never reset a live DB or force-kill OS services.
    assert '--confirm-reset' not in harness
    assert 'Stop-Process' not in harness
    # Keep all packaging/*.ps1 scripts pure ASCII so Windows PowerShell 5.1 never misparses UTF-8 without BOM.
    for ps_path in sorted((ROOT / 'packaging').glob('*.ps1')):
        ps_path.read_text(encoding='utf-8').encode('ascii')

    block2 = (ROOT / 'packaging' / 'run-windows-block2.ps1').read_text(encoding='utf-8')
    for required in (
        'RapidAdd15m',
        'Acls',
        'AppBlock',
        'Visibility',
        'ClockTamper',
        'DnsRollback',
        'enrolled_original.exe',
        'dns_filter_reloaded',
        'Read-Host',
        'AsSecureString',
        'ZeroFreeBSTR',
        'summary.md',
    ):
        assert required in block2, f'Missing invariant in run-windows-block2.ps1: {required}'
    assert '--confirm-reset' not in block2


def test_windows_prelogin_error_1008_and_no_console_window_flags(monkeypatch):
    import subprocess as sp
    import sys
    import types
    from agent import dns_settings, service_platform

    # 1. WTSQueryUserToken winerror=1008 (pre-login no user token) maps to RuntimeError so service waits cleanly.
    class FakePyWinError(Exception):
        def __init__(self, winerror, fn, msg):
            super().__init__(winerror, fn, msg)
            self.winerror = winerror

    fake_pywintypes = types.SimpleNamespace(error=FakePyWinError)
    fake_win32ts = types.SimpleNamespace(
        WTSGetActiveConsoleSessionId=lambda: 1,
        WTSQueryUserToken=lambda sid: (_ for _ in ()).throw(FakePyWinError(1008, 'WTSQueryUserToken', 'no token')),
    )
    for name, mod in (
        ('pywintypes', fake_pywintypes),
        ('win32api', types.SimpleNamespace()),
        ('win32con', types.SimpleNamespace(CREATE_UNICODE_ENVIRONMENT=0x400, CREATE_NO_WINDOW=0x08000000)),
        ('win32security', types.SimpleNamespace()),
        ('win32ts', fake_win32ts),
    ):
        monkeypatch.setitem(sys.modules, name, mod)
    with pytest.raises(RuntimeError, match='no interactive session'):
        service_platform.active_session()

    # 2. launch_companion passes CREATE_NO_WINDOW so frozen console=True binary does not spawn a stray CMD window.
    captured_flags = []
    fake_thread = types.SimpleNamespace(Close=lambda: None)
    fake_token = types.SimpleNamespace(Close=lambda: None)
    monkeypatch.setitem(sys.modules, 'win32ts', types.SimpleNamespace(WTSQueryUserToken=lambda sid: fake_token))
    monkeypatch.setitem(sys.modules, 'win32profile', types.SimpleNamespace(CreateEnvironmentBlock=lambda tok, inherit: {}))
    monkeypatch.setitem(sys.modules, 'win32process', types.SimpleNamespace(
        STARTUPINFO=lambda: types.SimpleNamespace(lpDesktop=None),
        CreateProcessAsUser=lambda tok, app, cmd, pa, ta, inh, flags, env, cwd, si: (
            captured_flags.append(flags) or ('proc', fake_thread, 1, 2)
        ),
    ))
    assert service_platform.launch_companion(1, Path('handoff.json'), working_directory=Path('.')) == 'proc'
    assert captured_flags == [0x400 | 0x08000000]

    # 3. WindowsDNSDriver passes CREATE_NO_WINDOW when calling subprocess.run on Windows.
    recorded = []
    monkeypatch.setattr(dns_settings.os, 'name', 'nt')
    monkeypatch.setattr(sp, 'CREATE_NO_WINDOW', 0x08000000, raising=False)
    def fake_subproc_run(args, **kwargs):
        recorded.append(kwargs)
        return types.SimpleNamespace(stdout='ok')
    monkeypatch.setattr(sp, 'run', fake_subproc_run)
    driver = dns_settings.WindowsDNSDriver([12], run=sp.run)
    assert driver.command(['ipconfig.exe', '/flushdns']) == 'ok'
    assert recorded[0].get('creationflags') == 0x08000000


def test_setup_wizard_refuses_unprotected_service_install_sets_safe_scm_recovery_and_persists_ca_file(tmp_path, monkeypatch):
    """F-P0-01 regression: LocalSystem service installation must fail closed outside the
    protected Program Files root, apply NTFS ACLs + clean sc.exe recovery + failureflag 0,
    persist cert.pem inside data_dir so USB/Downloads cleanup cannot break restarts, and
    avoid off-thread Tkinter mutations."""
    import ast
    import base64
    import subprocess as sp

    # 1. Refuse user-writable Downloads path before invoking any subprocess.
    protected_root = tmp_path / 'Program Files' / 'OGK-Agent'
    protected_root.mkdir(parents=True)
    protected_exe = protected_root / 'OGK-Agent.exe'
    protected_exe.write_bytes(b'MZ-protected')

    downloads_exe = tmp_path / 'Users' / 'child' / 'Downloads' / 'OGK-Agent' / 'OGK-Agent.exe'
    downloads_exe.parent.mkdir(parents=True)
    downloads_exe.write_bytes(b'MZ-unprotected')

    calls = []
    monkeypatch.setattr(setup_wizard, '_is_windows', lambda: True)
    monkeypatch.setattr(sp, 'run', lambda cmd, **kw: calls.append((cmd, kw)))

    with pytest.raises(PermissionError, match='Program Files'):
        setup_wizard.install_and_start_windows_service(downloads_exe, protected_root=protected_root)
    assert calls == [], 'No subprocess may run when rejecting an unprotected executable path'

    # 2. Protected install applies ACLs, installs service, sets clean sc.exe failure + failureflag 0, and starts.
    setup_wizard.install_and_start_windows_service(protected_exe, protected_root=protected_root)
    cmds = [c[0] for c in calls]
    assert any(cmd[0].lower() == 'icacls.exe' and 'Users:(OI)(CI)RX' in cmd for cmd in cmds), cmds
    assert [str(protected_exe.resolve()), '--startup', 'auto', 'install'] in cmds
    assert ['sc.exe', 'failure', 'OGKAgentService', 'reset=', '86400', 'actions=', 'restart/5000/restart/15000//0'] in cmds
    assert ('sc.exe', 'failureflag', 'OGKAgentService', '0') in [tuple(c) for c in cmds]
    failureflag_kw = next(kw for cmd, kw in calls if cmd[:2] == ['sc.exe', 'failureflag'])
    assert failureflag_kw.get('check') is True
    assert [str(protected_exe.resolve()), 'start'] in cmds

    # 3. Enrollment copies cert.pem into data_dir/trust/ca.pem so removing transient USB/Downloads copy is safe.
    monkeypatch.setattr(setup_wizard, '_is_windows', lambda: os.name == 'nt')
    state_dir = tmp_path / 'server'
    info = setup_server.ensure_household_server(
        state_dir=state_dir,
        hosts=['localhost', '127.0.0.1', '192.168.50.30'],
        port=8008,
        password_provider=lambda: 'StrongParentPass2026',
    )
    usb_dir = tmp_path / 'usb-public-trust'
    usb_dir.mkdir()
    for fname in ('cert.pem', 'trust.json'):
        (usb_dir / fname).write_bytes((Path(info['public_trust_dir']) / fname).read_bytes())

    secrets_cfg = json.loads((state_dir / 'secrets.json').read_text(encoding='utf-8'))
    signing_priv = Ed25519PrivateKey.from_private_bytes(base64.b64decode(secrets_cfg['MMT_SIGNING_KEY']))
    parent_id, child_id, device_id = uuid4(), uuid4(), uuid4()
    now = datetime.now(timezone.utc)
    from agent.domain_filter import defaults_6_11
    pol = Policy(
        policy_id=uuid4(), parent_id=parent_id, child_id=child_id, device_id=device_id,
        policy_version=1, key_id='sign-v1', issued_at=now, expires_at=now + timedelta(days=7),
        timezone='Asia/Ho_Chi_Minh', daily_quotas={'weekday_seconds': 5400, 'weekend_seconds': 7200},
        weekly_schedule='1' * 336, category_rules=defaults_6_11(),
        nt6_allowlist={'school_portals': ['moet.gov.vn']},
        safesearch=[
            {'provider': 'google', 'query_domains': ['google.com'], 'cname': 'forcesafesearch.google.com'},
            {'provider': 'bing', 'query_domains': ['bing.com'], 'cname': 'strict.bing.com'},
        ],
    )
    envelope = sign_policy(pol, signing_priv).model_dump(mode='json')

    class FakeTransport:
        async def request(self, method, path, token=None, json=None):
            if (method, path) == ('POST', 'enroll'):
                return {'device_id': str(device_id), 'child_id': str(child_id), 'access_token': 'a' * 40, 'refresh_token': 'r' * 40}
            if (method, path) == ('GET', 'policy'):
                return envelope
            if (method, path) == ('GET', 'agent/status'):
                return {'device_id': str(device_id), 'child_id': str(child_id), 'server_time': now.isoformat()}
            raise AssertionError(f'Unexpected {method} {path}')
        async def close(self):
            return None

    agent_dir = tmp_path / 'agent-data-persist'
    setup_wizard.run_guided_enrollment(
        server_url='https://192.168.50.30:8008/api/v1',
        ca_file=usb_dir / 'cert.pem',
        trust_bundle=usb_dir / 'trust.json',
        code='ABCD1234',
        dns_upstream='192.168.50.1',
        interface_indexes=[12],
        data_dir=agent_dir,
        consent_confirmed=True,
        fingerprint_confirmed=True,
        transport_factory=lambda *a, **kw: FakeTransport(),
    )
    cfg = json.loads((agent_dir / 'service.json').read_text(encoding='utf-8'))
    ca_saved = Path(cfg['ca_file']).resolve()
    assert agent_dir.resolve() in ca_saved.parents, f'ca_file must persist inside data_dir, got {ca_saved}'
    # Delete transient USB copy; persisted CA file must remain intact.
    (usb_dir / 'cert.pem').unlink()
    assert ca_saved.is_file() and 'BEGIN CERTIFICATE' in ca_saved.read_text(encoding='utf-8')

    # 4. Static AST guard: worker() inside launch_tk_wizard must not call Tk var .get()/.set() directly off main thread.
    wizard_src = (ROOT / 'agent' / 'setup_wizard.py').read_text(encoding='utf-8')
    tree = ast.parse(wizard_src)
    worker_fn = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == 'worker':
            worker_fn = node
            break
    assert worker_fn is not None
    for call in ast.walk(worker_fn):
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name):
            if call.func.value.id.endswith('_var') and call.func.attr in {'get', 'set'}:
                # Only allowed inside root.after(0, lambda: ...)
                raise AssertionError(f'Direct off-thread Tk variable call in worker(): {call.func.value.id}.{call.func.attr}()')


def test_kids_package_and_caidat_launcher_enforce_protected_install_and_single_wizard():
    """F-P0-01 + F-P1-08 regression: OGK-Agent-Windows.zip bundles the protected installer,
    /kids/ directs parents to CaiDat_MayCon.bat, CaiDat_MayCon.bat resets CWD & avoids
    double-launching setup, and install-windows.ps1 resolves relative Source safely."""
    build_ps1 = (ROOT / 'packaging' / 'build-windows.ps1').read_text(encoding='utf-8')
    assert 'install-windows.ps1' in build_ps1 and 'CaiDat_MayCon.bat' in build_ps1

    kids_src = (ROOT / 'backend' / 'app' / 'kids_app.py').read_text(encoding='utf-8')
    assert 'CaiDat_MayCon.bat' in kids_src
    assert 'Program Files' in kids_src

    bat = (ROOT / 'packaging' / 'CaiDat_MayCon.bat').read_text(encoding='ascii')
    assert 'cd /d' in bat.lower()
    assert '-Source' in bat
    assert '-SkipWizard' in bat

    install_ps1 = (ROOT / 'packaging' / 'install-windows.ps1').read_text(encoding='ascii')
    assert 'restart/5000/restart/15000//0' in install_ps1
    assert 'IsPathRooted' in install_ps1


def test_serve_skips_legacy_password_prompt_when_v1_db_provisioned_and_prompts_when_unprovisioned(tmp_path, monkeypatch):
    """F-P1-09 regression: backend.serve must not block on legacy MMT_PARENT_PASSWORD getpass
    when launching against an already-provisioned v1 database, while preserving prompt behavior
    for unprovisioned legacy startups."""
    import getpass
    import uvicorn
    from backend import serve

    state_dir = tmp_path / 'ogk-server'
    info = setup_server.ensure_household_server(
        state_dir=state_dir,
        hosts=['localhost', '127.0.0.1', '192.168.1.50'],
        port=8443,
        password_provider=lambda: 'HouseholdSecret#2026',
    )

    monkeypatch.delenv('MMT_PARENT_PASSWORD', raising=False)
    monkeypatch.setenv('MMT_DB_PATH', info['db_path'])

    started = []
    monkeypatch.setattr(uvicorn.Server, 'run', lambda self: started.append(self.config.port))

    def fail_prompt(_prompt=''):
        raise AssertionError('backend.serve must not prompt for legacy password on a provisioned v1 DB')

    monkeypatch.setattr(getpass, 'getpass', fail_prompt)
    serve.main(['--cert', info['cert_path'], '--key', info['key_path'], '--port', '8443'])
    assert started == [8443]
    assert 'MMT_PARENT_PASSWORD' not in os.environ

    # Unprovisioned DB still prompts when MMT_PARENT_PASSWORD is unset.
    monkeypatch.setenv('MMT_DB_PATH', str(tmp_path / 'nonexistent.db'))
    prompted = []
    monkeypatch.setattr(getpass, 'getpass', lambda _p='': (prompted.append(True), 'LegacySecret#2026')[1])
    serve.main(['--cert', info['cert_path'], '--key', info['key_path'], '--port', '8444'])
    assert prompted == [True]
    assert started == [8443, 8444]


def test_setup_server_detects_dhcp_lan_ip_san_mismatch_and_warns_visibly(tmp_path):
    """F-P1-09 regression: reusing an existing TLS cert after DHCP changes the LAN IP must
    surface san_mismatch explicitly instead of silently advertising an uncertified HTTPS URL."""
    state_dir = tmp_path / 'ogk-dhcp'
    info1 = setup_server.ensure_household_server(
        state_dir=state_dir,
        hosts=['localhost', '127.0.0.1', '192.168.1.50'],
        port=8008,
        password_provider=lambda: 'HouseholdSecret#2026',
    )
    assert info1['san_mismatch'] == []
    assert '192.168.1.50' in info1['san_hosts']

    # Simulate DHCP lease changing host IP to 192.168.1.99 on restart.
    info2 = setup_server.ensure_household_server(
        state_dir=state_dir,
        hosts=['localhost', '127.0.0.1', '192.168.1.99'],
        port=8008,
        password_provider=lambda: (_ for _ in ()).throw(AssertionError('should not prompt')),
    )
    assert info2['certificate_sha256'] == info1['certificate_sha256']
    assert info2['san_mismatch'] == ['192.168.1.99']
    assert info2['lan_ip'] == '192.168.1.50'  # Certified SAN host preserved for valid HTTPS URLs
    verification_text = (Path(info2['public_trust_dir']) / 'VERIFICATION.txt').read_text(encoding='utf-8')
    assert '192.168.1.50' in verification_text
    assert '192.168.1.99' in verification_text
    assert 'WARNING' in verification_text


def test_windows_acceptance_scripts_have_no_duplicate_helpers_exit_nonzero_on_fail_and_stay_ascii():
    """F-P2-13 regression: acceptance scripts must remain pure ASCII, define helpers once,
    exit non-zero whenever FAIL > 0, and avoid silently overwriting existing child passwords."""
    acc_raw = (ROOT / 'packaging' / 'run-windows-acceptance.ps1').read_bytes()
    b2_raw = (ROOT / 'packaging' / 'run-windows-block2.ps1').read_bytes()
    assert all(b < 128 for b in acc_raw), 'run-windows-acceptance.ps1 must be pure ASCII'
    assert all(b < 128 for b in b2_raw), 'run-windows-block2.ps1 must be pure ASCII'
    acc = acc_raw.decode('ascii')
    b2 = b2_raw.decode('ascii')

    assert acc.count('function Invoke-PythonStdin') == 1, 'Duplicate Invoke-PythonStdin in run-windows-acceptance.ps1'
    assert acc.count('function Invoke-NativeCaptured') == 1, 'Duplicate Invoke-NativeCaptured in run-windows-acceptance.ps1'
    assert 'exit 1' in acc, 'run-windows-acceptance.ps1 must exit non-zero on FAIL'
    assert 'exit 1' in b2, 'run-windows-block2.ps1 must exit non-zero on FAIL'
    assert 'AllowResetExistingChildPassword' in b2, 'run-windows-block2.ps1 must guard existing child account password reset'


def test_initialize_backend_on_provisioned_v1_skips_legacy_discovery_without_name_error(monkeypatch):
    """Regression: initialize_backend() must evaluate MMT_ENABLE_LEGACY_DISCOVERY cleanly when v1 is provisioned."""
    import sys
    import types
    from backend.app import bootstrap

    monkeypatch.delenv('MMT_ENABLE_LEGACY_DISCOVERY', raising=False)
    monkeypatch.setattr(bootstrap.models.Base.metadata, 'create_all', lambda bind: None)
    monkeypatch.setattr(bootstrap, 'auto_migrate_db', lambda: None)
    monkeypatch.setattr(bootstrap.security, 'core_provisioned', lambda: True)
    called = []
    monkeypatch.setitem(sys.modules, 'lan_discovery', types.SimpleNamespace(
        start_discovery_responder=lambda http_port=8008: called.append(http_port),
    ))

    bootstrap.initialize_backend()
    assert called == []

    monkeypatch.setenv('MMT_ENABLE_LEGACY_DISCOVERY', '1')
    bootstrap.initialize_backend()
    assert called == [8008]




