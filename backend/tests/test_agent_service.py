"""Milestone 5 integration: real API/SQLite, TLS sockets and injected desktop."""
import asyncio
import base64
import copy
import hashlib
import ipaddress
import json
import ssl
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from agent.local_cache import LocalCache, QueuePressure, SQLiteCounterStore
from agent.loopback import CompanionBridge, Observation, create_ipc
from agent.secure_transport import SecureTransport, PinMismatch
from agent.service_cli import DevelopmentProtection
from agent.service_platform import issue_session
from agent.service_runtime import AgentService
from agent.sync_engine import SyncEngine, CommandProcessor
from agent.time_enforcer import TimeEnforcer, TimePolicy, SessionObservation
from agent.trusted_clock import TrustedClock
from shared.contracts.events import ActivityEvent
from shared.contracts.policy import Policy, DomainCategory, sign_policy, PolicyVerificationError

# Use the isolated mounted-server fixture rather than a second mock server schema.
from test_server_core import server, login, enroll, publish, bearer


NOW = datetime(2026, 11, 30, 2, tzinfo=timezone.utc)


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv('OGK_DEVELOPMENT_KEY', base64.b64encode(b'k' * 32).decode())
    value = LocalCache(tmp_path / 'local', DevelopmentProtection(tmp_path / 'local'))
    yield value
    value.close()


def signed_policy():
    key = Ed25519PrivateKey.generate()
    policy = Policy(policy_id=uuid4(), parent_id=uuid4(), child_id=uuid4(), device_id=uuid4(),
        policy_version=1, key_id='lab', issued_at=NOW, expires_at=NOW + timedelta(days=7),
        daily_quotas={'weekday_seconds': 5400, 'weekend_seconds': 7200}, weekly_schedule='1' * 336,
        category_rules=[{'category': c, 'action': 'allow'} for c in DomainCategory],
        nt6_allowlist={'school_portals': ['school.example']}, safesearch=[
            {'provider': 'google', 'query_domains': ['google.com'], 'cname': 'forcesafesearch.google.com'},
            {'provider': 'bing', 'query_domains': ['bing.com'], 'cname': 'strict.bing.com'}])
    return sign_policy(policy, key), key


def setup_engine(cache, transport=None):
    elapsed = [0.0]
    clock = TrustedClock(cache, elapsed=lambda: elapsed[0], boot_id='test-boot')
    clock.reconcile(NOW)
    envelope, key = signed_policy()
    policy = envelope.policy
    identity = {name: str(getattr(policy, name)) for name in ('device_id', 'child_id', 'parent_id')}
    counter = TimeEnforcer.provision(TimePolicy(5400, 7200, '1' * 336), NOW,
        monotonic=0, observation=SessionObservation(True, 0))
    bridge = CompanionBridge(issue_session(1, 'S-1-5-21-1'), monotonic=lambda: elapsed[0])
    effects = []
    async def changed(command, status):
        effects.append((command.action, status))
    engine = SyncEngine(cache=cache, clock=clock, transport=transport, identity=identity,
        keys={'lab': key.public_key()}, counter=counter, bridge=bridge,
        on_policy=lambda _: None, on_command=changed)
    engine.accept_policy(envelope.model_dump(mode='json'))
    return engine, elapsed, effects, key


def command(engine, action, sequence=1):
    value = dict(command_id=str(uuid4()), device_id=engine.identity['device_id'],
        child_id=engine.identity['child_id'], sequence=sequence, action=action,
        issued_at=NOW.isoformat(), expires_at=(NOW + timedelta(minutes=5)).isoformat())
    if action == 'add_15m':
        value['period_id'] = str(engine.period_id())
    if action == 'wipe_local_data':
        value['deletion_id'] = str(uuid4())
    return value


def test_runtime_rejects_tampering_rollback_and_equal_version_conflict(cache):
    engine, _, _, key = setup_engine(cache)
    original = cache.get('policy')
    forged = copy.deepcopy(original)
    forged['policy']['weekly_schedule'] = '0' * 336
    with pytest.raises(PolicyVerificationError):
        engine.accept_policy(forged)
    conflict = sign_policy(engine.policy.model_copy(update={'weekly_schedule': '0' * 336}), key)
    with pytest.raises(ValueError, match='conflicting'):
        engine.accept_policy(conflict.model_dump(mode='json'))
    newer = sign_policy(engine.policy.model_copy(update={'policy_version': 2}), key)
    engine.accept_policy(newer.model_dump(mode='json'))
    with pytest.raises(PolicyVerificationError, match='rollback'):
        engine.accept_policy(original)
    assert cache.get('policy')['policy']['policy_version'] == 2


def test_seven_day_expiry_survives_restart_wall_changes_and_ambiguous_reboot(cache):
    engine, elapsed, _, _ = setup_engine(cache)
    elapsed[0] = 7 * 86400 - 1
    assert not engine.clock.expired(engine.policy)
    engine.clock.save()
    restarted = TrustedClock(cache, elapsed=lambda: elapsed[0], boot_id='test-boot')
    assert not restarted.expired(engine.policy)
    elapsed[0] += 1
    assert restarted.expired(engine.policy)
    assert engine.clock.now() == engine.policy.expires_at
    rebooted = TrustedClock(cache, elapsed=lambda: 1, boot_id='new-boot')
    assert rebooted.expired(engine.policy)


def test_local_cache_encrypts_payloads_and_pressure_preserves_existing_records(cache):
    cache.put('tokens', {'access_token': 'private-access-token'})
    cache.enqueue('appeal', {'reason': 'private-appeal'})
    values = b''.join(row[0] for row in cache.db.execute('SELECT value FROM state'))
    values += b''.join(row[0] for row in cache.db.execute('SELECT value FROM outbox'))
    assert b'private-access-token' not in values and b'private-appeal' not in values
    cache.max_bytes = 1
    with pytest.raises(QueuePressure):
        cache.enqueue('activity', {'subject': 'new.exe'})
    assert cache.get('tokens')['access_token'] == 'private-access-token'
    assert cache.rows('appeal')[0][1]['reason'] == 'private-appeal'
    assert cache.get('queue_pressure') is True


def test_idempotent_commands_order_expiry_and_grant_survive_restart(cache):
    async def exercise():
        engine, _, effects, _ = setup_engine(cache)
        engine.commands.visible = lambda: True
        unlock = command(engine, 'unlock', 9)
        await engine.commands.apply(unlock)
        await engine.commands.apply(command(engine, 'lock_now', 8))
        assert not cache.get('command_state')['manual_lock']
        assert effects == [('unlock', 'applied')]
        grant = command(engine, 'add_15m', 2)
        first = await engine.commands.apply(grant)
        # New processor instance simulates service restart against the same DB.
        processor = CommandProcessor(cache, engine.clock, device_id=engine.identity['device_id'],
            child_id=engine.identity['child_id'], period_id=engine.period_id,
            changed=engine.commands.changed, visible=lambda: True)
        assert await processor.apply(grant) == first
        assert len(cache.get('command_state')['grants']) == 1
        old = command(engine, 'lock_now', 10)
        old['expires_at'] = (NOW - timedelta(seconds=1)).isoformat()
        old['issued_at'] = (NOW - timedelta(minutes=1)).isoformat()
        assert (await processor.apply(old)).status == 'expired'
        wrong = command(engine, 'unlock', 11)
        wrong['device_id'] = str(uuid4())
        with pytest.raises(ValueError, match='binding'):
            await processor.apply(wrong)
    asyncio.run(exercise())


def test_shared_quota_baseline_never_becomes_local_usage(cache):
    engine, _, _, _ = setup_engine(cache)
    engine.counter.state.used_seconds = 120
    cache.put('quota', {'period_id': str(engine.period_id()), 'remaining_seconds': 300, 'local_baseline': 100})
    assert engine.remaining() == 280
    assert engine.counter.state.used_seconds == 120
    engine.counter.state.used_seconds += 400
    assert engine.remaining() == 0
    # Retry/restart cannot reset the last confirmed shared remainder.
    assert cache.get('quota')['remaining_seconds'] == 300


def ipc_headers(bridge):
    return {'Authorization': 'Bearer ' + bridge.session.token.get_secret_value(),
        'X-MMT-Session-ID': str(bridge.session.session_id),
        'X-MMT-Windows-Session-ID': str(bridge.session.windows_session_id)}


def test_loopback_token_origin_host_peer_and_session_binding(cache):
    engine, elapsed, _, _ = setup_engine(cache)
    bridge = engine.bridge
    with TestClient(create_ipc(bridge), base_url='http://127.0.0.1:8765', client=('127.0.0.1', 4567)) as client:
        headers = ipc_headers(bridge)
        body = dict(session_id=str(bridge.session.session_id), ts=NOW.isoformat(), icon_visible=True,
                    unlocked=True, idle_seconds=1)
        assert client.post('/v1/tray/heartbeat', json=body).status_code == 403
        assert client.post('/v1/tray/heartbeat', headers=headers, json=body).status_code == 200
        assert bridge.visible()
        for changed in ({'Authorization': 'Bearer invalid'}, {'Origin': 'https://evil.example'},
                        {'Host': 'evil.example'}, {'X-MMT-Windows-Session-ID': '2'},
                        {'X-MMT-Session-ID': str(uuid4())}):
            assert client.post('/v1/tray/heartbeat', headers={**headers, **changed}, json=body).status_code == 403
        body['session_id'] = str(uuid4())
        assert client.post('/v1/tray/heartbeat', headers=headers, json=body).status_code == 403
        elapsed[0] = 7
        assert not bridge.visible()
        bridge.stop()
        assert client.get('/v1/tray/remaining-time', headers=headers).status_code == 403
    with TestClient(create_ipc(bridge), base_url='http://127.0.0.1:8765', client=('10.1.1.2', 4567)) as client:
        assert client.get('/v1/tray/remaining-time', headers=headers).status_code == 403


def test_explanation_ack_required_and_appeals_are_durable_without_unlock(cache):
    from concurrent.futures import ThreadPoolExecutor
    from agent.app_enforcer import AppDecision
    engine, _, _, _ = setup_engine(cache)
    bridge = engine.bridge
    bridge.last_seen, bridge.icon_visible = 0, True
    bridge.appeal_sink = lambda appeal: cache.enqueue('appeal', appeal.model_dump(mode='json'), appeal.request_id)
    with TestClient(create_ipc(bridge), base_url='http://127.0.0.1:8765', client=('127.0.0.1', 1234)) as client:
        headers = ipc_headers(bridge)
        with ThreadPoolExecutor() as pool:
            pending = pool.submit(bridge.notice, AppDecision('game.exe', 'Quy tắc của phụ huynh'))
            deadline = time.monotonic() + 1
            while not bridge.messages and time.monotonic() < deadline:
                time.sleep(0.001)
            message = client.get('/v1/tray/operations', headers=headers).json()
            assert message['reason'] and message['author']
            assert not pending.done()
            assert client.post('/v1/tray/display-receipt', headers=headers,
                json={'message_id': message['message_id'], 'displayed': True}).status_code == 204
            pending.result(timeout=1)
        appeal = dict(request_id=str(uuid4()), session_id=str(bridge.session.session_id), kind='request_more_time')
        assert client.post('/v1/tray/appeals', headers=headers, json=appeal).status_code == 200
        assert client.post('/v1/tray/appeals', headers=headers, json=appeal).status_code == 200
        assert len(cache.rows('appeal')) == 1
        assert not cache.get('command_state', {}).get('manual_lock')


class ServerTransport:
    def __init__(self, client):
        self.client, self.lose_receipt, self.calls = client, False, []

    async def request_with_headers(self, method, path, *, token=None, json=None):
        response = self.client.request(method, '/api/v1/' + path,
            headers={'Authorization': 'Bearer ' + token} if token else {}, json=json)
        response.raise_for_status()
        self.calls.append((method, path, json))
        if path == 'events/batch' and self.lose_receipt:
            self.lose_receipt = False
            raise httpx.ReadTimeout('simulated lost committed response')
        headers = {k.lower(): v for k, v in response.headers.items()}
        body = None if response.status_code == 204 else response.json()
        return body, headers

    async def request(self, method, path, *, token=None, json=None):
        body, _ = await self.request_with_headers(method, path, token=token, json=json)
        return body

    async def close(self):
        pass


def test_offline_batch_retry_reconnect_quota_and_transparency(server, cache):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    envelope = publish(client, ids, tokens, headers)
    from app.crypto import signing_key
    from app import core_models as m
    async def exercise():
        engine, _, _, _ = setup_engine(cache)
        cache.put('policy', None)
        engine.identity = dict(parent_id=ids['parent'], child_id=ids['child'], device_id=tokens['device_id'])
        engine.keys = {'sign-v1': signing_key().public_key()}
        engine.clock.uncertain = True  # replace the synthetic fixture anchor
        engine.clock.reconcile(datetime.now(timezone.utc))
        engine.transport = ServerTransport(client)
        engine.accept_policy(envelope)
        policy = engine.policy
        engine.counter = TimeEnforcer.provision(TimePolicy(5400, 7200, '1'*336), engine.clock.now(),
            monotonic=0, observation=SessionObservation(True, 0))
        engine.counter.state.used_seconds = 45
        cache.put('tokens', tokens)
        event = ActivityEvent(ts=engine.clock.now(), device_id=policy.device_id, child_id=policy.child_id,
            type='app_stop', subject='notepad.exe', duration_sec=45, policy_id=policy.policy_id)
        delivery_id = cache.activity(event)
        engine.transport.lose_receipt = True
        with pytest.raises(httpx.ReadTimeout):
            await engine.upload()
        assert cache.rows('activity')[0][0] == delivery_id
        await engine.upload()
        assert not cache.rows('activity')
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo(policy.timezone)).date()
        base = policy.daily_quotas.weekend_seconds if today.weekday() >= 5 else policy.daily_quotas.weekday_seconds
        await engine.cycle()
        assert engine.remaining() == base - 45
        await engine.cycle()
        with sessions() as db:
            assert db.query(m.Activity).count() == 1
            assert db.query(m.HeartbeatUsage).one().used_seconds == 45
        assert engine.bridge.transparency['events'][0]['subject'] == 'notepad.exe'
    asyncio.run(exercise())


def test_websocket_urgent_command_and_heartbeat_share_durable_queue(server):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    publish(client, ids, tokens, headers)
    from app import core_models as m
    from app.services import core as service
    from shared.contracts.commands import CommandAcknowledgement
    issued = client.post(f"/api/v1/devices/{tokens['device_id']}/commands", headers=headers,
                         json={'action': 'lock_now'})
    assert issued.status_code == 200
    start = time.monotonic()
    with client.websocket_connect('/api/v1/commands', headers=bearer(tokens)) as ws:
        command = ws.receive_json()
        assert command['command_id'] == issued.json()['command_id']
        assert time.monotonic() - start < 5
        ack = CommandAcknowledgement(command_id=command['command_id'], device_id=tokens['device_id'],
            sequence=command['sequence'], ts=service.stamp(), status='applied')
        assert client.post('/api/v1/commands/ack', headers=bearer(tokens), json=ack.model_dump(mode='json')).status_code == 204
    with sessions() as db:
        assert db.get(m.PendingCommand, command['command_id']).status == 'applied'
    # Cross-owner parent cannot issue commands against this device.
    foreign = login(client, 'other')
    assert client.post(f"/api/v1/devices/{tokens['device_id']}/commands", headers=foreign,
                       json={'action': 'unlock'}).status_code == 404


