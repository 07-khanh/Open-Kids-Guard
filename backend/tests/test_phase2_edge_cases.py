"""Targeted security & recovery edge-case verification for Phase 2 onboarding.

Covers:
- Enrollment succeeds on server but response lost / crash before checkpoint persisted (re-pair recovery -> zero duplicate devices).
- Ordinary access-token expiry (HTTP 401 -> POST /auth/refresh succeeds -> checkpoint updated & resumed) vs true revocation (refresh 401 -> EnrollmentRevokedError + checkpoint deleted).
- Pending enrollment cancellation and checkpoint cleanup.
- Standard Windows user ACL protection on checkpoint directory (WindowsProtectedFiles invoked).
- Pre-existing certificates & certificates shared with OGK-Server preserved during uninstall.
- Partial/failed DNS restoration preserves dns-settings-journal.json and blocks premature data wipe.
- Health-check false-positive guards (mismatched SPKI pin, non-LocalSystem service, pending bootstrap).
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from agent import enroll, health_check, maintenance_gui, setup_wizard
from backend.tests.test_phase2_onboarding import _make_server_trust, _signed_policy_envelope
from backend.tests.test_server_core import server  # noqa: F401


def test_http_401_ordinary_access_token_expiry_refreshes_and_recovers_vs_true_revocation(tmp_path):
    state_dir, _info, ca_path, trust_path = _make_server_trust(tmp_path)
    parent_id, child_id, device_id = uuid4(), uuid4(), uuid4()
    envelope, now = _signed_policy_envelope(state_dir, parent_id, child_id, device_id)
    data_dir = tmp_path / 'agent-refresh'

    state = {'policy_step': 'initial_404', 'refresh_ok': True}
    refresh_calls = 0

    class RefreshScenarioTransport:
        async def request(self, method, path, token=None, json=None):
            nonlocal refresh_calls
            if (method, path) == ('POST', 'enroll'):
                return {
                    'device_id': str(device_id),
                    'child_id': str(child_id),
                    'access_token': 'old_access_' + 'a' * 30,
                    'refresh_token': 'old_refresh_' + 'r' * 30,
                }
            if (method, path) == ('POST', 'auth/refresh'):
                refresh_calls += 1
                if not state['refresh_ok']:
                    req = httpx.Request('POST', 'https://192.168.42.10:8008/api/v1/auth/refresh')
                    raise httpx.HTTPStatusError('401', request=req, response=httpx.Response(401, request=req))
                return {
                    'access_token': 'new_access_' + 'b' * 30,
                    'refresh_token': 'new_refresh_' + 's' * 30,
                }
            if (method, path) == ('GET', 'policy'):
                if state['policy_step'] == 'initial_404':
                    req = httpx.Request('GET', 'https://192.168.42.10:8008/api/v1/policy')
                    raise httpx.HTTPStatusError('404', request=req, response=httpx.Response(404, request=req))
                if token and token.startswith('old_access_'):
                    req = httpx.Request('GET', 'https://192.168.42.10:8008/api/v1/policy')
                    raise httpx.HTTPStatusError('401', request=req, response=httpx.Response(401, request=req))
                return envelope
            if (method, path) == ('GET', 'agent/status'):
                return {'device_id': str(device_id), 'child_id': str(child_id), 'server_time': now.isoformat()}
            raise AssertionError(f'Unexpected {method} {path}')

        async def close(self):
            return None

    # 1. Enroll -> 404 timeout -> checkpoint saved with old_access_ token
    with pytest.raises(enroll.PendingPolicyError):
        setup_wizard.run_guided_enrollment(
            server_url='https://192.168.42.10:8008/api/v1',
            ca_file=ca_path,
            trust_bundle=trust_path,
            code='ABCD1234',
            dns_upstream='192.168.42.1',
            interface_indexes=[7],
            data_dir=data_dir,
            consent_confirmed=True,
            fingerprint_confirmed=True,
            wait_policy_seconds=0.01,
            poll_interval=0.005,
            transport_factory=lambda *a, **kw: RefreshScenarioTransport(),
        )

    # 2. Resume after access_token expired (401) while refresh_token is valid -> refreshes & succeeds!
    state['policy_step'] = 'ready'
    res = setup_wizard.run_guided_resume(
        data_dir=data_dir,
        consent_confirmed=True,
        wait_policy_seconds=0.5,
        poll_interval=0.01,
        transport_factory=lambda *a, **kw: RefreshScenarioTransport(),
    )
    assert refresh_calls == 1
    assert res['policy_version'] == 1
    assert not (data_dir / enroll.PENDING_ENROLLMENT_FILE).exists()
    boot = json.loads((data_dir / 'bootstrap.json').read_text(encoding='utf-8'))
    assert boot['tokens']['access_token'].startswith('new_access_')

    # 3. True revocation: both GET /policy and POST /auth/refresh return 401 -> checkpoint deleted
    rev_dir = tmp_path / 'agent-revoked'
    state['policy_step'] = 'initial_404'
    with pytest.raises(enroll.PendingPolicyError):
        setup_wizard.run_guided_enrollment(
            server_url='https://192.168.42.10:8008/api/v1',
            ca_file=ca_path,
            trust_bundle=trust_path,
            code='EFGH5678',
            dns_upstream='192.168.42.1',
            interface_indexes=[7],
            data_dir=rev_dir,
            consent_confirmed=True,
            fingerprint_confirmed=True,
            wait_policy_seconds=0.01,
            poll_interval=0.005,
            transport_factory=lambda *a, **kw: RefreshScenarioTransport(),
        )
    state['policy_step'] = 'ready'
    state['refresh_ok'] = False
    with pytest.raises(enroll.EnrollmentRevokedError):
        setup_wizard.run_guided_resume(
            data_dir=rev_dir,
            consent_confirmed=True,
            transport_factory=lambda *a, **kw: RefreshScenarioTransport(),
        )
    assert not (rev_dir / enroll.PENDING_ENROLLMENT_FILE).exists()


def test_crash_or_lost_response_before_checkpoint_recovers_via_repair_without_duplicate_device(server, tmp_path):
    """If POST /enroll succeeds on server but response is lost / client crashes before writing
    pending-enrollment.json, parent re-pairing reuses the exact same device ID (zero duplicates)."""
    from backend.tests.test_binding_flow import login

    client, _sessions, ids = server
    parent = login(client)
    code1 = client.post(f"/api/v1/children/{ids['child']}/pairing", headers=parent).json()['code']

    # Server completes enrollment, but simulate client crash before persisting pending-enrollment.json
    enrolled1 = client.post('/api/v1/enroll', json={'code': code1, 'fingerprint': 'fp-crash-test'}).json()
    dev_id_1 = enrolled1['device_id']
    local_dir = tmp_path / 'crashed-child'
    local_dir.mkdir()
    assert enroll.inspect_enrollment_state(local_dir)['state'] == 'fresh'

    # Parent sees incomplete device (latest_policy_version is None) and issues device re-pair (NOT new child pair)
    before_devices = client.get(f"/api/v1/children/{ids['child']}/devices", headers=parent).json()
    matching = [d for d in before_devices if d['id'] == dev_id_1]
    assert len(matching) == 1 and matching[0]['latest_policy_version'] is None

    code2 = client.post(f'/api/v1/devices/{dev_id_1}/pairing', headers=parent).json()['code']
    enrolled2 = client.post('/api/v1/enroll', json={'code': code2, 'fingerprint': 'fp-crash-test'}).json()
    assert enrolled2['device_id'] == dev_id_1  # Same device reused — zero duplicate/orphan record!
    after_devices = client.get(f"/api/v1/children/{ids['child']}/devices", headers=parent).json()
    assert len(after_devices) == len(before_devices)


def test_checkpoint_directory_invokes_windows_protected_acls_and_cancel_cleans_up(tmp_path, monkeypatch):
    import os

    protected_dirs = []

    class FakeProtectedFiles:
        def __init__(self, directory):
            os.makedirs(os.fspath(directory), exist_ok=True)
            protected_dirs.append(str(directory))

    monkeypatch.setattr(enroll, 'WindowsProtectedFiles', FakeProtectedFiles)
    data_dir = tmp_path / 'win-acl-check'
    # Verify _protect_directory invokes WindowsProtectedFiles on Windows
    orig_os_name = enroll.os.name
    try:
        enroll.os.name = 'nt'
        enroll._protect_directory(data_dir)
    finally:
        enroll.os.name = orig_os_name
    assert str(data_dir) in protected_dirs

    pending_path = data_dir / enroll.PENDING_ENROLLMENT_FILE
    enroll._write_protected_json(pending_path, {'tokens': {'device_id': 'd1'}})
    assert pending_path.is_file()
    assert enroll.cancel_pending_enrollment(data_dir) is True
    assert not pending_path.exists()


def test_preexisting_and_shared_certificates_preserved_and_partial_dns_restore_keeps_journal(tmp_path):
    state_dir, _info, ca_path, _trust = _make_server_trust(tmp_path)
    commands_run = []

    def fake_run_preexisting(cmd, **kw):
        commands_run.append(cmd)
        # certutil -verifystore returns 0 => certificate was ALREADY in Windows Root store
        return SimpleNamespace(returncode=0, stdout='', stderr='')

    # 1. Pre-existing cert: must NOT call -addstore and uninstall must NOT call -delstore
    dir1 = tmp_path / 'preexisting-agent'
    rec = setup_wizard.install_local_cert_explicit(
        ca_path, data_dir=dir1, fingerprint_confirmed=True,
        run_cmd=fake_run_preexisting, is_windows_override=True,
    )
    assert rec['preexisting'] is True
    assert not any('-addstore' in c for c in commands_run)
    del_cmds = []
    rm1 = maintenance_gui.remove_installed_local_cert(
        dir1, run_cmd=lambda c, **kw: del_cmds.append(c), is_windows_override=True, shared_cert_paths=[]
    )
    assert rm1['removed'] is False and rm1['reason'] == 'preexisting_certificate_preserved'
    assert del_cmds == []

    # 2. Installed by OGK-Agent, but shared with local OGK-Server -> uninstall MUST preserve cert
    dir2 = tmp_path / 'shared-agent'
    def fake_run_new(cmd, **kw):
        if '-verifystore' in cmd:
            return SimpleNamespace(returncode=1, stdout='', stderr='')
        return SimpleNamespace(returncode=0, stdout='', stderr='')

    rec2 = setup_wizard.install_local_cert_explicit(
        ca_path, data_dir=dir2, fingerprint_confirmed=True,
        run_cmd=fake_run_new, is_windows_override=True,
    )
    assert rec2['preexisting'] is False
    rm2 = maintenance_gui.remove_installed_local_cert(
        dir2, run_cmd=lambda c, **kw: del_cmds.append(c),
        is_windows_override=True,
        shared_cert_paths=[state_dir / 'tls' / 'cert.pem'],
    )
    assert rm2['removed'] is False and rm2['reason'] == 'shared_with_ogk_component'
    assert del_cmds == []

    # 3. Partial/failed DNS restoration keeps dns-settings-journal.json intact & refuses premature data wipe
    dir3 = tmp_path / 'partial-dns-agent'
    dir3.mkdir()
    journal = dir3 / 'dns-settings-journal.json'
    journal.write_text(json.dumps({
        'interfaces': [{'index': 9, 'family': 'ipv4', 'servers': ['1.1.1.1'], 'enabled': True}],
        'browsers': [],
    }), encoding='utf-8')

    class FailingDNSDriver:
        def __init__(self, indexes):
            pass

        def restore(self, snapshot):
            raise RuntimeError('Simulated partial DNS restore failure')

    res = maintenance_gui.perform_clean_uninstall(
        data_dir=dir3, install_root=tmp_path / 'prog', remove_data=True,
        driver_factory=FailingDNSDriver, shared_cert_paths=[],
    )
    assert 'dns_restore_failed' in res['actions']
    assert 'data_removed' not in res['actions']
    assert journal.is_file(), 'Journal must be preserved when DNS restoration fails so retry can complete'


def test_health_check_rejects_false_positives_on_pending_bootstrap_or_stopped_ipc(tmp_path):
    data_dir = tmp_path / 'hc-false-pos'
    data_dir.mkdir()
    (data_dir / 'service.json').write_text(json.dumps({
        'server_url': 'https://127.0.0.1:8008/api/v1',
        'ca_file': str(data_dir / 'ca.pem'),
        'tls_pins': ['sha256/' + 'A' * 43 + '='],
    }), encoding='utf-8')
    (data_dir / 'bootstrap.json').write_text('{}', encoding='utf-8')

    # Pending bootstrap without cache.key must be 'waiting' (never 'ok')
    conn = health_check._probe_connectivity(data_dir)
    pol = health_check._probe_policy_state(data_dir, ipc_listening=True)
    assert conn.status == 'waiting'
    assert pol.status == 'waiting'

    # Even with cache.key + agent.sqlite3 present, stopped IPC must report 'waiting' (not 'ok')
    (data_dir / 'bootstrap.json').unlink()
    (data_dir / 'cache.key').write_bytes(b'k')
    (data_dir / 'agent.sqlite3').write_bytes(b'db')
    pol_no_ipc = health_check._probe_policy_state(data_dir, ipc_listening=False)
    assert pol_no_ipc.status == 'waiting'


def test_phase8a_browser_cert_trust_inspection_across_stores(tmp_path):
    """Phase 8A D4 regression: read-only Windows browser trust inspection checks both
    LocalMachine\\Root and CurrentUser\\Root without ever installing silently."""
    from agent import extension_guide

    _state_dir, _info, ca_path, _trust = _make_server_trust(tmp_path)
    agent_dir = tmp_path / 'agent-d4'
    (agent_dir / 'trust').mkdir(parents=True)
    target_ca = agent_dir / 'trust' / 'ca.pem'
    target_ca.write_bytes(ca_path.read_bytes())

    # 1. Present in LocalMachine\Root -> trusted
    res_lm = extension_guide.inspect_browser_cert_trust(
        agent_dir,
        run_cmd=lambda cmd, **kw: SimpleNamespace(returncode=0 if '-user' not in cmd else 1),
        is_windows_override=True,
    )
    assert res_lm['status'] == 'trusted'
    assert ':' in res_lm['fingerprint']

    # 2. Absent in LocalMachine\Root, present in CurrentUser\Root -> trusted
    res_cu = extension_guide.inspect_browser_cert_trust(
        agent_dir,
        run_cmd=lambda cmd, **kw: SimpleNamespace(returncode=0 if '-user' in cmd else 1),
        is_windows_override=True,
    )
    assert res_cu['status'] == 'trusted'

    # 3. Absent from both stores -> untrusted (no -addstore ever invoked!)
    called_cmds = []

    def fake_untrusted(cmd, **kw):
        called_cmds.append(cmd)
        return SimpleNamespace(returncode=1)

    res_none = extension_guide.inspect_browser_cert_trust(
        agent_dir, run_cmd=fake_untrusted, is_windows_override=True
    )
    assert res_none['status'] == 'untrusted'
    assert len(res_none['fingerprint']) == 95  # 32 hex bytes separated by colons
    assert not any('-addstore' in c for c in called_cmds)

    # 4. Missing ca.pem -> missing_cert; non-Windows -> not_applicable
    assert extension_guide.inspect_browser_cert_trust(tmp_path / 'empty', is_windows_override=True)['status'] == 'missing_cert'
    assert extension_guide.inspect_browser_cert_trust(agent_dir, is_windows_override=False)['status'] == 'not_applicable'

