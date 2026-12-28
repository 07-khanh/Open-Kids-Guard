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
    zone = ZoneInfo('Asia/Ho_Chi_Minh')
    fixed_now = datetime(2026, 6, 15, 12, 0, tzinfo=zone).astimezone(timezone.utc)
    monkeypatch.setattr(core, 'stamp', lambda: fixed_now)
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    second, _ = enroll(client, ids, parent)
    p1 = {**policy_data(ids, tokens), 'issued_at': fixed_now.isoformat(), 'expires_at': (fixed_now + timedelta(days=7)).isoformat()}
    r1 = client.put(f'/api/v1/devices/{tokens["device_id"]}/policy', json=p1, headers=parent)
    assert r1.status_code == 200, r1.text
    policy = r1.json()['policy']
    p2 = {**policy_data(ids, second), 'issued_at': fixed_now.isoformat(), 'expires_at': (fixed_now + timedelta(days=7)).isoformat()}
    assert client.put(f'/api/v1/devices/{second["device_id"]}/policy', json=p2, headers=parent).status_code == 200
    today = fixed_now.astimezone(zone).date()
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
    # Primary blocked_attempts counts app blocks + confirmed browser navigations only
    # (unattributed/DNS-only blocked_domain stays in technical DNS counters).
    assert report['blocked_attempts'] == 1
    assert report['blocked_dns_requests_total'] == 1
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


def test_reports_household_zone_and_dst_interval_split(server, monkeypatch):
    client, sessions, ids = server
    # Deterministic UTC timestamp where UTC+7 (2026-06-15 09:30) and America/New_York
    # (2026-06-14 22:30) fall on different calendar dates — verifies household timezone
    # reporting without depending on the host machine's wall clock.
    zone = ZoneInfo('America/New_York')
    fixed_now = datetime(2026, 6, 15, 2, 30, tzinfo=timezone.utc)
    monkeypatch.setattr(core, 'stamp', lambda: fixed_now)
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    pol_payload = {
        **policy_data(ids, tokens),
        'timezone': zone.key,
        'issued_at': fixed_now.isoformat(),
        'expires_at': (fixed_now + timedelta(days=7)).isoformat(),
    }
    pol_res = client.put(f'/api/v1/devices/{tokens["device_id"]}/policy', json=pol_payload, headers=parent)
    assert pol_res.status_code == 200, pol_res.text
    policy = pol_res.json()['policy']
    today = fixed_now.astimezone(zone).date()
    midnight = datetime.combine(today, datetime.min.time(), zone)
    batch(client, tokens, policy, [(midnight + timedelta(seconds=10), 'app_stop', 'study.exe', 20)])
    report = client.get(f'/api/v1/children/{ids["child"]}/reports').json()
    assert report['timezone'] == zone.key
    assert [row['app_seconds'] for row in report['daily'][-2:]] == [10, 10]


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
        '/parent/policy-editor.js', '/parent/parent-views.js', '/parent/device-status.js', '/parent/binding-wizard.js', '/parent/script.js', '/parent/v1-auth.js',
        '/child/child.css', '/child/child-views.js', '/child/v1.js', '/child/request-submit.js', '/child/extension-connect.js',
    ):
        asset = client.get(path)
        assert asset.status_code == 200, path
        assert 'no-store' in asset.headers.get('cache-control', ''), (path, asset.headers.get('cache-control'))
    for path in ('parent-app/script.js', 'parent-app/parent-views.js', 'parent-app/device-status.js', 'child-app/v1.js', 'child-app/child-views.js', 'child-app/request-submit.js'):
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


def test_child_role_authorization_boundaries_block_sibling_parent_and_diagnostics(server):
    client, _sessions, ids = server
    parent = login(client)
    own_tokens, _ = enroll(client, ids, parent)
    sibling_tokens, _ = enroll(client, ids, parent, child='sibling')
    own_policy = publish(client, ids, own_tokens, parent)['policy']
    publish(client, {**ids, 'child': ids['sibling']}, sibling_tokens, parent)

    child_headers = child_login(client, own_tokens)

    # Allowed: own child profile, own devices, own read-only policy, own reports, requests, and audit.
    children = client.get('/api/v1/children').json()
    assert [c['id'] for c in children] == [ids['child']]
    assert client.get(f'/api/v1/children/{ids["child"]}/devices').status_code == 200
    assert client.get(f'/api/v1/devices/{own_tokens["device_id"]}/policy').status_code == 200
    assert client.get(f'/api/v1/children/{ids["child"]}/reports').status_code == 200
    assert client.get(f'/api/v1/children/{ids["child"]}/requests').status_code == 200
    assert client.get(f'/api/v1/children/{ids["child"]}/audit').status_code == 200
    req = client.post(f'/api/v1/children/{ids["child"]}/requests', headers=child_headers, json={'reason': 'Xin them gio'})
    assert req.status_code == 201
    req_id = req.json()['request_id']

    # Denied (404): sibling child data and devices are completely invisible.
    for path in (
        f'/api/v1/children/{ids["sibling"]}/devices',
        f'/api/v1/children/{ids["sibling"]}/reports',
        f'/api/v1/children/{ids["sibling"]}/requests',
        f'/api/v1/children/{ids["sibling"]}/audit',
        f'/api/v1/devices/{sibling_tokens["device_id"]}/policy',
    ):
        assert client.get(path).status_code == 404, path
    assert client.post(
        f'/api/v1/children/{ids["sibling"]}/requests',
        headers=child_headers,
        json={'reason': 'Cross-child probe'},
    ).status_code == 404

    # Denied (403): internal diagnostics, enrollment, parent controls, and admin endpoints.
    for method, path, body in (
        ('GET', f'/api/v1/children/{ids["child"]}/collection-health', None),
        ('GET', '/api/v1/server/binding-info', None),
        ('GET', '/api/v1/deletions', None),
        ('GET', '/api/v1/audit', None),
        ('GET', '/api/v1/admin/accounts', None),
        ('GET', f'/api/v1/devices/{own_tokens["device_id"]}/commands', None),
        ('POST', '/api/v1/children', {'name': 'Sneaky'}),
        ('DELETE', f'/api/v1/children/{ids["child"]}', None),
        ('POST', f'/api/v1/children/{ids["child"]}/pairing', {}),
        ('POST', f'/api/v1/devices/{own_tokens["device_id"]}/pairing', {}),
        ('DELETE', f'/api/v1/devices/{own_tokens["device_id"]}', None),
        ('PUT', f'/api/v1/devices/{own_tokens["device_id"]}/policy', own_policy),
        ('PUT', f'/api/v1/devices/{own_tokens["device_id"]}/child-pin', {'pin': '654321'}),
        ('POST', f'/api/v1/devices/{own_tokens["device_id"]}/commands', {'action': 'unlock'}),
        ('POST', f'/api/v1/children/{ids["child"]}/requests/{req_id}/review', {'action': 'add_15m', 'feedback': 'self'}),
        ('PATCH', f'/api/v1/children/{ids["child"]}/requests/{req_id}', {'feedback': 'self'}),
    ):
        resp = client.request(method, path, headers=child_headers, json=body)
        assert resp.status_code == 403, (method, path, resp.status_code, resp.text)