def test_native_components_cancel_and_restore_when_tray_liveness_is_lost(cache):
    async def exercise():
        engine, elapsed, _, key = setup_engine(cache)
        cache.put('counter', engine.counter.state.dump())
        bridge = engine.bridge
        alive = [True]
        bridge.visible = lambda: alive[0]
        bridge.notice = lambda _: None
        restored = []
        settings = SimpleNamespace(restore=lambda: restored.append(True), apply=lambda: None)
        service = AgentService(cache=cache, clock=engine.clock, transport=ServerTransport(None),
            identity=engine.identity, keys={'lab': key.public_key()}, bridge=bridge, processes=lambda: [],
            dns_upstream=lambda _: None, settings=None, dns_port=0, recovery_seconds=0.01)
        async def idle():
            await asyncio.Future()
        service.engine.heartbeat_loop = service.engine.websocket_loop = service.engine.outbox_loop = service.engine.browser_loop = idle
        task = asyncio.create_task(service.run(serve_ipc=False))
        deadline = time.monotonic() + 2
        while (service.dns is None or service.dns.tcp is None) and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
        assert service.dns.tcp is not None
        # Attach a restoration spy after starting the unprivileged ephemeral DNS
        # listener; production SettingsTransaction is tested in DNS acceptance.
        service.dns.settings = settings
        alive[0] = False
        with pytest.raises((ExceptionGroup, RuntimeError)):
            await asyncio.wait_for(task, 3)
        assert service.stopping and bridge.stopped and service.worker._stopped
        assert service.dns.tcp is None and service.dns.udp is None
        assert restored
    asyncio.run(exercise())


def test_real_tls_pins_checked_before_http_or_websocket_credentials(tmp_path):
    from websockets.asyncio.server import serve
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, 'localhost')])
    certificate = x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key()).serial_number(
        x509.random_serial_number()).not_valid_before(datetime.now(timezone.utc)-timedelta(minutes=1)).not_valid_after(
        datetime.now(timezone.utc)+timedelta(days=1)).add_extension(
        x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]), False).sign(key, hashes.SHA256())
    cert_path, key_path = tmp_path / 'cert.pem', tmp_path / 'key.pem'
    cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_path, key_path)
    spki = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    pin = 'sha256/' + base64.b64encode(hashlib.sha256(spki).digest()).decode()
    bad_pin = 'sha256/' + base64.b64encode(b'x'*32).decode()

    async def exercise():
        seen = []
        async def http(reader, writer):
            data = await reader.read(16384)
            seen.append(data)
            if data:
                writer.write(b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}')
                await writer.drain()
            writer.close()
            await writer.wait_closed()
        listener = await asyncio.start_server(http, '127.0.0.1', 0, ssl=context)
        port = listener.sockets[0].getsockname()[1]
        good = SecureTransport(f'https://127.0.0.1:{port}', cafile=str(cert_path), pins=[pin])
        bad = SecureTransport(f'https://127.0.0.1:{port}', cafile=str(cert_path), pins=[bad_pin])
        try:
            with pytest.raises(PinMismatch):
                await bad.request('GET', 'policy', token='must-never-be-sent')
            await good.request('GET', 'policy', token='allowed-token')
            assert all(b'must-never-be-sent' not in data for data in seen)
            assert any(b'allowed-token' in data for data in seen)
        finally:
            await good.close()
            await bad.close()
            listener.close()
            await listener.wait_closed()
        ws_seen = []
        async def handle(socket):
            ws_seen.append(socket.request.headers.get('Authorization'))
            await socket.send('{"action":"lock_now"}')
        async with serve(handle, '127.0.0.1', 0, ssl=context) as listener:
            port = listener.sockets[0].getsockname()[1]
            good = SecureTransport(f'https://127.0.0.1:{port}', cafile=str(cert_path), pins=[pin])
            bad = SecureTransport(f'https://127.0.0.1:{port}', cafile=str(cert_path), pins=[bad_pin])
            try:
                with pytest.raises(PinMismatch):
                    async with bad.commands('must-never-be-sent'):
                        pass
                async with good.commands('allowed-token') as socket:
                    assert json.loads(await socket.recv())['action'] == 'lock_now'
                assert ws_seen == ['Bearer allowed-token']
            finally:
                await good.close()
                await bad.close()
    asyncio.run(exercise())


def enrolled_engine(cache, client, ids, tokens, envelope):
    from app.crypto import signing_key
    clock = TrustedClock(cache, elapsed=time.monotonic, boot_id='test')
    clock.reconcile(datetime.now(timezone.utc))
    policy = Policy.model_validate(envelope['policy'])
    counter = TimeEnforcer.provision(TimePolicy(5400, 7200, '1' * 336), clock.now(),
        monotonic=time.monotonic(), observation=SessionObservation(True, 0))
    bridge = CompanionBridge(issue_session(1, 'S-1-5-21-1'))
    bridge.visible = lambda: True
    async def changed(command, status):
        pass
    engine = SyncEngine(cache=cache, clock=clock, transport=ServerTransport(client),
        identity=dict(parent_id=ids['parent'], child_id=ids['child'], device_id=tokens['device_id']),
        keys={'sign-v1': signing_key().public_key()}, counter=counter, bridge=bridge,
        on_policy=lambda _: None, on_command=changed)
    cache.put('tokens', tokens)
    engine.accept_policy(envelope)
    return engine


@pytest.mark.parametrize('end_session', ['logout', 'expiry'])
def test_dashboard_session_end_does_not_stop_timing_or_lock_enforcement(server, cache, end_session):
    from app import core_models as m
    from app.services import core_auth as auth
    from test_pin_extension import extension
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    envelope = publish(client, ids, tokens, parent)
    command = client.post(f'/api/v1/devices/{tokens["device_id"]}/commands',
        json={'action': 'lock_now'}, headers=parent).json()
    extension_headers, result = extension(client, tokens)
    engine = enrolled_engine(cache, client, ids, tokens, envelope)
    cache.put('counter', engine.counter.state.dump())
    from app.crypto import signing_key
    bridge = engine.bridge
    bridge.observe = lambda: SessionObservation(True, 0)
    effects = []
    bridge.notice = lambda decision: effects.append('explanation')
    bridge.lock = lambda: effects.append('native_lock')
    runtime = AgentService(cache=cache, clock=engine.clock, transport=engine.transport,
        identity=engine.identity, keys={'sign-v1': signing_key().public_key()}, bridge=bridge,
        processes=lambda: [], dns_upstream=lambda _: None, dns_port=0)
    # Rebase the observation clock to make measurement deterministic.
    runtime.counter = TimeEnforcer(runtime.counter.policy, runtime.counter.state, monotonic=0,
        observation=SessionObservation(True, 0))
    runtime.engine.counter = runtime.counter
    start = runtime.counter.state.used_seconds
    if end_session == 'logout':
        assert client.post('/api/v1/auth/logout', headers={'X-CSRF-Token': result.json()['csrf_token']}).status_code == 204
    else:
        with sessions.begin() as db:
            db.get(m.Session, auth.digest(client.cookies.get(auth.COOKIE))).expires = auth.now()-1
    assert client.get('/api/v1/children').status_code == 401
    assert runtime.active()
    for elapsed in range(1, 6):
        runtime.counter.tick(monotonic=elapsed, wall_time=runtime.clock.now()+timedelta(seconds=elapsed),
            observation=SessionObservation(True, 0))
    assert runtime.counter.state.used_seconds == start+5
    async def exercise():
        await runtime.engine.quota_heartbeat()
        await runtime.engine.commands.apply(command)
    asyncio.run(exercise())
    assert effects == ['explanation', 'native_lock']
    assert client.post('/api/v1/extension/pulse', headers=extension_headers, json={}).status_code == 204
    assert client.get('/api/v1/agent/status', headers=bearer(tokens)).status_code == 200


def test_agent_policy_overlap_rejects_retired_cached_key_and_rollback(server, cache):
    from app.crypto import signing_key
    from test_server_core import policy_data
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    old = publish(client, ids, tokens, parent)
    engine = enrolled_engine(cache, client, ids, tokens, old)
    next_key = Ed25519PrivateKey.generate()
    engine.keys['next'] = next_key.public_key()
    from shared.contracts.policy import sign_policy
    next_policy = Policy.model_validate({**policy_data(ids, tokens, 2), 'key_id': 'next'})
    next_envelope = sign_policy(next_policy, next_key).model_dump(mode='json')
    engine.accept_policy(next_envelope)
    engine.keys = {'next': next_key.public_key()}
    engine.accept_policy(next_envelope, cached=True)
    with pytest.raises(PolicyVerificationError):
        engine.accept_policy(old, cached=True)
    with pytest.raises(PolicyVerificationError):
        engine.accept_policy(sign_policy(next_policy.model_copy(update={'policy_version': 1}), next_key).model_dump(mode='json'))
    engine.keys = {'sign-v1': signing_key().public_key()}
    with pytest.raises(PolicyVerificationError):
        engine.accept_policy(next_envelope, cached=True)


def test_two_device_offline_usage_reconciles_once_and_grant_is_shared(server, cache, tmp_path):
    client, sessions, ids = server
    headers = login(client)
    first_tokens, _ = enroll(client, ids, headers)
    first_policy = publish(client, ids, first_tokens, headers)
    second_tokens, _ = enroll(client, ids, headers)
    second_policy = publish(client, ids, second_tokens, headers)
    other_dir = tmp_path / 'second'
    other = LocalCache(other_dir, DevelopmentProtection(other_dir))
    async def exercise():
        first = enrolled_engine(cache, client, ids, first_tokens, first_policy)
        second = enrolled_engine(other, client, ids, second_tokens, second_policy)
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo(first.policy.timezone)).date()
        base = first.policy.daily_quotas.weekend_seconds if today.weekday() >= 5 else first.policy.daily_quotas.weekday_seconds
        first.counter.state.used_seconds = 60
        second.counter.state.used_seconds = 100
        await first.cycle()
        await second.cycle()
        await first.cycle()
        assert first.remaining() == second.remaining() == base - 160
        first.online = second.online = False
        first.counter.state.used_seconds += 10
        second.counter.state.used_seconds += 20
        assert first.remaining() == base - 170 and second.remaining() == base - 180
        await first.cycle()
        await second.cycle()
        await first.cycle()
        assert first.remaining() == second.remaining() == base - 190
        issued = client.post(f"/api/v1/devices/{first_tokens['device_id']}/commands", headers=headers,
                             json={'action': 'add_15m'}).json()
        await first.deliver(issued)
        await first.deliver(issued)
        await first.cycle()
        await second.cycle()
        assert first.remaining() == second.remaining() == base - 190 + 900
        from app import core_models as m
        with sessions() as db:
            assert db.query(m.QuotaGrant).count() == 1
            assert sum(r.used_seconds for r in db.query(m.HeartbeatUsage)) == 190
    try:
        asyncio.run(exercise())
    finally:
        other.close()


def test_wipe_erases_child_cache_retains_dns_recovery_and_only_scoped_ack(server, cache):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    envelope = publish(client, ids, tokens, headers)
    engine = enrolled_engine(cache, client, ids, tokens, envelope)
    cache.put('dns_settings', {'original': 'lab-adapter'})
    cache.enqueue('activity', {'private': 'child-record'})
    issued = client.post(f"/api/v1/devices/{tokens['device_id']}/commands", headers=headers,
                         json={'action': 'wipe_local_data'}).json()
    asyncio.run(engine.deliver(issued))
    assert engine.wiped and cache.get('wiped')['ack']['status'] == 'applied'
    assert cache.get('tokens') is None and cache.get('policy') is None
    assert cache.get('counter') is None and not cache.rows('activity')
    assert cache.get('dns_settings') == {'original': 'lab-adapter'}
    assert 'wipe_token' not in cache.get('wiped')
    with pytest.raises(ValueError, match='resurrection'):
        cache.put('counter', {'used_seconds': 0})
    with pytest.raises(ValueError, match='queued'):
        cache.enqueue('activity', {'subject': 'late.exe'})
    from app import core_models as m
    with sessions() as db:
        assert db.get(m.PendingCommand, issued['command_id']).status == 'applied'


def test_refresh_rotates_once_without_exposing_credentials_to_ipc(server, cache, monkeypatch):
    from app.services import core_auth as auth
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    envelope = publish(client, ids, tokens, headers)
    engine = enrolled_engine(cache, client, ids, tokens, envelope)
    instant = auth.now()
    monkeypatch.setattr(auth, 'now', lambda: instant + 901)
    assert asyncio.run(engine.request('GET', 'agent/status'))['device_id'] == tokens['device_id']
    replacement = cache.get('tokens')
    assert replacement['access_token'] != tokens['access_token']
    assert replacement['refresh_token'] != tokens['refresh_token']
    assert cache.get('refresh_pending') is False
    engine.bridge.remaining = dict(session_id=str(engine.bridge.session.session_id), child_id=ids['child'],
        remaining_seconds=100, source='offline_local', locked=False)
    with TestClient(create_ipc(engine.bridge), base_url='http://127.0.0.1:8765', client=('127.0.0.1', 1234)) as ipc:
        response = ipc.get('/v1/tray/remaining-time', headers=ipc_headers(engine.bridge))
        assert response.status_code == 200
        assert 'token' not in response.text and replacement['access_token'] not in response.text


def test_no_enforcement_or_dns_before_visible_startup(cache):
    async def exercise():
        engine, _, _, key = setup_engine(cache)
        cache.put('counter', engine.counter.state.dump())
        closed = []
        class Transport:
            async def close(self):
                closed.append(True)
        service = AgentService(cache=cache, clock=engine.clock, transport=Transport(),
            identity=engine.identity, keys={'lab': key.public_key()}, bridge=engine.bridge,
            processes=lambda: pytest.fail('hidden collection'), dns_upstream=None,
            dns_port=0, recovery_seconds=0)
        with pytest.raises(RuntimeError, match='did not become visible'):
            await service.run(serve_ipc=False)
        assert service.worker is None and service.dns is None and closed
    asyncio.run(exercise())


