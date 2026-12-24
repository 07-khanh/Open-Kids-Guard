"""Operational trust staging/retirement, real HTTPS/WSS and signed policy IDs."""
import asyncio
import base64
import json
import ssl
from datetime import datetime, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from websockets.asyncio.server import serve

from agent.secure_transport import SecureTransport, PinMismatch
from agent.trust import update, validate_trust, main as update_config
from backend.scripts.lab_tls import generate
from backend.serve import configuration, TLSConfig, main as launch
from app.crypto import signing_key
from shared.contracts.policy import SignedPolicyEnvelope, verify_policy, PolicyVerificationError
from test_server_core import server, login, enroll, policy_data


def public(key):
    return base64.b64encode(key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()


def test_local_tls_provisioning_and_mandatory_launcher(tmp_path, monkeypatch):
    directory = tmp_path / 'tls'
    trust = generate(directory, ['localhost', '127.0.0.1', '::1'])
    assert len(trust['certificate_sha256']) == 64
    assert len(trust['tls_pins'][0]) == 51
    with pytest.raises(FileExistsError):
        generate(directory, ['localhost'])
    with pytest.raises(ValueError):
        configuration(None, None)
    with pytest.raises(ValueError):
        configuration(directory / 'missing.pem', directory / 'key.pem')
    monkeypatch.delenv('MMT_TLS_CERT', raising=False)
    monkeypatch.delenv('MMT_TLS_KEY', raising=False)
    with pytest.raises(SystemExit):
        launch([])
    config = configuration(directory / 'cert.pem', directory / 'key.pem')
    assert config.app == 'backend.app.main:app' and config.proxy_headers is False
    # Loading the exact production TLS class without importing/starting an app.
    config.app = lambda scope, receive, send: None
    config.load()
    assert config.ssl.minimum_version == ssl.TLSVersion.TLSv1_2


def test_atomic_local_overlap_and_retirement_preserve_identity(tmp_path):
    old_key, new_key = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    old = {**generate(tmp_path/'old', ['localhost']), 'signing_keys': {'old': public(old_key)}}
    new = {**generate(tmp_path/'new', ['localhost']), 'signing_keys': {'next': public(new_key)}}
    config = {**old, 'identity': {'device_id': 'unchanged'}, 'server_url': 'https://localhost'}
    path, bundle = tmp_path/'config.json', tmp_path/'bundle.json'
    path.write_text(json.dumps(config))
    bundle.write_text(json.dumps(new))
    update_config(['--config', str(path), '--bundle', str(bundle)])
    staged = json.loads(path.read_text())
    assert set(staged['tls_pins']) == set(old['tls_pins'] + new['tls_pins'])
    assert set(validate_trust(staged)) == {'old', 'next'}
    assert staged['identity'] == config['identity']
    update_config(['--config', str(path), '--bundle', str(bundle), '--replace'])
    retired = json.loads(path.read_text())
    assert retired['tls_pins'] == new['tls_pins'] and set(validate_trust(retired)) == {'next'}
    with pytest.raises(ValueError, match='rebound'):
        update(config, {**new, 'signing_keys': {'old': public(new_key)}})
    for malformed in ({**new, 'tls_pins': []}, {**new, 'signing_keys': {}}, {**new, 'tls_pins': ['sha256/no']}):
        bundle.write_text(json.dumps(malformed))
        before = path.read_bytes()
        with pytest.raises(ValueError):
            update_config(['--config', str(path), '--bundle', str(bundle)])
        assert path.read_bytes() == before


def test_real_http_wss_pin_overlap_then_retirement_before_credentials(tmp_path):
    material = [generate(tmp_path/name, ['127.0.0.1']) for name in ('old', 'next', 'unknown')]
    ca = tmp_path/'ca.pem'
    ca.write_bytes(b''.join((tmp_path/name/'cert.pem').read_bytes() for name in ('old', 'next', 'unknown')))

    async def exercise():
        for index, name in enumerate(('old', 'next', 'unknown')):
            config = TLSConfig(lambda scope, receive, send: None,
                ssl_certfile=str(tmp_path/name/'cert.pem'), ssl_keyfile=str(tmp_path/name/'key.pem'))
            config.load()
            seen = []
            async def http(reader, writer):
                data = await reader.read(16384)
                seen.append(data)
                if data:
                    writer.write(b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}')
                    await writer.drain()
                writer.close()
                await writer.wait_closed()
            listener = await asyncio.start_server(http, '127.0.0.1', 0, ssl=config.ssl)
            try:
                port = listener.sockets[0].getsockname()[1]
                for phase, pins in [('overlap', material[0]['tls_pins']+material[1]['tls_pins']),
                                    ('retired', material[1]['tls_pins'])]:
                    transport = SecureTransport(f'https://127.0.0.1:{port}', cafile=str(ca), pins=pins)
                    accepted = index == 1 or (index == 0 and phase == 'overlap')
                    try:
                        if accepted:
                            await transport.request('GET', 'status', token='allowed')
                        else:
                            with pytest.raises(PinMismatch):
                                await transport.request('GET', 'status', token='never-send')
                    finally:
                        await transport.close()
                assert all(b'never-send' not in data for data in seen)
                # A TLS 1.1-only peer cannot negotiate with the production context.
                legacy = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                legacy.check_hostname, legacy.verify_mode = False, ssl.CERT_NONE
                legacy.minimum_version = ssl.TLSVersion.TLSv1_1
                legacy.maximum_version = ssl.TLSVersion.TLSv1_1
                legacy.set_ciphers('DEFAULT:@SECLEVEL=0')
                with pytest.raises((ssl.SSLError, ConnectionError)):
                    await asyncio.open_connection('127.0.0.1', port, ssl=legacy)
            finally:
                listener.close()
                await listener.wait_closed()
            ws_seen = []
            async def handle(socket):
                ws_seen.append(socket.request.headers.get('Authorization'))
                await socket.send('{}')
            async with serve(handle, '127.0.0.1', 0, ssl=config.ssl) as listener:
                port = listener.sockets[0].getsockname()[1]
                for phase, pins in [('overlap', material[0]['tls_pins']+material[1]['tls_pins']),
                                    ('retired', material[1]['tls_pins'])]:
                    transport = SecureTransport(f'https://127.0.0.1:{port}', cafile=str(ca), pins=pins)
                    accepted = index == 1 or (index == 0 and phase == 'overlap')
                    try:
                        if accepted:
                            async with transport.commands('allowed') as socket:
                                assert await socket.recv() == '{}'
                        else:
                            with pytest.raises(PinMismatch):
                                async with transport.commands('never-send'):
                                    pass
                    finally:
                        await transport.close()
                assert all(value == 'Bearer allowed' for value in ws_seen)
            await asyncio.sleep(0.05)  # Drain transports rejected before handshake.
    asyncio.run(exercise())


def test_signing_key_overlap_publish_promote_and_revoke(server, monkeypatch):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    old_seed, next_seed = b's'*32, b'n'*32
    keys = {'sign-v1': base64.b64encode(old_seed).decode(), 'sign-v2': base64.b64encode(next_seed).decode()}
    monkeypatch.setenv('MMT_SIGNING_KEYS', json.dumps(keys))
    trust = {name: signing_key(name).public_key() for name in keys}
    envelopes = []
    for version, kid in enumerate(('sign-v1', 'sign-v2'), 1):
        payload = {**policy_data(ids, tokens, version), 'key_id': kid}
        response = client.put(f'/api/v1/devices/{tokens["device_id"]}/policy', json=payload, headers=headers)
        assert response.status_code == 200, response.text
        envelope = SignedPolicyEnvelope.model_validate(response.json())
        args = dict(now=datetime.now(timezone.utc), expected_parent_id=envelope.policy.parent_id,
            expected_child_id=envelope.policy.child_id, expected_device_id=envelope.policy.device_id,
            minimum_version=version)
        verify_policy(envelope, trust, **args)
        envelopes.append((envelope, args))
    monkeypatch.setenv('MMT_SIGNING_KEY_ID', 'sign-v2')
    monkeypatch.setenv('MMT_SIGNING_KEYS', json.dumps({'sign-v2': keys['sign-v2']}))
    assert signing_key().public_key().public_bytes_raw() == trust['sign-v2'].public_bytes_raw()
    retired = {'sign-v2': trust['sign-v2']}
    with pytest.raises(PolicyVerificationError):
        verify_policy(envelopes[0][0], retired, **envelopes[0][1])
    verify_policy(envelopes[1][0], retired, **envelopes[1][1])
    for kid in ('sign-v1', 'unknown'):
        response = client.put(f'/api/v1/devices/{tokens["device_id"]}/policy',
            json={**policy_data(ids, tokens, 3), 'key_id': kid}, headers=headers)
        assert response.status_code == 422
    # A trusted next key cannot relabel an old version or bypass rollback.
    with pytest.raises(PolicyVerificationError):
        verify_policy(envelopes[0][0], trust, **{**envelopes[0][1], 'minimum_version': 2})
    with pytest.raises(PolicyVerificationError):
        verify_policy(envelopes[1][0], {'sign-v2': trust['sign-v1']}, **envelopes[1][1])


def test_appeal_approval_after_signing_key_rotation_uses_active_key_id(server, monkeypatch):
    """F-P2-05 regression: dashboard.review() allow_domain after rotating MMT_SIGNING_KEY_ID
    and retiring the old key must sign the new policy with the active key ID instead of 422."""
    from test_server_core import bearer
    client, _sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    old_seed, next_seed = b's' * 32, b'n' * 32
    keys = {'sign-v1': base64.b64encode(old_seed).decode(), 'sign-v2': base64.b64encode(next_seed).decode()}
    monkeypatch.setenv('MMT_SIGNING_KEYS', json.dumps(keys))
    monkeypatch.setenv('MMT_SIGNING_KEY_ID', 'sign-v1')

    # Publish v1 signed with sign-v1.
    p1 = {**policy_data(ids, tokens, 1), 'key_id': 'sign-v1'}
    assert client.put(f"/api/v1/devices/{tokens['device_id']}/policy", json=p1, headers=headers).status_code == 200

    # Child submits domain appeal.
    req_id = client.post('/api/v1/requests', headers=bearer(tokens), json={'reason': 'Allow study.example'}).json()['id']

    # Rotate active key to sign-v2 and retire sign-v1.
    monkeypatch.setenv('MMT_SIGNING_KEY_ID', 'sign-v2')
    monkeypatch.setenv('MMT_SIGNING_KEYS', json.dumps({'sign-v2': keys['sign-v2']}))

    # Approving allow_domain must succeed and sign with sign-v2.
    res = client.post(
        f"/api/v1/children/{ids['child']}/requests/{req_id}/review",
        headers=headers,
        json={'action': 'allow_domain', 'domain': 'study.example', 'feedback': 'Approved'},
    )
    assert res.status_code == 200, res.text
    latest = client.get('/api/v1/policy', headers=bearer(tokens)).json()
    assert latest['policy']['policy_version'] == 2
    assert latest['policy']['key_id'] == 'sign-v2'

