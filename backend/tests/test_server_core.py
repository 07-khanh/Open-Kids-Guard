"""Security acceptance through the actual mounted API and isolated SQLite files."""
import base64
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app import database, core_models as m
from app.main import app
from app.crypto import signing_key
from app.services import core_auth as auth, core as service
from shared.contracts.policy import DomainCategory, SignedPolicyEnvelope, verify_policy, PolicyVerificationError

PASSWORD = 'test-parent-password'


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv('MMT_DATA_KEY', base64.b64encode(b'd' * 32).decode())
    monkeypatch.setenv('MMT_SIGNING_KEY', base64.b64encode(b's' * 32).decode())
    monkeypatch.setenv('MMT_DATA_KEY_ID', 'data-v1')
    monkeypatch.setenv('MMT_SIGNING_KEY_ID', 'sign-v1')
    engine = create_engine(f'sqlite:///{tmp_path / "core.db"}', connect_args={'check_same_thread': False})
    try:
        connection = engine.raw_connection()
        try:
            database.configure_sqlite(connection, None)
        finally:
            connection.close()
        m.Base.metadata.create_all(engine)
        sessions = sessionmaker(bind=engine, autoflush=False)
        monkeypatch.setattr(database, 'SessionLocal', sessions)
        ids = {name: str(uuid4()) for name in ('parent', 'other', 'child', 'sibling', 'foreign', 'viewer', 'admin')}
        with sessions.begin() as db:
            for name in ('parent', 'other'):
                household = m.Household(id=str(uuid4()))
                db.add(household)
                db.flush()
                db.add(m.Account(id=ids[name], username=name, password_hash=auth.hash_password(PASSWORD),
                                 role='parent', household_id=household.id))
            db.flush()
            for name in ('child', 'sibling', 'foreign'):
                db.add(m.Child(id=ids[name], parent_id=ids['other' if name == 'foreign' else 'parent'], name='Private ' + name))
            db.flush()
            db.add(m.Account(id=ids['viewer'], username='viewer', password_hash=auth.hash_password(PASSWORD),
                             role='child-view', parent_id=ids['parent'], child_id=ids['child']))
            db.add(m.Account(id=ids['admin'], username='admin', role='admin', password_hash=auth.hash_password(PASSWORD)))
        with TestClient(app, base_url='https://testserver') as client:
            yield client, sessions, ids
    finally:
        engine.dispose()


def login(client, username='parent'):
    response = client.post('/api/v1/auth/login', json={'username': username, 'password': PASSWORD})
    assert response.status_code == 200, response.text
    return {'X-CSRF-Token': response.json()['csrf_token']}


def enroll(client, ids, headers, child='child'):
    response = client.post(f'/api/v1/children/{ids[child]}/pairing', headers=headers)
    assert response.status_code == 200, response.text
    code = response.json()['code']
    assert len(code) == 8
    paired = client.post('/api/v1/enroll', json={'code': code, 'fingerprint': 'lab-machine'})
    assert paired.status_code == 201, paired.text
    assert client.put(f'/api/v1/devices/{paired.json()["device_id"]}/child-pin',
        json={'pin': '123456'}, headers=headers).status_code == 204
    return paired.json(), code


def policy_data(ids, tokens, version=1):
    instant = datetime.now(timezone.utc)
    return dict(policy_id=str(uuid4()), parent_id=ids['parent'], child_id=ids['child'],
        device_id=tokens['device_id'], policy_version=version, key_id='sign-v1',
        issued_at=instant.isoformat(), expires_at=(instant+timedelta(days=7)).isoformat(),
        daily_quotas={'weekday_seconds': 5400, 'weekend_seconds': 7200}, weekly_schedule='1'*336,
        category_rules=[{'category': category.value, 'action': 'allow'} for category in DomainCategory],
        nt6_allowlist={'school_portals': ['school.example']}, safesearch=[
        {'provider': 'google', 'query_domains': ['google.com'], 'cname': 'forcesafesearch.google.com'},
        {'provider': 'bing', 'query_domains': ['bing.com'], 'cname': 'strict.bing.com'}])


