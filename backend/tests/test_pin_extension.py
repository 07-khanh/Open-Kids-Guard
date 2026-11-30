"""v1 child/extension boundaries through the mounted server and durable SQLite."""
from uuid import uuid4

import pytest
from app import core_models as m
from app.services import core_auth as auth
from test_server_core import server, login, enroll, bearer, publish, PASSWORD


def child_login(client, tokens, pin='123456'):
    return client.post('/api/v1/auth/child-login', json={'device_id': tokens['device_id'], 'pin': pin})


def extension(client, tokens):
    result = child_login(client, tokens)
    assert result.status_code == 200, result.text
    response = client.post('/api/v1/auth/extension-credential', json={},
        headers={'X-CSRF-Token': result.json()['csrf_token']})
    assert response.status_code == 200, response.text
    value = response.json()
    assert set(value) == {'extension_token', 'expires_in', 'device_id', 'scopes'}
    assert value['scopes'] == ['timing-pulse', 'status', 'notice-display']
    return {'Authorization': 'Bearer ' + value['extension_token']}, result


def test_device_pin_durable_lockout_ip_limit_and_recovery(server, monkeypatch):
    client, sessions, ids = server
    tokens, _ = enroll(client, ids, login(client))
    clock = auth.now()
    monkeypatch.setattr(auth, 'now', lambda: clock)
    for _ in range(5):
        assert child_login(client, tokens, '000000').status_code == 401
    # Every HTTP request uses a new DB session, including after engine disposal.
    with sessions() as db:
        record = db.get(m.ChildPIN, tokens['device_id'])
        assert record.failures == 5 and record.locked_until == clock+900
        assert record.pin_hash.startswith('$argon2id$') and '123456' not in record.pin_hash
    sessions.kw['bind'].dispose()
    assert child_login(client, tokens).status_code == 429
    clock += 901
    assert child_login(client, tokens).status_code == 200
    with sessions() as db:
        assert db.get(m.ChildPIN, tokens['device_id']).failures == 0
    for _ in range(19):
        assert child_login(client, {'device_id': str(uuid4())}).status_code == 401
    assert child_login(client, tokens).status_code == 429


def test_pin_cross_device_owner_origin_and_legacy_password_rejected(server):
    client, sessions, ids = server
    parent = login(client)
    first, _ = enroll(client, ids, parent)
    second, _ = enroll(client, ids, parent)
    assert client.put(f'/api/v1/devices/{second["device_id"]}/child-pin',
        json={'pin': '654321'}, headers=parent).status_code == 204
    assert child_login(client, second, '123456').status_code == 401
    assert child_login(client, first, '654321').status_code == 401
    foreign, _ = enroll(client, ids, login(client, 'other'), child='foreign')
    assert client.put(f'/api/v1/devices/{foreign["device_id"]}/child-pin',
        json={'pin': '987654'}, headers=login(client, 'other')).status_code == 204
    assert child_login(client, foreign, '123456').status_code == 401
    assert client.put(f'/api/v1/devices/{first["device_id"]}/child-pin',
        json={'pin': '654321'}, headers=login(client, 'other')).status_code == 404
    assert client.post('/api/v1/auth/child-login', json={'device_id': first['device_id'], 'pin': '123456'},
        headers={'Origin': 'https://evil.example'}).status_code == 403
    assert client.post('/api/v1/auth/child-login', json={'username': 'viewer', 'password': PASSWORD},
        headers=bearer(first)).status_code == 422
    assert child_login(client, first).status_code == 200
    assert client.get(f'/api/v1/children/{ids["foreign"]}/events').status_code == 404
    assert client.get('/api/v1/children').json()[0]['id'] == ids['child']
    assert client.get('/api/v1/policy', headers={'Authorization': 'Bearer ' + client.cookies.get(auth.COOKIE)}).status_code == 401
    assert foreign['device_id'] != first['device_id']