def test_runtime_fail_open_suspends_app_time_and_dns_but_keeps_nt6(cache):
    from agent.enforcement_worker import EnforcementWorker
    from agent.domain_filter import DomainFilter
    from agent.dns_proxy import DNSProxy
    from agent.local_cache import SQLiteCounterStore
    import dns.message
    import dns.rrset
    engine, elapsed, _, _ = setup_engine(cache)
    engine.counter.state.used_seconds = 5400
    calls, notices = [], []
    bridge = SimpleNamespace(visible=lambda: True, notice=notices.append,
        observe=lambda: SessionObservation(True, 0), lock=lambda: calls.append('lock'))
    worker = EnforcementWorker(policy=engine.policy, counter=engine.counter, store=SQLiteCounterStore(cache),
        session=bridge, processes=lambda: calls.append('scan') or [], activity_sink=cache.activity,
        security_sink=lambda _: None, tray=bridge, restrictions_active=lambda: not engine.clock.expired(engine.policy))
    elapsed[0] = 7 * 86400
    worker.step(monotonic=1, wall_time=NOW + timedelta(seconds=1))
    assert not calls and len(notices) == 1
    domain_filter = DomainFilter(engine.policy, school_portals=['school.example'], used_seconds=lambda *args: 0)
    assert domain_filter.decision('tongdai111.vn').exempt and domain_filter.decision('school.example').exempt
    async def exercise():
        async def forward(query):
            response = dns.message.make_response(query)
            response.answer.append(dns.rrset.from_text(query.question[0].name, 60, 'IN', 'A', '192.0.2.1'))
            return response
        async def sink(value):
            pass
        proxy = DNSProxy(domain_filter, upstream=forward, activity_sink=sink, tray=bridge,
            trusted_now=engine.clock.now, fault_sink=sink, port=0,
            restrictions_active=lambda: not engine.clock.expired(engine.policy))
        result = await proxy.resolve(dns.message.make_query('tongdai111.vn', 'A'))
        assert result.answer and result.rcode() == 0
    asyncio.run(exercise())


def test_foreground_intervals_use_exact_f3_and_never_change_overall_counter(tmp_path):
    from test_agent_enforcement import worker, MONDAY
    instance, events, _, _, _ = worker(tmp_path, quota=180)
    instance.foreground = lambda: 'notepad.exe'
    for second in range(1, 5):
        instance.step(monotonic=second, wall_time=MONDAY + timedelta(seconds=second), scan_apps=False)
    instance.flush()
    attributed = [e for e in events if e.type == 'app_stop']
    assert len(attributed) == 1
    assert sum(e.duration_sec for e in attributed) == 4
    assert instance.counter.state.used_seconds == 4
    assert events[0].type == 'app_start'
    assert all(set(e.model_dump()) == {'ts','device_id','child_id','type','subject','duration_sec','policy_id'} for e in events)


def test_urgent_commands_and_shared_grant_are_not_blocked_by_outbox(cache):
    async def exercise():
        from shared.contracts.commands import HeartbeatResponse, QuotaSnapshot
        started, release = asyncio.Event(), asyncio.Event()
        engine, _, effects, _ = setup_engine(cache)
        engine.commands.visible = lambda: True
        cache.put('tokens', {'access_token': 'test-access', 'refresh_token': 'test-refresh'})
        event = ActivityEvent(ts=NOW, device_id=engine.identity['device_id'], child_id=engine.identity['child_id'],
            type='app_stop', subject='notepad.exe', duration_sec=1, policy_id=engine.policy.policy_id)
        cache.activity(event)
        class Transport:
            async def request(self, method, path, *, token=None, json=None):
                if path == 'events/batch':
                    started.set()
                    await release.wait()
                    return {'batch_id': json['batch_id'], 'receipts': [dict(
                        idempotency_key=e['idempotency_key'], status='accepted') for e in json['events']]}
                if path == 'heartbeat':
                    return HeartbeatResponse(device_id=engine.identity['device_id'], child_id=engine.identity['child_id'],
                        server_time=NOW, latest_policy_version=1, quota=QuotaSnapshot(period_id=engine.period_id(),
                            day=NOW.date(), limit_seconds=6300, used_seconds=0, remaining_seconds=6300)).model_dump(mode='json')
                return None
        engine.transport = Transport()
        uploading = asyncio.create_task(engine.upload())
        await asyncio.wait_for(started.wait(), 1)
        try:
            assert (await asyncio.wait_for(engine.deliver(command(engine, 'lock_now')), 1)).status == 'applied'
            assert effects == [('lock_now', 'applied')]
            assert not release.is_set()
            assert (await asyncio.wait_for(engine.deliver(command(engine, 'add_15m', 2)), 1)).status == 'applied'
            assert engine.remaining() == 6300
        finally:
            release.set()
            await uploading
    asyncio.run(exercise())


def test_appeal_feedback_is_owned_encrypted_and_child_reads_same_record(server):
    from app import core_models as m
    from sqlalchemy import text
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    appeal = dict(request_id=str(uuid4()), session_id=str(uuid4()), kind='appeal_block',
                  target_type='domain', subject='school.example')
    assert client.post('/api/v1/agent/appeals', headers=bearer(tokens), json=appeal).status_code == 200
    path = f"/api/v1/children/{ids['child']}/requests/{appeal['request_id']}"
    feedback = 'Mẹ đã nhận yêu cầu, mình cùng kiểm tra nhé.'
    assert client.patch(path, headers=headers, json={'feedback': feedback}).status_code == 200
    rows = client.get(f"/api/v1/children/{ids['child']}/requests").json()
    assert client.get('/api/v1/agent/transparency/requests', headers=bearer(tokens)).json() == rows
    with sessions() as db:
        raw = db.execute(text('SELECT feedback FROM v1_requests')).scalar()
        assert feedback not in raw
    foreign = login(client, 'other')
    assert client.patch(path, headers=foreign, json={'feedback': 'forged'}).status_code == 404


def test_wipe_receipt_capability_is_atomic_before_stopping_components(cache):
    async def exercise():
        engine, _, _, _ = setup_engine(cache)
        cache.put('tokens', {'access_token': 'old-device-secret'})
        observed = []
        async def stopped(command, status):
            # Simulate the lifecycle callback just before an abrupt process stop.
            observed.append(cache.get('wiped'))
            assert cache.get('tokens') is None
        engine.commands.changed = stopped
        ack = await engine.commands.apply(command(engine, 'wipe_local_data'), wipe_token='narrow-receipt-only')
        assert ack.status == 'applied'
        assert observed[0]['wipe_token'] == 'narrow-receipt-only'
        assert cache.get('wiped')['ack']['command_id'] == str(ack.command_id)
    asyncio.run(exercise())


def test_override_granted_f3_event_emitted_only_on_applied_override_and_deduplicated(cache):
    async def exercise():
        engine, _, _, key = setup_engine(cache)
        cache.put('counter', engine.counter.state.dump())
        service = AgentService(cache=cache, clock=engine.clock, transport=SimpleNamespace(close=lambda: None),
            identity=engine.identity, keys={'lab': key.public_key()}, bridge=engine.bridge,
            processes=lambda: [], dns_upstream=None, dns_port=0)
        # Applied unlock / add_15m emit deduplicated zero-duration override_granted F3 events.
        unlock_cmd = TypeAdapter(Command).validate_python(command(engine, 'unlock'))
        add_cmd = TypeAdapter(Command).validate_python(command(engine, 'add_15m'))
        lock_cmd = TypeAdapter(Command).validate_python(command(engine, 'lock_now'))
        await service.on_command(unlock_cmd, 'applied')
        await service.on_command(unlock_cmd, 'applied')  # duplicate delivery deduplicated by stable delivery_id
        await service.on_command(add_cmd, 'applied')
        await service.on_command(add_cmd, 'expired')     # non-applied never emits
        await service.on_command(add_cmd, 'failed')      # failed never emits
        await service.on_command(lock_cmd, 'applied')    # lock_now is not an override
        rows = cache.rows('activity', limit=20)
        overrides = [payload for _, payload in rows if payload.get('type') == 'override_granted']
        assert len(overrides) == 2
        assert all(ev['duration_sec'] == 0 and ev['subject'] == 'mmt-agent.exe' for ev in overrides)
    from pydantic import TypeAdapter
    from shared.contracts.commands import Command
    asyncio.run(exercise())


def test_poll_browser_uses_per_response_headers_immune_to_concurrent_requests(cache):
    async def exercise():
        engine, _, _, _ = setup_engine(cache)
        cache.put('tokens', {'access_token': 'tok-1', 'refresh_token': 'ref-1'})
        engine.bridge.foreground_app = 'msedge.exe'
        engine.browser_timing = SimpleNamespace(observe=lambda *a, **kw: None)

        class ConcurrentTransport:
            def __init__(self):
                self.last_headers = {}

            async def request_with_headers(self, method, path, *, token=None, json=None):
                # Simulate another concurrent task overwriting last_headers during await.
                self.last_headers = {'x-unrelated': '1'}
                return {'domain': 'news.example.org'}, {
                    'x-mmt-extension-enforcing': '1',
                    'x-mmt-extension-policy-version': str(engine.policy.policy_version),
                }

            async def request(self, method, path, *, token=None, json=None):
                body, _ = await self.request_with_headers(method, path, token=token, json=json)
                return body

        engine.transport = ConcurrentTransport()
        await engine.poll_browser()
        assert engine.extension_handles_notice() is True
        # Switching foreground away from msedge.exe immediately disables suppression (fallback safe).
        engine.bridge.foreground_app = 'powershell.exe'
        assert engine.extension_handles_notice() is False
    asyncio.run(exercise())


def test_online_startup_reconciles_uncertain_reboot_clock_without_false_expiry(cache):
    from agent.enforcement_worker import EnforcementWorker
    from agent.local_cache import SQLiteCounterStore
    from agent.time_enforcer import SessionObservation
    from datetime import datetime, timezone

    engine, _, _, key = setup_engine(cache)
    cache.put('counter', engine.counter.state.dump())
    # Offline reboot: clock.uncertain=True before expiry shows reboot-reconciliation text, not 7-day expiry.
    notices = []
    tray = SimpleNamespace(visible=lambda: True, recover=lambda: None, notice=notices.append)
    session = SimpleNamespace(observe=lambda: SessionObservation(True, 0), lock=lambda: None)
    worker = EnforcementWorker(
        policy=engine.policy, counter=engine.counter, store=SQLiteCounterStore(cache),
        session=session, processes=lambda: [], activity_sink=lambda _: None,
        security_sink=lambda _: None, tray=tray, restrictions_active=lambda: False,
        clock_uncertain=lambda: True,
    )
    worker.step(monotonic=10.0, wall_time=engine.policy.issued_at, scan_apps=False)
    assert len(notices) == 1
    assert 'khởi động lại' in notices[0].reason
    assert 'Chính sách hết hạn' not in notices[0].reason
    # Once restrictions resume, _expired_notice resets so genuine later expiry still notifies.
    worker.restrictions_active = lambda: True
    worker.clock_uncertain = lambda: False
    worker.step(monotonic=11.0, wall_time=engine.policy.issued_at, scan_apps=False)
    assert worker._expired_notice is False


def test_speculative_dns_refreshes_extension_status_and_preserves_inprivate_fallback(server, cache):
    import dns.message
    import dns.rcode
    from agent.dns_proxy import DNSProxy, Upstream
    from agent.domain_filter import DomainFilter

    from test_server_core import policy_data

    client, _, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    payload = policy_data(ids, tokens, version=1)
    payload['domain_rules'] = [dict(domain='example.com', category='unclassified', action='block')]
    envelope = client.put(
        f"/api/v1/devices/{tokens['device_id']}/policy",
        headers=parent,
        json=payload,
    ).json()
    # Issue a real scoped child extension token (matching PIN login flow).
    assert client.put(
        f"/api/v1/devices/{tokens['device_id']}/child-pin",
        headers=parent,
        json={'pin': '123456'},
    ).status_code == 204
    child_res = client.post(
        '/api/v1/auth/child-login',
        json={'device_id': tokens['device_id'], 'pin': '123456'},
    )
    assert child_res.status_code == 200
    ext_token = client.post(
        '/api/v1/auth/extension-credential',
        json={},
        headers={'X-CSRF-Token': child_res.json()['csrf_token']},
    ).json()['extension_token']
    ext_headers = {'Authorization': 'Bearer ' + ext_token}

    # 1. Confirm backend rejects raw IPv4 literal (422) and accepts domain: null (204) after connect/New Tab.
    assert client.post('/api/v1/extension/pulse', headers=ext_headers, json={
        'domain': '192.168.1.10', 'browser': 'msedge.exe',
        'navigation_enforcing': True, 'policy_version': 1,
    }).status_code == 422
    assert client.post('/api/v1/extension/pulse', headers=ext_headers, json={
        'domain': None, 'browser': 'msedge.exe',
        'navigation_enforcing': True, 'policy_version': 1,
    }).status_code == 204

    engine = enrolled_engine(cache, client, ids, tokens, envelope)
    engine.bridge.foreground_app = 'msedge.exe'
    # Wrap transport to count browser-domain polls and verify coalescing.
    poll_calls = []
    orig_req_with_headers = engine.transport.request_with_headers
    async def counting_request_with_headers(method, path, *, token=None, json=None):
        if path.startswith('agent/browser-domain'):
            poll_calls.append(path)
        return await orig_req_with_headers(method, path, token=token, json=json)
    engine.transport.request_with_headers = counting_request_with_headers

    notices = []
    events = []
    tray = SimpleNamespace(visible=lambda: True, notice=notices.append)
    async def record_activity(ev):
        events.append(ev)
    async def noop_fault(_):
        return None
    proxy = DNSProxy(
        DomainFilter(engine.policy, school_portals=engine.policy.nt6_allowlist.school_portals, used_seconds=lambda *_: 0),
        upstream=Upstream('127.0.0.1', port=5353),
        activity_sink=record_activity,
        tray=tray,
        trusted_now=engine.clock.now,
        fault_sink=noop_fault,
        settings=None,
        port=0,
        extension_notice_active=engine.check_extension_handles_notice,
    )

    async def exercise():
        # 2. Speculative A + AAAA queries immediately after connect/New Tab while
        #    engine.extension_enforcing is still None (before browser_loop's 1s tick):
        #    on-demand coalesced poll confirms extension is enforcing -> ZERO companion popup,
        #    DNS still refuses and records F3 blocked_domain.
        assert engine.extension_enforcing is None
        q_a = dns.message.make_query('example.com', 'A')
        q_aaaa = dns.message.make_query('example.com', 'AAAA')
        r_a, r_aaaa = await asyncio.gather(proxy.resolve(q_a), proxy.resolve(q_aaaa))
        assert r_a.rcode() == dns.rcode.REFUSED
        assert r_aaaa.rcode() == dns.rcode.REFUSED
        assert len(poll_calls) == 1
        assert len(notices) == 0
        # Concurrent A + AAAA burst coalesces to 1 DNS blocked_domain episode (MT-04).
        assert sum(1 for e in events if e.type == 'blocked_domain') == 1

        # 3. User switches to unprotected InPrivate (extension sends navigation_enforcing: false):
        #    even 0.3s later (well within old 5s cache), check_extension_handles_notice refreshes
        #    and MUST show the companion fallback notice.
        assert client.post('/api/v1/extension/pulse', headers=ext_headers, json={
            'domain': None, 'browser': 'msedge.exe',
            'navigation_enforcing': False,
        }).status_code == 204
        engine.extension_enforcing['at'] -= 0.3
        r_inprivate = await proxy.resolve(dns.message.make_query('example.com', 'A'))
        assert r_inprivate.rcode() == dns.rcode.REFUSED
        assert len(notices) == 1

        # 4. Non-browser foreground app (e.g. nslookup.exe) never suppresses companion fallback
        #    and does not waste a server poll.
        notices.clear()
        proxy._recent_notices.clear()
        before_non_browser = len(poll_calls)
        engine.bridge.foreground_app = 'nslookup.exe'
        r_cli = await proxy.resolve(dns.message.make_query('example.com', 'A'))
        assert r_cli.rcode() == dns.rcode.REFUSED
        assert len(poll_calls) == before_non_browser
        assert len(notices) == 1

        # 5. Offline / network error during on-demand check fails safe -> shows companion fallback.
        notices.clear()
        proxy._recent_notices.clear()
        engine.bridge.foreground_app = 'msedge.exe'
        engine.extension_enforcing = None
        async def failing_request_with_headers(*a, **kw):
            raise httpx.ConnectError('offline')
        engine.transport.request_with_headers = failing_request_with_headers
        r_offline = await proxy.resolve(dns.message.make_query('example.com', 'A'))
        assert r_offline.rcode() == dns.rcode.REFUSED
        assert len(notices) == 1

    asyncio.run(exercise())