def publish(client, ids, tokens, headers, version=1):
    payload = policy_data(ids, tokens, version)
    response = client.put(f'/api/v1/devices/{tokens["device_id"]}/policy', json=payload, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def bearer(tokens):
    return {'Authorization': 'Bearer ' + tokens['access_token']}


def test_password_lockout_persists_and_expires(server, monkeypatch):
    client, sessions, ids = server
    clock = 2000000000
    monkeypatch.setattr(auth, 'now', lambda: clock)
    for _ in range(5):
        assert client.post('/api/v1/auth/login', json={'username': 'parent', 'password': 'incorrect'}).status_code == 401
    with sessions() as db:
        account = db.get(m.Account, ids['parent'])
        assert account.failures == 5 and account.locked_until == clock+900
        assert account.password_hash.startswith('$argon2id$v=19$m=65536,t=3,p=2$')
    assert client.post('/api/v1/auth/login', json={'username': 'parent', 'password': PASSWORD}).status_code == 429
    clock += 901
    login(client)
    with sessions() as db:
        assert db.get(m.Account, ids['parent']).failures == 0
    with pytest.raises(ValueError):
        auth.hash_password('short')


def test_ip_rate_limit_includes_unknown_accounts(server):
    client, sessions, _ = server
    for _ in range(20):
        assert client.post('/api/v1/auth/login', json={'username': 'unknown', 'password': 'bad'}).status_code == 401
    assert client.post('/api/v1/auth/login', json={'username': 'parent', 'password': PASSWORD}).status_code == 429
    with sessions() as db:
        assert db.get(m.LoginRate, '127.0.0.1').attempts == 21


def test_cookie_csrf_logout_and_absolute_expiry(server, monkeypatch):
    client, sessions, ids = server
    result = client.post('/api/v1/auth/login', json={'username': 'parent', 'password': PASSWORD})
    cookie = result.headers['set-cookie'].lower()
    assert all(flag in cookie for flag in ('httponly', 'secure', 'samesite=lax', 'max-age=43200'))
    headers = {'X-CSRF-Token': result.json()['csrf_token']}
    assert client.post('/api/v1/children', json={'name': 'child'}).status_code == 403
    assert client.post('/api/v1/children', json={'name': 'child'}, headers={'X-CSRF-Token': 'bad'}).status_code == 403
    assert client.post('/api/v1/children', json={'name': 'child'}, headers={**headers, 'Origin': 'https://evil.example'}).status_code == 403
    assert client.post('/api/v1/children', json={'name': 'child'}, headers=headers).status_code == 201
    saved = client.cookies.get(auth.COOKIE)
    with sessions() as db:
        session = db.get(m.Session, auth.digest(saved))
        assert session is not None and session.csrf_digest != result.json()['csrf_token']
        expiry = session.expires
    monkeypatch.setattr(auth, 'now', lambda: expiry-1)
    assert client.get('/api/v1/children').status_code == 200
    monkeypatch.setattr(auth, 'now', lambda: expiry)
    assert client.get('/api/v1/children').status_code == 401


def test_logout_revokes_server_record(server):
    client, sessions, _ = server
    headers = login(client)
    token = client.cookies.get(auth.COOKIE)
    assert client.post('/api/v1/auth/logout', headers=headers).status_code == 204
    client.cookies.set(auth.COOKIE, token, path='/api/v1')
    assert client.get('/api/v1/children').status_code == 401
    with sessions() as db:
        assert db.get(m.Session, auth.digest(token)) is None


def test_idor_admin_and_child_scope(server):
    client, sessions, ids = server
    headers = login(client)
    assert {row['id'] for row in client.get('/api/v1/children').json()} == {ids['child'], ids['sibling']}
    for endpoint in ('audit', 'events'):
        assert client.get(f'/api/v1/children/{ids["foreign"]}/{endpoint}').status_code == 404
    assert client.post(f'/api/v1/children/{ids["foreign"]}/pairing', headers=headers).status_code == 404
    tokens, _ = enroll(client, ids, headers)
    # A second device belongs to the same child; fingerprint isn't a credential.
    second, _ = enroll(client, ids, headers)
    assert second['device_id'] != tokens['device_id']
    login(client, 'other')
    assert client.put(f'/api/v1/devices/{tokens["device_id"]}/policy',
                      json=policy_data(ids, tokens), headers=login(client, 'other')).status_code == 404
    login(client, 'admin')
    assert client.get('/api/v1/admin/accounts').status_code == 200
    assert client.get('/api/v1/children').status_code == 403
    assert client.get(f'/api/v1/children/{ids["child"]}/audit').status_code == 403
    client.cookies.clear()
    assert client.post('/api/v1/auth/login', json={'username': 'viewer', 'password': PASSWORD}).status_code == 401
    response = client.post('/api/v1/auth/child-login', json={'device_id': tokens['device_id'], 'pin': '123456'})
    assert response.status_code == 200
    assert client.get('/api/v1/children').json() == [{'id': ids['child'], 'name': 'Private child'}]
    assert client.get(f'/api/v1/children/{ids["child"]}/audit').status_code == 200
    assert client.get(f'/api/v1/children/{ids["sibling"]}/audit').status_code == 404
    assert client.post('/api/v1/children', json={'name': 'bad'}, headers={'X-CSRF-Token': response.json()['csrf_token']}).status_code == 403


def test_pairing_expiry_rotation_reuse_and_revocation(server, monkeypatch):
    client, sessions, ids = server
    headers = login(client)
    tokens, code = enroll(client, ids, headers)
    assert client.post('/api/v1/enroll', json={'code': code, 'fingerprint': 'lab-machine'}).status_code == 401
    with sessions() as db:
        stored = db.get(m.DeviceToken, auth.digest(tokens['access_token']))
        assert stored.digest != tokens['access_token']
        assert 899 <= stored.expires-auth.now() <= 900
    rotated = client.post('/api/v1/auth/refresh', json={'refresh_token': tokens['refresh_token']})
    assert rotated.status_code == 200
    new = rotated.json()
    assert new['refresh_token'] != tokens['refresh_token']
    assert client.get('/api/v1/policy', headers=bearer(tokens)).status_code == 401
    assert client.get('/api/v1/policy', headers=bearer(new)).status_code == 404
    assert client.post('/api/v1/auth/refresh', json={'refresh_token': tokens['refresh_token']}).status_code == 401
    assert client.get('/api/v1/policy', headers=bearer(new)).status_code == 401
    assert client.post('/api/v1/auth/refresh', json={'refresh_token': new['refresh_token']}).status_code == 401
    fresh, _ = enroll(client, ids, headers)
    assert client.delete(f'/api/v1/devices/{fresh["device_id"]}', headers=headers).status_code == 204
    assert client.get('/api/v1/policy', headers=bearer(fresh)).status_code == 401
    assert client.post('/api/v1/auth/refresh', json={'refresh_token': fresh['refresh_token']}).status_code == 401
    code = client.post(f'/api/v1/children/{ids["child"]}/pairing', headers=headers).json()['code']
    with sessions.begin() as db:
        db.get(m.Pairing, auth.digest(code)).expires = auth.now()-1
    assert client.post('/api/v1/enroll', json={'code': code, 'fingerprint': 'lab-machine'}).status_code == 401


def test_policy_signing_versions_audit_and_device_binding(server):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    first = publish(client, ids, tokens, headers)
    second = publish(client, ids, tokens, headers, version=2)
    envelope = SignedPolicyEnvelope.model_validate(second)
    args = dict(now=service.stamp(), expected_parent_id=envelope.policy.parent_id,
                expected_child_id=envelope.policy.child_id, expected_device_id=envelope.policy.device_id, minimum_version=2)
    verify_policy(envelope, {'sign-v1': signing_key().public_key()}, **args)
    tampered = envelope.model_copy(update={'policy': envelope.policy.model_copy(update={'weekly_schedule': '0'*336})})
    with pytest.raises(PolicyVerificationError):
        verify_policy(tampered, {'sign-v1': signing_key().public_key()}, **args)
    with pytest.raises(PolicyVerificationError):
        verify_policy(SignedPolicyEnvelope.model_validate(first), {'sign-v1': signing_key().public_key()}, **args)
    assert client.get('/api/v1/policy', headers=bearer(tokens)).json() == second
    assert client.put(f'/api/v1/devices/{tokens["device_id"]}/policy', json=policy_data(ids, tokens, 2), headers=headers).status_code == 409
    audits = client.get(f'/api/v1/children/{ids["child"]}/audit').json()
    changes = [entry for entry in audits if entry['action'] == 'policy_changed']
    assert len(changes) == 2
    change = next(row for row in changes if row['after']['policy']['policy_version'] == 2)
    assert change['before']['policy']['policy_version'] == 1
    assert change['actor']['principal_id'] == ids['parent']
    assert change['source_ip'] == '127.0.0.1' and change['ts']
    client.cookies.clear()
    assert client.post('/api/v1/auth/child-login', json={'device_id': tokens['device_id'], 'pin': '123456'}).status_code == 200
    assert client.get(f'/api/v1/children/{ids["child"]}/audit').json() == audits


def test_f3_idempotency_conflict_strict_schema_and_heartbeat(server):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    envelope = publish(client, ids, tokens, headers)
    policy = envelope['policy']
    event = dict(ts=service.stamp().isoformat(), device_id=tokens['device_id'], child_id=ids['child'],
                 type='app_stop', subject='notepad.exe', duration_sec=12, policy_id=policy['policy_id'])
    batch = dict(batch_id=str(uuid4()), device_id=tokens['device_id'], child_id=ids['child'],
                 events=[{'idempotency_key': str(uuid4()), 'event': event}])
    def upload(value):
        return client.post('/api/v1/events/batch', json=value, headers=bearer(tokens))
    assert upload(batch).json()['receipts'][0]['status'] == 'accepted'
    batch['batch_id'] = str(uuid4())
    assert upload(batch).json()['receipts'][0]['status'] == 'duplicate'
    event['duration_sec'] = 13
    assert upload(batch).json()['receipts'][0]['status'] == 'conflict'
    event['url'] = 'https://example.org/private'
    assert upload(batch).status_code == 422
    del event['url']
    event['duration_sec'] = '12'
    assert upload(batch).status_code == 422
    event['duration_sec'] = 12
    event['subject'] = 'https://example.org/private'
    assert upload(batch).status_code == 422
    event['subject'] = 'notepad.exe'
    event['policy_id'] = str(uuid4())
    assert upload(batch).status_code == 422
    with sessions() as db:
        assert db.query(m.Activity).count() == 1
        assert db.query(m.Activity).one().duration_sec == 12
    period, _ = service.quota_period(ids['child'], 'Asia/Ho_Chi_Minh')
    heartbeat = dict(device_id=tokens['device_id'], child_id=ids['child'], ts=service.stamp().isoformat(),
        policy_version=1, period_id=period, local_used_seconds=120, last_command_sequence=0, tray_visible=True)
    response = client.post('/api/v1/heartbeat', json=heartbeat, headers=bearer(tokens))
    assert response.status_code == 200, response.text
    assert response.json()['heartbeat_interval_sec'] == 60
    assert response.json()['quota']['used_seconds'] == 120
    heartbeat['local_used_seconds'] = 90
    assert client.post('/api/v1/heartbeat', json=heartbeat, headers=bearer(tokens)).json()['quota']['used_seconds'] == 120
    heartbeat['child_id'] = ids['foreign']
    assert client.post('/api/v1/heartbeat', json=heartbeat, headers=bearer(tokens)).status_code == 403


def test_encryption_wal_and_legacy_bypass_closure(server):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    assert client.post('/api/v1/requests', json={'reason': 'Private reason'}, headers=bearer(tokens)).status_code == 201
    with sessions() as db:
        assert db.execute(text('PRAGMA journal_mode')).scalar() == 'wal'
        name = db.execute(text('SELECT name FROM v1_children WHERE id=:id'), {'id': ids['child']}).scalar()
        reason = db.execute(text('SELECT reason FROM v1_requests')).scalar()
        assert 'Private' not in name and 'Private' not in reason
        assert name.startswith('data-v1:') and reason.startswith('data-v1:')
        assert db.get(m.Child, ids['child']).name == 'Private child'
        assert db.query(m.ChildRequest).one().reason == 'Private reason'
    for path in ('/children/', '/devices/', '/rules/', '/telemetry/', '/web-tracking/session'):
        assert client.get(path, auth=('parent', PASSWORD)).status_code == 410
    with pytest.raises(Exception):
        with client.websocket_connect('/ws/agent/parent_dashboard'):
            pass


def test_access_refresh_expiry_and_cross_device_upload(server, monkeypatch):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    other, _ = enroll(client, ids, headers)
    policy = publish(client, ids, tokens, headers)['policy']
    batch = {'batch_id': str(uuid4()), 'device_id': tokens['device_id'], 'child_id': ids['child'], 'events': [
        {'idempotency_key': str(uuid4()), 'event': {'ts': service.stamp().isoformat(),
         'device_id': tokens['device_id'], 'child_id': ids['child'], 'type': 'app_stop',
         'subject': 'notepad.exe', 'duration_sec': 1, 'policy_id': policy['policy_id']}}]}
    assert client.post('/api/v1/events/batch', json=batch, headers=bearer(other)).status_code == 403
    with sessions.begin() as db:
        db.get(m.DeviceToken, auth.digest(tokens['access_token'])).expires = auth.now()-1
        db.get(m.DeviceToken, auth.digest(tokens['refresh_token'])).expires = auth.now()-1
    assert client.get('/api/v1/policy', headers=bearer(tokens)).status_code == 401
    assert client.post('/api/v1/auth/refresh', json={'refresh_token': tokens['refresh_token']}).status_code == 401


def test_concurrent_pairing_and_event_retries(server):
    from concurrent.futures import ThreadPoolExecutor
    client, sessions, ids = server
    headers = login(client)
    code = client.post(f'/api/v1/children/{ids["child"]}/pairing', headers=headers).json()['code']
    def pair(_):
        return client.post('/api/v1/enroll', json={'code': code, 'fingerprint': 'same-machine'})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(pair, range(2)))
    assert sorted(row.status_code for row in results) == [201, 401]
    tokens = next(row.json() for row in results if row.status_code == 201)
    policy = publish(client, ids, tokens, headers)['policy']
    batch = {'batch_id': str(uuid4()), 'device_id': tokens['device_id'], 'child_id': ids['child'], 'events': [
        {'idempotency_key': str(uuid4()), 'event': {'ts': service.stamp().isoformat(),
         'device_id': tokens['device_id'], 'child_id': ids['child'], 'type': 'app_stop',
         'subject': 'notepad.exe', 'duration_sec': 1, 'policy_id': policy['policy_id']}}]}
    def upload(_):
        return client.post('/api/v1/events/batch', json=batch, headers=bearer(tokens))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(upload, range(2)))
    assert sorted(row.json()['receipts'][0]['status'] for row in results) == ['accepted', 'duplicate']
    with sessions() as db:
        assert db.query(m.Activity).count() == 1