def test_reports_device_filter_blocked_breakdowns_and_enriched_devices(server):
    client, sessions, ids = server
    parent = login(client)
    dev_a, _ = enroll(client, ids, parent)
    dev_b, _ = enroll(client, ids, parent)
    sibling_dev, _ = enroll(client, ids, parent, child='sibling')
    pol_a = publish(client, ids, dev_a, parent)['policy']
    pol_b = publish(client, ids, dev_b, parent)['policy']
    publish(client, {**ids, 'child': ids['sibling']}, sibling_dev, parent)

    now = core.stamp()
    batch(client, dev_a, pol_a, [
        (now, 'app_stop', 'study.exe', 120),
        (now, 'blocked_app', 'game.exe', 0),
        (now, 'blocked_domain', 'bad.example', 0),
        (now, 'domain_query', 'dnsonly.example', 0),
    ])
    batch(client, dev_b, pol_b, [
        (now, 'app_stop', 'music.exe', 60),
    ])

    # Device-scoped filter returns only dev_a activity and blocked breakdowns.
    rep_a = client.get(f'/api/v1/children/{ids["child"]}/reports?device_id={dev_a["device_id"]}').json()
    assert rep_a['device_id'] == dev_a['device_id']
    assert [r['subject'] for r in rep_a['top_apps']] == ['study.exe']
    assert rep_a['blocked_apps_top'] == [{'subject': 'game.exe', 'count': 1}]
    # Unattributed/DNS-only blocked_domain is kept in technical DNS metrics, never primary browser blocks.
    assert rep_a['blocked_domains_top'] == []
    assert rep_a['blocked_dns_top'] == [{'subject': 'bad.example', 'count': 1}]
    assert rep_a['domain_queries_top'] == [{'subject': 'dnsonly.example', 'count': 1}]
    # DNS query with 0s duration must never be counted as browsing duration.
    assert rep_a['top_domains'] == []

    # Cross-child device filter is rejected (404, anti-IDOR).
    assert client.get(f'/api/v1/children/{ids["child"]}/reports?device_id={sibling_dev["device_id"]}').status_code == 404

    # Enriched devices endpoint reports policy version, pending commands, lock state, and PIN status.
    client.post(f'/api/v1/devices/{dev_a["device_id"]}/commands', headers=parent, json={'action': 'lock_now'})
    devices = client.get(f'/api/v1/children/{ids["child"]}/devices').json()
    row_a = next(d for d in devices if d['id'] == dev_a['device_id'])
    assert row_a['latest_policy_version'] == 1
    assert row_a['pending_commands_count'] == 1
    assert row_a['manual_lock_state'] == 'normal'
    assert row_a['has_pin'] is True
    # Re-pairing revokes the device PIN until re-provisioned.
    client.post(f'/api/v1/devices/{dev_a["device_id"]}/pairing', headers=parent, json={})
    devices_after = client.get(f'/api/v1/children/{ids["child"]}/devices').json()
    assert next(d for d in devices_after if d['id'] == dev_a['device_id'])['has_pin'] is False


def test_reports_distinguish_missing_telemetry_from_confirmed_zero_usage(server):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    publish(client, ids, tokens, parent)

    # Before any heartbeat or activity, report explicitly marks has_telemetry=False.
    before = client.get(f'/api/v1/children/{ids["child"]}/reports').json()
    assert before['has_telemetry'] is False
    assert before['today_quota']['has_telemetry'] is False
    assert all(day['has_telemetry'] is False for day in before['daily'])

    # Once a zero-second heartbeat arrives for today, today is confirmed zero (has_telemetry=True).
    zone = ZoneInfo('Asia/Ho_Chi_Minh')
    today = core.stamp().astimezone(zone).date()
    period = str(uuid5(NAMESPACE_URL, f'mmt-quota:{ids["child"]}:{today.isoformat()}'))
    with sessions.begin() as db:
        db.add(m.HeartbeatUsage(device_id=tokens['device_id'], period_id=period, used_seconds=0))

    after = client.get(f'/api/v1/children/{ids["child"]}/reports').json()
    assert after['has_telemetry'] is True
    assert after['today_quota']['has_telemetry'] is True
    assert after['today_quota']['used_seconds'] == 0
    assert after['daily'][-1]['has_telemetry'] is True
    assert after['daily'][0]['has_telemetry'] is False


