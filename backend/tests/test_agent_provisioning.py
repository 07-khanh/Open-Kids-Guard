"""Regressions for frozen/source service_cli launch and admin enrollment staging."""
import asyncio
import base64
import json
import os
import stat
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import httpx
import pytest
from cryptography.hazmat.primitives import serialization

from agent import bundle_entry, enroll as enroll_mod, service_cli
from agent.local_cache import LocalCache
from agent.secure_transport import PinMismatch, SecureTransport
from agent.service_cli import DevelopmentProtection, companion_interpreter, companion_working_directory
from agent.trusted_clock import TrustedClock
from app.crypto import signing_key
from app.main import app as main_app
from backend.scripts.lab_tls import generate as generate_tls
from backend.serve import TLSConfig
from shared.contracts.policy import PolicyVerificationError
from test_server_core import server, login, publish, policy_data


ROOT = Path(__file__).resolve().parents[2]


def _public_trust(tls_dir: Path) -> tuple[Path, Path]:
    trust = generate_tls(tls_dir, ['127.0.0.1', 'localhost'])
    pub = base64.b64encode(
        signing_key('sign-v1').public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
    ).decode()
    trust['signing_keys'] = {'sign-v1': pub}
    bundle_path = tls_dir / 'trust.json'
    bundle_path.write_text(json.dumps(trust, indent=2), encoding='utf-8')
    return tls_dir / 'cert.pem', bundle_path


class _MountedTransport:
    """Routes SecureTransport-like requests directly to the mounted FastAPI app."""
    def __init__(self, server_url, *, cafile, pins, hooks=None):
        self.base = server_url.rstrip('/') + '/'
        self.hooks = hooks or {}
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main_app),
            base_url=self.base,
        )

    async def request(self, method, path, *, token=None, json=None):
        if hook := self.hooks.get((method, path)):
            hook()
        headers = {'Authorization': 'Bearer ' + token} if token else {}
        response = await self.client.request(method, path, headers=headers, json=json)
        response.raise_for_status()
        return None if response.status_code == 204 else response.json()

    async def close(self):
        await self.client.aclose()


def test_companion_interpreter_optional_when_frozen_and_required_for_source(tmp_path):
    fake_python = tmp_path / 'python.exe'
    fake_python.write_bytes(b'stub')

    # Frozen build does not require python_executable and ignores it when absent or present.
    assert companion_interpreter({}, frozen=True) is None
    assert companion_interpreter({'python_executable': ''}, frozen=True) is None
    assert companion_interpreter({'python_executable': str(tmp_path / 'missing.exe')}, frozen=True) is None
    assert companion_working_directory(frozen=True) == Path(sys.executable).resolve().parent

    # Source launches require an existing python_executable with clear errors.
    with pytest.raises(ValueError, match='python_executable is required'):
        companion_interpreter({}, frozen=False)
    with pytest.raises(ValueError, match='python_executable is required'):
        companion_interpreter({'python_executable': '   '}, frozen=False)
    with pytest.raises(FileNotFoundError, match='Configured python_executable not found'):
        companion_interpreter({'python_executable': str(tmp_path / 'missing.exe')}, frozen=False)
    assert companion_interpreter({'python_executable': str(fake_python)}, frozen=False) == str(fake_python)
    assert companion_working_directory(frozen=False) == ROOT