def test_batch_failure_rolls_back_all_events_and_data_key_tamper(server, monkeypatch):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    policy = publish(client, ids, tokens, headers)['policy']
    event = {'ts': service.stamp().isoformat(), 'device_id': tokens['device_id'], 'child_id': ids['child'],
             'type': 'app_stop', 'subject': 'notepad.exe', 'duration_sec': 1, 'policy_id': policy['policy_id']}
    batch = {'batch_id': str(uuid4()), 'device_id': tokens['device_id'], 'child_id': ids['child'], 'events': [
        {'idempotency_key': str(uuid4()), 'event': event},
        {'idempotency_key': str(uuid4()), 'event': {**event, 'policy_id': str(uuid4())}}]}
    assert client.post('/api/v1/events/batch', json=batch, headers=bearer(tokens)).status_code == 422
    with sessions() as db:
        assert db.query(m.Activity).count() == 0
    from cryptography.exceptions import InvalidTag
    monkeypatch.setenv('MMT_DATA_KEY', base64.b64encode(b'x'*32).decode())
    with sessions() as db, pytest.raises(InvalidTag):
        db.get(m.Child, ids['child'])


def test_explicit_repair_revokes_tokens_and_child_sessions(server):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    child_login = client.post('/api/v1/auth/child-login', json={'device_id': tokens['device_id'], 'pin': '123456'})
    assert child_login.status_code == 200
    child_cookie = client.cookies.get(auth.COOKIE)
    headers = login(client)
    code = client.post(f'/api/v1/devices/{tokens["device_id"]}/pairing', headers=headers).json()['code']
    assert client.get('/api/v1/policy', headers=bearer(tokens)).status_code == 401
    result = client.post('/api/v1/enroll', json={'code': code, 'fingerprint': 'updated-machine'})
    assert result.status_code == 201
    assert result.json()['device_id'] == tokens['device_id']
    assert client.post('/api/v1/auth/refresh', json={'refresh_token': tokens['refresh_token']}).status_code == 401
    with sessions() as db:
        assert db.get(m.Session, auth.digest(child_cookie)) is None