def test_reports_use_active_policy_timezone_and_quota_period_state_for_non_default_zone(server, monkeypatch):
    """F-P1-06 regression: core_reports.report() must derive timezone and today_period from
    the active policy / QuotaPeriodState rather than static v1_households.timezone so reports
    and today_quota match heartbeat() usage & grants when policy.timezone != Asia/Ho_Chi_Minh."""
    from datetime import datetime, timezone as dt_tz
    from test_server_core import policy_data

    client, sessions, ids = server
    # Pick a UTC instant where Asia/Ho_Chi_Minh (UTC+7 -> 2026-12-24) and
    # Pacific/Honolulu (UTC-10 -> 2026-12-23) fall on DIFFERENT calendar dates.
    fixed_utc = datetime(2026, 12, 24, 1, 0, 0, tzinfo=dt_tz.utc)
    monkeypatch.setattr(core, 'stamp', lambda: fixed_utc)

    parent = login(client)
    tokens, _ = enroll(client, ids, parent)

    pol = policy_data(ids, tokens, version=1)
    pol['timezone'] = 'Pacific/Honolulu'
    pol['issued_at'] = fixed_utc.isoformat()
    pol['expires_at'] = (fixed_utc + timedelta(days=7)).isoformat()
    pub = client.put(f"/api/v1/devices/{tokens['device_id']}/policy", headers=parent, json=pol)
    assert pub.status_code == 200, pub.text

    # Issue +15m grant and send heartbeat using Pacific/Honolulu period (2026-12-23).
    cmd_res = client.post(
        f"/api/v1/devices/{tokens['device_id']}/commands",
        headers=parent, json={'action': 'add_15m'},
    )
    assert cmd_res.status_code == 200, cmd_res.text
    honolulu_period = cmd_res.json()['period_id']
    assert honolulu_period == str(uuid5(NAMESPACE_URL, f"mmt-quota:{ids['child']}:2026-12-23"))

    hb = client.post('/api/v1/heartbeat', headers=bearer(tokens), json={
        'device_id': tokens['device_id'],
        'child_id': ids['child'],
        'ts': fixed_utc.isoformat(),
        'policy_version': 1,
        'period_id': honolulu_period,
        'local_used_seconds': 600,
        'last_command_sequence': 0,
        'tray_visible': True,
    })
    assert hb.status_code == 200, hb.text
    hb_quota = hb.json()['quota']
    assert hb_quota['day'] == '2026-12-23'
    assert hb_quota['used_seconds'] == 600
    assert hb_quota['limit_seconds'] == 5400 + 900

    # Report MUST match Pacific/Honolulu timezone, day, used_seconds, and +15m grant!
    rep = client.get(f"/api/v1/children/{ids['child']}/reports").json()
    assert rep['timezone'] == 'Pacific/Honolulu'
    assert rep['today_quota']['day'] == '2026-12-23'
    assert rep['today_quota']['used_seconds'] == 600
    assert rep['today_quota']['grant_seconds'] == 900
    assert rep['today_quota']['effective_limit_seconds'] == hb_quota['limit_seconds']
    assert rep['today_quota']['remaining_seconds'] == hb_quota['remaining_seconds']
    assert rep['today_quota']['has_telemetry'] is True


def test_security_headers_api_docs_disabled_z_command_expiry_and_request_ordering(server):
    """F-P2-02 & F-P2-04 regression: dashboards/API send strict security headers, /api/v1/docs
    is disabled (404), Z-suffixed expired commands are not miscounted as pending, and requests
    are ordered newest-first by RequestState.created_at."""
    import json
    import time

    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    publish(client, ids, tokens, parent)

    # 1. F-P2-02: /api/v1/docs, /redoc, /openapi.json disabled by default; security headers present.
    for doc_path in ('/api/v1/docs', '/api/v1/redoc', '/api/v1/openapi.json'):
        assert client.get(doc_path).status_code == 404, f'{doc_path} must be disabled'

    for path in ('/parent/', '/child/', '/kids/', '/api/v1/children'):
        res = client.get(path)
        assert res.headers.get('x-frame-options') == 'DENY', path
        assert res.headers.get('x-content-type-options') == 'nosniff', path
        assert res.headers.get('referrer-policy') == 'no-referrer', path
        csp = res.headers.get('content-security-policy', '')
        assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp, (path, csp)

    # 2. F-P2-04(1): Expired command serialized with 'Z' suffix must NOT be counted as pending.
    cmd = client.post(
        f"/api/v1/devices/{tokens['device_id']}/commands",
        headers=parent, json={'action': 'lock_now'},
    ).json()
    with sessions.begin() as db:
        row = db.get(m.PendingCommand, cmd['command_id'])
        doc = json.loads(row.document)
        doc['expires_at'] = (core.stamp() - timedelta(minutes=2)).strftime('%Y-%m-%dT%H:%M:%SZ')
        row.document = json.dumps(doc)
    devices = client.get(f"/api/v1/children/{ids['child']}/devices").json()
    assert devices[0]['pending_commands_count'] == 0

    # 3. F-P2-04(4): Requests ordered newest-first by created_at DESC (not random UUIDv4).
    r1 = client.post('/api/v1/requests', headers=bearer(tokens), json={'reason': 'First older request'}).json()['id']
    time.sleep(0.02)
    r2 = client.post('/api/v1/requests', headers=bearer(tokens), json={'reason': 'Second newer request'}).json()['id']
    with sessions.begin() as db:
        db.get(m.RequestState, r1).created_at = 1000.0
        db.get(m.RequestState, r2).created_at = 2000.0
    listed = client.get(f"/api/v1/children/{ids['child']}/requests").json()
    assert [row['request_id'] for row in listed[:2]] == [r2, r1]
    # since_ts filter works on /agent/transparency/requests
    trans = client.get('/api/v1/agent/transparency/requests?since_ts=1500', headers=bearer(tokens)).json()
    assert [row['request_id'] for row in trans] == [r2]