def test_mt05_browser_timing_enforcing_liveness_outlasts_10s_domain_ttl(server, monkeypatch):
    from app import core_models as m
    from app.services import browser_timing
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    publish(client, ids, tokens, parent)
    assert client.put(
        f"/api/v1/devices/{tokens['device_id']}/child-pin",
        headers=parent,
        json={'pin': '123456'},
    ).status_code == 204
    child_res = client.post('/api/v1/auth/child-login', json={'device_id': tokens['device_id'], 'pin': '123456'})
    assert child_res.status_code == 200
    ext_token = client.post(
        '/api/v1/auth/extension-credential',
        json={},
        headers={'X-CSRF-Token': child_res.json()['csrf_token']},
    ).json()['extension_token']

    fake_wall = [1_700_000_000.0]
    fake_mono = [1000.0]
    monkeypatch.setattr(browser_timing.time, 'monotonic', lambda: fake_mono[0])

    with sessions() as db:
        cred = db.query(m.ExtensionCredential).filter_by(device_id=tokens['device_id']).first()
        cred_digest = cred.digest
        # Record active pulse on a regular webpage at t=0.
        browser_timing.record(
            cred, 'news.example', 'msedge.exe', fake_wall[0],
            navigation_enforcing=True, policy_version=1,
        )
        # Immediately fresh: both domain and navigation_enforcing are active.
        s0 = browser_timing.current_state(db, tokens['device_id'], 'msedge.exe', fake_wall[0] + 2.0)
        assert s0 == {'domain': 'news.example', 'navigation_enforcing': True, 'policy_version': 1}

        # At +12s (> 10s domain TTL, < 45s enforcing TTL — e.g. MV3 worker idle on edge://newtab):
        # domain attribution expires cleanly to None, while navigation_enforcing stays True so
        # omnibox autocomplete prefetch does NOT trigger a premature native popup!
        fake_mono[0] = 1012.0
        s12 = browser_timing.current_state(db, tokens['device_id'], 'msedge.exe', fake_wall[0] + 12.0)
        assert s12 == {'domain': None, 'navigation_enforcing': True, 'policy_version': 1}

        # Explicit navigation_enforcing=False (InPrivate / unfocused) clears immediately.
        browser_timing.record(
            cred, None, 'msedge.exe', fake_wall[0] + 13.0,
            navigation_enforcing=False, policy_version=None,
        )
        s13 = browser_timing.current_state(db, tokens['device_id'], 'msedge.exe', fake_wall[0] + 13.5)
        assert s13 == {'domain': None, 'navigation_enforcing': False, 'policy_version': None}

        # Re-activate and verify full expiry at +46s (> 45s enforcing TTL).
        fake_mono[0] = 1020.0
        browser_timing.record(
            cred, None, 'msedge.exe', fake_wall[0] + 20.0,
            navigation_enforcing=True, policy_version=1,
        )
        fake_mono[0] = 1066.0
        s66 = browser_timing.current_state(db, tokens['device_id'], 'msedge.exe', fake_wall[0] + 66.0)
        assert s66 == {'domain': None, 'navigation_enforcing': False, 'policy_version': None}
        assert cred_digest not in browser_timing._pulses
        assert ext_token  # keep lint/unused clear


def test_mt06_urgent_blocked_app_wakes_outbox_within_debounce_and_batches_burst(server, tmp_path):
    from app.crypto import signing_key
    from app.services import core

    client, _, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    policy_env = publish(client, ids, tokens, parent)
    pol_id = policy_env['policy']['policy_id']

    batch_posts = []

    class CountingTransport:
        async def request(self, method, path, *, token=None, json=None):
            if method == 'POST' and path == 'events/batch':
                batch_posts.append(len(json['events']))
            headers = {'Authorization': 'Bearer ' + token} if token else {}
            res = client.request(method, '/api/v1/' + path, headers=headers, json=json)
            if res.status_code >= 400:
                raise httpx.HTTPStatusError('err', request=httpx.Request(method, path), response=res)
            return None if res.status_code == 204 else res.json()

    protection = SimpleNamespace(protect=lambda v: v, unprotect=lambda v: v)
    cache = LocalCache(tmp_path / 'mt06', protection)
    now = core.stamp()
    clock = TrustedClock(cache, boot_id='mt06-boot', elapsed=time.monotonic)
    clock.reconcile(now)
    counter = TimeEnforcer.provision(
        TimePolicy(5400, 7200, '1' * 336), now, monotonic=0.0, observation=SessionObservation(True, 0),
    )
    bridge = CompanionBridge(issue_session(1, 'S-1-5-21-1'), monotonic=lambda: 0.0)
    cache.put('tokens', tokens)
    engine = SyncEngine(
        cache=cache, clock=clock, transport=CountingTransport(),
        identity=dict(parent_id=ids['parent'], child_id=ids['child'], device_id=tokens['device_id']),
        keys={'sign-v1': signing_key('sign-v1').public_key()},
        counter=counter, bridge=bridge, on_policy=lambda _: None, on_command=lambda *_: None,
        outbox_interval_seconds=15.0, urgent_flush_debounce_seconds=0.08,
    )
    engine.accept_policy(policy_env)
    engine.online = True

    async def exercise():
        loop_task = asyncio.create_task(engine.outbox_loop())
        try:
            await asyncio.sleep(0.05)  # Initial empty pass completes and enters 15s wait.
            assert batch_posts == []
            t0 = time.monotonic()
            # Enqueue a 3-event blocked_app burst from a worker thread (matching EnforcementWorker).
            def enqueue_burst():
                for name in ('putty.exe', 'test-app.exe', 'notepad.exe'):
                    ev = ActivityEvent(
                        ts=now, device_id=tokens['device_id'], child_id=ids['child'],
                        type='blocked_app', subject=name, duration_sec=0, policy_id=pol_id,
                    )
                    cache.enqueue('activity', ev.model_dump(mode='json'))
                    engine.notify_outbox()

            await asyncio.to_thread(enqueue_burst)
            # Wait well under the 15s steady interval (and far below the old 60s sleep).
            deadline = time.monotonic() + 2.0
            while not batch_posts and time.monotonic() < deadline:
                await asyncio.sleep(0.02)
            elapsed = time.monotonic() - t0
            assert elapsed < 1.5, f'urgent outbox flush took too long: {elapsed:.2f}s'
            # All 3 burst events batched into ONE single POST request.
            assert batch_posts == [3]
        finally:
            engine.wiped = True
            engine.notify_outbox()
            loop_task.cancel()
            await asyncio.gather(loop_task, return_exceptions=True)

    asyncio.run(exercise())
    rep = client.get(f'/api/v1/children/{ids["child"]}/reports?days=1').json()
    assert rep['daily'][-1]['blocked_apps'] == 3


def test_existing_installation_upgrades_from_legacy_hotline_policy_without_reset_or_repairing(server, cache):
    from app import core_models as m
    from app.crypto import signing_key
    from agent.domain_filter import DomainFilter
    from shared.contracts.policy import LegacyPolicy, Policy, SignedPolicyEnvelope, policy_signing_bytes
    from test_server_core import policy_data

    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)

    # 1. Seed an existing historical v1 policy signed with the old "111.vn" literal in BOTH
    #    the server DB and the agent's encrypted cache (plus existing tokens, consumed quota,
    #    usage history, and a queued outbox event — simulating an already-deployed lab machine).
    raw_v1 = policy_data(ids, tokens, version=1)
    raw_v1['nt6_allowlist'] = {
        'school_portals': ['school.example'],
        'hotline_domain': '111.vn',
        'os_emergency': True,
    }
    raw_v1['domain_rules'] = [
        {'domain': 'tongdai111.vn', 'category': 'unclassified', 'action': 'block'},
        {'domain': '111.vn', 'category': 'unclassified', 'action': 'block'},
        {'domain': 'vietsi.net', 'category': 'unclassified', 'action': 'block'},
    ]
    legacy_v1 = LegacyPolicy.model_validate(raw_v1)
    priv = signing_key('sign-v1')
    v1_sig = base64.b64encode(priv.sign(policy_signing_bytes(legacy_v1))).decode('ascii')
    v1_envelope = SignedPolicyEnvelope(policy=legacy_v1, signature=v1_sig)
    with sessions.begin() as db:
        db.add(m.PolicyRecord(
            id=str(legacy_v1.policy_id),
            device_id=tokens['device_id'],
            version=1,
            envelope=v1_envelope.model_dump_json(),
        ))

    now = datetime.now(timezone.utc)
    clock = TrustedClock(cache, elapsed=lambda: 0.0, boot_id='upgrade-boot')
    clock.reconcile(now)
    counter = TimeEnforcer.provision(
        TimePolicy(5400, 7200, '1' * 336), now, monotonic=0.0, observation=SessionObservation(True, 0),
    )
    counter.state.used_seconds = 320
    SQLiteCounterStore(cache).save(counter.state)
    cache.put_many({
        'tokens': tokens,
        'policy': v1_envelope.model_dump(mode='json'),
        'usage': {counter.state.period: 320},
    })
    queued_event = ActivityEvent(
        ts=now, device_id=legacy_v1.device_id, child_id=legacy_v1.child_id,
        type='app_stop', subject='study.exe', duration_sec=45, policy_id=legacy_v1.policy_id,
    )
    cache.activity(queued_event)

    # 2. Restart upgraded AgentService directly on the populated legacy cache (zero reset/re-pair).
    identity = dict(parent_id=ids['parent'], child_id=ids['child'], device_id=tokens['device_id'])
    bridge = CompanionBridge(issue_session(1, 'S-1-5-21-1'), monotonic=lambda: 0.0)
    transport = ServerTransport(client)
    service = AgentService(
        cache=cache, clock=clock, transport=transport, identity=identity,
        keys={'sign-v1': priv.public_key()}, bridge=bridge, processes=lambda: [],
        dns_upstream=None, dns_port=0,
    )
    assert isinstance(service.engine.policy, LegacyPolicy)
    assert service.counter.state.used_seconds == 320
    assert cache.get('tokens') == tokens

    # 3. Even while LegacyPolicy v1 is active, effective runtime exemptions MUST be tongdai111.vn
    #    ONLY — 111.vn and vietsi.net must NOT be exempted in either DNS or extension snapshots.
    df = DomainFilter(
        service.engine.policy,
        school_portals=service.engine.policy.nt6_allowlist.school_portals,
        used_seconds=lambda *_: 0,
    )
    assert df.decision('tongdai111.vn').exempt and not df.decision('tongdai111.vn').blocked
    assert not df.decision('111.vn').exempt and df.decision('111.vn').blocked
    assert not df.decision('vietsi.net').exempt and df.decision('vietsi.net').blocked

    assert client.put(
        f"/api/v1/devices/{tokens['device_id']}/child-pin", headers=parent, json={'pin': '123456'}
    ).status_code == 204
    child_res = client.post('/api/v1/auth/child-login', json={'device_id': tokens['device_id'], 'pin': '123456'})
    ext_token = client.post(
        '/api/v1/auth/extension-credential', json={},
        headers={'X-CSRF-Token': child_res.json()['csrf_token']},
    ).json()['extension_token']
    ext_snap = client.get('/api/v1/extension/policy', headers={'Authorization': 'Bearer ' + ext_token}).json()
    assert 'tongdai111.vn' in ext_snap['exempt_domains']
    assert '111.vn' not in ext_snap['exempt_domains']
    assert 'vietsi.net' not in ext_snap['exempt_domains']

    # 4. Existing server read/sync endpoints work on legacy v1; new publication rejects "111.vn"
    #    and accepts corrected v2 ("tongdai111.vn") without losing any device state.
    parent = login(client)
    assert client.get('/api/v1/policy', headers=bearer(tokens)).status_code == 200
    loaded = client.get(f"/api/v1/devices/{tokens['device_id']}/policy", headers=parent).json()
    assert loaded['published'] is True and loaded['policy']['nt6_allowlist']['hotline_domain'] == '111.vn'

    bad_v2 = policy_data(ids, tokens, version=2)
    bad_v2['nt6_allowlist'] = {'school_portals': ['school.example'], 'hotline_domain': '111.vn', 'os_emergency': True}
    assert client.put(f"/api/v1/devices/{tokens['device_id']}/policy", headers=parent, json=bad_v2).status_code == 422

    # Parent updates from legacy v1 -> corrected v2 (matching PolicyEditor's normalization).
    good_v2 = dict(loaded['policy'])
    good_v2['policy_id'] = str(uuid4())
    good_v2['policy_version'] = 2
    good_v2['issued_at'] = now.isoformat()
    good_v2['expires_at'] = (now + timedelta(days=7)).isoformat()
    good_v2['nt6_allowlist'] = {**good_v2['nt6_allowlist'], 'hotline_domain': 'tongdai111.vn'}
    put_v2 = client.put(f"/api/v1/devices/{tokens['device_id']}/policy", headers=parent, json=good_v2)
    assert put_v2.status_code == 200, put_v2.text

    # 5. Existing agent uploads its queued outbox and synchronizes v2 while preserving credentials,
    #    encryption cache, consumed quota (320s), and rejecting rollback back to legacy v1.
    async def sync_upgrade():
        await service.engine.cycle()
    asyncio.run(sync_upgrade())

    assert isinstance(service.engine.policy, Policy)
    assert service.engine.policy.policy_version == 2
    assert service.engine.policy.nt6_allowlist.hotline_domain == 'tongdai111.vn'
    assert cache.get('tokens') == tokens
    assert service.counter.state.used_seconds == 320
    assert not cache.rows('activity')  # queued outbox flushed cleanly
    with sessions() as db:
        assert db.query(m.Activity).count() == 1
        assert db.query(m.HeartbeatUsage).one().used_seconds == 320
    audit_rows = client.get(f"/api/v1/children/{ids['child']}/audit", headers=parent).json()
    changed = [row for row in audit_rows if row['action'] == 'policy_changed']
    assert changed[-1]['before']['policy']['nt6_allowlist']['hotline_domain'] == '111.vn'
    assert changed[-1]['after']['policy']['nt6_allowlist']['hotline_domain'] == 'tongdai111.vn'

    # Rollback to legacy v1 is rejected after v2 is persisted.
    with pytest.raises(PolicyVerificationError):
        service.engine.accept_policy(v1_envelope.model_dump(mode='json'))