def test_audit_completeness_for_child_creation_pairing_and_zero_pii_deletion(server):
    """P1-6: create_child, pairing, re-pairing, and delete_child are audited with zero PII/secret leaks."""
    client, sessions, ids = server
    headers = login(client)
    created = client.post('/api/v1/children', json={'name': 'Secret Child Name'}, headers=headers)
    assert created.status_code == 201
    new_child_id = created.json()['id']

    pair_resp = client.post(f'/api/v1/children/{new_child_id}/pairing', headers=headers)
    assert pair_resp.status_code == 200
    pair_code = pair_resp.json()['code']
    enrolled = client.post('/api/v1/enroll', json={'code': pair_code, 'fingerprint': 'fp-1'}).json()
    repair_code = client.post(f'/api/v1/devices/{enrolled["device_id"]}/pairing', headers=headers).json()['code']

    child_audits = client.get(f'/api/v1/children/{new_child_id}/audit').json()
    actions = [row['action'] for row in child_audits]
    assert 'child_created' in actions
    assert actions.count('pairing_created') == 2
    assert 'device_enrolled' in actions
    assert 'device_revoked' in actions
    for row in child_audits:
        assert row['actor']['principal_id'] == ids['parent']
        assert row['source_ip'] == '127.0.0.1' and row['ts']
        raw = json.dumps(row)
        assert 'Secret Child Name' not in raw
        assert pair_code not in raw and repair_code not in raw

    # Deleting child erases all child-scoped audit rows and records one minimal parent-scoped data_deleted row.
    deleted = client.delete(f'/api/v1/children/{new_child_id}', headers=headers)
    assert deleted.status_code == 200
    parent_audits = client.get('/api/v1/audit').json()
    data_deleted = [row for row in parent_audits if row['action'] == 'data_deleted']
    assert len(data_deleted) == 1
    entry = data_deleted[0]
    assert entry['child_id'] is None and entry['parent_id'] == ids['parent']
    assert entry['source_ip'] == '127.0.0.1' and entry['before']['enabled'] is True and entry['after']['enabled'] is False
    raw_del = json.dumps(entry)
    assert 'Secret Child Name' not in raw_del and new_child_id not in raw_del

    # Other parent and admin cannot read this parent's audit log.
    login(client, 'other')
    assert client.get('/api/v1/audit').json() == []
    login(client, 'admin')
    assert client.get('/api/v1/audit').status_code == 403