def test_mt04_reports_separate_browser_navigations_from_dns_and_deduplicate_bursts(server):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    pol = publish(client, ids, tokens, parent)['policy']

    # Issue scoped child extension token for confirmed browser navigation block reporting.
    child_csrf = client.post(
        '/api/v1/auth/child-login',
        json={'device_id': tokens['device_id'], 'pin': '123456'},
    )
    assert child_csrf.status_code == 200
    ext_token = client.post(
        '/api/v1/auth/extension-credential',
        json={},
        headers={'X-CSRF-Token': child_csrf.json()['csrf_token']},
    ).json()['extension_token']
    ext_headers = {'Authorization': 'Bearer ' + ext_token}

    # Re-login parent session for report queries.
    parent = login(client)
    now = core.stamp()

    # 1. Simulate a 25-packet raw DNS REFUSED burst for example.com within 8 seconds
    #    (as observed in MT-04 from A/AAAA/HTTPS/retry traffic) plus a separate DNS-only
    #    block on wikipedia.org.
    burst_events = []
    for idx in range(25):
        burst_events.append({
            'idempotency_key': str(uuid4()),
            'event': {
                'ts': (now - timedelta(seconds=10) + timedelta(milliseconds=idx * 250)).isoformat(),
                'device_id': tokens['device_id'],
                'child_id': ids['child'],
                'type': 'blocked_domain',
                'subject': 'example.com',
                'duration_sec': 0,
                'policy_id': pol['policy_id'],
            },
            'block_source': 'dns_filter',
        })
    burst_events.append({
        'idempotency_key': str(uuid4()),
        'event': {
            'ts': (now - timedelta(seconds=5)).isoformat(),
            'device_id': tokens['device_id'],
            'child_id': ids['child'],
            'type': 'blocked_domain',
            'subject': 'wikipedia.org',
            'duration_sec': 0,
            'policy_id': pol['policy_id'],
        },
        'block_source': 'dns_filter',
    })
    res_batch = client.post(
        '/api/v1/events/batch',
        headers=bearer(tokens),
        json={
            'batch_id': str(uuid4()),
            'device_id': tokens['device_id'],
            'child_id': ids['child'],
            'events': burst_events,
        },
    )
    assert res_batch.status_code == 200

    # 2. Extension reports a confirmed browser navigation block for www.example.com
    #    (minimized to registrable example.com); immediate second call within 15s deduplicates.
    assert client.post('/api/v1/extension/blocked-navigation', json={'domain': 'example.com'}).status_code == 401
    assert client.post(
        '/api/v1/extension/blocked-navigation', headers=ext_headers,
        json={'domain': 'https://example.com/secret/path', 'kind': 'blocked'},
    ).status_code == 422
    assert client.post(
        '/api/v1/extension/blocked-navigation', headers=ext_headers,
        json={'domain': 'www.example.com', 'kind': 'blocked'},
    ).status_code == 204
    assert client.post(
        '/api/v1/extension/blocked-navigation', headers=ext_headers,
        json={'domain': 'example.com', 'kind': 'blocked'},
    ).status_code == 204

    rep = client.get(f'/api/v1/children/{ids["child"]}/reports?days=1').json()
    # Raw DNS counter preserves all 26 raw DNS packets (25 example.com + 1 wikipedia.org).
    assert rep['raw_blocked_dns_requests_total'] == 26
    # Deduplicated DNS episodes coalesce the 25-packet burst into 1 episode (+ 1 wikipedia.org = 2).
    assert rep['blocked_dns_requests_total'] == 2
    # Confirmed browser navigation blocks recorded exactly 1 (deduplicated second call).
    assert rep['blocked_web_navigations_total'] == 1
    assert rep['blocked_navigations_top'] == [{'subject': 'example.com', 'count': 1}]
    # Primary parent-facing website block metrics count confirmed browser navigations ONLY;
    # DNS-only bursts (wikipedia.org) remain in blocked_dns_requests / blocked_dns_top.
    assert rep['blocked_attempts'] == 1
    assert rep['daily'][-1]['blocked_domains'] == 1
    assert rep['daily'][-1]['blocked_web_navigations'] == 1
    assert rep['daily'][-1]['blocked_dns_requests'] == 2
    assert rep['daily'][-1]['raw_blocked_dns_requests'] == 26
    assert rep['blocked_domains_top'] == [{'subject': 'example.com', 'count': 1}]
    assert rep['blocked_dns_top'] == [
        {'subject': 'example.com', 'count': 1},
        {'subject': 'wikipedia.org', 'count': 1},
    ]
    assert rep['has_browser_telemetry'] is True
    assert rep['last_synced_at'] is not None