def test_command_processor_allows_benign_rtt_skew_but_rejects_far_future_and_uncertain_clock(cache):
    async def exercise():
        engine, _, effects, _ = setup_engine(cache)
        engine.commands.visible = lambda: True

        # Benign LAN heartbeat RTT lag (42 ms and 4 s behind server issued_at) applies cleanly.
        for seq, skew in ((1, timedelta(milliseconds=42)), (2, timedelta(seconds=4))):
            cmd = command(engine, 'add_15m', seq)
            cmd['issued_at'] = (NOW + skew).isoformat()
            cmd['expires_at'] = (NOW + skew + timedelta(minutes=5)).isoformat()
            ack = await engine.commands.apply(cmd)
            assert ack.status == 'applied' and ack.error_code is None

        # Beyond bounded tolerance (> 5 s in future) is still rejected.
        far_future = command(engine, 'add_15m', 3)
        far_future['issued_at'] = (NOW + timedelta(seconds=6)).isoformat()
        far_future['expires_at'] = (NOW + timedelta(minutes=5)).isoformat()
        ack_future = await engine.commands.apply(far_future)
        assert ack_future.status == 'failed' and ack_future.error_code == 'untrusted_command_time'

        # Uncertain post-reboot clock always fails regardless of skew tolerance.
        engine.clock.uncertain = True
        uncertain_cmd = command(engine, 'add_15m', 4)
        ack_uncertain = await engine.commands.apply(uncertain_cmd)
        assert ack_uncertain.status == 'failed' and ack_uncertain.error_code == 'untrusted_command_time'

        # Only the two genuinely applied commands recorded grants; callbacks receive exact status.
        assert len(cache.get('command_state')['grants']) == 2
        assert effects == [
            ('add_15m', 'applied'),
            ('add_15m', 'applied'),
            ('add_15m', 'failed'),
            ('add_15m', 'failed'),
        ]

    asyncio.run(exercise())


def test_failed_and_expired_add_15m_grants_excluded_from_server_limit_including_historical_rows(server, cache):
    from app import core_models as m

    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    envelope = publish(client, ids, tokens, headers)
    engine = enrolled_engine(cache, client, ids, tokens, envelope)
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo(engine.policy.timezone)).date()
    base_limit = engine.policy.daily_quotas.weekend_seconds if today.weekday() >= 5 else engine.policy.daily_quotas.weekday_seconds

    async def exercise():
        await engine.cycle()
        assert cache.get('quota')['limit_seconds'] == base_limit

        # 1. Applied add_15m counts once (+900s).
        applied_cmd = client.post(
            f"/api/v1/devices/{tokens['device_id']}/commands", headers=headers, json={'action': 'add_15m'}
        ).json()
        ack1 = await engine.deliver(applied_cmd)
        assert ack1.status == 'applied'
        assert cache.get('quota')['limit_seconds'] == base_limit + 900

        # 2. Failed add_15m (e.g. untrusted_command_time / quota_period_mismatch) removes its QuotaGrant
        #    and does NOT inflate limit_seconds.
        failed_cmd = client.post(
            f"/api/v1/devices/{tokens['device_id']}/commands", headers=headers, json={'action': 'add_15m'}
        ).json()
        failed_ack = {
            'command_id': failed_cmd['command_id'],
            'device_id': tokens['device_id'],
            'sequence': failed_cmd['sequence'],
            'ts': datetime.now(timezone.utc).isoformat(),
            'status': 'failed',
            'error_code': 'untrusted_command_time',
        }
        assert client.post('/api/v1/commands/ack', headers=bearer(tokens), json=failed_ack).status_code == 204
        hb = await engine.quota_heartbeat()
        assert hb.quota.limit_seconds == base_limit + 900
        with sessions() as db:
            assert db.get(m.QuotaGrant, failed_cmd['command_id']) is None

        # 3. Historical pre-fix DB state: even if a lingering QuotaGrant row exists for a failed
        #    PendingCommand, server heartbeat excludes it automatically.
        with sessions() as db:
            db.add(m.QuotaGrant(
                command_id=failed_cmd['command_id'],
                child_id=ids['child'],
                period_id=failed_cmd['period_id'],
                seconds=900,
            ))
            db.commit()
        hb_legacy = await engine.quota_heartbeat()
        assert hb_legacy.quota.limit_seconds == base_limit + 900

        # 4. Expired undelivered add_15m is marked expired and excluded before computing limit_seconds.
        expired_cmd = client.post(
            f"/api/v1/devices/{tokens['device_id']}/commands", headers=headers, json={'action': 'add_15m'}
        ).json()
        past = datetime.now(timezone.utc) - timedelta(minutes=10)
        with sessions() as db:
            row = db.get(m.PendingCommand, expired_cmd['command_id'])
            doc = json.loads(row.document)
            doc['issued_at'] = (past - timedelta(minutes=5)).isoformat()
            doc['expires_at'] = past.isoformat()
            row.document = json.dumps(doc)
            db.commit()
        hb_after_exp = await engine.quota_heartbeat()
        assert hb_after_exp.quota.limit_seconds == base_limit + 900
        assert all(c.command_id != UUID(expired_cmd['command_id']) for c in hb_after_exp.commands)
        with sessions() as db:
            assert db.get(m.PendingCommand, expired_cmd['command_id']).status == 'expired'
            assert db.get(m.QuotaGrant, expired_cmd['command_id']) is None

        # 5. Late 'applied' ack (race where agent applied just before expiry) restores the grant cleanly.
        late_ack = {
            'command_id': expired_cmd['command_id'],
            'device_id': tokens['device_id'],
            'sequence': expired_cmd['sequence'],
            'ts': (past - timedelta(seconds=1)).isoformat(),
            'status': 'applied',
            'error_code': None,
        }
        assert client.post('/api/v1/commands/ack', headers=bearer(tokens), json=late_ack).status_code == 204
        hb_after_late = await engine.quota_heartbeat()
        assert hb_after_late.quota.limit_seconds == base_limit + 1800

    asyncio.run(exercise())


def test_unchanged_policy_redelivery_does_not_trigger_on_policy_and_updates_reload_dns_in_place(cache):
    policy_callbacks = []
    engine, _, _, key = setup_engine(cache)
    engine.on_policy = policy_callbacks.append

    # Redelivering the exact same policy (e.g. after transient disconnect setting online=False)
    # verifies signature/binding/conflict without triggering on_policy or tearing down DNSProxy.
    same_envelope = cache.get('policy')
    engine.accept_policy(same_envelope)
    assert policy_callbacks == []

    # Publishing a genuinely newer policy version fires on_policy exactly once.
    v2_policy = engine.policy.model_copy(update={'policy_id': uuid4(), 'policy_version': 2})
    v2_envelope = sign_policy(v2_policy, key).model_dump(mode='json')
    engine.accept_policy(v2_envelope)
    assert len(policy_callbacks) == 1 and policy_callbacks[0].policy_version == 2

    # Subsequent redelivery of v2 again does not re-trigger on_policy.
    engine.accept_policy(v2_envelope)
    assert len(policy_callbacks) == 1


def test_agent_service_components_reloads_dns_filter_in_place_without_restarting_dns_proxy(cache, monkeypatch):
    from agent.dns_proxy import DNSProxy
    from agent.enforcement_worker import EnforcementWorker

    async def exercise():
        engine, _, _, key = setup_engine(cache)
        cache.put('counter', engine.counter.state.dump())
        service = AgentService(
            cache=cache,
            clock=engine.clock,
            transport=SimpleNamespace(close=lambda: None),
            identity=engine.identity,
            keys={'lab': key.public_key()},
            bridge=engine.bridge,
            processes=lambda: [],
            dns_upstream=None,
            dns_port=0,
        )
        dns_runs = []
        worker_versions = []
        worker_started = asyncio.Event()
        v2_loaded = asyncio.Event()

        async def fake_dns_run(self):
            dns_runs.append(id(self))
            await asyncio.Event().wait()

        async def fake_worker_run(self):
            worker_versions.append(self.policy.policy_version)
            worker_started.set()
            if self.policy.policy_version == 2:
                v2_loaded.set()
            await asyncio.Event().wait()

        monkeypatch.setattr(DNSProxy, 'run', fake_dns_run)
        monkeypatch.setattr(EnforcementWorker, 'run', fake_worker_run)

        task = asyncio.create_task(service.components())
        try:
            await asyncio.wait_for(worker_started.wait(), 2)
            first_dns = service.dns
            assert first_dns is not None
            assert first_dns.filter.policy.policy_version == 1
            assert len(dns_runs) == 1

            # Trigger genuine v2 policy update: EnforcementWorker restarts, DNSProxy stays bound and reloads filter in-place.
            v2_policy = service.engine.policy.model_copy(update={'policy_id': uuid4(), 'policy_version': 2})
            service.engine.accept_policy(sign_policy(v2_policy, key).model_dump(mode='json'))
            await asyncio.wait_for(v2_loaded.wait(), 2)

            assert service.dns is first_dns
            assert len(dns_runs) == 1
            assert service.dns.filter.policy.policy_version == 2
            assert worker_versions == [1, 2]
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(exercise())


def test_manual_lock_pauses_for_explanation_and_aborts_if_unlocked_during_delay(cache):
    async def exercise():
        engine, _, _, key = setup_engine(cache)
        cache.put('counter', engine.counter.state.dump())
        events = []

        bridge = engine.bridge
        bridge.visible = lambda: True
        bridge.observe = lambda: SessionObservation(True, 0)
        bridge.notice = lambda decision: events.append(('notice', time.monotonic(), decision.reason))
        bridge.lock = lambda: events.append(('lock', time.monotonic(), None))

        service = AgentService(
            cache=cache,
            clock=engine.clock,
            transport=SimpleNamespace(close=lambda: None),
            identity=engine.identity,
            keys={'lab': key.public_key()},
            bridge=bridge,
            processes=lambda: [],
            dns_upstream=None,
            dns_port=0,
            pre_lock_delay=0.08,
        )
        # 1. Normal manual lock shows explanation, waits pre_lock_delay, locks, and emits exact F3 'locked' event.
        cache.put('command_state', {'manual_lock': True})
        await service.manual_lock()
        assert [e[0] for e in events] == ['notice', 'lock']
        assert 'Phụ huynh yêu cầu nghỉ ngay' in events[0][2]
        assert events[1][1] - events[0][1] >= 0.06
        locked_rows = [row for _, row in cache.rows('activity') if row.get('type') == 'locked']
        assert len(locked_rows) == 1
        assert set(locked_rows[0]) == {'ts', 'device_id', 'child_id', 'type', 'subject', 'duration_sec', 'policy_id'}
        assert locked_rows[0]['subject'] == 'mmt-agent.exe'
        assert locked_rows[0]['duration_sec'] == 0
        assert locked_rows[0]['policy_id'] == str(service.engine.policy.policy_id)

        # 2. If unlock arrives during pre_lock_delay, lock is aborted and no 'locked' event is emitted.
        events.clear()
        cache.put('command_state', {'manual_lock': True})
        task = asyncio.create_task(service.manual_lock())
        await asyncio.sleep(0.02)
        cache.put('command_state', {'manual_lock': False})
        await task
        assert [e[0] for e in events] == ['notice']
        assert len([row for _, row in cache.rows('activity') if row.get('type') == 'locked']) == 1

    asyncio.run(exercise())


def test_heartbeat_loop_logs_failure_and_retries_quickly_and_counter_tick_none_is_safe(cache):
    async def exercise():
        engine, _, _, _ = setup_engine(cache)
        diag = []
        engine._diagnostic_log = lambda event, **fields: diag.append((event, fields))
        engine.retry_seconds = 0.05

        # Counter tick with monotonic=None stays safe after monotonic advances.
        now = engine.clock.now()
        engine.counter.tick(monotonic=engine.counter._mono + 5.0, wall_time=now + timedelta(seconds=5),
                            observation=SessionObservation(True, 0))
        res = engine.counter.tick(monotonic=None, wall_time=now + timedelta(seconds=5),
                                  observation=SessionObservation(False, 300))
        assert res.clock_fault is None

        attempts = []
        done = asyncio.Event()

        async def flaky_cycle(*, include_uploads=True):
            attempts.append(time.monotonic())
            if len(attempts) == 1:
                raise httpx.ConnectError('transient lan glitch')
            done.set()

        engine.cycle = flaky_cycle
        task = asyncio.create_task(engine.heartbeat_loop())
        try:
            await asyncio.wait_for(done.wait(), timeout=1.0)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        assert len(attempts) >= 2
        assert attempts[1] - attempts[0] < 0.5
        assert diag and diag[0][0] == 'heartbeat_failed'
        assert diag[0][1]['error_type'] == 'ConnectError'

    asyncio.run(exercise())


def test_transparency_sync_bounds_events_window_and_skips_idle_redownload(server, cache):
    from app import core_models as m

    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    policy_env = publish(client, ids, tokens, parent)
    now = datetime.now(timezone.utc)
    old_ts = now - timedelta(hours=72)
    recent_ts = now - timedelta(hours=1)
    with sessions.begin() as db:
        for label, ts in (('old.example', old_ts), ('recent.example', recent_ts)):
            ev = ActivityEvent(
                ts=ts, device_id=tokens['device_id'], child_id=ids['child'],
                type='domain_query', subject=label, duration_sec=60,
                policy_id=policy_env['policy']['policy_id'],
            )
            db.add(m.Activity(
                delivery_id=str(uuid4()), device_id=tokens['device_id'], child_id=ids['child'],
                ts=ts.timestamp(), type='domain_query', subject=label, duration_sec=60,
                policy_id=policy_env['policy']['policy_id'],
                canonical=json.dumps(ev.model_dump(mode='json'), sort_keys=True, separators=(',', ':')),
            ))

    base_transport = ServerTransport(client)
    seen_paths = []

    class RecordingTransport:
        async def request(self, method, path, *, token=None, json=None):
            seen_paths.append((method, path))
            return await base_transport.request(method, path, token=token, json=json)

    clock = TrustedClock(cache, elapsed=lambda: 0.0, boot_id='sync-boot')
    clock.reconcile(now)
    counter = TimeEnforcer.provision(
        TimePolicy(5400, 7200, '1' * 336), now, monotonic=0.0, observation=SessionObservation(True, 0),
    )
    bridge = CompanionBridge(issue_session(1, 'S-1-5-21-1'), monotonic=lambda: 0.0)
    cache.put('tokens', tokens)
    from app.crypto import signing_key
    engine = SyncEngine(
        cache=cache, clock=clock, transport=RecordingTransport(),
        identity=dict(parent_id=ids['parent'], child_id=ids['child'], device_id=tokens['device_id']),
        keys={'sign-v1': signing_key('sign-v1').public_key()},
        counter=counter, bridge=bridge, on_policy=lambda _: None, on_command=lambda *_: None,
    )
    engine.accept_policy(policy_env)

    async def exercise():
        # First pass fetches bounded 48h events window (excludes 72h-old row).
        await engine.sync_outbox_and_views(force_views=False)
        subjects = [row['subject'] for row in bridge.transparency['events']]
        assert subjects == ['recent.example']
        event_gets = [p for mth, p in seen_paths if mth == 'GET' and p.startswith('agent/transparency/events')]
        assert len(event_gets) == 1 and 'since_ts=' in event_gets[0] and 'limit=500' in event_gets[0]

        # Second pass immediately after with empty outbox skips redundant transparency GETs.
        seen_paths.clear()
        await engine.sync_outbox_and_views(force_views=False)
        assert not [p for mth, p in seen_paths if p.startswith('agent/transparency/')]

        # Queueing a new activity event triggers upload + view refresh on the next pass.
        fresh = ActivityEvent(
            ts=now, device_id=tokens['device_id'], child_id=ids['child'],
            type='app_stop', subject='study.exe', duration_sec=60,
            policy_id=policy_env['policy']['policy_id'],
        )
        cache.activity(fresh)
        await engine.sync_outbox_and_views(force_views=False)
        assert any(p.startswith('agent/transparency/events') for _, p in seen_paths)
        assert 'study.exe' in [row['subject'] for row in bridge.transparency['events']]

    asyncio.run(exercise())