def test_two_device_shared_child_quota_stays_consistent_across_divergent_policies(server):
    """P2-6: Two active devices for one child compute identical shared limit/remaining after single-device update."""
    client, _, ids = server
    headers = login(client)
    dev_a, _ = enroll(client, ids, headers)
    dev_b, _ = enroll(client, ids, headers)

    # Initial v1 (5400 weekday / 7200 weekend) published to both devices.
    publish(client, ids, dev_a, headers, version=1)
    publish(client, ids, dev_b, headers, version=1)

    # Update ONLY Device A to v2 (3600 weekday / 4800 weekend, strictly later issued_at).
    p2 = policy_data(ids, dev_a, version=2)
    later = (datetime.now(timezone.utc) + timedelta(seconds=5))
    p2['issued_at'] = later.isoformat()
    p2['expires_at'] = (later + timedelta(days=7)).isoformat()
    p2['daily_quotas'] = {'weekday_seconds': 3600, 'weekend_seconds': 4800}
    assert client.put(f'/api/v1/devices/{dev_a["device_id"]}/policy', json=p2, headers=headers).status_code == 200

    period, day = service.quota_period(ids['child'], 'Asia/Ho_Chi_Minh')
    expected_limit = 4800 if day.weekday() >= 5 else 3600

    hb_a = client.post('/api/v1/heartbeat', headers=bearer(dev_a), json=dict(
        device_id=dev_a['device_id'], child_id=ids['child'], ts=service.stamp().isoformat(),
        policy_version=2, period_id=period, local_used_seconds=600, last_command_sequence=0, tray_visible=True,
    ))
    assert hb_a.status_code == 200, hb_a.text
    hb_b = client.post('/api/v1/heartbeat', headers=bearer(dev_b), json=dict(
        device_id=dev_b['device_id'], child_id=ids['child'], ts=service.stamp().isoformat(),
        policy_version=1, period_id=period, local_used_seconds=300, last_command_sequence=0, tray_visible=True,
    ))
    assert hb_b.status_code == 200, hb_b.text
    hb_a2 = client.post('/api/v1/heartbeat', headers=bearer(dev_a), json=dict(
        device_id=dev_a['device_id'], child_id=ids['child'], ts=service.stamp().isoformat(),
        policy_version=2, period_id=period, local_used_seconds=600, last_command_sequence=0, tray_visible=True,
    ))
    assert hb_a2.status_code == 200

    # Both devices see the exact same shared child daily limit and remaining budget.
    assert hb_b.json()['quota']['limit_seconds'] == expected_limit
    assert hb_a2.json()['quota']['limit_seconds'] == expected_limit
    assert hb_b.json()['quota']['used_seconds'] == 900
    assert hb_b.json()['quota']['remaining_seconds'] == expected_limit - 900
    assert hb_a2.json()['quota']['remaining_seconds'] == expected_limit - 900

    # Revoking Device A removes its policy from the active set; Device B uses its own active quota.
    assert client.delete(f'/api/v1/devices/{dev_a["device_id"]}', headers=headers).status_code == 204
    hb_b_after = client.post('/api/v1/heartbeat', headers=bearer(dev_b), json=dict(
        device_id=dev_b['device_id'], child_id=ids['child'], ts=service.stamp().isoformat(),
        policy_version=1, period_id=period, local_used_seconds=300, last_command_sequence=0, tray_visible=True,
    ))
    assert hb_b_after.status_code == 200
    expected_b_only = 7200 if day.weekday() >= 5 else 5400
    assert hb_b_after.json()['quota']['limit_seconds'] == expected_b_only