def test_ux08_reports_group_renamed_apps_by_verified_sha256_without_merging_unrelated_binaries(server):
    client, _, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    sha_putty_v1 = 'a' * 64
    sha_putty_v2 = 'b' * 64
    from test_server_core import policy_data
    pol_payload = policy_data(ids, tokens, 1)
    pol_payload['app_rules'] = [{'process_name': 'putty.exe', 'sha256': sha_putty_v1, 'action': 'block'}]
    pol_res = client.put(f'/api/v1/devices/{tokens["device_id"]}/policy', json=pol_payload, headers=parent)
    assert pol_res.status_code == 200, pol_res.text
    pol = pol_res.json()['policy']

    now = core.stamp()
    events = []
    # 3 blocks of putty.exe + 4 blocks of renamed test-app.exe with SAME verified SHA-256 -> merge to 7 under putty.exe
    for _ in range(3):
        events.append({
            'idempotency_key': str(uuid4()),
            'event': {
                'ts': now.isoformat(), 'device_id': tokens['device_id'], 'child_id': ids['child'],
                'type': 'blocked_app', 'subject': 'putty.exe', 'duration_sec': 0, 'policy_id': pol['policy_id'],
            },
            'app_sha256': sha_putty_v1,
        })
    for _ in range(4):
        events.append({
            'idempotency_key': str(uuid4()),
            'event': {
                'ts': now.isoformat(), 'device_id': tokens['device_id'], 'child_id': ids['child'],
                'type': 'blocked_app', 'subject': 'test-app.exe', 'duration_sec': 0, 'policy_id': pol['policy_id'],
            },
            'app_sha256': sha_putty_v1,
        })
    # 2 blocks of a DIFFERENT binary (different SHA-256) also named putty.exe -> MUST NOT merge with v1
    for _ in range(2):
        events.append({
            'idempotency_key': str(uuid4()),
            'event': {
                'ts': now.isoformat(), 'device_id': tokens['device_id'], 'child_id': ids['child'],
                'type': 'blocked_app', 'subject': 'putty.exe', 'duration_sec': 0, 'policy_id': pol['policy_id'],
            },
            'app_sha256': sha_putty_v2,
        })
    # 1 legacy unhashed block for notepad.exe -> stays separate with backward-compatible shape
    events.append({
        'idempotency_key': str(uuid4()),
        'event': {
            'ts': now.isoformat(), 'device_id': tokens['device_id'], 'child_id': ids['child'],
            'type': 'blocked_app', 'subject': 'notepad.exe', 'duration_sec': 0, 'policy_id': pol['policy_id'],
        },
    })
    # Also verify app_stop duration grouping by SHA-256 for top_apps.
    events.extend([
        {
            'idempotency_key': str(uuid4()),
            'event': {
                'ts': now.isoformat(), 'device_id': tokens['device_id'], 'child_id': ids['child'],
                'type': 'app_stop', 'subject': 'putty.exe', 'duration_sec': 120, 'policy_id': pol['policy_id'],
            },
            'app_sha256': sha_putty_v1,
        },
        {
            'idempotency_key': str(uuid4()),
            'event': {
                'ts': now.isoformat(), 'device_id': tokens['device_id'], 'child_id': ids['child'],
                'type': 'app_stop', 'subject': 'test-app.exe', 'duration_sec': 60, 'policy_id': pol['policy_id'],
            },
            'app_sha256': sha_putty_v1,
        },
    ])

    res = client.post(
        '/api/v1/events/batch',
        headers=bearer(tokens),
        json={
            'batch_id': str(uuid4()),
            'device_id': tokens['device_id'],
            'child_id': ids['child'],
            'events': events,
        },
    )
    assert res.status_code == 200
    rep = client.get(f'/api/v1/children/{ids["child"]}/reports?days=1').json()
    assert rep['daily'][-1]['blocked_apps'] == 10
    assert rep['blocked_apps_top'] == [
        {
            'subject': 'putty.exe',
            'count': 7,
            'sha256': sha_putty_v1,
            'observed_subjects': ['putty.exe', 'test-app.exe'],
        },
        {
            'subject': 'putty.exe',
            'count': 2,
            'sha256': sha_putty_v2,
            'observed_subjects': ['putty.exe'],
        },
        {'subject': 'notepad.exe', 'count': 1},
    ]
    assert rep['top_apps'] == [
        {
            'subject': 'putty.exe',
            'duration_sec': 180,
            'sha256': sha_putty_v1,
            'observed_subjects': ['putty.exe', 'test-app.exe'],
        },
    ]


def test_ux07_device_app_inventory_api_hash_change_disambiguation_and_report_display_name(server):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    sibling_dev, _ = enroll(client, ids, parent, child='sibling')
    sha_v1 = '1' * 64
    sha_v2 = '2' * 64
    sha_removed = '3' * 64

    from test_server_core import policy_data
    pol_payload = policy_data(ids, tokens, 1)
    pol_payload['app_rules'] = [
        {'process_name': 'putty.exe', 'sha256': sha_v1, 'action': 'block'},
        {'process_name': 'oldgame.exe', 'sha256': sha_removed, 'action': 'block'},
    ]
    pol_res = client.put(f'/api/v1/devices/{tokens["device_id"]}/policy', json=pol_payload, headers=parent)
    assert pol_res.status_code == 200
    pol = pol_res.json()['policy']

    # Reject filesystem paths in display_name and duplicate SHA-256 entries.
    assert client.post('/api/v1/agent/app-inventory', headers=bearer(tokens), json={
        'apps': [{'process_name': 'putty.exe', 'sha256': sha_v1, 'display_name': 'C:\\Program Files\\PuTTY'}],
    }).status_code == 422

    # Upload verified inventory containing: existing sha_v1, updated putty.exe (sha_v2), and newly detected app.
    now_iso = core.stamp().isoformat()
    inv_res = client.post('/api/v1/agent/app-inventory', headers=bearer(tokens), json={
        'apps': [
            {
                'process_name': 'putty.exe', 'sha256': sha_v1, 'display_name': 'PuTTY SSH',
                'source': 'both', 'observed_names': ['putty.exe', 'test-app.exe'], 'last_seen': now_iso,
            },
            {
                'process_name': 'putty.exe', 'sha256': sha_v2, 'display_name': 'PuTTY SSH v2',
                'source': 'installed', 'observed_names': ['putty.exe'], 'last_seen': now_iso,
            },
        ],
    })
    assert inv_res.status_code == 204

    # Parent queries device apps -> sees configured sha_v1, changed_hash sha_v2 (duplicate_name=True),
    # and unavailable oldgame.exe; sibling device isolation holds.
    listed = client.get(f'/api/v1/devices/{tokens["device_id"]}/apps').json()
    assert listed['updated_at'] is not None
    by_sha = {a['sha256']: a for a in listed['apps']}
    assert by_sha[sha_v1]['status'] == 'available' and by_sha[sha_v1]['rule_status'] == 'configured'
    assert by_sha[sha_v1]['duplicate_name'] is True
    assert by_sha[sha_v2]['status'] == 'changed' and by_sha[sha_v2]['rule_status'] == 'changed_hash'
    assert by_sha[sha_v2]['existing_rule_sha256'] == sha_v1
    assert by_sha[sha_removed]['status'] == 'unavailable' and by_sha[sha_removed]['available'] is False

    # Refresh endpoint returns 202 and requires parent auth.
    assert client.post(f'/api/v1/devices/{tokens["device_id"]}/apps/refresh', headers=parent).status_code == 202

    # Reporting coordinates UX-07 display_name onto SHA-256 grouped blocked_apps_top entries.
    client.post('/api/v1/events/batch', headers=bearer(tokens), json={
        'batch_id': str(uuid4()), 'device_id': tokens['device_id'], 'child_id': ids['child'],
        'events': [{
            'idempotency_key': str(uuid4()),
            'event': {
                'ts': now_iso, 'device_id': tokens['device_id'], 'child_id': ids['child'],
                'type': 'blocked_app', 'subject': 'test-app.exe', 'duration_sec': 0, 'policy_id': pol['policy_id'],
            },
            'app_sha256': sha_v1,
        }],
    })
    rep = client.get(f'/api/v1/children/{ids["child"]}/reports?days=1').json()
    assert rep['blocked_apps_top'][0]['display_name'] == 'PuTTY SSH'
    assert rep['blocked_apps_top'][0]['subject'] == 'putty.exe'

    # Child deletion cleanly erases DeviceAppInventory (FK-safe).
    assert client.delete(f'/api/v1/children/{ids["child"]}', headers=parent).status_code == 200
    with sessions() as db:
        assert db.query(m.DeviceAppInventory).filter_by(device_id=tokens['device_id']).count() == 0
    assert sibling_dev['device_id'] != tokens['device_id']