def test_coalesced_30_day_offline_queue_stays_well_under_100_mib(tmp_path):
    from agent.local_cache import LocalCache
    protection = SimpleNamespace(protect=lambda v: v, unprotect=lambda v: v)
    cache = LocalCache(tmp_path / 'q30', protection)
    now = datetime(2026, 12, 21, 8, 0, tzinfo=timezone.utc)
    cache.maintain(now)
    dev_id, child_id, pol_id = uuid4(), uuid4(), uuid4()
    # 30 days * 3 active hours/day * 60 coalesced 1-minute intervals/hour = 5,400 events.
    for i in range(5400):
        ev = ActivityEvent(
            ts=now + timedelta(seconds=i * 60), device_id=dev_id, child_id=child_id,
            type='app_stop', subject='study.exe', duration_sec=60, policy_id=pol_id,
        )
        cache.activity(ev)
    charged = cache.db.execute('SELECT bytes FROM queue_size WHERE id=1').fetchone()[0]
    cache.close()
    assert charged < 10 * 1024 * 1024  # < 10 MiB for 30 days (vs. > 90 MiB overflow at 1 Hz)


def test_command_socket_read_only_snapshot_and_overdue_write_upgrade(server):
    """P2-3: Idle WSS reads use BEGIN (WAL snapshot), upgrading to BEGIN IMMEDIATE only on expiry."""
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    publish(client, ids, tokens, headers)
    from sqlalchemy import event as sa_event
    from app import core_models as m
    from app.services import commands

    auth_header = bearer(tokens)['Authorization']
    sql_log = []
    bind = sessions.kw['bind']

    def _capture_sql(conn, cursor, statement, parameters, context, executemany):
        upper = statement.strip().upper()
        if upper.startswith('BEGIN'):
            sql_log.append(upper)

    sa_event.listen(bind, 'before_cursor_execute', _capture_sql)
    try:
        # 1. Idle read: zero BEGIN IMMEDIATE statements.
        with sessions() as db:
            device_id, rows, latest_ver = commands.read_socket_state(db, auth_header)
        assert device_id == tokens['device_id']
        assert rows == [] and latest_ver == 1
        assert sql_log == ['BEGIN']

        # 2. Active non-expired command: still read-only BEGIN.
        issued = client.post(
            f"/api/v1/devices/{tokens['device_id']}/commands",
            headers=headers,
            json={'action': 'add_15m'},
        )
        assert issued.status_code == 200
        cmd_id = issued.json()['command_id']
        sql_log.clear()
        with sessions() as db:
            _, rows, _ = commands.read_socket_state(db, auth_header)
        assert [r['command_id'] for r in rows] == [cmd_id]
        assert sql_log == ['BEGIN']

        # 3. Overdue command: upgrades to BEGIN IMMEDIATE, expires row, revokes grant.
        with sessions.begin() as db:
            row = db.get(m.PendingCommand, cmd_id)
            doc = json.loads(row.document)
            doc['issued_at'] = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()
            doc['expires_at'] = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
            row.document = json.dumps(doc)
        sql_log.clear()
        with sessions() as db:
            _, rows, _ = commands.read_socket_state(db, auth_header)
        assert rows == []
        assert sql_log == ['BEGIN', 'BEGIN IMMEDIATE']
        with sessions() as db:
            assert db.get(m.PendingCommand, cmd_id).status == 'expired'
            assert db.get(m.QuotaGrant, cmd_id) is None
    finally:
        sa_event.remove(bind, 'before_cursor_execute', _capture_sql)


def test_websocket_policy_update_wakeup_and_revocation_close(server):
    """P1-1 + P2-3: Policy publish pushes policy_updated in <1s; revoke closes WSS immediately with zero waiter leak."""
    import threading
    from starlette.websockets import WebSocketDisconnect
    from app.services import commands

    client, _, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    publish(client, ids, tokens, headers, version=1)

    with client.websocket_connect('/api/v1/commands', headers=bearer(tokens)) as ws:
        started = time.monotonic()

        def _publish_v2():
            time.sleep(0.05)
            publish(client, ids, tokens, headers, version=2)

        worker = threading.Thread(target=_publish_v2, daemon=True)
        worker.start()
        notice = ws.receive_json()
        elapsed = time.monotonic() - started
        worker.join(timeout=2)
        assert notice == {
            'type': 'policy_updated',
            'device_id': tokens['device_id'],
            'policy_version': 2,
        }
        assert elapsed < 2.0

        # Revoking the device immediately wakes and closes the socket with 1008.
        revoke_started = time.monotonic()

        def _revoke():
            time.sleep(0.05)
            resp = client.delete(f"/api/v1/devices/{tokens['device_id']}", headers=headers)
            assert resp.status_code == 204

        revoker = threading.Thread(target=_revoke, daemon=True)
        revoker.start()
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        revoker.join(timeout=2)
        assert exc.value.code == 1008
        assert time.monotonic() - revoke_started < 2.0

    # Waiter registry must be empty for this device after disconnect.
    assert tokens['device_id'] not in commands._DEVICE_WAITERS


def test_sync_engine_applies_post_heartbeat_policy_under_2s_via_ws_wakeup_and_uses_safe_fallback(server, cache):
    """P1-1: Policy published right after a heartbeat syncs in <2s via WSS wakeup and <=45s fallback without WSS."""
    client, _, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    v1 = publish(client, ids, tokens, headers, version=1)

    from app.crypto import signing_key
    from app.services import core as service
    now = service.stamp()
    clock = TrustedClock(cache, elapsed=lambda: 0.0, boot_id='p1-1-boot')
    clock.reconcile(now)
    counter = TimeEnforcer.provision(
        TimePolicy(5400, 7200, '1' * 336), now, monotonic=0.0, observation=SessionObservation(True, 0),
    )
    bridge = CompanionBridge(issue_session(1, 'S-1-5-21-1'), monotonic=lambda: 0.0)
    cache.put('tokens', tokens)
    applied_versions = []
    engine = SyncEngine(
        cache=cache, clock=clock, transport=ServerTransport(client),
        identity=dict(parent_id=ids['parent'], child_id=ids['child'], device_id=tokens['device_id']),
        keys={'sign-v1': signing_key('sign-v1').public_key()},
        counter=counter, bridge=bridge,
        on_policy=lambda p: applied_versions.append(p.policy_version),
        on_command=lambda *_: None,
        heartbeat_seconds=60.0,
        fallback_heartbeat_seconds=45.0,
    )
    engine.accept_policy(v1)
    assert applied_versions == [1]

    async def exercise():
        # Verify default fallback polling interval is safely inside the 60s SLA.
        assert engine.fallback_heartbeat_seconds <= 45.0
        engine.ws_connected = True
        hb_task = asyncio.create_task(engine.heartbeat_loop())
        try:
            # Wait for initial heartbeat cycle to settle into its 60s sleep.
            await asyncio.sleep(0.15)
            assert engine.online and engine.policy.policy_version == 1

            # Publish v2 immediately after heartbeat; simulate WSS policy_updated frame.
            started = time.monotonic()
            publish(client, ids, tokens, headers, version=2)
            # Binding mismatch must be rejected.
            with pytest.raises(ValueError, match='binding mismatch'):
                await engine.handle_ws_message({
                    'type': 'policy_updated',
                    'device_id': str(uuid4()),
                    'policy_version': 2,
                })
            handled_as_command = await engine.handle_ws_message({
                'type': 'policy_updated',
                'device_id': tokens['device_id'],
                'policy_version': 2,
            })
            assert handled_as_command is False

            deadline = time.monotonic() + 2.0
            while engine.policy.policy_version < 2 and time.monotonic() < deadline:
                await asyncio.sleep(0.02)
            assert engine.policy.policy_version == 2
            assert applied_versions == [1, 2]
            assert time.monotonic() - started < 2.0

            # Already-applied version does not trigger a redundant wakeup.
            engine.wakeup.clear()
            await engine.handle_ws_message({
                'type': 'policy_updated',
                'device_id': tokens['device_id'],
                'policy_version': 2,
            })
            assert not engine.wakeup.is_set()

            # When WSS is disconnected, heartbeat_loop falls back to fallback_heartbeat_seconds (<60s).
            engine.ws_connected = False
            engine.fallback_heartbeat_seconds = 0.15
            engine.wakeup.set()
            await asyncio.sleep(0.05)
            publish(client, ids, tokens, headers, version=3)
            deadline = time.monotonic() + 1.5
            while engine.policy.policy_version < 3 and time.monotonic() < deadline:
                await asyncio.sleep(0.02)
            assert engine.policy.policy_version == 3
            assert applied_versions == [1, 2, 3]
        finally:
            hb_task.cancel()
            try:
                await hb_task
            except asyncio.CancelledError:
                pass

    asyncio.run(exercise())


def test_windows_service_defines_svc_shutdown_and_safely_stops_closed_loop():
    """F-P1-11 regression: OGKAgentService must define SvcShutdown (registering
    SERVICE_ACCEPT_SHUTDOWN for clean DNS restore / flush on OS reboot) and
    request_service_stop() must tolerate closed event loops without RuntimeError."""
    import ast
    import threading
    from pathlib import Path
    from agent import windows_service

    src = (Path(__file__).resolve().parents[2] / 'agent' / 'windows_service.py').read_text(encoding='utf-8')
    tree = ast.parse(src)
    svc_cls = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.ClassDef) and n.name == 'OGKAgentService'
    )
    methods = {n.name for n in svc_cls.body if isinstance(n, ast.FunctionDef)}
    assert 'SvcStop' in methods
    assert 'SvcShutdown' in methods, 'OGKAgentService must define SvcShutdown for clean Windows reboot/shutdown'

    # Helper cancels active task safely and ignores already-closed loops.
    stopped = threading.Event()
    loop = asyncio.new_event_loop()
    loop.close()
    fake_task = SimpleNamespace(cancel=lambda: None)
    windows_service.request_service_stop(loop, fake_task, stopped)
    assert stopped.is_set()

    # AMD64-M1-001 regression: unexpected startup/runtime failures must report non-zero
    # SCM exit codes (ERROR_SERVICE_SPECIFIC_ERROR=1066, svcExitCode=1), while intentional
    # NT1 VisibilityUnavailable stops return None (clean stop without error exit code).
    from agent.enforcement_worker import VisibilityUnavailable
    assert windows_service.service_failure_exit_codes(FileNotFoundError('missing bootstrap.json')) == (1066, 1)
    assert windows_service.service_failure_exit_codes(RuntimeError('startup failed')) == (1066, 1)
    assert windows_service.service_failure_exit_codes(VisibilityUnavailable('tray missing 15s')) is None
    assert 'ERROR_SERVICE_SPECIFIC_ERROR' in src and 'SERVICE_STOPPED' in src and 'raise RuntimeError(summary) from None' in src


def test_refresh_pending_degrades_to_offline_instead_of_crashing_service_and_connect_error_does_not_lock_out(cache):
    """F-P1-11 regression: ConnectError before refresh transmission must clear refresh_pending,
    and a genuinely persisted refresh_pending=True must degrade heartbeat/outbox loops to
    offline mode with visible diagnostics instead of crashing AgentService with RuntimeError."""
    engine, _, _, _ = setup_engine(cache)
    cache.put('tokens', {'access_token': 'expired', 'refresh_token': 'ref-1',
                         'device_id': engine.identity['device_id'], 'child_id': engine.identity['child_id']})
    diag = []
    engine._diagnostic_log = lambda ev, **kw: diag.append((ev, kw))
    engine.retry_seconds = 0.05

    req = httpx.Request('POST', 'https://testserver/api/v1/heartbeat')
    unauth = httpx.HTTPStatusError('401', request=req, response=httpx.Response(401, request=req))

    # 1. ConnectError on POST auth/refresh (never sent) clears refresh_pending so later reconnect works.
    class ConnectFailOnRefresh:
        async def request(self, method, path, token=None, json=None):
            if path == 'auth/refresh':
                raise httpx.ConnectError('LAN temporarily down')
            if path.startswith('agent/deletion/'):
                raise unauth
            raise unauth

    engine.transport = ConnectFailOnRefresh()
    with pytest.raises(httpx.ConnectError):
        asyncio.run(engine.request('GET', 'agent/status'))
    assert cache.get('refresh_pending') is False

    # 2. Genuinely ambiguous refresh_pending=True must NOT crash heartbeat_loop or outbox_loop.
    cache.put('refresh_pending', True)

    async def exercise_loops():
        hb = asyncio.create_task(engine.heartbeat_loop())
        try:
            await asyncio.sleep(0.12)
            assert not hb.done(), 'heartbeat_loop crashed on refresh_pending instead of degrading offline'
            assert engine.online is False
            assert any(ev == 'heartbeat_failed' for ev, _ in diag)
        finally:
            hb.cancel()
            with pytest.raises(asyncio.CancelledError):
                await hb

    asyncio.run(exercise_loops())