def test_revoking_device_invalidates_pre_revocation_pairing_code_and_blocks_cross_parent_access(server):
    """F-P1-01 regression: DELETE /devices/{id} must invalidate any existing pairing code for
    that device so a pre-revocation code can never un-revoke the device; cross-parent revoke/repair
    must be denied."""
    client, _, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    device_id = tokens['device_id']

    # Parent issues a 10-minute re-pairing code, then revokes the device.
    repair_code = client.post(f'/api/v1/devices/{device_id}/pairing', headers=headers).json()['code']

    # Other parent cannot revoke or re-pair this device (IDOR check).
    other_headers = login(client, 'other')
    assert client.post(f'/api/v1/devices/{device_id}/pairing', headers=other_headers).status_code == 404
    assert client.delete(f'/api/v1/devices/{device_id}', headers=other_headers).status_code == 404

    headers = login(client)
    assert client.delete(f'/api/v1/devices/{device_id}', headers=headers).status_code == 204

    # Pre-revocation pairing code MUST fail and NEVER resurrect the revoked device.
    res = client.post('/api/v1/enroll', json={'code': repair_code, 'fingerprint': 'resurrect-attempt'})
    assert res.status_code == 401
    assert client.get('/api/v1/policy', headers=bearer(tokens)).status_code == 401