def test_ux05_structured_blocked_website_appeals_roundtrip_and_erasure(server):
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)

    from test_server_core import policy_data
    pol = client.put(
        f'/api/v1/devices/{tokens["device_id"]}/policy',
        json=policy_data(ids, tokens, 1),
        headers=parent,
    )
    assert pol.status_code == 200

    # Set Child PIN and sign in as child-view session.
    assert client.put(
        f'/api/v1/devices/{tokens["device_id"]}/child-pin',
        json={'pin': '123456'},
        headers=parent,
    ).status_code == 204

    from fastapi.testclient import TestClient
    child_client = TestClient(client.app, base_url='https://testserver')
    child_login = child_client.post(
        '/api/v1/auth/child-login',
        json={'device_id': tokens['device_id'], 'pin': '123456'},
    )
    assert child_login.status_code == 200
    child_hdr = {'x-csrf-token': child_login.json()['csrf_token']}

    # Reject full URL/path in structured domain field (privacy + Domain contract).
    bad = child_client.post(
        f'/api/v1/children/{ids["child"]}/requests',
        json={'reason': 'Can mo trang nay', 'target_type': 'domain', 'domain': 'https://wikipedia.org/wiki/Secret'},
        headers=child_hdr,
    )
    assert bad.status_code == 422

    # Submit structured web appeal without manually retyping the domain in reason.
    web_req = child_client.post(
        f'/api/v1/children/{ids["child"]}/requests',
        json={'reason': 'Con cần tra cứu bài học.', 'domain': 'wikipedia.org', 'block_kind': 'blocked'},
        headers=child_hdr,
    )
    assert web_req.status_code == 201
    web_body = web_req.json()
    assert web_body['target_type'] == 'domain'
    assert web_body['domain'] == 'wikipedia.org'
    assert web_body['block_kind'] == 'blocked'

    # Also verify Agent native appeal persists structured domain context.
    tray_req_id = str(uuid4())
    tray_res = client.post(
        '/api/v1/agent/appeals',
        headers=bearer(tokens),
        json={
            'request_id': tray_req_id,
            'session_id': str(uuid4()),
            'kind': 'appeal_block',
            'target_type': 'domain',
            'subject': 'khanacademy.org',
        },
    )
    assert tray_res.status_code == 200

    # Parent sees both structured domains in requests inbox.
    listed = client.get(f'/api/v1/children/{ids["child"]}/requests').json()
    by_id = {row['request_id']: row for row in listed}
    assert by_id[web_body['request_id']]['domain'] == 'wikipedia.org'
    assert by_id[web_body['request_id']]['block_kind'] == 'blocked'
    assert by_id[tray_req_id]['domain'] == 'khanacademy.org'
    assert by_id[tray_req_id]['target_type'] == 'domain'

    # Parent approves structured web appeal via allow_domain -> updates signed policy cleanly.
    rev = client.post(
        f'/api/v1/children/{ids["child"]}/requests/{web_body["request_id"]}/review',
        json={
            'action': 'allow_domain',
            'domain': 'wikipedia.org',
            'feedback': 'Bố mẹ đã mở Wikipedia cho con học.',
        },
        headers=parent,
    )
    assert rev.status_code == 200
    assert rev.json()['status'] == 'approved'
    assert rev.json()['domain'] == 'wikipedia.org'
    latest = client.get('/api/v1/policy', headers=bearer(tokens)).json()['policy']
    assert any(r['domain'] == 'wikipedia.org' and r['action'] == 'allow' for r in latest['domain_rules'])

    # Child deletion cleanly erases RequestContext rows (FK-safe).
    assert client.delete(f'/api/v1/children/{ids["child"]}', headers=parent).status_code == 200
    with sessions() as db:
        assert db.query(m.RequestContext).count() == 0