def test_service_cli_rotates_session_across_logoff_and_relogon_while_still_stopping_on_visibility_loss(tmp_path, monkeypatch):
    """F-P1-16 regression: interactive user logoff / fast user switching must tear down the old
    session cleanly, rotate IPC credentials, and wait for the next logon without killing the
    Windows service — while VisibilityUnavailable during an active session MUST still stop."""
    from pathlib import Path
    from agent import service_cli
    from agent.enforcement_worker import VisibilityUnavailable
    from agent.service_runtime import SessionChanged
    DevelopmentProtection = service_cli.DevelopmentProtection
    from agent.time_enforcer import SessionObservation, TimeEnforcer, TimePolicy
    from backend.scripts.lab_tls import generate as generate_lab_tls
    import base64

    data_dir = tmp_path / 'data'
    data_dir.mkdir()
    tls_dir = tmp_path / 'tls'
    trust = generate_lab_tls(tls_dir, ['localhost', '127.0.0.1'])
    key = Ed25519PrivateKey.generate()
    trust['signing_keys'] = {'lab': base64.b64encode(key.public_key().public_bytes_raw()).decode()}
    trust_path = tls_dir / 'trust.json'
    trust_path.write_text(json.dumps(trust))
    config = {
        'server_url': 'https://127.0.0.1:8008/api/v1',
        'ca_file': str(tls_dir / 'cert.pem'),
        'tls_pins': trust['tls_pins'],
        'signing_keys': trust['signing_keys'],
        'identity': {'parent_id': str(uuid4()), 'child_id': str(uuid4()), 'device_id': str(uuid4())},
        'dns_upstream': '192.168.1.1',
        'interface_indexes': [12],
        'provision_file': str(data_dir / 'bootstrap.json'),
    }
    config_path = data_dir / 'service.json'
    config_path.write_text(json.dumps(config))

    monkeypatch.setenv('OGK_DEVELOPMENT_KEY', base64.b64encode(b'k' * 32).decode())
    # Pre-populate minimal cached policy + counter so provision() is skipped.
    c = LocalCache(data_dir, DevelopmentProtection(data_dir))
    c.put('policy', {'cached': True})
    c.close()

    sessions_seq = iter([
        (1, 'S-1-5-21-1001'),  # Session 1 active
        RuntimeError('no interactive session'),  # Logged off (pre-login gap)
        (2, 'S-1-5-21-1002'),  # Session 2 logged on
    ])
    issued_tokens = []
    closed_handoffs = []
    stopped_procs = []
    run_count = [0]

    def fake_active_session():
        val = next(sessions_seq)
        if isinstance(val, Exception):
            raise val
        return val

    class FakeHandoff:
        def __init__(self, directory, session):
            self.path = Path(directory) / 'session.json'
            self.session = session
            issued_tokens.append((session.windows_session_id, session.session_id, session.token.get_secret_value()))
        def pickup(self):
            pass
        def close(self):
            closed_handoffs.append(self.session.session_id)

    class FakeService:
        def __init__(self, **kwargs):
            self.stop_event = asyncio.Event()
        async def run(self):
            run_count[0] += 1
            if run_count[0] == 1:
                raise SessionChanged('user logged off')
            # Second session loses tray visibility -> MUST terminate service without looping.
            raise VisibilityUnavailable('tray icon missing 15s')

    monkeypatch.setattr(service_cli, '_is_windows', lambda: True)
    monkeypatch.setattr(service_cli, '_is_frozen', lambda: True)
    monkeypatch.setattr(service_cli, 'WindowsProtectedFiles', lambda d: DevelopmentProtection(d))
    monkeypatch.setattr(service_cli, 'boot_clock', lambda: (lambda: 0.0, 'boot-1'))
    monkeypatch.setattr(service_cli, 'active_session', fake_active_session)
    monkeypatch.setattr(service_cli, 'session_shell_ready', lambda _sid: True)
    monkeypatch.setattr(service_cli, 'WindowsHandoff', FakeHandoff)
    monkeypatch.setattr(service_cli, 'WindowsProcesses', lambda sid: (lambda: []))
    monkeypatch.setattr(service_cli, 'WindowsDNSDriver', lambda idxs: SimpleNamespace())
    monkeypatch.setattr(service_cli, 'SettingsTransaction', lambda driver, journal: SimpleNamespace())
    monkeypatch.setattr(service_cli, 'AgentService', FakeService)
    monkeypatch.setattr(service_cli, 'launch_companion', lambda sid, h, **kw: SimpleNamespace(sid=sid))
    monkeypatch.setattr(service_cli, 'stop_companion', lambda proc: stopped_procs.append(proc.sid))
    real_sleep = asyncio.sleep
    monkeypatch.setattr(service_cli.asyncio, 'sleep', lambda _s: real_sleep(0))

    with pytest.raises(VisibilityUnavailable, match='tray icon missing'):
        asyncio.run(service_cli.run(config_path, directory=data_dir, diagnostic=False, service_mode=True))

    assert run_count[0] == 2
    assert len(issued_tokens) == 2
    assert issued_tokens[0][0] == 1 and issued_tokens[1][0] == 2
    assert issued_tokens[0][1] != issued_tokens[1][1]  # rotated session_id
    assert issued_tokens[0][2] != issued_tokens[1][2]  # rotated bearer token
    assert len(closed_handoffs) == 2
    assert stopped_procs == [1, 2]


def test_offline_reboot_reconciles_and_resumes_enforcement_automatically_on_reconnect(server, cache):
    """F-P1-16 regression: after an offline reboot (new boot_id -> uncertain clock), consumed
    quota is retained without resetting, fail-open suspends enforcement per Decision #18, and
    reconnecting automatically reconciles TrustedClock and resumes active() without restart."""
    client, _, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    envelope = publish(client, ids, tokens, headers)
    engine = enrolled_engine(cache, client, ids, tokens, envelope)
    engine.counter.state.used_seconds = 1200
    cache.put('counter', engine.counter.state.dump())
    engine.clock.save()

    # Simulate offline reboot (new boot_id -> uncertain clock -> Decision #18 fail-open).
    rebooted_clock = TrustedClock(cache, elapsed=lambda: 5.0, boot_id='rebooted-boot-id')
    assert rebooted_clock.uncertain is True
    svc = AgentService(
        cache=cache, clock=rebooted_clock, transport=engine.transport,
        identity=engine.identity, keys=engine.keys, bridge=engine.bridge,
        processes=lambda: [], dns_upstream=None, dns_port=0,
    )
    assert svc.active() is False  # fail-open while uncertain
    assert svc.counter.state.used_seconds == 1200  # consumed quota preserved, no reset

    # Server comes back online -> heartbeat cycle reconciles clock and resumes enforcement automatically.
    asyncio.run(svc.engine.cycle(include_uploads=False))
    assert svc.clock.uncertain is False
    assert svc.active() is True
    assert svc.counter.state.used_seconds >= 1200


def test_child_tray_queue_pressure_503_on_appeal_does_not_starve_heartbeats(monkeypatch):
    """F-P1-12 regression: HTTP 503 on POST /v1/tray/appeals under QueuePressure must surface
    a visible failure notice instead of infinitely re-queuing ahead of /v1/tray/heartbeat."""
    import queue as queue_mod
    import threading
    import time
    from agent import child_tray
    from shared.contracts.ipc import LocalSession

    tray = child_tray.ChildTray.__new__(child_tray.ChildTray)
    tray.session = LocalSession(
        session_id=uuid4(), windows_session_id=1, user_sid='S-1-5-21-1000-1001',
        token='s' * 43, issued_at=NOW,
    )
    tray.outgoing = queue_mod.Queue()
    tray.incoming = queue_mod.Queue()
    tray.stopped = threading.Event()
    tray.outgoing_ready = threading.Event()
    tray.sample_lock = threading.Lock()
    tray.sample = {'unlocked': True, 'idle_seconds': 0, 'foreground_app': 'chrome.exe',
                   'icon_visible': True, 'session_id': str(tray.session.session_id), 'windows_session_id': 1}
    tray.sample_at = time.monotonic()
    tray.reports = {'events': [], 'audit': [], 'requests': []}

    tray.outgoing.put(('POST', '/v1/tray/appeals', {
        'kind': 'domain_access', 'subject': 'game.example', 'reason': 'study',
    }))

    calls = []
    appeal_attempts = 0

    class FakeClient:
        def __init__(self, *a, **kw):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def request(self, method, path, json=None):
            nonlocal appeal_attempts
            calls.append((method, path))
            req = httpx.Request(method, 'http://127.0.0.1:8765' + path)
            if path.endswith('/appeals'):
                appeal_attempts += 1
                if appeal_attempts >= 5:
                    tray.stopped.set()
                return httpx.Response(503, request=req, json={'detail': 'queue full'})
            return httpx.Response(200, request=req, json={})
        def post(self, path, json=None):
            calls.append(('POST', path))
            req = httpx.Request('POST', 'http://127.0.0.1:8765' + path)
            tray.stopped.set()
            return httpx.Response(200, request=req, json={'ok': True})
        def get(self, path):
            calls.append(('GET', path))
            req = httpx.Request('GET', 'http://127.0.0.1:8765' + path)
            if path.endswith('/operations'):
                return httpx.Response(204, request=req)
            if path.endswith('/remaining-time'):
                return httpx.Response(200, request=req, json={'remaining_seconds': 600, 'source': 'offline_local', 'locked': False})
            if path.endswith('/context'):
                return httpx.Response(200, request=req, json={'timezone': 'Asia/Ho_Chi_Minh'})
            return httpx.Response(200, request=req, json=[])

    monkeypatch.setattr(child_tray.httpx, 'Client', FakeClient)
    tray.poll_network()

    assert ('POST', '/v1/tray/appeals') in calls
    assert ('POST', '/v1/tray/heartbeat') in calls, 'Heartbeat was starved by 503 on /appeals!'
    assert tray.outgoing.empty(), '503 appeal must not re-enqueue infinitely'
    events = []
    while not tray.incoming.empty():
        events.append(tray.incoming.get_nowait())
    assert ('appeal_failed', 503) in events
    assert not any(k == 'service_stopped' for k, _ in events)


def test_companion_daily_limit_reflects_online_snapshot_limit_seconds_and_offline_grants(cache):
    """F-P1-13 regression: AgentService._current_daily_limit_seconds() must read QuotaSnapshot's
    limit_seconds (reflecting +15m grants) and include locally applied same-day grants offline."""
    engine, _, _, key = setup_engine(cache)
    cache.put('counter', engine.counter.state.dump())
    svc = AgentService(
        cache=cache, clock=engine.clock, transport=None,
        identity=engine.identity, keys={'lab': key.public_key()}, bridge=engine.bridge,
        processes=lambda: [], dns_upstream=None, dns_port=0,
    )
    period_id = str(engine.period_id())
    # 1. Online cached QuotaSnapshot uses `limit_seconds` (base 5400 + 900 grant = 6300).
    cache.put('quota', {
        'period_id': period_id,
        'day': engine.counter.state.period,
        'limit_seconds': 6300,
        'used_seconds': 600,
        'remaining_seconds': 5700,
    })
    assert svc._current_daily_limit_seconds() == 6300

    # 2. Offline fallback (no cached quota snapshot for today) adds locally applied grants.
    cache.put('quota', None)
    cache.put('command_state', {
        'sequence': 1, 'manual_sequence': 0, 'manual_lock': False,
        'grants': {str(uuid4()): {'period_id': period_id, 'seconds': 900}},
    })
    assert svc._current_daily_limit_seconds() == 6300


def test_p2_agent_deliver_ack_resilience_pre_lock_recheck_and_bootstrap_cleanup(cache, tmp_path):
    """F-P2-06, F-P2-07 & F-P2-09 regression: transient immediate ACK failure in _deliver()
    must not abort quota_heartbeat(), EnforcementWorker.step() must re-check lock eligibility
    after pre_lock_delay if +15m/schedule_exception arrived mid-delay, AgentService reuses a
    cached DomainTable across reloads, and service_cli unlinks bootstrap.json after provisioning."""
    from agent.enforcement_worker import EnforcementWorker
    from agent.app_enforcer import AppEnforcer
    from agent.time_enforcer import SessionObservation
    from agent import service_cli

    engine, _, _, key = setup_engine(cache)
    cache.put('counter', engine.counter.state.dump())

    # 1. F-P2-06(2): Transient immediate POST commands/ack failure does not abort quota_heartbeat().
    heartbeat_called = []

    async def flaky_request(method, path, body=None):
        if path == 'commands/ack':
            raise httpx.ConnectError('transient ack drop')
        return {}

    async def fake_quota_hb():
        heartbeat_called.append(True)

    engine.request = flaky_request
    engine.quota_heartbeat = fake_quota_hb
    cmd = {
        'command_id': str(uuid4()), 'device_id': engine.identity['device_id'],
        'child_id': engine.identity['child_id'], 'sequence': 1,
        'issued_at': NOW.isoformat(), 'expires_at': (NOW + timedelta(minutes=5)).isoformat(),
        'action': 'add_15m', 'period_id': str(engine.period_id()), 'added_seconds': 900,
    }
    ack = asyncio.run(engine._deliver(cmd))
    assert ack.status == 'applied'
    assert heartbeat_called == [True], 'Transient immediate ACK failure aborted quota_heartbeat()'

    # 2. F-P2-06(3): EnforcementWorker re-checks lock eligibility after pre_lock_delay.
    locks = []
    notices = []
    override_active = [False]

    class FakeSession:
        def observe(self):
            return SessionObservation(True, 0)
        def lock(self):
            locks.append(True)

    class FakeTray:
        def visible(self):
            return True
        def notice(self, decision):
            notices.append(decision)
            # Simulate a schedule_exception arriving during pre_lock_delay!
            override_active[0] = True

    closed_policy = engine.policy.model_copy(update={'weekly_schedule': '0' * 336})
    engine.counter.policy = engine.counter.policy.__class__(
        closed_policy.daily_quotas.weekday_seconds,
        closed_policy.daily_quotas.weekend_seconds,
        '0' * 336,
        closed_policy.timezone,
    )
    engine.counter.schedule_override = lambda: override_active[0]
    w = EnforcementWorker(
        policy=closed_policy, counter=engine.counter,
        store=SimpleNamespace(save=lambda _s: None),
        session=FakeSession(), processes=lambda: [],
        activity_sink=lambda _e: None, security_sink=lambda _e: None,
        tray=FakeTray(), pre_lock_delay=0.01,
    )
    w.step(monotonic=engine.counter._mono + 1, wall_time=NOW, scan_apps=False)
    assert notices and locks == [], 'Device locked even though schedule_exception arrived during pre_lock_delay'

    # 3. F-P2-07: AgentService reuses the same DomainTable across _build_domain_filter reloads.
    svc = AgentService(
        cache=cache, clock=engine.clock, transport=None,
        identity=engine.identity, keys={'lab': key.public_key()}, bridge=engine.bridge,
        processes=lambda: [], dns_upstream=None, dns_port=0,
    )
    df1 = svc._build_domain_filter(engine.policy)
    df2 = svc._build_domain_filter(engine.policy)
    assert df1.table is df2.table, 'DomainTable must be reused across policy reloads'

    # 4. F-P2-09(2): _cleanup_provision_file removes plaintext bootstrap.json safely.
    boot = tmp_path / 'bootstrap.json'
    boot.write_text('{"secret":"pair"}', encoding='utf-8')
    service_cli._cleanup_provision_file(boot)
    assert not boot.exists()


