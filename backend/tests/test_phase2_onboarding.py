"""Phase 2 regression tests: resumable enrollment, address-only LAN discovery (P1),
genuine 5-point health verification, Vietnamese error translation, and clean uninstall."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from agent import bundle_check, enroll, error_messages, health_check, maintenance_gui, setup_wizard
from backend.scripts import setup_server
from shared import lan_discovery_v1

ROOT = Path(__file__).resolve().parents[2]


def _make_server_trust(tmp_path: Path):
    state_dir = tmp_path / 'srv-state'
    info = setup_server.ensure_household_server(
        state_dir=state_dir,
        hosts=['localhost', '127.0.0.1', '192.168.42.10'],
        port=8008,
        password_provider=lambda: 'Phase2StrongPass#2026',
    )
    pub_dir = Path(info['public_trust_dir'])
    ca_path, trust_path = setup_wizard.resolve_trust_folder(pub_dir)
    return state_dir, info, ca_path, trust_path


def _signed_policy_envelope(state_dir: Path, parent_id, child_id, device_id):
    import base64
    from datetime import timedelta
    from agent.domain_filter import defaults_6_11
    from shared.contracts.policy import Policy, sign_policy

    cfg = json.loads((state_dir / 'secrets.json').read_text(encoding='utf-8'))
    priv = Ed25519PrivateKey.from_private_bytes(base64.b64decode(cfg['MMT_SIGNING_KEY']))
    now = datetime.now(timezone.utc)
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
    return sign_policy(policy, priv).model_dump(mode='json'), now


def test_resumable_enrollment_recovers_from_policy_timeout_network_drop_and_revocation(tmp_path):
    state_dir, _info, ca_path, trust_path = _make_server_trust(tmp_path)
    parent_id, child_id, device_id = uuid4(), uuid4(), uuid4()
    envelope, now = _signed_policy_envelope(state_dir, parent_id, child_id, device_id)
    data_dir = tmp_path / 'agent-data'

    enroll_calls = 0
    policy_mode = {'state': '404'}

    class ScenarioTransport:
        async def request(self, method, path, token=None, json=None):
            nonlocal enroll_calls
            if (method, path) == ('POST', 'enroll'):
                enroll_calls += 1
                return {
                    'device_id': str(device_id),
                    'child_id': str(child_id),
                    'access_token': 't' * 40,
                    'refresh_token': 'r' * 40,
                }
            if (method, path) == ('GET', 'policy'):
                st = policy_mode['state']
                if st == '404':
                    req = httpx.Request('GET', 'https://192.168.42.10:8008/api/v1/policy')
                    resp = httpx.Response(404, request=req, json={'detail': 'Policy not yet published'})
                    raise httpx.HTTPStatusError('404', request=req, response=resp)
                if st == 'network_drop':
                    raise httpx.ConnectError('Network unreachable')
                if st == '401':
                    req = httpx.Request('GET', 'https://192.168.42.10:8008/api/v1/policy')
                    resp = httpx.Response(401, request=req, json={'detail': 'Revoked'})
                    raise httpx.HTTPStatusError('401', request=req, response=resp)
                return envelope
            if (method, path) == ('POST', 'auth/refresh'):
                req = httpx.Request('POST', 'https://192.168.42.10:8008/api/v1/auth/refresh')
                resp = httpx.Response(401, request=req, json={'detail': 'Revoked'})
                raise httpx.HTTPStatusError('401', request=req, response=resp)
            if (method, path) == ('GET', 'agent/status'):
                return {'device_id': str(device_id), 'child_id': str(child_id), 'server_time': now.isoformat()}
            raise AssertionError(f'Unexpected {method} {path}')

        async def close(self):
            return None

    # 1. Parent hasn't published initial policy yet -> PendingPolicyError preserves checkpoint
    with pytest.raises(enroll.PendingPolicyError) as exc_info:
        setup_wizard.run_guided_enrollment(
            server_url='https://192.168.42.10:8008/api/v1',
            ca_file=ca_path,
            trust_bundle=trust_path,
            code='AB3K 9M2Q',
            dns_upstream='192.168.42.1',
            interface_indexes=[7],
            data_dir=data_dir,
            consent_confirmed=True,
            fingerprint_confirmed=True,
            wait_policy_seconds=0.02,
            poll_interval=0.01,
            transport_factory=lambda *a, **kw: ScenarioTransport(),
        )
    assert exc_info.value.device_id == str(device_id)
    assert enroll_calls == 1
    assert enroll.inspect_enrollment_state(data_dir)['state'] == 'pending_policy'
    assert not (data_dir / 'service.json').exists()

    # 2. Child loses connectivity on first resume attempt -> checkpoint still preserved (zero re-enroll)
    policy_mode['state'] = 'network_drop'
    with pytest.raises(httpx.ConnectError):
        setup_wizard.run_guided_resume(
            data_dir=data_dir,
            consent_confirmed=True,
            wait_policy_seconds=0.02,
            poll_interval=0.01,
            transport_factory=lambda *a, **kw: ScenarioTransport(),
        )
    assert enroll_calls == 1
    assert enroll.inspect_enrollment_state(data_dir)['state'] == 'pending_policy'

    # 3. Parent publishes policy v1 -> resume succeeds cleanly without calling POST /enroll again
    policy_mode['state'] = 'ok'
    resumed = setup_wizard.run_guided_resume(
        data_dir=data_dir,
        consent_confirmed=True,
        wait_policy_seconds=0.5,
        poll_interval=0.01,
        transport_factory=lambda *a, **kw: ScenarioTransport(),
    )
    assert enroll_calls == 1, 'Resume must NEVER create a duplicate device via POST /enroll'
    assert resumed['device_id'] == str(device_id)
    assert resumed['policy_version'] == 1
    assert resumed['resumed_stage'] == 'pending_policy'
    assert (data_dir / 'service.json').is_file()
    assert (data_dir / 'bootstrap.json').is_file()
    assert not (data_dir / enroll.PENDING_ENROLLMENT_FILE).exists()
    # Interrupted before LocalSystem starts -> state is pending_service
    assert enroll.inspect_enrollment_state(data_dir)['state'] == 'pending_service'

    # 4. Revoked pending enrollment (401) automatically cleans up stale checkpoint
    revoked_dir = tmp_path / 'revoked-agent'
    policy_mode['state'] = '404'
    with pytest.raises(enroll.PendingPolicyError):
        setup_wizard.run_guided_enrollment(
            server_url='https://192.168.42.10:8008/api/v1',
            ca_file=ca_path,
            trust_bundle=trust_path,
            code='ZZZZ9999',
            dns_upstream='192.168.42.1',
            interface_indexes=[7],
            data_dir=revoked_dir,
            consent_confirmed=True,
            fingerprint_confirmed=True,
            wait_policy_seconds=0.01,
            poll_interval=0.01,
            transport_factory=lambda *a, **kw: ScenarioTransport(),
        )
    assert (revoked_dir / enroll.PENDING_ENROLLMENT_FILE).is_file()
    policy_mode['state'] = '401'
    with pytest.raises(enroll.EnrollmentRevokedError):
        setup_wizard.run_guided_resume(
            data_dir=revoked_dir,
            consent_confirmed=True,
            transport_factory=lambda *a, **kw: ScenarioTransport(),
        )
    assert enroll.inspect_enrollment_state(revoked_dir)['state'] == 'fresh'


def test_address_only_lan_discovery_validation_and_strict_untrusted_boundary():
    valid_raw = lan_discovery_v1.build_v1_announcement(
        https_port=8008, server_name='MayPhuHuynh', cert_sha256_prefix='66bef0629999'
    )
    parsed = lan_discovery_v1.parse_v1_announcement(valid_raw, '192.168.1.25')
    assert parsed is not None
    assert parsed.host == '192.168.1.25'
    assert parsed.port == 8008
    assert parsed.server_name == 'MayPhuHuynh'
    assert parsed.cert_sha256_prefix == '66bef062'
    assert parsed.trusted is False, 'Discovery must NEVER mark a server as trusted'
    assert parsed.kids_url == 'https://192.168.1.25:8008/kids/'
    assert parsed.api_url == 'https://192.168.1.25:8008/api/v1'

    # Reject HTTP downgrade, wrong protocol, bad ports, and multicast sender IPs
    assert lan_discovery_v1.parse_v1_announcement(
        json.dumps({'protocol': 'ogk-v1-https', 'scheme': 'http', 'port': 8008}).encode(), '192.168.1.25'
    ) is None
    assert lan_discovery_v1.parse_v1_announcement(
        json.dumps({'protocol': 'MMT_PARENT_SERVER', 'scheme': 'https', 'port': 8008}).encode(), '192.168.1.25'
    ) is None
    assert lan_discovery_v1.parse_v1_announcement(
        json.dumps({'protocol': 'ogk-v1-https', 'scheme': 'https', 'port': 70000}).encode(), '192.168.1.25'
    ) is None
    assert lan_discovery_v1.parse_v1_announcement(valid_raw, '224.0.0.1') is None


def test_genuine_health_checks_never_fake_green_and_redact_diagnostics(tmp_path):
    data_dir = tmp_path / 'agent-hc'
    data_dir.mkdir()
    # Even if service.json exists, without real runtime evidence overall status must NOT be healthy.
    (data_dir / 'service.json').write_text(json.dumps({
        'server_url': 'https://192.168.1.10:8008/api/v1',
        'ca_file': str(data_dir / 'missing.pem'),
        'tls_pins': ['sha256/' + 'A' * 43 + '='],
    }), encoding='utf-8')
    (data_dir / 'startup-diagnostics.log').write_text(
        'Authorization: Bearer supersecret_device_token_12345678901234567890\n'
        'stage=sync_init ok\n',
        encoding='utf-8',
    )

    rep_incomplete = health_check.run_health_checks(
        data_dir=data_dir,
        service_probe=lambda: health_check.HealthCheckItem('service', 'Service', 'ok', 'Running'),
        ipc_probe=lambda: (False, 'refused'),
        dns_probe=lambda: health_check.HealthCheckItem('dns', 'DNS', 'failed', 'timeout'),
        companion_probe=lambda ipc: health_check.HealthCheckItem('companion', 'Tray', 'failed', 'not running'),
    )
    assert rep_incomplete.overall_status == 'degraded'

    exported = health_check.export_redacted_diagnostics(data_dir, rep_incomplete)
    assert 'supersecret_device_token_12345678901234567890' not in exported
    assert 'Runtime Checks:' in exported

    # Only when ALL 5 runtime probes return 'ok' is overall_status == 'healthy'
    rep_ok = health_check.run_health_checks(
        data_dir=data_dir,
        service_probe=lambda: health_check.HealthCheckItem('service', 'Service', 'ok', 'Running PID 42'),
        connectivity_probe=lambda d: health_check.HealthCheckItem('connectivity', 'HTTPS', 'ok', 'Verified'),
        ipc_probe=lambda: (True, '127.0.0.1:8765'),
        policy_probe=lambda d, ipc: health_check.HealthCheckItem('policy', 'Policy', 'ok', 'v1 active'),
        dns_probe=lambda: health_check.HealthCheckItem('dns', 'DNS', 'ok', '127.0.0.1:53 ok'),
        companion_probe=lambda ipc: health_check.HealthCheckItem('companion', 'Tray', 'ok', 'PID 99'),
    )
    assert rep_ok.overall_status == 'healthy'


def test_error_translator_and_explicit_cert_and_uninstall_dns_restore(tmp_path):
    # Error translation redacts tokens and returns actionable Vietnamese
    err = error_messages.translate_error(
        enroll.PendingPolicyError('Policy wait Bearer tok_12345678901234567890123456789012',
                                  device_id='d1', child_id='c1', pending_file=tmp_path / 'p.json')
    )
    assert 'quy tắc ban đầu' in err.title.lower()
    assert 'không cần tạo mã' in err.action_hint.lower()
    assert 'tok_12345678901234567890123456789012' not in err.technical_detail

    # Local cert trust fails closed unless parent explicitly confirmed SHA-256
    _state, _info, ca_path, _trust = _make_server_trust(tmp_path)
    with pytest.raises(PermissionError):
        setup_wizard.install_local_cert_explicit(ca_path, data_dir=tmp_path / 'cert-out', fingerprint_confirmed=False)

    # Clean uninstall explicitly restores durable DNS journal & removes recorded cert thumbprint
    agent_dir = tmp_path / 'uninstall-agent'
    agent_dir.mkdir()
    journal_path = agent_dir / 'dns-settings-journal.json'
    journal_path.write_text(json.dumps({
        'interfaces': [{'index': 12, 'family': 'ipv4', 'servers': ['192.168.1.1'], 'enabled': True}],
        'browsers': [],
    }), encoding='utf-8')
    (agent_dir / setup_wizard.INSTALLED_CERT_THUMBPRINT_FILE).write_text('a' * 40 + '\n', encoding='utf-8')
    (agent_dir / enroll.PENDING_ENROLLMENT_FILE).write_text('{}', encoding='utf-8')

    restored_snapshots = []

    class FakeDNSDriver:
        def __init__(self, indexes):
            assert indexes == [12]

        def restore(self, snapshot):
            restored_snapshots.append(snapshot)

    res = maintenance_gui.perform_clean_uninstall(
        data_dir=agent_dir,
        install_root=tmp_path / 'prog',
        remove_data=False,
        driver_factory=FakeDNSDriver,
    )
    assert len(restored_snapshots) == 1
    assert 'dns_restored' in res['actions']
    assert 'local_cert_removed' in res['actions']
    assert not journal_path.exists()
    assert not (agent_dir / setup_wizard.INSTALLED_CERT_THUMBPRINT_FILE).exists()
    assert not (agent_dir / enroll.PENDING_ENROLLMENT_FILE).exists()


def test_phase2_modules_wired_into_bundle_entry_check_and_spec():
    entry = (ROOT / 'agent' / 'bundle_entry.py').read_text(encoding='utf-8')
    spec = (ROOT / 'packaging' / 'windows-agent.spec').read_text(encoding='utf-8')
    for mod in ('agent.health_check', 'agent.error_messages', 'agent.maintenance_gui', 'shared.lan_discovery_v1'):
        assert mod in bundle_check.CORE_MODULES
        assert f"'{mod}'" in spec
    assert "'health-check'" in entry
    assert "'maintenance'" in entry
    assert setup_wizard.format_safety_code('66:BE:F0:62:EE:3E:35:46:' + '00:' * 23 + '00') == '66BE · F062 · EE3E · 3546'


def test_address_only_lan_discovery_live_loopback_multi_server():
    """Verify V1DiscoveryResponder advertises multiple HTTPS servers on loopback with trusted=False."""
    r1 = lan_discovery_v1.V1DiscoveryResponder(
        https_port=8008, listen_port=0, bind_host='127.0.0.1',
        server_name='PhongKhach-PC', cert_sha256_prefix='a1b2c3d4',
    )
    r2 = lan_discovery_v1.V1DiscoveryResponder(
        https_port=8443, listen_port=0, bind_host='127.0.0.1',
        server_name='PhongHoc-PC', cert_sha256_prefix='e5f67890',
    )
    assert r1.start() and r1.bound_port
    assert r2.start() and r2.bound_port
    try:
        found = lan_discovery_v1.discover_v1_servers(
            timeout=0.4,
            targets=[('127.0.0.1', r1.bound_port), ('127.0.0.1', r2.bound_port)],
        )
        assert len(found) == 2
        assert all(s.trusted is False for s in found)
        assert {(s.server_name, s.port, s.cert_sha256_prefix) for s in found} == {
            ('PhongKhach-PC', 8008, 'a1b2c3d4'),
            ('PhongHoc-PC', 8443, 'e5f67890'),
        }
    finally:
        r1.stop()
        r2.stop()


def test_setup_wizard_4_steps_and_maintenance_gui_render_cleanly_in_tk(tmp_path):
    """Smoke-render all 4 wizard steps + maintenance GUI in an isolated subprocess so
    Tk/Tcl objects are never garbage-collected from background pytest/anyio threads."""
    import subprocess
    import sys

    _state, _info, ca_path, _trust = _make_server_trust(tmp_path)
    agent_dir = tmp_path / 'tk-agent-data'
    agent_dir.mkdir()
    script = (
        'import sys, tkinter as tk\n'
        'from pathlib import Path\n'
        'try:\n'
        '    p = tk.Tk(); p.withdraw(); p.destroy()\n'
        'except tk.TclError as exc:\n'
        '    print("SKIP_TK:", exc); sys.exit(42)\n'
        'from agent import setup_wizard, maintenance_gui\n'
        'orig = tk.Tk.mainloop\n'
        'titles = []\n'
        'def smoke(self, n=0):\n'
        '    self.update_idletasks(); self.update(); titles.append(self.title()); self.destroy()\n'
        'tk.Tk.mainloop = smoke\n'
        f'trust_dir = Path({str(ca_path.parent)!r})\n'
        f'agent_dir = Path({str(agent_dir)!r})\n'
        'for step in (1, 2, 3, 4):\n'
        '    setup_wizard.launch_tk_wizard(default_trust_dir=trust_dir, data_dir=agent_dir, initial_step=step, preview_mode=True)\n'
        'maintenance_gui.launch_maintenance_gui(data_dir=agent_dir)\n'
        'assert len(titles) == 5, titles\n'
    )
    proc = subprocess.run([sys.executable, '-c', script], cwd=str(ROOT), capture_output=True, text=True, timeout=20)
    if proc.returncode == 42:
        pytest.skip(f'Tk display unavailable on this host: {proc.stdout.strip()}')
    assert proc.returncode == 0, f'Tk smoke failed: {proc.stderr}\n{proc.stdout}'