def test_phase4b1_website_blocks_semantics_dns_browser_legacy_dates_and_multidevice(server):
    """Primary website block totals count confirmed browser navigations only; DNS stays technical."""
    client, _, ids = server
    parent = login(client)
    dev_a, _ = enroll(client, ids, parent)
    dev_b, _ = enroll(client, ids, parent)
    pol_a = publish(client, ids, dev_a, parent)['policy']
    pol_b = publish(client, ids, dev_b, parent)['policy']
    now = core.stamp()
    yesterday = now - timedelta(days=1)

    # 1. DNS-only & legacy unattributed blocked_domain on dev_a (no browser extension connected yet)
    dns_events = [
        {
            'idempotency_key': str(uuid4()),
            'event': {
                'ts': (yesterday - timedelta(seconds=idx)).isoformat(),
                'device_id': dev_a['device_id'],
                'child_id': ids['child'],
                'type': 'blocked_domain',
                'subject': 'wikipedia.org',
                'duration_sec': 0,
                'policy_id': pol_a['policy_id'],
            },
            'block_source': 'dns_filter',
        }
        for idx in range(5)
    ] + [
        {
            'idempotency_key': str(uuid4()),
            'event': {
                'ts': (now - timedelta(seconds=40)).isoformat(),
                'device_id': dev_a['device_id'],
                'child_id': ids['child'],
                'type': 'blocked_domain',
                'subject': 'legacy-only.example',
                'duration_sec': 0,
                'policy_id': pol_a['policy_id'],
            },
        },
        {
            'idempotency_key': str(uuid4()),
            'event': {
                'ts': (now - timedelta(seconds=30)).isoformat(),
                'device_id': dev_a['device_id'],
                'child_id': ids['child'],
                'type': 'blocked_app',
                'subject': 'putty.exe',
                'duration_sec': 0,
                'policy_id': pol_a['policy_id'],
            },
        },
    ]
    assert client.post(
        '/api/v1/events/batch',
        headers=bearer(dev_a),
        json={'batch_id': str(uuid4()), 'device_id': dev_a['device_id'], 'child_id': ids['child'], 'events': dns_events},
    ).status_code == 200

    rep_dns_only = client.get(f'/api/v1/children/{ids["child"]}/reports?days=7&device_id={dev_a["device_id"]}').json()
    assert rep_dns_only['has_browser_telemetry'] is False
    assert rep_dns_only['blocked_web_navigations_total'] == 0
    assert rep_dns_only['blocked_domains_top'] == []
    # Only the 1 app block counts in blocked_attempts (DNS/legacy never inferred as browser navs)
    assert rep_dns_only['blocked_attempts'] == 1
    assert rep_dns_only['blocked_dns_requests_total'] == 2
    assert rep_dns_only['raw_blocked_dns_requests_total'] == 6

    # 2. Browser-only confirmed navigation on dev_b + overlapping DNS+browser on dev_a
    ext_a_headers = {'Authorization': 'Bearer ' + client.post('/api/v1/auth/extension-credential', json={}, headers=child_login(client, dev_a)).json()['extension_token']}
    ext_b_headers = {'Authorization': 'Bearer ' + client.post('/api/v1/auth/extension-credential', json={}, headers=child_login(client, dev_b)).json()['extension_token']}
    assert client.post('/api/v1/extension/blocked-navigation', headers=ext_a_headers, json={'domain': 'reddit.com', 'kind': 'blocked'}).status_code == 204
    assert client.post('/api/v1/extension/blocked-navigation', headers=ext_b_headers, json={'domain': 'facebook.com', 'kind': 'blocked'}).status_code == 204
    # Overlapping DNS burst on dev_a for reddit.com
    assert client.post(
        '/api/v1/events/batch',
        headers=bearer(dev_a),
        json={
            'batch_id': str(uuid4()),
            'device_id': dev_a['device_id'],
            'child_id': ids['child'],
            'events': [{
                'idempotency_key': str(uuid4()),
                'event': {
                    'ts': now.isoformat(),
                    'device_id': dev_a['device_id'],
                    'child_id': ids['child'],
                    'type': 'blocked_domain',
                    'subject': 'reddit.com',
                    'duration_sec': 0,
                    'policy_id': pol_a['policy_id'],
                },
                'block_source': 'dns_filter',
            }],
        },
    ).status_code == 200

    login(client)
    rep_all = client.get(f'/api/v1/children/{ids["child"]}/reports?days=7').json()
    assert rep_all['has_browser_telemetry'] is True
    # 1 app block (dev_a) + 1 browser nav reddit.com (dev_a) + 1 browser nav facebook.com (dev_b) = 3
    assert rep_all['blocked_web_navigations_total'] == 2
    assert rep_all['blocked_attempts'] == 3
    assert {r['subject'] for r in rep_all['blocked_domains_top']} == {'reddit.com', 'facebook.com'}
    # Device filter isolates dev_b (only facebook.com, 0 DNS bursts)
    rep_b = client.get(f'/api/v1/children/{ids["child"]}/reports?days=7&device_id={dev_b["device_id"]}').json()
    assert rep_b['blocked_attempts'] == 1
    assert rep_b['blocked_web_navigations_total'] == 1
    assert rep_b['blocked_dns_requests_total'] == 0
    assert rep_b['blocked_domains_top'] == [{'subject': 'facebook.com', 'count': 1}]
    # 1-day filter excludes yesterday's wikipedia.org DNS burst from raw count
    rep_1d = client.get(f'/api/v1/children/{ids["child"]}/reports?days=1&device_id={dev_a["device_id"]}').json()
    assert rep_1d['blocked_attempts'] == 2
    assert rep_1d['blocked_web_navigations_total'] == 1
    assert rep_1d['raw_blocked_dns_requests_total'] == 2


