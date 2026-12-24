"""Lifecycle acceptance against real SQLite transactions and mounted endpoints."""
import asyncio
import base64
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from uuid import uuid4

import pytest
import httpx
from sqlalchemy import text
from app import core_models as m
from app.services import retention, core_auth as auth
from test_server_core import server, login, enroll, publish, bearer
from test_agent_service import cache, enrolled_engine, ServerTransport


def populate(client, sessions, ids, headers, tokens):
    envelope = publish(client, ids, tokens, headers)
    client.post('/api/v1/requests', headers=bearer(tokens), json={'reason': 'Private request'})
    client.post(f"/api/v1/devices/{tokens['device_id']}/commands", headers=headers, json={'action': 'add_15m'})
    with sessions.begin() as db:
        db.add(m.Activity(delivery_id=str(uuid4()), device_id=tokens['device_id'], child_id=ids['child'],
            ts=auth.now(), type='app_stop', subject='test.exe', duration_sec=10,
            policy_id=envelope['policy']['policy_id'], canonical='{}'))
        db.add(m.SecurityRecord(id=str(uuid4()), device_id=tokens['device_id'], child_id=ids['child'],
            ts=auth.now(), document='{}'))
        db.add(m.CollectionHealth(device_id=tokens['device_id'], document='{}'))
    return envelope