def test_supervise_visibility_stop_anchors_at_last_heartbeat_avoiding_6s_plus_15s_double_wait(monkeypatch):
    """Regression: when companion dies silently (icon_visible=True, heartbeats cease),
    supervise() must count the 15s bounded recovery from bridge.last_seen rather than
    waiting 6s staleness + 15s recovery (=21s+)."""
    from agent import service_runtime
    from agent.enforcement_worker import VisibilityUnavailable
    from agent.loopback import CompanionBridge
    from agent.service_platform import issue_session
    from agent.service_runtime import AgentService

    clock_val = [100.0]
    bridge = CompanionBridge(issue_session(1, 'S-1-5-21-1'), monotonic=lambda: clock_val[0])
    bridge.last_seen = 100.0
    bridge.icon_visible = True

    svc = AgentService.__new__(AgentService)
    svc.stopping = False
    svc.recovery_seconds = 15
    svc.session_check = lambda: True
    svc.bridge = bridge
    svc.cache = SimpleNamespace(get=lambda k, d=None: d, maintain=lambda _now: None)
    svc.clock = SimpleNamespace(uncertain=True, expired=lambda _p: False, save=lambda: None)
    svc.engine = SimpleNamespace(policy=None, identity={'child_id': str(uuid4())}, remaining=lambda: 60, online=True)
    svc._current_daily_limit_seconds = lambda: 60

    monkeypatch.setattr(service_runtime, 'time', SimpleNamespace(monotonic=lambda: clock_val[0]))
    real_sleep = asyncio.sleep

    async def fast_sleep(sec):
        clock_val[0] += sec
        await real_sleep(0)

    monkeypatch.setattr(service_runtime, 'asyncio', SimpleNamespace(to_thread=asyncio.to_thread, sleep=fast_sleep))

    # Advance past the 6s heartbeat staleness window -> visible() turns False at t=106.5.
    clock_val[0] = 106.5
    assert bridge.visible() is False
    with pytest.raises(VisibilityUnavailable, match='fifteen seconds'):
        asyncio.run(svc.supervise())

    # Must stop at ~15s after last_seen (t=115.0), NOT 6s + 15s = 21.5s (t=121.5)!
    assert clock_val[0] <= 116.0, f'Expected stop by t<=116.0s (15s after last_seen), got t={clock_val[0]}s'


def test_mt09_session_changed_closes_real_ipc_listener_and_rebinds_same_port_preserving_usage(cache):
    """MT-09 regression: switching Windows accounts (SessionChanged) must shut down
    the loopback Uvicorn IPC server cleanly and close its listening socket before the
    next session binds the exact same port (no WinError 10048 / EADDRINUSE / SystemExit 3),
    rotate IPC tokens across sessions, and preserve accumulated quota without reset."""
    import socket
    import httpx
    from agent.service_platform import issue_session
    from agent.service_runtime import AgentService, SessionChanged

    engine, _, _, key = setup_engine(cache)
    engine.counter.state.used_seconds = 321.0
    cache.put('counter', engine.counter.state.dump())

    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.bind(('127.0.0.1', 0))
    ipc_port = probe.getsockname()[1]
    probe.close()

    async def run_one_session(win_session_id, sid, *, prior_headers=None, trigger_switch=True):
        session = issue_session(win_session_id, sid)
        bridge = CompanionBridge(session)
        headers = {**ipc_headers(bridge), 'Host': '127.0.0.1:8765'}
        active = [True]

        class DummyTransport:
            base = 'https://127.0.0.1:8008/api/v1'
            async def close(self):
                return None

        svc = AgentService(
            cache=cache, clock=engine.clock, transport=DummyTransport(),
            identity=engine.identity, keys={'lab': key.public_key()}, bridge=bridge,
            processes=lambda: [], dns_upstream=lambda _: None, settings=None,
            dns_port=0, session_check=lambda: active[0], recovery_seconds=5,
            ipc_port=ipc_port, pre_lock_delay=0.0,
        )
        async def idle():
            await asyncio.Future()
        svc.components = idle
        svc.engine.heartbeat_loop = idle
        svc.engine.websocket_loop = idle
        svc.engine.outbox_loop = idle
        svc.engine.browser_loop = idle

        async def drive_companion():
            base = f'http://127.0.0.1:{ipc_port}'
            async with httpx.AsyncClient(base_url=base, timeout=2.0) as client:
                # Wait until real Uvicorn listener accepts connections.
                body = dict(
                    session_id=str(session.session_id),
                    ts=NOW.isoformat(),
                    icon_visible=True,
                    unlocked=True,
                    idle_seconds=0,
                )
                for _ in range(50):
                    try:
                        r = await client.post('/v1/tray/heartbeat', headers=headers, json=body)
                        if r.status_code == 200:
                            break
                    except httpx.HTTPError:
                        await asyncio.sleep(0.05)
                else:
                    raise AssertionError(f'Session {win_session_id} IPC listener did not accept heartbeat')

                if prior_headers is not None:
                    stale = await client.get('/v1/tray/remaining-time', headers=prior_headers)
                    assert stale.status_code == 403, 'Previous session IPC token must be rejected after rotation'

                # Acknowledge startup notice so AgentService reaches stage=running.
                for _ in range(50):
                    op = await client.get('/v1/tray/operations', headers=headers)
                    if op.status_code == 200:
                        msg = op.json()
                        ack = await client.post(
                            '/v1/tray/display-receipt',
                            headers=headers,
                            json={'message_id': msg['message_id'], 'displayed': True, 'disposition': 'displayed'},
                        )
                        assert ack.status_code == 204
                        break
                    await asyncio.sleep(0.05)
                else:
                    raise AssertionError('Startup notice was never delivered over IPC')

                # Wait briefly for supervise() to populate remaining-time, keeping HTTP pool alive.
                for _ in range(40):
                    rem = await client.get('/v1/tray/remaining-time', headers=headers)
                    if rem.status_code == 200:
                        break
                    await asyncio.sleep(0.05)
                assert rem.status_code == 200

                if trigger_switch:
                    active[0] = False
                else:
                    svc.stop_event.set()

        driver = asyncio.create_task(drive_companion())
        try:
            if trigger_switch:
                with pytest.raises(SessionChanged):
                    await svc.run(serve_ipc=True)
            else:
                await svc.run(serve_ipc=True)
        finally:
            await driver
        return headers, svc.counter.state.used_seconds

    async def exercise():
        s1_headers, used_after_s1 = await run_one_session(1, 'S-1-5-21-1001', trigger_switch=True)
        # Session 2 must bind the EXACT same ipc_port immediately after Session 1 exits via SessionChanged.
        _, used_after_s2 = await run_one_session(2, 'S-1-5-21-1002', prior_headers=s1_headers, trigger_switch=False)
        assert used_after_s1 == 321.0
        assert used_after_s2 == 321.0

    asyncio.run(exercise())


def test_mt09_session_change_during_wait_companion_visible_raises_session_changed_while_same_session_stops(cache):
    """MT-09 regression: switching users during startup wait_companion_visible must raise
    SessionChanged (returning to standby) rather than VisibilityUnavailable, while an unchanged
    session with no visible companion must still raise VisibilityUnavailable (NT1)."""
    from agent.enforcement_worker import VisibilityUnavailable
    from agent.service_platform import issue_session
    from agent.service_runtime import AgentService, SessionChanged

    engine, _, _, key = setup_engine(cache)
    cache.put('counter', engine.counter.state.dump())

    class DummyTransport:
        base = 'https://127.0.0.1:8008/api/v1'
        async def close(self):
            return None

    async def exercise():
        # 1. Session changes while waiting for companion -> SessionChanged
        checks = iter([True, False])
        svc_switch = AgentService(
            cache=cache, clock=engine.clock, transport=DummyTransport(),
            identity=engine.identity, keys={'lab': key.public_key()},
            bridge=CompanionBridge(issue_session(1, 'S-1-5-21-1')),
            processes=lambda: [], dns_upstream=lambda _: None, settings=None,
            dns_port=0, session_check=lambda: next(checks, False), recovery_seconds=5,
        )
        with pytest.raises(SessionChanged):
            await svc_switch.run(serve_ipc=False)

        # 2. Same session stays active but companion never appears -> VisibilityUnavailable (NT1 preserved)
        svc_missing = AgentService(
            cache=cache, clock=engine.clock, transport=DummyTransport(),
            identity=engine.identity, keys={'lab': key.public_key()},
            bridge=CompanionBridge(issue_session(1, 'S-1-5-21-1')),
            processes=lambda: [], dns_upstream=lambda _: None, settings=None,
            dns_port=0, session_check=lambda: True, recovery_seconds=0.05,
        )
        with pytest.raises(VisibilityUnavailable):
            await svc_missing.run(serve_ipc=False)

    asyncio.run(exercise())


def test_mt09_visibility_error_caused_by_session_switch_raises_session_changed_while_same_session_stops(cache):
    """MT-09 regression: if companion exit on Windows logoff/account switch makes components()
    raise VisibilityUnavailable before supervise() polls session_check(), run() must classify it
    as SessionChanged; if the session did NOT change, VisibilityUnavailable must still stop the service."""
    from agent.enforcement_worker import VisibilityUnavailable
    from agent.service_platform import issue_session
    from agent.service_runtime import AgentService, SessionChanged

    engine, _, _, key = setup_engine(cache)
    cache.put('counter', engine.counter.state.dump())

    class DummyTransport:
        base = 'https://127.0.0.1:8008/api/v1'
        async def close(self):
            return None

    async def run_case(*, session_still_same: bool):
        session_flag = [True]
        bridge = CompanionBridge(issue_session(1, 'S-1-5-21-1'))
        bridge.last_seen = time.monotonic()
        bridge.icon_visible = True
        bridge.notice = lambda _decision: None

        svc = AgentService(
            cache=cache, clock=engine.clock, transport=DummyTransport(),
            identity=engine.identity, keys={'lab': key.public_key()}, bridge=bridge,
            processes=lambda: [], dns_upstream=lambda _: None, settings=None,
            dns_port=0, session_check=lambda: session_flag[0], recovery_seconds=5,
        )
        async def idle():
            await asyncio.Future()
        async def failing_components():
            if not session_still_same:
                session_flag[0] = False
            raise VisibilityUnavailable('companion exited during desktop teardown')
        svc.components = failing_components
        svc.supervise = idle
        svc.engine.heartbeat_loop = idle
        svc.engine.websocket_loop = idle
        svc.engine.outbox_loop = idle
        svc.engine.browser_loop = idle
        await svc.run(serve_ipc=False)

    async def exercise():
        with pytest.raises(SessionChanged):
            await run_case(session_still_same=False)
        with pytest.raises(VisibilityUnavailable):
            await run_case(session_still_same=True)

    asyncio.run(exercise())


def test_mt09_service_cli_waits_for_session_shell_and_recovers_mid_launch_session_switch(tmp_path, monkeypatch):
    """MT-09 regression: service_cli.run() must wait in pre-login standby until the session's
    desktop shell is ready (e.g. first Standard User profile logon) and treat a launch_companion
    failure caused by a concurrent session switch as SessionChanged rather than a fatal crash."""
    from pathlib import Path
    from agent import service_cli
    from agent.enforcement_worker import VisibilityUnavailable
    from agent.time_enforcer import SessionObservation, TimeEnforcer, TimePolicy
    from backend.scripts.lab_tls import generate as generate_lab_tls
    import base64

    data_dir = tmp_path / 'data'
    data_dir.mkdir()
    tls_dir = tmp_path / 'tls'
    trust = generate_lab_tls(tls_dir, ['localhost', '127.0.0.1'])
    envelope, key = signed_policy()
    policy = envelope.policy
    trust['signing_keys'] = {'lab': base64.b64encode(key.public_key().public_bytes_raw()).decode()}
    config = {
        'server_url': 'https://127.0.0.1:8008/api/v1',
        'ca_file': str(tls_dir / 'cert.pem'),
        'tls_pins': trust['tls_pins'],
        'signing_keys': trust['signing_keys'],
        'identity': {
            'parent_id': str(policy.parent_id),
            'child_id': str(policy.child_id),
            'device_id': str(policy.device_id),
        },
        'dns_upstream': '192.168.1.1',
        'interface_indexes': [1],
        'provision_file': str(data_dir / 'bootstrap.json'),
    }
    config_path = data_dir / 'service.json'
    config_path.write_text(json.dumps(config))
    monkeypatch.setenv('OGK_DEVELOPMENT_KEY', base64.b64encode(b'k' * 32).decode())
    cache = LocalCache(data_dir, service_cli.DevelopmentProtection(data_dir))
    counter = TimeEnforcer.provision(
        TimePolicy(policy.daily_quotas.weekday_seconds, policy.daily_quotas.weekend_seconds, policy.weekly_schedule, policy.timezone),
        NOW, monotonic=0.0, observation=SessionObservation(False, 300),
    )
    cache.put_many({
        'tokens': {'device_id': config['identity']['device_id'], 'child_id': config['identity']['child_id'],
                   'access_token': 'a' * 40, 'refresh_token': 'r' * 40},
        'policy': envelope.model_dump(mode='json'),
        'counter': counter.state.dump(),
    })
    cache.close()

    # Sequence:
    # 1) Session 2 appears, shell not ready yet -> wait; shell ready -> launch_companion fails because
    #    active_session switched to RuntimeError (no interactive session) -> must recover via SessionChanged!
    # 2) Session 2 returns with shell ready -> launch succeeds -> FakeService runs once cleanly and exits on VisibilityUnavailable.
    active_seq = iter([
        (2, 'S-1-5-21-1002'),  # poll 1: shell not ready
        (2, 'S-1-5-21-1002'),  # poll 2: shell ready, launch fails
        RuntimeError('session disconnected mid-launch'),  # re-check inside launch_companion except
        (2, 'S-1-5-21-1002'),  # poll 3: next session ready
    ])
    shell_seq = iter([False, True, True])
    launch_calls = [0]
    run_calls = [0]

    def fake_active():
        val = next(active_seq)
        if isinstance(val, Exception):
            raise val
        return val

    def fake_launch(sid, h, **kw):
        launch_calls[0] += 1
        if launch_calls[0] == 1:
            raise OSError('WTSQueryUserToken failed during fast user switch')
        return SimpleNamespace(sid=sid)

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
            run_calls[0] += 1
            raise VisibilityUnavailable('stop test after verifying recovery')

    monkeypatch.setattr(service_cli, '_is_windows', lambda: True)
    monkeypatch.setattr(service_cli, '_is_frozen', lambda: True)
    monkeypatch.setattr(service_cli, 'WindowsProtectedFiles', lambda d: service_cli.DevelopmentProtection(d))
    monkeypatch.setattr(service_cli, 'boot_clock', lambda: (lambda: 0.0, 'boot-1'))
    monkeypatch.setattr(service_cli, 'active_session', fake_active)
    monkeypatch.setattr(service_cli, 'session_shell_ready', lambda _sid: next(shell_seq))
    monkeypatch.setattr(service_cli, 'WindowsHandoff', FakeHandoff)
    monkeypatch.setattr(service_cli, 'WindowsProcesses', lambda sid: (lambda: []))
    monkeypatch.setattr(service_cli, 'WindowsDNSDriver', lambda idxs: SimpleNamespace())
    monkeypatch.setattr(service_cli, 'SettingsTransaction', lambda driver, journal: SimpleNamespace())
    monkeypatch.setattr(service_cli, 'AgentService', FakeService)
    monkeypatch.setattr(service_cli, 'launch_companion', fake_launch)
    monkeypatch.setattr(service_cli, 'stop_companion', lambda _proc: None)
    real_sleep = asyncio.sleep
    monkeypatch.setattr(service_cli.asyncio, 'sleep', lambda _s: real_sleep(0))

    with pytest.raises(VisibilityUnavailable, match='stop test after verifying recovery'):
        asyncio.run(service_cli.run(config_path, directory=data_dir, diagnostic=False, service_mode=True))

    assert launch_calls[0] == 2
    assert run_calls[0] == 1