def test_readonly_get_routes_and_argon2_login_do_not_hold_sqlite_write_lock(server, monkeypatch):
    """F-P1-04 regression: read-only GET routes must use WAL read snapshots (never BEGIN IMMEDIATE),
    and Argon2id verification during login/child-login must run outside SQLite's write lock so
    concurrent urgent commands/heartbeats are never blocked."""
    import sqlite3
    from sqlalchemy import event as sa_event
    from app.services import core_auth as auth_svc, extension_policy

    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    publish(client, ids, tokens, headers)

    # Set up child-view session + extension credential for testing extension/agent GETs.
    child_res = client.post('/api/v1/auth/child-login', json={'device_id': tokens['device_id'], 'pin': '123456'})
    assert child_res.status_code == 200
    ext_token = client.post(
        '/api/v1/auth/extension-credential',
        headers={'X-CSRF-Token': child_res.json()['csrf_token']},
    ).json()['extension_token']
    ext_headers = {'Authorization': 'Bearer ' + ext_token}

    # Re-login as parent for parent GET routes.
    headers = login(client)

    # 1. Verify read-only GET routes execute zero BEGIN IMMEDIATE statements.
    engine = sessions.kw['bind']
    begins = []

    def track_sql(_conn, _cursor, statement, *_args):
        norm = ' '.join(statement.strip().upper().split())
        if norm.startswith('BEGIN'):
            begins.append(norm)

    sa_event.listen(engine, 'before_cursor_execute', track_sql)
    try:
        readonly_calls = [
            ('GET', '/api/v1/children', headers),
            ('GET', f"/api/v1/children/{ids['child']}/devices", headers),
            ('GET', f"/api/v1/devices/{tokens['device_id']}/policy", headers),
            ('GET', f"/api/v1/devices/{tokens['device_id']}/commands", headers),
            ('GET', '/api/v1/deletions', headers),
            ('GET', '/api/v1/server/binding-info', headers),
            ('GET', '/api/v1/audit', headers),
            ('GET', f"/api/v1/children/{ids['child']}/audit", headers),
            ('GET', f"/api/v1/children/{ids['child']}/events", headers),
            ('GET', f"/api/v1/children/{ids['child']}/requests", headers),
            ('GET', f"/api/v1/children/{ids['child']}/collection-health", headers),
            ('GET', '/api/v1/policy', bearer(tokens)),
            ('GET', '/api/v1/agent/browser-domain', bearer(tokens)),
            ('GET', '/api/v1/extension/status', ext_headers),
            ('GET', '/api/v1/extension/policy', ext_headers),
            ('GET', '/api/v1/extension/notices', ext_headers),
        ]
        for method, path, hdrs in readonly_calls:
            begins.clear()
            r = client.request(method, path, headers=hdrs)
            assert r.status_code == 200, (path, r.status_code, r.text)
            assert 'BEGIN IMMEDIATE' not in begins, f'{path} acquired BEGIN IMMEDIATE write lock!'
    finally:
        sa_event.remove(engine, 'before_cursor_execute', track_sql)

    # 2. Verify Argon2id verify runs OUTSIDE SQLite BEGIN IMMEDIATE on both parent & child logins.
    db_file = engine.url.database
    real_verify = auth_svc.PASSWORD.verify
    write_locks_free_during_verify = []

    def probing_verify(secret, hashed):
        # Attempt an independent BEGIN IMMEDIATE with 0ms timeout while Argon2id executes.
        # If the login route held BEGIN IMMEDIATE across Argon2id, this raises OperationalError.
        probe = sqlite3.connect(db_file, timeout=0.0, isolation_level=None)
        try:
            probe.execute('BEGIN IMMEDIATE')
            probe.execute('ROLLBACK')
            write_locks_free_during_verify.append(True)
        except sqlite3.OperationalError:
            write_locks_free_during_verify.append(False)
        finally:
            probe.close()
        return real_verify(secret, hashed)

    monkeypatch.setattr(auth_svc.PASSWORD, 'verify', probing_verify)
    r_parent = client.post('/api/v1/auth/login', json={'username': 'parent', 'password': PASSWORD})
    assert r_parent.status_code == 200
    r_child = client.post('/api/v1/auth/child-login', json={'device_id': tokens['device_id'], 'pin': '123456'})
    assert r_child.status_code == 200
    assert write_locks_free_during_verify == [True, True], (
        f'SQLite write lock was held during Argon2id verify: {write_locks_free_during_verify}'
    )

    # 3. Verify POST /extension/pulse runs build_extension_policy outside BEGIN IMMEDIATE.
    pulse_lock_free = []
    real_build = extension_policy.build_extension_policy

    def probing_build(*args, **kwargs):
        probe = sqlite3.connect(db_file, timeout=0.0, isolation_level=None)
        try:
            probe.execute('BEGIN IMMEDIATE')
            probe.execute('ROLLBACK')
            pulse_lock_free.append(True)
        except sqlite3.OperationalError:
            pulse_lock_free.append(False)
        finally:
            probe.close()
        return real_build(*args, **kwargs)

    monkeypatch.setattr(extension_policy, 'build_extension_policy', probing_build)
    r_pulse = client.post('/api/v1/extension/pulse', headers=ext_headers, json={'domain': 'school.example'})
    assert r_pulse.status_code == 204
    assert pulse_lock_free == [True], 'SQLite write lock was held across extension_policy build during pulse'


