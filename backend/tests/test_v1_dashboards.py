"""Reports, decisions and HTML integration through the mounted v1 API."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4, uuid5, NAMESPACE_URL
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text
from app import core_models as m
from app.services import core, core_auth as auth
from test_server_core import server, login, enroll, publish, bearer, policy_data

ROOT = Path(__file__).resolve().parents[2]


def batch(client, tokens, policy, rows):
    payload = dict(batch_id=str(uuid4()), device_id=tokens['device_id'], child_id=tokens['child_id'], events=[
        {'idempotency_key': str(uuid4()), 'event': dict(ts=ts.isoformat(), device_id=tokens['device_id'],
            child_id=tokens['child_id'], type=kind, subject=subject, duration_sec=seconds,
            policy_id=policy['policy_id'])} for ts, kind, subject, seconds in rows])
    response = client.post('/api/v1/events/batch', headers=bearer(tokens), json=payload)
    assert response.status_code == 200, response.text
    return payload


def child_login(client, tokens):
    response = client.post('/api/v1/auth/child-login', json={'device_id': tokens['device_id'], 'pin': '123456'})
    assert response.status_code == 200
    return {'X-CSRF-Token': response.json()['csrf_token']}


def test_report_intervals_daily_weekly_top_ten_separation_dedup_and_shared_overall(server, monkeypatch):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    second, _ = enroll(client, ids, parent)
    policy = publish(client, ids, tokens, parent)['policy']
    publish(client, ids, second, parent)
    zone = ZoneInfo('Asia/Ho_Chi_Minh')
    today = core.stamp().astimezone(zone).date()
    midnight = datetime.combine(today, datetime.min.time(), zone)
    rows = [(midnight+timedelta(seconds=30), 'domain_query', 'pbskids.org', 60),
            (midnight+timedelta(seconds=60), 'app_stop', 'lesson.exe', 60),
            (midnight, 'blocked_domain', 'restricted.example', 0),
            (midnight-timedelta(seconds=1), 'blocked_app', 'blocked.exe', 0),
            (midnight+timedelta(seconds=2), 'domain_query', 'pbskids.org', 0)]
    for index in range(12):
        rows += [(midnight+timedelta(hours=1, seconds=index*20), 'app_stop', f'app{index:02}.exe', index+1),
                 (midnight+timedelta(hours=2, seconds=index*20), 'domain_query', f'learning{index:02}.example', index+1)]
    payload = batch(client, tokens, policy, rows)
    assert all(row['status'] == 'duplicate' for row in client.post('/api/v1/events/batch', headers=bearer(tokens), json=payload).json()['receipts'])
    period = str(uuid5(NAMESPACE_URL, f'mmt-quota:{ids["child"]}:{today.isoformat()}'))
    with sessions.begin() as db:
        db.add_all([m.HeartbeatUsage(device_id=tokens['device_id'], period_id=period, used_seconds=1000),
                    m.HeartbeatUsage(device_id=second['device_id'], period_id=period, used_seconds=500)])
    path = f'/api/v1/children/{ids["child"]}/reports'
    response = client.get(path)
    assert response.status_code == 200, response.text
    report = response.json()
    assert len(report['daily']) == 7
    yesterday, current = report['daily'][-2:]
    assert yesterday['domain_seconds'] == 30 and yesterday['blocked_apps'] == 1
    assert current['domain_seconds'] == 30 + sum(range(1,13))
    assert current['app_seconds'] == 60 + sum(range(1,13))
    assert current['overall_seconds'] == 1500
    assert report['blocked_attempts'] == 2
    assert report['category_seconds']['entertainment'] == 60
    assert len(report['top_apps']) == len(report['top_domains']) == 10
    assert report['top_apps'][0] == {'subject': 'lesson.exe', 'duration_sec': 60}
    assert report['top_domains'][0] == {'subject': 'pbskids.org', 'duration_sec': 60}
    assert all(row['subject'].endswith('.exe') for row in report['top_apps'])
    assert not any(row['subject'].endswith('.exe') for row in report['top_domains'])
    assert sum(row['overall_seconds'] for row in report['weekly']) == 1500
    assert sum(row['domain_seconds'] for row in report['weekly']) == 60 + sum(range(1,13))
    child_login(client, tokens)
    assert client.get(path).json() == report
    assert client.get(f'/api/v1/children/{ids["sibling"]}/reports').status_code == 404
    assert client.get(path + '?days=28').status_code == 200
    assert client.get(path + '?days=90').status_code == 200
    for query in ('days=0', 'days=91', 'start=2000-01-01', 'start=2099-01-01'):
        assert client.get(path + '?' + query).status_code == 422
    login(client, 'other')
    assert client.get(path).status_code == 404
    login(client, 'admin')
    assert client.get(path).status_code == 403


def test_reports_household_zone_and_dst_interval_split(server):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    policy = publish(client, ids, tokens, parent)['policy']
    zone = ZoneInfo('America/New_York')
    today = core.stamp().astimezone(zone).date()
    midnight = datetime.combine(today, datetime.min.time(), zone)
    batch(client, tokens, policy, [(midnight+timedelta(seconds=10), 'app_stop', 'study.exe', 20)])
    with sessions.begin() as db:
        db.get(m.Household, db.get(m.Account, ids['parent']).household_id).timezone = zone.key
    report = client.get(f'/api/v1/children/{ids["child"]}/reports').json()
    assert report['timezone'] == zone.key
    assert [row['app_seconds'] for row in report['daily'][-2:]] == [10,10]


def test_dashboard_routes_templates_policy_controls_csrf_and_owned_devices(server):
    client, sessions, ids = server
    for path, marker in [('/parent/', 'OpenGuard Kids'), ('/child/', 'Góc của con'),
                         ('/child/v1.html', 'Gửi yêu cầu cho bố mẹ'), ('/parent/v1-auth.html', 'Cài đặt mã PIN thiết bị')]:
        response = client.get(path)
        assert response.status_code == 200 and marker in response.text
        assert 'no-store' in response.headers.get('cache-control', '')
        assert 'id="login" method="post"' in response.text
        assert 'type="submit" disabled' in response.text
        assert 'id="script-warning"' in response.text
    for path in (
        '/assets/v1-api.js', '/assets/v1-reports.js', '/assets/v1.css', '/assets/qr-svg.js',
        '/parent/policy-editor.js', '/parent/device-status.js', '/parent/binding-wizard.js', '/parent/script.js', '/parent/v1-auth.js',
        '/child/v1.js', '/child/request-submit.js', '/child/extension-connect.js',
    ):
        asset = client.get(path)
        assert asset.status_code == 200, path
        assert 'no-store' in asset.headers.get('cache-control', ''), (path, asset.headers.get('cache-control'))
    for path in ('parent-app/script.js', 'parent-app/device-status.js', 'child-app/v1.js', 'child-app/request-submit.js'):
        source = (ROOT/path).read_text(encoding='utf-8')
        assert 'localStorage' not in source and 'Basic ' not in source
    assert 'script.js' not in (ROOT/'child-app/index.html').read_text(encoding='utf-8')
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    path = f'/api/v1/devices/{tokens["device_id"]}'
    devices = client.get(f'/api/v1/children/{ids["child"]}/devices').json()
    assert devices[0]['id'] == tokens['device_id']
    template = client.get(path + '/policy').json()
    assert not template['published']
    assert {r['category']: r['action'] for r in template['policy']['category_rules']}['social'] == 'ask'
    assert template['policy']['nt6_allowlist']['school_portals'] == ['moet.gov.vn']
    assert client.put(path+'/policy', json=template['policy']).status_code == 403
    assert client.put(path+'/policy', json=template['policy'], headers=parent).status_code == 200
    assert client.get(path+'/policy').json()['published']
    # Exercise all policy editor fields through the same endpoint.
    policy = policy_data(ids, tokens, 2)
    policy.update(weekly_schedule='10'*168, app_rules=[dict(process_name='game.exe', sha256='a'*64, action='block')],
                  domain_rules=[dict(domain='poki.com', category='games', action='allow', daily_limit_seconds=120)])
    assert client.put(path+'/policy', headers=parent, json=policy).status_code == 200
    for action in ('lock_now','unlock','add_15m'):
        assert client.post(path+'/commands', json={'action': action}).status_code == 403
        assert client.post(path+'/commands', headers=parent, json={'action': action}).status_code == 200
    states = client.get(path+'/commands').json()
    assert [row['status'] for row in states] == ['pending']*3
    assert [row['command']['sequence'] for row in states] == [1,2,3]
    child_login(client, tokens)
    assert client.get(path+'/policy').status_code == 200
    assert client.post(path+'/commands', headers=parent, json={'action':'unlock'}).status_code == 403
    login(client,'other')
    assert client.get(path+'/policy').status_code == 404
    assert client.get(f'/api/v1/children/{ids["child"]}/devices').status_code == 404


def test_request_approval_and_audit_consistency_atomic_grant_and_ownership(server):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    publish(client, ids, tokens, parent)
    child_headers = child_login(client, tokens)
    path = f'/api/v1/children/{ids["child"]}'
    assert client.post(path+'/requests', json={'reason':'More homework time'}).status_code == 403
    created = client.post(path+'/requests', headers=child_headers, json={'reason':'More homework time'})
    assert created.status_code == 201, created.text
    request = created.json()
    assert request['device_id'] == tokens['device_id'] and request['created_at'] and request['status'] == 'pending'
    decision = dict(action='add_15m', feedback='Approved for homework')
    url = path+f'/requests/{request["request_id"]}/review'
    assert client.post(url, headers=child_headers, json=decision).status_code == 403
    parent = login(client)
    assert client.post(url, json=decision).status_code == 403
    result = client.post(url, headers=parent, json=decision)
    assert result.status_code == 200, result.text
    assert result.json()['status'] == 'approved' and result.json()['command_id']
    assert client.post(url, headers=parent, json=decision).status_code == 409
    requests = client.get(path+'/requests').json()
    audit = client.get(path+'/audit').json()
    reviewed = [row for row in audit if row['action'] == 'request_reviewed'][0]
    assert reviewed['actor']['principal_id'] == ids['parent']
    assert reviewed['source_ip'] == '127.0.0.1' and reviewed['ts']
    assert reviewed['before']['request_status'] == 'pending'
    assert reviewed['after']['request_status'] == 'approved'
    with sessions() as db:
        assert db.query(m.QuotaGrant).count() == 1
        assert 'Approved for homework' not in db.execute(text('SELECT feedback FROM v1_requests')).scalar()
    child_login(client, tokens)
    assert client.get(path+'/requests').json() == requests
    assert client.get(path+'/audit').json() == audit
    assert client.get('/api/v1/agent/transparency/requests', headers=bearer(tokens)).json() == requests
    login(client,'other')
    assert client.post(url, headers=login(client,'other'), json=decision).status_code == 404


def test_explicit_domain_appeal_approval_publishes_once_and_denial_does_not_change_policy(server):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    publish(client, ids, tokens, parent)
    headers = child_login(client, tokens)
    path = f'/api/v1/children/{ids["child"]}'
    request = client.post(path+'/requests', headers=headers, json={'reason':'Please review chess.com'}).json()
    parent = login(client)
    review = path+f'/requests/{request["request_id"]}/review'
    result = client.post(review, headers=parent, json=dict(action='allow_domain', domain='chess.com', feedback='Reviewed together'))
    assert result.status_code == 200, result.text
    policy = client.get(f'/api/v1/devices/{tokens["device_id"]}/policy').json()['policy']
    assert policy['policy_version'] == 2
    assert policy['domain_rules'][0]['domain'] == 'chess.com' and policy['domain_rules'][0]['action'] == 'allow'
    headers = child_login(client,tokens)
    request = client.post(path+'/requests', headers=headers, json={'reason':'Another request'}).json()
    parent = login(client)
    assert client.post(path+f'/requests/{request["request_id"]}/review', headers=parent,
                       json=dict(action='deny', feedback='Try tomorrow')).status_code == 200
    assert client.get(f'/api/v1/devices/{tokens["device_id"]}/policy').json()['policy']['policy_version'] == 2


def test_create_schema_is_explicit_additive_and_preserves_existing_records(server, monkeypatch, capsys):
    from backend.scripts import database as administration
    import sys
    from sqlalchemy import inspect
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    publish(client, ids, tokens, parent)
    with sessions() as db:
        engine = db.get_bind()
    # Simulate an older clean v1 installation lacking the new metadata table.
    m.RequestState.__table__.drop(engine)
    monkeypatch.setattr(administration.database, 'engine', engine)
    monkeypatch.setattr(sys, 'argv', ['database', 'create-schema'])
    administration.main()
    assert 'v1_request_states' in inspect(engine).get_table_names()
    with sessions() as db:
        assert db.get(m.Child, ids['child']).name == 'Private child'
        assert db.query(m.PolicyRecord).count() == 1
    assert 'existing data preserved' in capsys.readouterr().out


def test_request_review_rejects_sibling_device_and_serializes_simultaneous_approval(server):
    from concurrent.futures import ThreadPoolExecutor
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    sibling, _ = enroll(client, ids, parent, child='sibling')
    publish(client, ids, tokens, parent)
    headers = child_login(client, tokens)
    path = f'/api/v1/children/{ids["child"]}'
    record = client.post(path+'/requests', headers=headers, json={'reason':'Please add time'}).json()
    parent = login(client)
    url = path+f'/requests/{record["request_id"]}/review'
    decision = dict(action='add_15m', feedback='For homework')
    assert client.post(url, headers=parent, json={**decision, 'device_id': sibling['device_id']}).status_code == 404
    def approve(_):
        return client.post(url, headers=parent, json=decision)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(approve, range(2)))
    assert sorted(response.status_code for response in responses) == [200,409]
    with sessions() as db:
        assert db.query(m.QuotaGrant).count() == db.query(m.PendingCommand).count() == 1


def test_command_states_show_receipts_and_expiry_through_dashboard_api(server):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    publish(client, ids, tokens, parent)
    path = f'/api/v1/devices/{tokens["device_id"]}/commands'
    commands = [client.post(path, headers=parent, json={'action': action}).json() for action in ('lock_now','unlock','lock_now')]
    for command, status in zip(commands, ['applied', 'failed']):
        ack = dict(command_id=command['command_id'], device_id=tokens['device_id'], sequence=command['sequence'], ts=core.stamp().isoformat(), status=status)
        if status == 'failed':
            ack['error_code'] = 'desktop_unavailable'
        assert client.post('/api/v1/commands/ack', headers=bearer(tokens), json=ack).status_code == 204
    import json
    with sessions.begin() as db:
        row = db.get(m.PendingCommand, commands[-1]['command_id'])
        document = json.loads(row.document)
        document['issued_at'] = (core.stamp()-timedelta(minutes=10)).isoformat()
        document['expires_at'] = (core.stamp()-timedelta(minutes=5)).isoformat()
        row.document = json.dumps(document)
    rows = client.get(path).json()
    assert [row['status'] for row in rows] == ['applied','failed','expired']
    assert [row['error_code'] for row in rows] == [None, 'desktop_unavailable', None]


@pytest.mark.parametrize('day,hours', [('2026-11-01',25),('2026-03-08',23)])
def test_dst_day_reports_real_elapsed_seconds_without_repeating_or_skipping_usage(server, monkeypatch, day, hours):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    policy = publish(client, ids, tokens, parent)['policy']
    zone = ZoneInfo('America/New_York')
    day = datetime.fromisoformat(day).date()
    midnight = datetime.combine(day, datetime.min.time(), zone)
    end = datetime.combine(day+timedelta(days=1), datetime.min.time(), zone)+timedelta(minutes=30)
    batch(client, tokens, policy, [(end, 'app_stop', 'study.exe', hours*3600)])
    with sessions.begin() as db:
        db.get(m.Household, db.get(m.Account, ids['parent']).household_id).timezone = zone.key
    monkeypatch.setattr(core,'stamp',lambda: end.astimezone(timezone.utc)+timedelta(hours=1))
    report = client.get(f'/api/v1/children/{ids["child"]}/reports?start={day.isoformat()}&days=2').json()
    assert [row['app_seconds'] for row in report['daily']] == [hours*3600-1800,1800]


def test_domain_category_envelope_is_minimized_deduplicated_and_closed(server):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    policy = publish(client, ids, tokens, parent)['policy']
    payload = batch(client,tokens,policy,[(core.stamp(),'domain_query','nationalgeographic.com',12)])
    # The same ID cannot silently change its attribution after acceptance.
    payload['events'][0]['attribution_category'] = 'education'
    assert client.post('/api/v1/events/batch',headers=bearer(tokens),json=payload).json()['receipts'][0]['status'] == 'conflict'
    payload['events'][0]['idempotency_key'] = str(uuid4())
    assert client.post('/api/v1/events/batch',headers=bearer(tokens),json=payload).json()['receipts'][0]['status'] == 'accepted'
    assert client.post('/api/v1/events/batch',headers=bearer(tokens),json=payload).json()['receipts'][0]['status'] == 'duplicate'
    assert client.get(f'/api/v1/children/{ids["child"]}/reports').json()['category_seconds']['education'] == 12
    event = payload['events'][0]['event']
    assert set(event) == {'ts','device_id','child_id','type','subject','duration_sec','policy_id'}
    event['duration_sec'] = 0
    assert client.post('/api/v1/events/batch',headers=bearer(tokens),json=payload).status_code == 422


def test_app_appeal_approval_requires_enrolled_identity_replaces_or_matches_and_audits(server):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    payload = policy_data(ids,tokens)
    payload['app_rules'] = [dict(process_name='game.exe',sha256='a'*64,action='block'),
                            dict(process_name='renamed.exe',sha256='b'*64,action='block'),
                            dict(process_name='other.exe',sha256='c'*64,action='block')]
    device_path = f'/api/v1/devices/{tokens["device_id"]}/policy'
    assert client.put(device_path, headers=parent, json=payload).status_code == 200
    headers = child_login(client,tokens)
    path = f'/api/v1/children/{ids["child"]}'
    request = client.post(path+'/requests',headers=headers,json={'reason':'Please review my app'}).json()
    parent = login(client)
    url = path+f'/requests/{request["request_id"]}/review'
    decision = dict(action='allow_app',process_name='game.exe',feedback='Identity checked together')
    assert client.post(url,headers=parent,json=decision).status_code == 422
    decision['sha256'] = 'b'*64
    assert client.post(url,headers=parent,json=decision).status_code == 200
    policy = client.get(device_path).json()['policy']
    assert policy['policy_version'] == 2
    assert policy['app_rules'] == [dict(process_name='other.exe',sha256='c'*64,action='block',daily_limit_seconds=None),
                                   dict(process_name='game.exe',sha256='b'*64,action='allow',daily_limit_seconds=None)]
    assert client.post(url,headers=parent,json=decision).status_code == 409
    audits = client.get(path+'/audit').json()
    assert any(row['action']=='policy_changed' and row['before']['policy']['policy_version']==1 and row['after']['policy']['policy_version']==2 for row in audits if row['before'])


def test_report_snapshot_does_not_hold_the_urgent_command_writer_lock(server, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from app.services import core_reports
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    publish(client, ids, tokens, parent)
    reading, release = Event(), Event()
    original = core_reports.report
    def slow_snapshot(db, child, start, days):
        # The authenticated ownership lookup has already opened a WAL snapshot.
        reading.set()
        assert release.wait(5)
        return original(db,child,start,days)
    monkeypatch.setattr(core_reports,'report',slow_snapshot)
    with ThreadPoolExecutor(max_workers=2) as pool:
        report = pool.submit(client.get,f'/api/v1/children/{ids["child"]}/reports')
        assert reading.wait(2)
        try:
            command = pool.submit(client.post,f'/api/v1/devices/{tokens["device_id"]}/commands',headers=parent,json={'action':'lock_now'})
            assert command.result(timeout=2).status_code == 200
        finally:
            release.set()
        assert report.result(timeout=2).status_code == 200


def test_reports_include_today_quota_summary_with_grants_for_parent_and_child_parity(server):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    policy = publish(client, ids, tokens, parent)['policy']
    zone = ZoneInfo('Asia/Ho_Chi_Minh')
    today = core.stamp().astimezone(zone).date()
    period = str(uuid5(NAMESPACE_URL, f'mmt-quota:{ids["child"]}:{today.isoformat()}'))
    with sessions.begin() as db:
        db.add(m.HeartbeatUsage(device_id=tokens['device_id'], period_id=period, used_seconds=600))
    # Grant +15 minutes (+900s)
    res = client.post(f'/api/v1/devices/{tokens["device_id"]}/commands', headers=parent, json={'action': 'add_15m'})
    assert res.status_code == 200
    parent_report = client.get(f'/api/v1/children/{ids["child"]}/reports').json()
    child_headers = child_login(client, tokens)
    child_report = client.get(f'/api/v1/children/{ids["child"]}/reports', headers=child_headers).json()
    for rep in (parent_report, child_report):
        tq = rep['today_quota']
        assert tq is not None
        assert tq['policy_version'] == policy['policy_version']
        assert tq['grant_seconds'] == 900
        assert tq['effective_limit_seconds'] == tq['base_limit_seconds'] + 900
        assert tq['used_seconds'] == 600
        assert tq['remaining_seconds'] == tq['effective_limit_seconds'] - 600
        assert len(tq['weekly_schedule']) == 336
    assert parent_report['today_quota'] == child_report['today_quota']