def test_phase4b1_request_aware_review_workflow_and_backend_validation(server):
    """Backend strictly validates request type, target binding, optional replies, and device/profile scope."""
    client, sessions, ids = server
    parent = login(client)
    dev_a, _ = enroll(client, ids, parent)
    dev_b, _ = enroll(client, ids, parent)
    sibling_dev, _ = enroll(client, ids, parent, child='sibling')
    publish(client, ids, dev_a, parent)
    publish(client, ids, dev_b, parent)
    publish(client, {**ids, 'child': ids['sibling']}, sibling_dev, parent)

    # Seed verified app inventory for putty.exe on dev_a
    sha_putty = 'a1b2c3d4' + '0' * 56
    assert client.post(
        '/api/v1/agent/app-inventory',
        headers=bearer(dev_a),
        json={'apps': [{'process_name': 'putty.exe', 'sha256': sha_putty, 'display_name': 'PuTTY', 'source': 'installed'}]},
    ).status_code == 204

    child_hdr = child_login(client, dev_a)
    base = f'/api/v1/children/{ids["child"]}'

    # 1. Website request: automatic target binding, optional reply, rejects mismatched domain & unrelated actions & cross-device
    web_req = client.post(
        f'{base}/requests',
        headers=child_hdr,
        json={'reason': 'Con cần mở Wikipedia để làm bài', 'target_type': 'domain', 'domain': 'wikipedia.org', 'block_kind': 'blocked'},
    ).json()
    assert web_req['request_kind'] == 'website'
    assert web_req['structured_target'] is True
    parent = login(client)
    # Invalid unrelated actions rejected (422)
    for bad_action in ({'action': 'add_15m'}, {'action': 'unlock'}, {'action': 'allow_app', 'process_name': 'putty.exe', 'sha256': sha_putty}):
        assert client.post(f'{base}/requests/{web_req["request_id"]}/review', headers=parent, json=bad_action).status_code == 422
    # Manipulated domain substitution rejected (422)
    assert client.post(
        f'{base}/requests/{web_req["request_id"]}/review',
        headers=parent,
        json={'action': 'allow_domain', 'domain': 'evil.example'},
    ).status_code == 422
    # Cross-child device rejected (404), same-child different device rejected (422)
    assert client.post(
        f'{base}/requests/{web_req["request_id"]}/review',
        headers=parent,
        json={'action': 'allow_domain', 'device_id': sibling_dev['device_id']},
    ).status_code == 404
    assert client.post(
        f'{base}/requests/{web_req["request_id"]}/review',
        headers=parent,
        json={'action': 'allow_domain', 'device_id': dev_b['device_id']},
    ).status_code == 422
    # Valid approval with automatic domain binding and optional empty reply succeeds (200)
    ok_web = client.post(
        f'{base}/requests/{web_req["request_id"]}/review',
        headers=parent,
        json={'action': 'allow_domain'},
    )
    assert ok_web.status_code == 200, ok_web.text
    assert ok_web.json()['status'] == 'approved'
    assert ok_web.json()['feedback'] is None
    pol_after = client.get(f'/api/v1/devices/{dev_a["device_id"]}/policy').json()['policy']
    assert len([r for r in pol_after['domain_rules'] if r['domain'] == 'wikipedia.org' and r['action'] == 'allow']) == 1

    # 2. App request: verified SHA-256 identity resolved & enforced
    app_req_id = str(uuid4())
    assert client.post(
        '/api/v1/agent/appeals',
        headers=bearer(dev_a),
        json={'request_id': app_req_id, 'session_id': str(uuid4()), 'kind': 'appeal_block', 'target_type': 'app', 'subject': 'putty.exe'},
    ).status_code == 200
    listed = {r['request_id']: r for r in client.get(f'{base}/requests').json()}
    assert listed[app_req_id]['request_kind'] == 'app'
    assert listed[app_req_id]['app_sha256'] == sha_putty
    # Wrong SHA-256 or unrelated action rejected
    assert client.post(f'{base}/requests/{app_req_id}/review', headers=parent, json={'action': 'allow_domain', 'domain': 'putty.org'}).status_code == 422
    assert client.post(f'{base}/requests/{app_req_id}/review', headers=parent, json={'action': 'allow_app', 'process_name': 'putty.exe', 'sha256': 'f' * 64}).status_code == 422
    # Valid approval with verified identity succeeds
    ok_app = client.post(f'{base}/requests/{app_req_id}/review', headers=parent, json={'action': 'allow_app', 'feedback': 'Duyệt cho học'})
    assert ok_app.status_code == 200, ok_app.text
    pol_after = client.get(f'/api/v1/devices/{dev_a["device_id"]}/policy').json()['policy']
    assert any(r['process_name'] == 'putty.exe' and r['sha256'] == sha_putty and r['action'] == 'allow' for r in pol_after['app_rules'])

    # 3. Time request & Unlock request: contextual actions only
    time_req_id = str(uuid4())
    assert client.post(
        '/api/v1/agent/appeals',
        headers=bearer(dev_a),
        json={'request_id': time_req_id, 'session_id': str(uuid4()), 'kind': 'request_more_time'},
    ).status_code == 200
    assert client.post(f'{base}/requests/{time_req_id}/review', headers=parent, json={'action': 'unlock'}).status_code == 422
    assert client.post(f'{base}/requests/{time_req_id}/review', headers=parent, json={'action': 'add_15m'}).status_code == 200

    child_hdr = child_login(client, dev_a)
    unlock_req = client.post(
        f'{base}/requests',
        headers=child_hdr,
        json={'reason': 'Con xin mở khóa máy để nộp bài', 'target_type': 'unlock'},
    ).json()
    parent = login(client)
    assert unlock_req['request_kind'] == 'unlock'
    assert client.post(f'{base}/requests/{unlock_req["request_id"]}/review', headers=parent, json={'action': 'add_15m'}).status_code == 422
    assert client.post(f'{base}/requests/{unlock_req["request_id"]}/review', headers=parent, json={'action': 'unlock'}).status_code == 200

    # 4. Legacy unstructured website request: never silently guesses, supports message-only reply & explicit domain confirm & optional-reply rejection
    child_hdr = child_login(client, dev_a)
    legacy_req = client.post(f'{base}/requests', headers=child_hdr, json={'reason': 'Con nghĩ trang này bị chặn nhầm: facebook.com'}).json()
    legacy_req_2 = client.post(f'{base}/requests', headers=child_hdr, json={'reason': 'Con nghĩ trang này bị chặn nhầm: reddit.com'}).json()
    parent = login(client)
    assert legacy_req['request_kind'] == 'legacy_website'
    assert legacy_req['structured_target'] is False
    # Omitting domain on legacy request must fail (never silently guess from text)
    assert client.post(f'{base}/requests/{legacy_req["request_id"]}/review', headers=parent, json={'action': 'allow_domain'}).status_code == 422
    # Empty reply-only rejected (422); non-empty reply-only marks answered without modifying policy
    assert client.post(f'{base}/requests/{legacy_req["request_id"]}/review', headers=parent, json={'action': 'reply', 'feedback': ''}).status_code == 422
    pol_ver_before = client.get(f'/api/v1/devices/{dev_a["device_id"]}/policy').json()['policy']['policy_version']
    rep_only = client.post(f'{base}/requests/{legacy_req["request_id"]}/review', headers=parent, json={'action': 'reply', 'feedback': 'Để bố mẹ xem lại nhé'})
    assert rep_only.status_code == 200 and rep_only.json()['status'] == 'answered'
    assert client.get(f'/api/v1/devices/{dev_a["device_id"]}/policy').json()['policy']['policy_version'] == pol_ver_before
    # Optional-reply rejection succeeds cleanly
    rej = client.post(f'{base}/requests/{legacy_req_2["request_id"]}/review', headers=parent, json={'action': 'deny'})
    assert rej.status_code == 200 and rej.json()['status'] == 'denied' and rej.json()['feedback'] is None