@pytest.mark.parametrize('frozen,with_interpreter', [(True, False), (False, False), (False, True)])
def test_service_cli_native_run_handles_frozen_and_source_interpreter(tmp_path, monkeypatch, frozen, with_interpreter):
    monkeypatch.setenv('MMT_DATA_KEY', base64.b64encode(b'd' * 32).decode())
    monkeypatch.setenv('MMT_SIGNING_KEY', base64.b64encode(b's' * 32).decode())
    monkeypatch.setenv('MMT_SIGNING_KEY_ID', 'sign-v1')
    monkeypatch.setenv('OGK_DEVELOPMENT_KEY', base64.b64encode(b'k' * 32).decode())

    ca_file, bundle_path = _public_trust(tmp_path / 'tls')
    trust = json.loads(bundle_path.read_text(encoding='utf-8'))
    fake_python = tmp_path / 'python.exe'
    fake_python.write_bytes(b'stub')

    data_dir = tmp_path / 'data'
    cache = LocalCache(data_dir, DevelopmentProtection(data_dir))
    cache.put('policy', {'policy': {}, 'signature': 'x'})  # skip bootstrap provisioning in this launch test
    cache.close()

    config = {
        'server_url': 'https://127.0.0.1:8008/api/v1',
        'ca_file': str(ca_file),
        'tls_pins': trust['tls_pins'],
        'signing_keys': trust['signing_keys'],
        'identity': {
            'parent_id': '00000000-0000-4000-8000-000000000001',
            'child_id': '00000000-0000-4000-8000-000000000002',
            'device_id': '00000000-0000-4000-8000-000000000003',
        },
        'dns_upstream': '192.168.1.1',
        'interface_indexes': [12],
        'provision_file': str(data_dir / 'bootstrap.json'),
    }
    if with_interpreter:
        config['python_executable'] = str(fake_python)
    config_path = data_dir / 'service.json'
    config_path.write_text(json.dumps(config), encoding='utf-8')

    launched = []
    session_called = []

    class FakeHandoff:
        def __init__(self, directory, session):
            self.path = Path(directory) / 'session.json'
        def pickup(self):
            pass
        def close(self):
            pass

    class FakeService:
        def __init__(self, **kwargs):
            self.stop_event = asyncio.Event()
        async def run(self):
            return None

    class FakeProcess:
        def __init__(self):
            self.closed = False
        def Close(self):
            self.closed = True

    stopped = []
    created_processes = []

    def fake_launch(sid, handoff, **kw):
        launched.append(kw)
        proc = FakeProcess()
        created_processes.append(proc)
        return proc

    def fake_stop(proc):
        stopped.append(proc)
        proc.Close()

    monkeypatch.setattr(service_cli, '_is_windows', lambda: True)
    monkeypatch.setattr(service_cli, '_is_frozen', lambda: frozen)
    monkeypatch.setattr(service_cli, 'WindowsProtectedFiles', lambda d: DevelopmentProtection(d))
    monkeypatch.setattr(service_cli, 'boot_clock', lambda: (lambda: 0.0, 'boot-1'))
    monkeypatch.setattr(service_cli, 'active_session', lambda: (session_called.append(True) or (1, 'S-1-5-21-1')))
    monkeypatch.setattr(service_cli, 'session_shell_ready', lambda _sid: True)
    monkeypatch.setattr(service_cli, 'WindowsHandoff', FakeHandoff)
    monkeypatch.setattr(service_cli, 'WindowsProcesses', lambda sid: (lambda: []))
    monkeypatch.setattr(service_cli, 'WindowsDNSDriver', lambda idxs: SimpleNamespace())
    monkeypatch.setattr(service_cli, 'SettingsTransaction', lambda driver, journal: SimpleNamespace())
    monkeypatch.setattr(service_cli, 'AgentService', FakeService)
    monkeypatch.setattr(service_cli, 'launch_companion', fake_launch)
    monkeypatch.setattr(service_cli, 'stop_companion', fake_stop)

    if not frozen and not with_interpreter:
        with pytest.raises(ValueError, match='python_executable is required'):
            asyncio.run(service_cli.run(config_path, directory=data_dir, diagnostic=False, service_mode=True))
        assert not session_called
        assert not launched
        assert not stopped
    else:
        asyncio.run(service_cli.run(config_path, directory=data_dir, diagnostic=False, service_mode=True))
        assert len(launched) == 1
        assert stopped == created_processes and created_processes[0].closed
        assert not getattr(sys, 'frozen', False)
        expected_interp = None if frozen else str(fake_python)
        expected_cwd = Path(sys.executable).resolve().parent if frozen else ROOT
        assert launched[0]['python_executable'] == expected_interp
        assert launched[0]['working_directory'] == expected_cwd