def test_atomic_erasure_revokes_all_credentials_quarantines_uploads_and_is_owned(server):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    second, _ = enroll(client, ids, headers)
    assert client.delete(f"/api/v1/devices/{second['device_id']}", headers=headers).status_code == 204
    envelope = populate(client, sessions, ids, headers, tokens)
    response = client.post('/api/v1/auth/child-login', json={'device_id': tokens['device_id'], 'pin': '123456'})
    child_headers = {'X-CSRF-Token': response.json()['csrf_token']}
    extension = client.post('/api/v1/auth/extension-credential', headers=child_headers).json()['extension_token']
    assert client.delete(f"/api/v1/children/{ids['child']}", headers=child_headers).status_code == 403
    headers = login(client, 'other')
    assert client.delete(f"/api/v1/children/{ids['child']}", headers=headers).status_code == 404
    headers = login(client)
    assert client.delete(f"/api/v1/children/{ids['child']}").status_code == 403
    deleted = client.delete(f"/api/v1/children/{ids['child']}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()['pending_wipes'] == 2
    assert {r['status'] for r in client.get('/api/v1/deletions').json()} == {'pending wipe'}
    for token in (tokens, second):
        assert client.get('/api/v1/agent/deletion/' + token['device_id'], headers=bearer(token)).status_code == 200
        for path, payload in [('events/batch', {'batch_id': str(uuid4()), 'device_id': token['device_id'],
                'child_id': ids['child'], 'events': [{'idempotency_key': str(uuid4()), 'event': {
                    'ts': datetime.now(timezone.utc).isoformat(), 'device_id': token['device_id'],
                    'child_id': ids['child'], 'type': 'app_stop', 'subject': 'late.exe',
                    'duration_sec': 10, 'policy_id': envelope['policy']['policy_id']}}]}), ('security/batch', {'events': []}),
                ('requests', {'reason': 'Late secret'}), ('agent/usage', []),
                ('agent/appeals', {'request_id': str(uuid4()), 'kind': 'extra_time', 'label': 'late'})]:
            assert client.post('/api/v1/' + path, headers=bearer(token), json=payload).status_code == 401
        assert client.post('/api/v1/auth/refresh', json={'refresh_token': token['refresh_token']}).status_code == 401
        assert client.get('/api/v1/policy', headers=bearer(token)).status_code == 401
    assert client.get('/api/v1/extension/status', headers={'Authorization': 'Bearer ' + extension}).status_code == 401
    assert client.post('/api/v1/auth/child-login', json={'device_id': tokens['device_id'], 'pin': '123456'}).status_code == 401
    with sessions() as db:
        assert db.get(m.Child, ids['child']) is None
        assert db.get(m.Child, ids['sibling']) is not None
        assert db.get(m.Child, ids['foreign']) is not None
        for model in (m.Device, m.DeviceToken, m.ExtensionCredential, m.ChildPIN, m.Pairing, m.PolicyRecord,
                      m.Activity, m.SecurityRecord, m.ChildRequest, m.RequestState, m.PendingCommand,
                      m.QuotaGrant, m.CollectionHealth):
            assert db.query(model).count() == 0, model.__name__
        # All child-scoped audit records are erased immediately; only one minimal
        # parent-scoped data_deleted audit record (child_id=None, zero PII) remains.
        assert db.query(m.AuditRecord).filter(m.AuditRecord.child_id.is_not(None)).count() == 0
        deleted_audits = db.query(m.AuditRecord).filter(m.AuditRecord.child_id.is_(None)).all()
        assert len(deleted_audits) == 1
        doc = json.loads(deleted_audits[0].document)
        assert doc['action'] == 'data_deleted' and doc['child_id'] is None and doc['parent_id'] == ids['parent']
        assert 'Private' not in deleted_audits[0].document and ids['child'] not in deleted_audits[0].document
        assert db.get(m.Account, ids['viewer']) is None
        assert db.query(m.DeletionWipe).count() == 2


def test_pending_wipe_reconnect_and_duplicate_ack_after_credentials_revoked(server, cache):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    envelope = publish(client, ids, tokens, headers)
    engine = enrolled_engine(cache, client, ids, tokens, envelope)
    cache.enqueue('activity', {'secret': 'queued'})
    client.delete(f"/api/v1/children/{ids['child']}", headers=headers)
    with pytest.raises(ValueError, match='profile deleted'):
        asyncio.run(engine.cycle())
    assert engine.wiped
    assert cache.get('tokens') is None and cache.get('policy') is None
    assert cache.rows('activity') == []
    assert cache.get('wiped')['ack']['status'] == 'applied'
    assert client.get('/api/v1/deletions').json()[0]['status'] == 'applied'
    with pytest.raises(ValueError, match='resurrection'):
        cache.put('policy', envelope)


def test_wipe_delivery_binding_receipt_retry_and_owner_visibility(server):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    client.delete(f"/api/v1/children/{ids['child']}", headers=headers)
    path = '/api/v1/agent/deletion/' + tokens['device_id']
    assert client.get(path).status_code == 401
    response = client.get(path, headers=bearer(tokens))
    assert response.status_code == 200
    command = response.json()['command']
    ack = {key: command[key] for key in ('command_id', 'device_id', 'sequence')}
    ack.update(ts=datetime.now(timezone.utc).isoformat(), status='failed', error_code='command_effect_failed')
    assert client.post('/api/v1/commands/wipe-ack', headers=bearer(tokens), json=ack).status_code == 204
    assert client.get('/api/v1/deletions').json()[0]['status'] == 'pending wipe'
    ack.update(status='applied', error_code=None)
    wrong = {**ack, 'sequence': ack['sequence'] + 1}
    assert client.post('/api/v1/commands/wipe-ack', headers=bearer(tokens), json=wrong).status_code == 403
    for _ in range(2):
        assert client.post('/api/v1/commands/wipe-ack', headers=bearer(tokens), json=ack).status_code == 204
    assert client.get('/api/v1/deletions').json()[0]['status'] == 'applied'
    assert client.post('/api/v1/commands/wipe-ack', headers=bearer(tokens), json={**ack, 'ts': '2026-01-01T00:00:00Z'}).status_code == 409
    login(client, 'other')
    assert client.get('/api/v1/deletions').json() == []


def test_inflight_previous_wipe_ticket_survives_profile_deletion(server, cache):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    envelope = publish(client, ids, tokens, headers)
    engine = enrolled_engine(cache, client, ids, tokens, envelope)
    command = client.post(f"/api/v1/devices/{tokens['device_id']}/commands", headers=headers,
                          json={'action': 'wipe_local_data'}).json()
    ticket = client.post(f"/api/v1/commands/{command['command_id']}/wipe-ticket", headers=bearer(tokens)).json()['wipe_token']
    ack = asyncio.run(engine.commands.apply(command, wipe_token=ticket)).model_dump(mode='json')
    client.delete(f"/api/v1/children/{ids['child']}", headers=headers)
    narrow = {'Authorization': 'Bearer ' + ticket}
    assert client.get('/api/v1/agent/deletion/' + tokens['device_id'], headers=narrow).status_code == 401
    assert client.post('/api/v1/commands/wipe-ack', headers=narrow, json=ack).status_code == 204
    assert client.get('/api/v1/deletions').json()[0]['status'] == 'applied'


def test_lost_wipe_ack_retries_on_actual_source_service_restart(server, cache, tmp_path, monkeypatch):
    from agent import service_cli
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    envelope = publish(client, ids, tokens, headers)
    engine = enrolled_engine(cache, client, ids, tokens, envelope)
    transport = engine.transport
    original_request = transport.request
    async def lose_ack(method, path, **kwargs):
        if path == 'commands/wipe-ack':
            raise httpx.ReadTimeout('offline before receipt')
        return await original_request(method, path, **kwargs)
    monkeypatch.setattr(transport, 'request', lose_ack)
    client.delete(f"/api/v1/children/{ids['child']}", headers=headers)
    with pytest.raises(httpx.ReadTimeout):
        asyncio.run(engine.cycle())
    assert cache.get('wiped')['wipe_token']
    assert cache.get('tokens') is None
    assert client.get('/api/v1/deletions').json()[0]['status'] == 'pending wipe'
    config = {'tls_pins': ['sha256/' + base64.b64encode(b'p' * 32).decode()],
              'signing_keys': {'sign-v1': base64.b64encode(engine.keys['sign-v1'].public_bytes_raw()).decode()},
              'server_url': 'https://testserver/api/v1', 'ca_file': 'unused-test-ca'}
    config_path = tmp_path / 'service.json'
    config_path.write_text(json.dumps(config))
    monkeypatch.setattr(service_cli, 'SecureTransport', lambda *args, **kwargs: ServerTransport(client))
    asyncio.run(service_cli.run(config_path, directory=tmp_path / 'local', diagnostic=True))
    assert 'wipe_token' not in cache.get('wiped')
    assert client.get('/api/v1/deletions').json()[0]['status'] == 'applied'
    with sessions.begin() as db:
        retention.cleanup(db, auth.now() + 91 * retention.DAY)
    with sessions() as db:
        assert db.query(m.DeletionWipe).count() == 0
    assert client.get('/api/v1/agent/status', headers=bearer(tokens)).status_code == 401


def test_deletion_rollback_keeps_profile_credentials_and_data(server):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    from app.services import lifecycle
    with sessions() as db:
        db.execute(text('PRAGMA foreign_keys=ON'))
        db.execute(text('BEGIN IMMEDIATE'))
        lifecycle.delete_child(db, db.get(m.Child, ids['child']))
        db.rollback()  # Simulate failure before transaction commit.
    with sessions() as db:
        assert db.get(m.Child, ids['child']) is not None
        assert db.get(m.DeviceToken, auth.digest(tokens['access_token'])) is not None
        assert db.query(m.DeletionWipe).count() == 0
    assert client.get('/api/v1/agent/status', headers=bearer(tokens)).status_code == 200


def test_hourly_worker_and_cli_cleanup_preserve_boundary_and_pending_wipes(server, monkeypatch):
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    envelope = publish(client, ids, tokens, headers)
    instant = auth.now()
    cutoff = instant - 90 * retention.DAY
    delivery_ids = [str(uuid4()) for _ in range(3)]
    with sessions.begin() as db:
        for delivery_id, ts in zip(delivery_ids, [cutoff - 1, cutoff, instant]):
            db.add(m.Activity(delivery_id=delivery_id, device_id=tokens['device_id'], child_id=ids['child'],
                ts=ts, type='domain_query', subject='school.example', duration_sec=1,
                policy_id=envelope['policy']['policy_id'], canonical='{}'))
        db.flush()
        db.add(m.DomainAttribution(delivery_id=delivery_ids[0], category='education'))
        for ts in [cutoff - 1, instant]:
            req = m.ChildRequest(child_id=ids['child'], reason='request')
            db.add(req); db.flush()
            db.add(m.RequestState(request_id=req.id, device_id=tokens['device_id'], created_at=ts))
            db.add(m.AuditRecord(parent_id=ids['parent'], child_id=ids['child'], ts=ts, document='{}'))
            db.add(m.SecurityRecord(id=str(uuid4()), device_id=tokens['device_id'], child_id=ids['child'], ts=ts, document='{}'))
    monkeypatch.setattr(auth, 'now', lambda: instant)
    monkeypatch.setattr(retention, 'INTERVAL_SECONDS', .01)
    async def exercise_worker():
        worker = asyncio.create_task(retention.worker())
        try:
            for _ in range(100):
                await asyncio.sleep(.01)
                with sessions() as db:
                    if db.get(m.Activity, delivery_ids[0]) is None:
                        return
            pytest.fail('automatic worker did not clean old activity')
        finally:
            worker.cancel()
            with pytest.raises(asyncio.CancelledError):
                await worker
    asyncio.run(exercise_worker())
    with sessions() as db:
        assert db.query(m.Activity).count() == 2  # Exact frozen-clock boundary survives.
    result = subprocess.run([sys.executable, '-m', 'backend.scripts.retention'],
        env={**os.environ, 'MMT_DB_PATH': sessions.kw['bind'].url.database},
        capture_output=True, text=True, check=True)
    assert 'v1_activity' in result.stdout
    with sessions() as db:
        assert db.query(m.Activity).count() == 1  # Real CLI time has advanced past that boundary.
        assert db.query(m.DomainAttribution).count() == 0
        assert db.query(m.ChildRequest).count() == db.query(m.SecurityRecord).count() == 1
        assert db.query(m.AuditRecord).filter(m.AuditRecord.ts < cutoff).count() == 0
        assert db.query(m.AuditRecord).filter_by(document='{}').count() == 1
    client.delete(f"/api/v1/children/{ids['child']}", headers=headers)
    with sessions.begin() as db:
        retention.cleanup(db, instant + 1000 * retention.DAY)
    with sessions() as db:
        assert db.query(m.DeletionWipe).count() == 1  # Still pending after years offline.


def test_local_transparency_retention_and_wiped_cache_cannot_be_repopulated(cache):
    from datetime import timedelta
    instant = datetime.now(timezone.utc)
    for kind in ('events', 'audit', 'requests'):
        field = 'created_at' if kind == 'requests' else 'ts'
        def value(day):
            stamp = instant - timedelta(days=day)
            return stamp.timestamp() if kind == 'requests' else stamp.isoformat()
        cache.put('transparency:' + kind, [{field: value(91)}, {field: value(89)}])
    cache.maintain(instant)
    for kind in ('events', 'audit', 'requests'):
        assert len(cache.get('transparency:' + kind)) == 1
    cache.wipe({'ack': 'minimal receipt'})
    cache.maintain(instant + timedelta(days=100))
    assert cache.get('queue_time') is None
    assert cache.get('transparency:events') is None


def test_delete_child_does_not_precomplete_wipe_from_earlier_applied_manual_wipe(server):
    """F-P1-02 regression: a historical applied manual wipe_local_data command must never mark
    a later profile deletion's DeletionWipe as already 'applied' or cause 409 on the real receipt."""
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    device_id = tokens['device_id']

    # 1. Publish policy, then parent sends an earlier manual wipe_local_data and device acknowledges it.
    publish(client, ids, tokens, headers)
    manual_wipe = client.post(
        f'/api/v1/devices/{device_id}/commands', headers=headers, json={'action': 'wipe_local_data'}
    ).json()
    ticket = client.post(
        f"/api/v1/commands/{manual_wipe['command_id']}/wipe-ticket", headers=bearer(tokens)
    ).json()['wipe_token']
    old_ack = {
        'command_id': manual_wipe['command_id'],
        'device_id': device_id,
        'sequence': manual_wipe['sequence'],
        'ts': datetime.now(timezone.utc).isoformat(),
        'status': 'applied',
        'error_code': None,
    }
    assert client.post('/api/v1/commands/wipe-ack', headers={'Authorization': 'Bearer ' + ticket}, json=old_ack).status_code == 204

    # 2. Device is re-paired and accumulates new data, then parent deletes the child profile.
    code = client.post(f'/api/v1/devices/{device_id}/pairing', headers=headers).json()['code']
    repaired = client.post('/api/v1/enroll', json={'code': code, 'fingerprint': 'repaired-fp'}).json()
    publish(client, ids, repaired, headers, version=2)
    client.post('/api/v1/requests', headers=bearer(repaired), json={'reason': 'New post-repair request'})

    deleted = client.delete(f"/api/v1/children/{ids['child']}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()['pending_wipes'] == 1, 'New deletion wipe must be pending, not pre-completed from old manual wipe'
    assert client.get('/api/v1/deletions').json()[0]['status'] == 'pending wipe'

    # 3. Device retrieves the new deletion wipe and acknowledges it cleanly (no 409 conflict).
    del_resp = client.get(f'/api/v1/agent/deletion/{device_id}', headers=bearer(repaired))
    assert del_resp.status_code == 200
    new_cmd = del_resp.json()['command']
    new_ack = {
        'command_id': new_cmd['command_id'],
        'device_id': device_id,
        'sequence': new_cmd['sequence'],
        'ts': datetime.now(timezone.utc).isoformat(),
        'status': 'applied',
        'error_code': None,
    }
    ack_resp = client.post(
        '/api/v1/commands/wipe-ack',
        headers={'Authorization': 'Bearer ' + del_resp.json()['wipe_token']},
        json=new_ack,
    )
    assert ack_resp.status_code == 204
    assert client.get('/api/v1/deletions').json()[0]['status'] == 'applied'


def test_wipe_local_data_completes_wipe_ack_before_service_teardown(server, cache):
    """F-P1-03 regression: AgentService must not cancel in-flight POST commands/wipe-ack during
    shutdown when a wipe_local_data command is delivered while the service is running."""
    from agent.service_runtime import AgentService

    client, _, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    envelope = publish(client, ids, tokens, headers)
    engine = enrolled_engine(cache, client, ids, tokens, envelope)

    base_transport = engine.transport
    wipe_ack_completed = False

    class DelayedWipeAckTransport:
        async def request(self, method, path, token=None, json=None):
            nonlocal wipe_ack_completed
            if path == 'commands/wipe-ack':
                # Delay longer than supervise()'s 0.5s loop so premature self.stopping=True would cancel us.
                await asyncio.sleep(0.75)
                res = await base_transport.request(method, path, token=token, json=json)
                wipe_ack_completed = True
                return res
            return await base_transport.request(method, path, token=token, json=json)

        async def close(self):
            return None

    async def exercise():
        cache.put('counter', engine.counter.state.dump())
        svc = AgentService(
            cache=cache, clock=engine.clock, transport=DelayedWipeAckTransport(),
            identity=engine.identity, keys=engine.keys, bridge=engine.bridge,
            processes=lambda: [], dns_upstream=None, dns_port=0,
        )
        # Keep bridge visible so supervise() runs normally until wipe teardown.
        svc.bridge.last_seen = float('inf')

        # Delete child on server so the very first heartbeat/401 triggers deletion_check + wipe-ack.
        client.delete(f"/api/v1/children/{ids['child']}", headers=headers)

        async def run_supervise_and_cycle():
            sup = asyncio.create_task(svc.supervise())
            cyc = asyncio.create_task(svc.engine.cycle(include_uploads=False))
            done, pending = await asyncio.wait({sup, cyc}, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            for task in done:
                try:
                    await task
                except ValueError:
                    pass

        await run_supervise_and_cycle()

    asyncio.run(exercise())
    assert wipe_ack_completed is True, 'In-flight POST commands/wipe-ack was cancelled by premature service teardown'
    assert 'wipe_token' not in (cache.get('wiped') or {})
    assert client.get('/api/v1/deletions').json()[0]['status'] == 'applied'


def test_retention_prunes_expired_device_tokens_and_bounds_deletion_wipe_digests(server):
    """F-P1-05 regression: retention.cleanup() must prune expired access tokens and long-expired
    refresh tokens without breaking active auth or unexpired refresh-reuse detection, and
    delete_child() must bound v1_deletion_wipes.delivery_digests even after many rotations."""
    client, sessions, ids = server
    headers = login(client)
    tokens, _ = enroll(client, ids, headers)
    device_id = tokens['device_id']

    # Rotate tokens 30 times (creating 62 total DeviceToken rows in one family).
    current = tokens
    prev_refresh = None
    first_refresh = tokens['refresh_token']
    for _ in range(30):
        prev_refresh = current['refresh_token']
        res = client.post('/api/v1/auth/refresh', json={'refresh_token': current['refresh_token']})
        assert res.status_code == 200
        current = res.json()

    # Backdate old expired access tokens (>1h ago) and very old expired refresh tokens (>95d ago),
    # while keeping first_refresh unexpired (for reuse detection check) and current active.
    now_ts = auth.now()
    with sessions.begin() as db:
        rows = db.query(m.DeviceToken).filter_by(device_id=device_id).all()
        assert len(rows) == 62
        first_digest = auth.digest(first_refresh)
        prev_digest = auth.digest(prev_refresh)
        cur_access_digest = auth.digest(current['access_token'])
        cur_refresh_digest = auth.digest(current['refresh_token'])
        old_refresh_marked = 0
        for row in rows:
            if row.kind == 'access' and row.digest != cur_access_digest:
                row.expires = now_ts - 3600
            elif row.kind == 'refresh' and row.digest not in {first_digest, prev_digest, cur_refresh_digest}:
                if old_refresh_marked < 20:
                    row.expires = now_ts - 95 * retention.DAY
                    old_refresh_marked += 1

    with sessions.begin() as db:
        counts = retention.cleanup(db, now_ts)
    assert counts.get('v1_device_tokens', 0) >= 50, f'Expired device tokens were not pruned: {counts}'

    # Active access token still works.
    assert client.get('/api/v1/agent/status', headers=bearer(current)).status_code == 200

    # Delete child -> delivery_digests must stay small/bounded AND authorize both current and prev refresh.
    deleted = client.delete(f"/api/v1/children/{ids['child']}", headers=headers)
    assert deleted.status_code == 200
    with sessions() as db:
        wipe = db.get(m.DeletionWipe, device_id)
        assert wipe is not None
        digests = json.loads(wipe.delivery_digests)
        assert len(digests) <= 10, f'delivery_digests grew unbounded ({len(digests)} entries)'
    assert client.get(f'/api/v1/agent/deletion/{device_id}', headers={'Authorization': 'Bearer ' + current['refresh_token']}).status_code == 200
    assert client.get(f'/api/v1/agent/deletion/{device_id}', headers={'Authorization': 'Bearer ' + prev_refresh}).status_code == 200