def test_p2_security_and_protocol_hardening_oracle_reuse_pending_ack_and_batch_bounds(server, monkeypatch):
    """F-P2-03 & F-P2-04 regression: child-view login returns unified 401 after Argon2id,
    refresh-token reuse records a SecurityRecord, non-terminal 'pending' ACK is rejected (422),
    and /events/batch rejects future timestamps, >25h durations, and unminimized subdomains."""
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    envelope = publish(client, ids, tokens, headers)
    policy_id = envelope['policy']['policy_id']

    # 1. F-P2-03(1): child-view username at /auth/login returns unified 401 (no distinct oracle)
    # and runs Argon2id timing equalizer.
    verify_calls = []
    real_verify = auth.PASSWORD.verify
    monkeypatch.setattr(auth.PASSWORD, 'verify', lambda s, h: (verify_calls.append(True), real_verify(s, h))[1])
    res_oracle = client.post('/api/v1/auth/login', json={'username': 'viewer', 'password': PASSWORD})
    assert res_oracle.status_code == 401
    assert res_oracle.json()['detail'] == 'Invalid credentials'
    assert len(verify_calls) == 1

    # 2. F-P2-03(2): Refresh-token reuse records a SecurityRecord (reason_code='refresh_token_reuse').
    first_refresh = tokens['refresh_token']
    r_rot = client.post('/api/v1/auth/refresh', json={'refresh_token': first_refresh})
    assert r_rot.status_code == 200
    r_reuse = client.post('/api/v1/auth/refresh', json={'refresh_token': first_refresh})
    assert r_reuse.status_code == 401
    with sessions() as db:
        sec_rows = db.query(m.SecurityRecord).filter_by(device_id=tokens['device_id']).all()
        assert any('refresh_token_reuse' in row.document for row in sec_rows)

    # Re-enroll a fresh device for command & batch checks (previous family was revoked).
    tokens2, _ = enroll(client, ids, headers)
    env2 = publish(client, ids, tokens2, headers)
    pid2 = env2['policy']['policy_id']

    # 3. F-P2-04(2): Non-terminal 'pending' ACK is rejected with 422.
    cmd = client.post(
        f"/api/v1/devices/{tokens2['device_id']}/commands",
        headers=headers, json={'action': 'lock_now'},
    ).json()
    bad_ack = {
        'command_id': cmd['command_id'], 'device_id': tokens2['device_id'],
        'sequence': cmd['sequence'], 'ts': service.stamp().isoformat(), 'status': 'pending',
    }
    assert client.post('/api/v1/commands/ack', headers=bearer(tokens2), json=bad_ack).status_code == 422

    # 4. F-P2-04(3): /events/batch rejects future ts (>5m), duration > 90000s, and unminimized subdomain.
    def make_batch(ts, ev_type, subject, duration_sec):
        return {
            'batch_id': str(uuid4()), 'device_id': tokens2['device_id'], 'child_id': ids['child'],
            'events': [{'idempotency_key': str(uuid4()), 'event': {
                'ts': ts.isoformat(), 'device_id': tokens2['device_id'], 'child_id': ids['child'],
                'type': ev_type, 'subject': subject, 'duration_sec': duration_sec, 'policy_id': pid2,
            }}],
        }

    now_dt = service.stamp()
    assert client.post('/api/v1/events/batch', headers=bearer(tokens2),
                       json=make_batch(now_dt + timedelta(hours=2), 'app_stop', 'calc.exe', 10)).status_code == 422
    assert client.post('/api/v1/events/batch', headers=bearer(tokens2),
                       json=make_batch(now_dt, 'app_stop', 'calc.exe', 95000)).status_code == 422
    assert client.post('/api/v1/events/batch', headers=bearer(tokens2),
                       json=make_batch(now_dt, 'domain_query', 'private.sub.example.com', 10)).status_code == 422
    # Valid registrable domain succeeds.
    assert client.post('/api/v1/events/batch', headers=bearer(tokens2),
                       json=make_batch(now_dt, 'domain_query', 'example.com', 10)).status_code == 200