def test_enroll_helper_stages_protected_files_waits_for_policy_and_provisions_cache(
    server, tmp_path, monkeypatch, capsys
):
    client, sessions, ids = server
    parent_headers = login(client)
    ca_file, bundle_path = _public_trust(tmp_path / 'tls')
    monkeypatch.setenv('OGK_DEVELOPMENT_KEY', base64.b64encode(b'k' * 32).decode())

    code = client.post(f'/api/v1/children/{ids["child"]}/pairing', headers=parent_headers).json()['code']
    data_dir = tmp_path / 'programdata'
    bootstrap_path = tmp_path / 'private' / 'bootstrap.json'

    policy_polls = [0]
    def publish_on_second_poll():
        policy_polls[0] += 1
        if policy_polls[0] == 2:
            devices = client.get(f'/api/v1/children/{ids["child"]}/devices').json()
            assert len(devices) == 1
            publish(client, ids, {'device_id': devices[0]['id']}, parent_headers)

    messages = []
    summary = asyncio.run(enroll_mod.enroll(
        server_url='https://testserver/api/v1',
        ca_file=ca_file,
        trust_bundle=bundle_path,
        code=code,
        dns_upstream='192.168.1.1',
        interface_indexes=[12],
        data_dir=data_dir,
        bootstrap_file=bootstrap_path,
        parent_id=ids['parent'],
        fingerprint='LAB-WIN11-01',
        wait_policy_seconds=5.0,
        poll_interval=0.01,
        transport_factory=lambda url, **kw: _MountedTransport(url, **kw, hooks={('GET', 'policy'): publish_on_second_poll}),
        status_output=messages.append,
    ))
    assert policy_polls[0] == 2
    assert summary['parent_id'] == ids['parent']
    assert summary['child_id'] == ids['child']
    assert summary['policy_version'] == 1
    assert summary['key_id'] == 'sign-v1'

    config_path = data_dir / 'service.json'
    assert config_path.is_file() and bootstrap_path.is_file()
    # Enrollment must NOT create LocalCache or DPAPI key files; LocalSystem owns DPAPI provisioning.
    assert not (data_dir / 'agent.sqlite3').exists()
    assert not (data_dir / 'cache.key').exists()

    service_cfg = json.loads(config_path.read_text(encoding='utf-8'))
    bootstrap_cfg = json.loads(bootstrap_path.read_text(encoding='utf-8'))
    assert 'python_executable' not in service_cfg
    assert service_cfg['provision_file'] == str(bootstrap_path.resolve())
    # F-P0-01: enrollment persists a protected copy of cert.pem inside data_dir so
    # service.json never breaks if the external USB/Downloads trust folder is removed.
    persisted_ca = (data_dir / 'trust' / 'ca.pem').resolve()
    assert service_cfg['ca_file'] == str(persisted_ca)
    assert persisted_ca.read_bytes() == ca_file.read_bytes()
    assert service_cfg['identity'] == {
        'parent_id': ids['parent'],
        'child_id': ids['child'],
        'device_id': summary['device_id'],
    }
    if os.name != 'nt':
        assert stat.S_IMODE(data_dir.stat().st_mode) == 0o700
        assert stat.S_IMODE(bootstrap_path.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(config_path.stat().st_mode) == 0o600
        assert stat.S_IMODE(bootstrap_path.stat().st_mode) == 0o600

    # No pairing code, device bearer/refresh token, or private key may appear in summary or output.
    captured = capsys.readouterr()
    visible = json.dumps(summary) + '\n' + '\n'.join(messages) + '\n' + captured.out + '\n' + captured.err
    for secret in (
        code,
        bootstrap_cfg['tokens']['access_token'],
        bootstrap_cfg['tokens']['refresh_token'],
        os.environ['MMT_SIGNING_KEY'],
        os.environ['MMT_DATA_KEY'],
    ):
        assert secret not in visible

    # Staged files must pass the real service_cli.provision() path unchanged.
    from agent.trust import validate_trust
    cache = LocalCache(data_dir, DevelopmentProtection(data_dir))
    try:
        clock = TrustedClock(cache, elapsed=lambda: 0.0, boot_id='boot-1')
        service_cli.provision(cache, clock, service_cfg, validate_trust(service_cfg), Path(service_cfg['provision_file']))
        assert cache.get('tokens')['device_id'] == summary['device_id']
        assert cache.get('policy')['policy']['policy_version'] == 1
    finally:
        cache.close()


@pytest.mark.parametrize('existing_name', ['service.json', 'bootstrap.json', 'agent.sqlite3', 'cache.key'])
def test_enroll_refuses_implicit_replacement_before_network(tmp_path, monkeypatch, existing_name):
    monkeypatch.setenv('MMT_DATA_KEY', base64.b64encode(b'd' * 32).decode())
    monkeypatch.setenv('MMT_SIGNING_KEY', base64.b64encode(b's' * 32).decode())
    monkeypatch.setenv('MMT_SIGNING_KEY_ID', 'sign-v1')
    ca_file, bundle_path = _public_trust(tmp_path / 'tls')
    data_dir = tmp_path / 'data'
    data_dir.mkdir()
    (data_dir / existing_name).write_text('existing', encoding='utf-8')

    def fail_if_called(*args, **kwargs):
        pytest.fail('Network transport must not be constructed when existing state is present')

    with pytest.raises(FileExistsError, match='Refusing implicit replacement'):
        asyncio.run(enroll_mod.enroll(
            server_url='https://127.0.0.1:8008/api/v1',
            ca_file=ca_file,
            trust_bundle=bundle_path,
            code='ABCD2345',
            dns_upstream='192.168.1.1',
            interface_indexes=[12],
            data_dir=data_dir,
            transport_factory=fail_if_called,
        ))


def test_enroll_rejects_wrong_parent_or_tampered_policy_without_writing_files(server, tmp_path):
    client, sessions, ids = server
    parent_headers = login(client)
    ca_file, bundle_path = _public_trust(tmp_path / 'tls')
    code = client.post(f'/api/v1/children/{ids["child"]}/pairing', headers=parent_headers).json()['code']
    data_dir = tmp_path / 'data'

    published = [False]
    def publish_once():
        if not published[0]:
            published[0] = True
            devices = client.get(f'/api/v1/children/{ids["child"]}/devices').json()
            publish(client, ids, {'device_id': devices[0]['id']}, parent_headers)

    with pytest.raises(PolicyVerificationError):
        asyncio.run(enroll_mod.enroll(
            server_url='https://testserver/api/v1',
            ca_file=ca_file,
            trust_bundle=bundle_path,
            code=code,
            dns_upstream='192.168.1.1',
            interface_indexes=[12],
            data_dir=data_dir,
            parent_id=ids['other'],  # wrong expected parent UUID
            wait_policy_seconds=1.0,
            poll_interval=0.01,
            transport_factory=lambda url, **kw: _MountedTransport(url, **kw, hooks={('GET', 'policy'): publish_once}),
        ))
    assert not (data_dir / 'service.json').exists()
    assert not (data_dir / 'bootstrap.json').exists()


def test_enroll_rejects_untrusted_tls_pin_before_sending_pairing_code(tmp_path, monkeypatch):
    monkeypatch.setenv('MMT_DATA_KEY', base64.b64encode(b'd' * 32).decode())
    monkeypatch.setenv('MMT_SIGNING_KEY', base64.b64encode(b's' * 32).decode())
    monkeypatch.setenv('MMT_SIGNING_KEY_ID', 'sign-v1')
    ca_file, bundle_path = _public_trust(tmp_path / 'tls')
    wrong_bundle = tmp_path / 'wrong-trust.json'
    trust = json.loads(bundle_path.read_text(encoding='utf-8'))
    trust['tls_pins'] = ['sha256/' + base64.b64encode(b'x' * 32).decode()]
    wrong_bundle.write_text(json.dumps(trust), encoding='utf-8')

    tls = TLSConfig(lambda s, r, w: None, ssl_certfile=str(ca_file), ssl_keyfile=str(ca_file.parent / 'key.pem'))
    tls.load()

    async def exercise():
        seen = []
        async def handle(reader, writer):
            seen.append(await reader.read(4096))
            writer.close()
            await writer.wait_closed()
        listener = await asyncio.start_server(handle, '127.0.0.1', 0, ssl=tls.ssl)
        port = listener.sockets[0].getsockname()[1]
        try:
            with pytest.raises(PinMismatch):
                await enroll_mod.enroll(
                    server_url=f'https://127.0.0.1:{port}/api/v1',
                    ca_file=ca_file,
                    trust_bundle=wrong_bundle,
                    code='SECRET99',
                    dns_upstream='192.168.1.1',
                    interface_indexes=[12],
                    data_dir=tmp_path / 'data',
                )
            assert all(b'SECRET99' not in chunk for chunk in seen)
        finally:
            listener.close()
            await listener.wait_closed()

    asyncio.run(exercise())


def test_frozen_bundle_entry_exposes_enroll_and_spec_includes_hidden_imports(monkeypatch):
    from agent import bundle_check, local_recovery, trust

    received = []
    monkeypatch.setattr(enroll_mod, 'main', lambda argv=None: (received.append(('enroll', argv)), 0)[1])
    monkeypatch.setattr(trust, 'main', lambda argv=None: (received.append(('trust', argv)), 0)[1])
    monkeypatch.setattr(local_recovery, 'main', lambda argv=None: (received.append(('recover', argv)), 0)[1])
    monkeypatch.setattr(bundle_check, 'main', lambda argv=None: (received.append(('self-check', argv)), 0)[1])
    monkeypatch.setattr(service_cli, 'main', lambda: received.append(('diagnostic', list(sys.argv[1:]))))

    for subcommand, flags in [
        ('enroll', ['--server', 'https://127.0.0.1:8008/api/v1']),
        ('trust', ['--config', 'service.json', '--bundle', 'trust.json']),
        ('recover', ['--trusted-time', '2026-12-01T00:00:00Z']),
        ('self-check', ['--no-tk']),
    ]:
        monkeypatch.setattr(sys, 'argv', ['OGK-Agent.exe', subcommand, *flags])
        with pytest.raises(SystemExit) as exit_info:
            bundle_entry.main()
        assert exit_info.value.code == 0

    monkeypatch.setattr(sys, 'argv', ['OGK-Agent.exe', 'diagnostic', '--config', 'c.json', '--data-dir', 'd'])
    bundle_entry.main()

    assert received == [
        ('enroll', ['--server', 'https://127.0.0.1:8008/api/v1']),
        ('trust', ['--config', 'service.json', '--bundle', 'trust.json']),
        ('recover', ['--trusted-time', '2026-12-01T00:00:00Z']),
        ('self-check', ['--no-tk']),
        ('diagnostic', ['--diagnostic', '--config', 'c.json', '--data-dir', 'd']),
    ]

    spec = (ROOT / 'packaging' / 'windows-agent.spec').read_text(encoding='utf-8')
    for module in (
        "'agent.enroll'", "'agent.trust'", "'agent.local_recovery'", "'agent.bundle_check'",
        "'agent.startup_diagnostics'", "'agent.notice_manager'", "'agent.hwid'",
        "'anyio._backends._asyncio'", "'httpcore._backends.anyio'",
        "'uvicorn.loops.asyncio'", "'uvicorn.protocols.http.h11_impl'",
    ):
        assert module in spec


def test_startup_diagnostics_captures_stage_cause_traceback_and_redacts_secrets(tmp_path):
    from agent.startup_diagnostics import LOG_FILENAME, MAX_LOG_BYTES, StartupTracker, sanitize_diagnostic_text
    from agent.windows_service import report_service_failure

    data_dir = tmp_path / 'ogk-data'
    data_dir.mkdir(mode=0o700)
    sentinels = {
        'service.json': b'{"server_url":"https://127.0.0.1:8008/api/v1"}',
        'bootstrap.json': b'{"tokens":{"access_token":"secret_bootstrap_token_1234567890abcdef"}}',
        'cache.key': b'dpapi-wrapped-bytes-do-not-touch',
        'agent.sqlite3': b'sqlite-placeholder-bytes',
    }
    for name, payload in sentinels.items():
        (data_dir / name).write_bytes(payload)

    access_token = 'tok_A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8S9t0'
    refresh_token = 'ref_Z9y8X7w6V5u4T3s2R1q0P9o8N7m6L5k4J3i2H1g0'
    data_key = base64.b64encode(b'K' * 32).decode('ascii')
    sig_b64 = base64.b64encode(b'S' * 64).decode('ascii')
    hex_secret = 'a1b2c3d4' * 8
    pem_secret = '-----BEGIN PRIVATE KEY-----\nMIGHAgEAMBMGByqGSM49AgEG\n-----END PRIVATE KEY-----'

    tracker = StartupTracker('service_init')
    tracker.mark('open_local_cache')
    tracker.mark('init_ipc_server')

    captured = None
    try:
        try:
            raise AttributeError("'NoneType' object has no attribute 'isatty'")
        except AttributeError as inner:
            raise ValueError(
                f"Unable to configure formatter 'default' access_token={access_token} "
                f"refresh_token=\"{refresh_token}\" Bearer {access_token} "
                f"MMT_DATA_KEY={data_key} signature={sig_b64} {hex_secret} {pem_secret}"
            ) from inner
    except ValueError as exc:
        captured = exc

    event_messages = []
    summary, log_path = report_service_failure(
        captured, tracker, data_dir=data_dir, log_error=event_messages.append
    )

    assert log_path == data_dir / LOG_FILENAME
    assert log_path.is_file()
    assert event_messages == [summary]
    assert 'stage=init_ipc_server' in summary
    assert 'ValueError' in summary
    assert "Unable to configure formatter 'default'" in summary
    assert 'cause=AttributeError' in summary
    assert str(log_path) in summary

    content = log_path.read_text(encoding='utf-8')
    assert 'stage: init_ipc_server' in content
    assert 'stages_completed: service_init, open_local_cache' in content
    assert 'exception_type: ValueError' in content
    assert 'cause_chain: AttributeError' in content
    assert 'files_present: service.json=True bootstrap.json=True cache.key=True agent.sqlite3=True' in content
    assert 'traceback:' in content
    assert "'NoneType' object has no attribute 'isatty'" in content

    for secret in (access_token, refresh_token, data_key, sig_b64, hex_secret, 'MIGHAgEAMBMGByqGSM49AgEG', 'secret_bootstrap_token'):
        assert secret not in summary
        assert secret not in content

    # Safe Python identifiers and Windows paths stay readable after sanitization.
    safe = sanitize_diagnostic_text(
        r"File 'C:\Program Files\OGK-Agent\_internal\uvicorn\logging.py', in WindowsProtectedFiles: token enrollment binding mismatch"
    )
    assert r'C:\Program Files\OGK-Agent\_internal\uvicorn\logging.py' in safe
    assert 'WindowsProtectedFiles' in safe
    assert 'token enrollment binding mismatch' in safe

    if os.name != 'nt':
        assert stat.S_IMODE(log_path.stat().st_mode) == 0o600

    # Existing enrollment/cache files must remain completely untouched.
    for name, payload in sentinels.items():
        assert (data_dir / name).read_bytes() == payload

    # Bounded log growth check.
    log_path.write_text('x' * (MAX_LOG_BYTES + 1024) + '\n', encoding='utf-8')
    tracker.record_failure(ValueError('bounded check'), data_dir=data_dir)
    assert log_path.stat().st_size <= MAX_LOG_BYTES
    assert 'bounded check' in log_path.read_text(encoding='utf-8')


def test_service_cli_tracker_records_exact_failure_stage_and_preserves_cache(tmp_path, monkeypatch):
    from agent.startup_diagnostics import StartupTracker
    from agent.windows_service import report_service_failure

    monkeypatch.setenv('MMT_DATA_KEY', base64.b64encode(b'd' * 32).decode())
    monkeypatch.setenv('MMT_SIGNING_KEY', base64.b64encode(b's' * 32).decode())
    monkeypatch.setenv('MMT_SIGNING_KEY_ID', 'sign-v1')
    monkeypatch.setenv('OGK_DEVELOPMENT_KEY', base64.b64encode(b'k' * 32).decode())

    ca_file, bundle_path = _public_trust(tmp_path / 'tls')
    trust = json.loads(bundle_path.read_text(encoding='utf-8'))

    data_dir = tmp_path / 'data'
    cache = LocalCache(data_dir, DevelopmentProtection(data_dir))
    cache.put('policy', {'policy': {}, 'signature': 'x'})
    cache.close()
    key_before = (data_dir / 'cache.key').read_bytes()
    bootstrap_path = data_dir / 'bootstrap.json'
    bootstrap_path.write_text('{"tokens":{"access_token":"never_log_this_token_0123456789abcdef"}}', encoding='utf-8')

    config = {
        'server_url': 'https://127.0.0.1:8008/api/v1',
        'ca_file': str(ca_file),
        'tls_pins': trust['tls_pins'],
        'signing_keys': trust['signing_keys'],
        'identity': {
            'parent_id': '00000000-0000-4000-8000-000000000001',
            'child_id': '00000000-0000-4000-8000-000000000002',
            'device_id': '00000000-0000-4000-8000-000000000003',
        },
        'dns_upstream': '192.168.1.1',
        'interface_indexes': [12],
        'provision_file': str(bootstrap_path),
    }
    config_path = data_dir / 'service.json'
    config_path.write_text(json.dumps(config), encoding='utf-8')

    class FakeHandoff:
        def __init__(self, directory, session):
            self.path = Path(directory) / 'session.json'
        def pickup(self):
            pass
        def close(self):
            pass

    class FakeProcess:
        def __init__(self):
            self.closed = False
        def Close(self):
            self.closed = True

    stopped = []
    fake_proc = FakeProcess()

    monkeypatch.setattr(service_cli, '_is_windows', lambda: True)
    monkeypatch.setattr(service_cli, '_is_frozen', lambda: True)
    monkeypatch.setattr(service_cli, 'WindowsProtectedFiles', lambda d: DevelopmentProtection(d))
    monkeypatch.setattr(service_cli, 'boot_clock', lambda: (lambda: 0.0, 'boot-1'))
    monkeypatch.setattr(service_cli, 'active_session', lambda: (0, 'S-1-5-21-1'))
    monkeypatch.setattr(service_cli, 'session_shell_ready', lambda _sid: True)
    monkeypatch.setattr(service_cli, 'WindowsHandoff', FakeHandoff)
    monkeypatch.setattr(service_cli, 'launch_companion', lambda sid, handoff, **kw: fake_proc)
    monkeypatch.setattr(service_cli, 'stop_companion', lambda proc: (stopped.append(proc), proc.Close()))
    monkeypatch.setattr(service_cli, 'WindowsProcesses', lambda sid: (_ for _ in ()).throw(ValueError('explicit interactive Windows session required')))

    tracker = StartupTracker('service_init')
    with pytest.raises(ValueError, match='explicit interactive Windows session required') as exc_info:
        asyncio.run(service_cli.run(config_path, directory=data_dir, diagnostic=False, service_mode=True, tracker=tracker))
    assert stopped == [fake_proc] and fake_proc.closed
    assert not getattr(sys, 'frozen', False)

    logged = []
    summary, log_path = report_service_failure(exc_info.value, tracker, data_dir=data_dir, log_error=logged.append)
    assert tracker.stage == 'init_windows_adapters'
    assert 'open_local_cache' in tracker.completed
    assert 'launch_companion' in tracker.completed
    assert 'stage=init_windows_adapters: ValueError: explicit interactive Windows session required' in summary
    assert log_path is not None and log_path.is_file()
    assert 'never_log_this_token' not in log_path.read_text(encoding='utf-8')
    assert (data_dir / 'cache.key').read_bytes() == key_before
    assert bootstrap_path.exists()


def test_bundle_self_check_succeeds_without_optional_sniffio_wmi_or_trio(monkeypatch):
    from agent import bundle_check
    import dns.asyncbackend

    for optional in ('sniffio', 'wmi', 'trio', 'uvloop', 'httptools', 'aioquic', 'watchfiles', 'gunicorn'):
        monkeypatch.setitem(sys.modules, optional, None)
    monkeypatch.setattr(dns.asyncbackend, '_default_backend', None)
    monkeypatch.setattr(dns.asyncbackend, '_no_sniffio', True)

    report = bundle_check.run_checks(check_tk=False, bind_ephemeral=True)
    assert report['imports']['timezone'] == 'Asia/Ho_Chi_Minh'
    assert report['bundled_data']['category_entries'] >= 200
    assert report['bundled_data']['psl_sample'] == 'bbc.co.uk'
    assert report['crypto_tls'] == {'ed25519': 'ok', 'aes_gcm': 'ok', 'pinned_tls_context': 'ok'}
    assert report['async_dns_ipc']['httpcore_async_library'] == 'asyncio'
    assert report['async_dns_ipc']['dns_backend'] == 'asyncio'
    assert report['async_dns_ipc']['uvicorn_http'] == 'H11Protocol'
    assert report['async_dns_ipc']['dns_ephemeral_port'] > 0


def test_ipc_server_config_loads_and_logs_safely_with_none_stdio_and_worker_thread(tmp_path):
    import logging
    import threading
    import uvicorn
    from agent.loopback import CompanionBridge, create_ipc
    from agent.service_platform import issue_session
    from agent.service_runtime import create_ipc_server_config
    from agent.startup_diagnostics import LOG_FILENAME

    data_dir = tmp_path / 'ogk-service'
    data_dir.mkdir(mode=0o700)
    preserved = {
        'service.json': b'{"server_url":"https://127.0.0.1:8008/api/v1"}',
        'bootstrap.json': b'{"tokens":{"access_token":"preserve_me_0123456789abcdef01234567"}}',
        'cache.key': b'dpapi-wrapped-key',
        'agent.sqlite3': b'sqlite-bytes',
    }
    for name, payload in preserved.items():
        (data_dir / name).write_bytes(payload)

    logger_names = ('uvicorn', 'uvicorn.error', 'uvicorn.asgi', 'uvicorn.access')
    saved_loggers = {
        name: (list(logging.getLogger(name).handlers), logging.getLogger(name).level, logging.getLogger(name).propagate)
        for name in logger_names
    }
    orig_stdin, orig_stdout, orig_stderr = sys.stdin, sys.stdout, sys.stderr
    leaked_token = 'tok_A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8S9t0'
    result = {}
    errors = []

    def worker():
        try:
            assert threading.current_thread() is not threading.main_thread()
            assert sys.stdin is None and sys.stdout is None and sys.stderr is None
            bridge = CompanionBridge(issue_session(1, 'S-1-5-21-1'))
            ipc_app = create_ipc(bridge)
            config = create_ipc_server_config(ipc_app, host='127.0.0.1', port=8765, log_dir=data_dir)
            config.load()
            server = uvicorn.Server(config)
            with server.capture_signals():
                logging.getLogger('uvicorn.error').warning(
                    'IPC bind warning Authorization: Bearer %s', leaked_token
                )
                logging.getLogger('uvicorn.access').info('127.0.0.1 - "GET /ipc/status HTTP/1.1" 200')
            result['loaded'] = config.loaded
            result['log_config'] = config.log_config
            result['access_log'] = config.access_log
            result['proxy_headers'] = config.proxy_headers
            result['use_colors'] = config.use_colors
            result['host'] = config.host
            result['port'] = config.port
            result['http'] = config.http_protocol_class.__name__
        except BaseException as exc:
            errors.append(exc)

    try:
        sys.stdin = None
        sys.stdout = None
        sys.stderr = None
        thread = threading.Thread(target=worker)
        thread.start()
        thread.join(timeout=10)
        assert not thread.is_alive()
    finally:
        sys.stdin, sys.stdout, sys.stderr = orig_stdin, orig_stdout, orig_stderr
        for name, (handlers, level, propagate) in saved_loggers.items():
            logger = logging.getLogger(name)
            logger.handlers = handlers
            logger.setLevel(level)
            logger.propagate = propagate

    assert sys.stdin is orig_stdin
    assert sys.stdout is orig_stdout
    assert sys.stderr is orig_stderr
    assert not errors, f'Worker thread failed: {errors!r}'
    assert result == {
        'loaded': True,
        'log_config': None,
        'access_log': False,
        'proxy_headers': False,
        'use_colors': False,
        'host': '127.0.0.1',
        'port': 8765,
        'http': 'H11Protocol',
    }

    log_path = data_dir / LOG_FILENAME
    assert log_path.is_file()
    log_text = log_path.read_text(encoding='utf-8')
    assert 'IPC bind warning' in log_text
    assert 'Authorization: <redacted>' in log_text
    assert leaked_token not in log_text
    assert '/ipc/status' not in log_text
    if os.name != 'nt':
        assert stat.S_IMODE(log_path.stat().st_mode) == 0o600
    for name, payload in preserved.items():
        assert (data_dir / name).read_bytes() == payload


def test_stop_companion_waits_terminates_orphans_and_always_closes_handle(monkeypatch):
    from agent import service_platform

    calls = []
    class FakeHandle:
        def __init__(self):
            self.closed = False
        def Close(self):
            self.closed = True
            calls.append('close')

    fake_win32event = SimpleNamespace(
        WAIT_TIMEOUT=258,
        WaitForSingleObject=lambda handle, ms: (calls.append(('wait', ms)), 0)[1],
    )
    fake_win32process = SimpleNamespace(
        TerminateProcess=lambda handle, code: calls.append(('terminate', code)),
    )
    fake_pywintypes = SimpleNamespace(error=OSError)

    monkeypatch.setattr(service_platform, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setitem(sys.modules, 'win32event', fake_win32event)
    monkeypatch.setitem(sys.modules, 'win32process', fake_win32process)
    monkeypatch.setitem(sys.modules, 'pywintypes', fake_pywintypes)

    # Clean exit within grace period: no TerminateProcess, handle closed.
    h1 = FakeHandle()
    service_platform.stop_companion(h1, wait_ms=2000)
    assert h1.closed
    assert calls == [('wait', 2000), 'close']

    # Orphan companion still running after grace period: terminated, waited, handle closed.
    calls.clear()
    wait_results = iter([258, 0])
    fake_win32event.WaitForSingleObject = lambda handle, ms: (calls.append(('wait', ms)), next(wait_results))[1]
    h2 = FakeHandle()
    service_platform.stop_companion(h2, wait_ms=2000)
    assert h2.closed
    assert calls == [('wait', 2000), ('terminate', 0), ('wait', 1000), 'close']

    # Shutdown DLL-loader failure (e.g., ImportError during OS reboot teardown) still closes handle cleanly.
    calls.clear()
    monkeypatch.setitem(sys.modules, 'win32event', None)
    h3 = FakeHandle()
    service_platform.stop_companion(h3, wait_ms=2000)
    assert h3.closed
    assert calls == ['close']


def test_child_tray_poll_network_exits_immediately_on_403_session_stopped(monkeypatch):
    import queue
    import threading
    from agent import child_tray
    from agent.service_platform import issue_session

    tray = child_tray.ChildTray.__new__(child_tray.ChildTray)
    tray.session = issue_session(1, 'S-1-5-21-1')
    tray.incoming = queue.Queue()
    tray.outgoing = queue.Queue()
    tray.stopped = threading.Event()
    tray.sample_lock = threading.Lock()
    tray.sample = {'session_id': str(tray.session.session_id), 'icon_visible': True}
    tray.sample_at = 1e12  # fresh sample
    tray.reports = {'events': [], 'audit': [], 'requests': []}

    class FakeClient:
        def __init__(self, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def post(self, path, json=None):
            req = httpx.Request('POST', 'http://127.0.0.1:8765' + path)
            return httpx.Response(403, request=req)

    monkeypatch.setattr(child_tray.httpx, 'Client', FakeClient)
    tray.poll_network()

    events = []
    while not tray.incoming.empty():
        events.append(tray.incoming.get_nowait())
    assert events == [('service_stopped', None)]


def test_windows_updater_script_safety_invariants():
    """Verify packaging/update-windows.ps1 enforces lock-safe developer updater invariants."""
    import re

    script_path = ROOT / 'packaging' / 'update-windows.ps1'
    assert script_path.is_file()
    raw = script_path.read_bytes()
    # Keep script pure ASCII so Windows PowerShell 5.1 parses UTF-8 without BOM cleanly.
    assert raw.isascii(), 'packaging/update-windows.ps1 must stay pure ASCII for Windows PowerShell 5.1 compatibility'
    text = raw.decode('ascii')

    # Strict error handling and Windows Administrator gate.
    assert "Set-StrictMode -Version Latest" in text
    assert "$ErrorActionPreference = 'Stop'" in text
    assert "WindowsBuiltInRole]::Administrator" in text
    assert "$env:OS -ne 'Windows_NT'" in text

    # Source/destination validation and strict ProgramData preservation.
    assert "OGK-Agent.exe" in text and "_internal" in text
    assert "Join-Path $programDataDir 'OGK-Agent'" in text
    assert "Test-PathOverlap -PathA $destFull -PathB $agentProgramData" in text
    assert "Test-PathOverlap -PathA $sourceFull -PathB $destFull" in text

    # Never kills EventLog or unrelated processes.
    lower = text.lower()
    assert 'stop-process' not in lower
    assert 'taskkill' not in lower
    assert 'stop-service' not in lower or 'eventlog' not in re.findall(r'stop-service[^\n]+', lower)
    assert 'net stop' not in lower

    # Lock check uses exclusive file open across every destination file, not tasklist alone.
    assert "Get-ChildItem -LiteralPath $destFull -Recurse -File" in text
    assert "[System.IO.File]::Open(" in text
    assert "[System.IO.FileAccess]::ReadWrite" in text
    assert "[System.IO.FileShare]::None" in text
    assert "diagnostic only; does not prove other files are unlocked" in text

    # Bounded no-retry robocopy preserving destination NTFS ACLs (no /COPYALL, /SEC, /SECFIX).
    assert "robocopy.exe $sourceFull $destFull /MIR /R:0 /W:0 /COPY:DAT /DCOPY:DA /NP" in text
    assert '/COPYALL' not in text.upper()
    assert '/SEC' not in text.upper()
    assert '$robocopyExit -ge 8' in text

    # Reboot recovery accounts for Automatic startup so the lock is not immediately recreated.
    assert '[switch]$PrepareRebootOnLock' in text
    assert "[ValidateSet('Preserve', 'Automatic', 'Manual')]" in text
    assert 'Set-Service -Name $ServiceName -StartupType Manual' in text
    assert 'Set-Service -Name $ServiceName -StartupType $targetStartup' in text
    assert 'update-windows.ps1 -StartupType Automatic' in text

    # Enforce strict execution order of the main stages.
    stage_source_check = text.index("Invoke-BundleSelfCheck -ExePath $sourceExe -Label 'source'")
    stage_stop_service = text.index("$serviceObj.Stop()")
    stage_wait_stopped = text.index("ServiceControllerStatus]::Stopped")
    stage_wait_procs = text.index("Get-Process -Name 'OGK-Agent'")
    stage_lock_probe = text.index("[System.IO.File]::Open(")
    stage_robocopy = text.index("& robocopy.exe $sourceFull $destFull")
    stage_hash_verify = text.index("$destExeHash -ne $sourceExeHash")
    stage_installed_check = text.index("Invoke-BundleSelfCheck -ExePath $destExe -Label 'installed'")
    stage_start_service = text.index("$serviceObj.Start()")

    assert (
        stage_source_check
        < stage_stop_service
        < stage_wait_procs
        < stage_lock_probe
        < stage_robocopy
        < stage_hash_verify
        < stage_installed_check
        < stage_start_service
    )
    assert stage_source_check < stage_wait_stopped < stage_wait_procs


def test_windows_updater_powershell_ast_parses_cleanly():
    """Parse packaging/update-windows.ps1 with PowerShell when available (runs on Windows)."""
    import shutil
    import subprocess

    shell = shutil.which('pwsh') or shutil.which('powershell')
    if not shell:
        pytest.skip('PowerShell (pwsh/powershell) is not installed on this host; Windows AST parse remains a Windows check')

    script_path = ROOT / 'packaging' / 'update-windows.ps1'
    escaped = str(script_path).replace("'", "''")
    ps_cmd = (
        "$tokens = $null; $errors = $null; "
        f"[void][System.Management.Automation.Language.Parser]::ParseFile('{escaped}', [ref]$tokens, [ref]$errors); "
        "if ($errors -and $errors.Count -gt 0) { "
        "  $errors | ForEach-Object { [Console]::Error.WriteLine($_.ToString()) }; exit 1 "
        "}"
    )
    proc = subprocess.run([shell, '-NoProfile', '-Command', ps_cmd], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f'PowerShell syntax error:\n{proc.stderr}\n{proc.stdout}'