def test_extension_strict_scope_device_binding_and_expiry(server):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    other, _ = enroll(client, ids, parent)
    publish(client, ids, tokens, parent)
    headers, _ = extension(client, tokens)
    client.cookies.clear()  # The bearer has authority only on three endpoints.
    assert client.get('/api/v1/extension/status', headers=headers).json() == {
        'device_id': tokens['device_id'], 'policy_version': 1}
    assert client.get('/api/v1/extension/notices', headers=headers).json() == []
    assert client.post('/api/v1/extension/pulse', headers=headers, json={}).status_code == 204
    for payload in ({'device_id': other['device_id']}, {'host': 'example.org'}, {'duration_sec': 50}, {'text': 'private'}):
        assert client.post('/api/v1/extension/pulse', headers=headers, json=payload).status_code == 422
    for method, path, payload in [
        ('GET', 'policy', None), ('GET', 'children', None), ('GET', 'agent/status', None),
        ('POST', 'events/batch', {}), ('POST', 'heartbeat', {}), ('POST', 'auth/refresh', {'refresh_token': headers['Authorization'][7:]}),
        ('POST', 'commands/ack', {}), ('POST', 'requests', {'reason': 'bad'}),
        ('POST', f'devices/{tokens["device_id"]}/commands', {'action': 'unlock'}),
        ('GET', f'children/{ids["child"]}/events', None), ('POST', 'auth/extension-credential', {})]:
        response = client.request(method, '/api/v1/' + path, headers=headers, json=payload)
        assert response.status_code == 401, (path, response.text)
    with pytest.raises(Exception):
        with client.websocket_connect('/api/v1/commands', headers=headers):
            pass
    assert client.get('/api/v1/extension/status', headers=bearer(tokens)).status_code == 401
    with sessions.begin() as db:
        row = db.get(m.ExtensionCredential, auth.digest(headers['Authorization'][7:]))
        assert row.device_id == tokens['device_id'] and row.last_pulse
        row.expires = auth.now()-1
    assert client.get('/api/v1/extension/status', headers=headers).status_code == 401


@pytest.mark.parametrize('action', ['pin', 'repair', 'remove'])
def test_pin_reset_repair_removal_revoke_child_and_extension_only(server, action):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    headers, result = extension(client, tokens)
    cookie = client.cookies.get(auth.COOKIE)
    parent = login(client)
    if action == 'pin':
        response = client.put(f'/api/v1/devices/{tokens["device_id"]}/child-pin', json={'pin': '654321'}, headers=parent)
    elif action == 'repair':
        response = client.post(f'/api/v1/devices/{tokens["device_id"]}/pairing', headers=parent)
    else:
        response = client.delete(f'/api/v1/devices/{tokens["device_id"]}', headers=parent)
    assert response.status_code in (200, 204)
    client.cookies.clear()
    client.cookies.set(auth.COOKIE, cookie, path='/api/v1')
    assert client.get('/api/v1/children').status_code == 401
    assert client.get('/api/v1/extension/status', headers=headers).status_code == 401
    assert child_login(client, tokens).status_code == 401
    assert client.get('/api/v1/agent/status', headers=bearer(tokens)).status_code == (200 if action == 'pin' else 401)


def test_extension_issuance_requires_child_csrf_and_replaces_previous_token(server):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    assert client.post('/api/v1/auth/extension-credential', headers=parent).status_code == 403
    result = child_login(client, tokens)
    assert client.post('/api/v1/auth/extension-credential').status_code == 403
    headers, _ = extension(client, tokens)
    replacement, _ = extension(client, tokens)
    assert client.get('/api/v1/extension/status', headers=headers).status_code == 401
    assert client.get('/api/v1/extension/status', headers=replacement).status_code == 200


def test_extension_notice_reads_are_device_scoped_and_do_not_expose_activity_reports(server):
    from app.services import core as service
    client, sessions, ids = server
    parent = login(client)
    first, _ = enroll(client, ids, parent)
    second, _ = enroll(client, ids, parent)
    for tokens in (first, second):
        policy = publish(client, ids, tokens, parent)['policy']
        events = [dict(ts=service.stamp().isoformat(), device_id=tokens['device_id'], child_id=ids['child'],
            type=kind, subject=subject, duration_sec=0, policy_id=policy['policy_id'])
            for kind, subject in [('blocked_domain', 'blocked.example'), ('app_start', 'private.exe')]]
        response = client.post('/api/v1/events/batch', headers=bearer(tokens), json={
            'batch_id': str(uuid4()), 'device_id': tokens['device_id'], 'child_id': ids['child'],
            'events': [{'idempotency_key': str(uuid4()), 'event': event} for event in events]})
        assert response.status_code == 200, response.text
    headers, _ = extension(client, first)
    client.cookies.clear()
    rows = client.get('/api/v1/extension/notices', headers=headers).json()
    assert len(rows) == 1
    assert rows[0]['device_id'] == first['device_id'] and rows[0]['type'] == 'blocked_domain'
    assert rows[0]['subject'] == 'blocked.example'
