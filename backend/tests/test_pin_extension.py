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
    first_policy = None
    for tokens in (first, second):
        policy = publish(client, ids, tokens, parent)['policy']
        if tokens is first:
            first_policy = policy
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
    assert rows[0].get('delivery_id')

    # Phase 4B.4: ?source=browser_navigation returns ONLY confirmed browser blocks (never DNS bursts or blocked_app).
    dns_batch = client.post('/api/v1/events/batch', headers=bearer(first), json={
        'batch_id': str(uuid4()), 'device_id': first['device_id'], 'child_id': ids['child'],
        'events': [
            {'idempotency_key': str(uuid4()), 'block_source': 'dns_filter', 'event': dict(
                ts=service.stamp().isoformat(), device_id=first['device_id'], child_id=ids['child'],
                type='blocked_domain', subject='dns-noise.example', duration_sec=0, policy_id=first_policy['policy_id'])},
            {'idempotency_key': str(uuid4()), 'event': dict(
                ts=service.stamp().isoformat(), device_id=first['device_id'], child_id=ids['child'],
                type='blocked_app', subject='putty.exe', duration_sec=0, policy_id=first_policy['policy_id'])},
        ],
    })
    assert dns_batch.status_code == 200, dns_batch.text
    nav_res = client.post('/api/v1/extension/blocked-navigation', headers=headers,
                          json={'domain': 'reddit.com', 'kind': 'blocked'})
    assert nav_res.status_code == 204
    nav_rows = client.get('/api/v1/extension/notices?source=browser_navigation', headers=headers).json()
    assert len(nav_rows) == 1
    assert nav_rows[0]['subject'] == 'reddit.com'
    assert nav_rows[0]['source'] == 'browser_navigation'
    assert nav_rows[0]['device_id'] == first['device_id']
    assert nav_rows[0].get('delivery_id')


def test_extension_policy_scope_headers_budget_and_cross_language_parity(server, monkeypatch):
    from datetime import datetime, timezone
    import json
    from pathlib import Path
    import shutil
    import subprocess
    from agent.domain_filter import DomainFilter
    from app.services import core as service
    from shared.contracts.policy import DomainCategory, SignedPolicyEnvelope
    from test_server_core import policy_data

    # Fix server time to midday Asia/Ho_Chi_Minh so the 600s interval never straddles local midnight.
    midday_utc = datetime(2026, 12, 1, 5, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(service, 'stamp', lambda: midday_utc)
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    # Publish a policy with conflicting NT6 block, non-exempt 111.vn/vietsi.net blocks, parent block, subdomain allow, and entertainment budget.
    rules = [
        {'domain': 'tongdai111.vn', 'category': 'unclassified', 'action': 'block'},
        {'domain': '111.vn', 'category': 'unclassified', 'action': 'block'},
        {'domain': 'vietsi.net', 'category': 'unclassified', 'action': 'block'},
        {'domain': 'example.com', 'category': 'unclassified', 'action': 'block'},
        {'domain': 'ok.example.com', 'category': 'education', 'action': 'allow'},
        {'domain': 'video.example.org', 'category': 'entertainment', 'action': 'allow', 'daily_limit_seconds': 600},
    ]
    payload = policy_data(ids, tokens, 1)
    payload['issued_at'] = midday_utc.isoformat()
    payload['expires_at'] = (midday_utc.replace(day=8)).isoformat()
    payload['domain_rules'] = rules
    put_resp = client.put(f'/api/v1/devices/{tokens["device_id"]}/policy', json=payload, headers=parent)
    assert put_resp.status_code == 200, put_resp.text
    envelope = put_resp.json()
    policy = SignedPolicyEnvelope.model_validate(envelope).policy
    headers, _ = extension(client, tokens)
    client.cookies.clear()

    # Unauthorized callers cannot read /api/v1/extension/policy.
    assert client.get('/api/v1/extension/policy', headers=bearer(tokens)).status_code == 401
    assert client.get('/api/v1/extension/policy').status_code == 401

    resp = client.get('/api/v1/extension/policy', headers=headers)
    assert resp.status_code == 200, resp.text
    snapshot = resp.json()
    assert snapshot['device_id'] == tokens['device_id']
    assert snapshot['policy_version'] == 1
    assert snapshot['expires_at'].endswith('Z')
    assert resp.headers['x-mmt-policy-version'] == '1'
    assert resp.headers['x-mmt-policy-hash'] == snapshot['policy_hash']
    assert 'tongdai111.vn' in snapshot['exempt_domains']
    assert '111.vn' not in snapshot['exempt_domains']
    assert 'vietsi.net' not in snapshot['exempt_domains']
    assert 'school.example' in snapshot['exempt_domains']

    # Pulse returns 204 + policy headers and relays navigation_enforcing to agent/browser-domain headers.
    pulse = client.post('/api/v1/extension/pulse', headers=headers, json={
        'domain': 'news.example.org', 'browser': 'msedge.exe', 'navigation_enforcing': True, 'policy_version': 1,
    })
    assert pulse.status_code == 204
    assert pulse.headers['x-mmt-policy-version'] == '1'
    assert pulse.headers['x-mmt-policy-hash'] == snapshot['policy_hash']
    agent_view = client.get('/api/v1/agent/browser-domain?browser=msedge.exe', headers=bearer(tokens))
    assert agent_view.status_code == 200
    assert agent_view.json() == {'domain': 'news.example.org'}
    assert agent_view.headers['x-mmt-extension-enforcing'] == '1'
    assert agent_view.headers['x-mmt-extension-policy-version'] == '1'

    # Record 600s of video.example.org usage -> snapshot marks it expired and changes policy_hash.
    events = [{
        'idempotency_key': str(uuid4()),
        'event': {
            'ts': service.stamp().isoformat(),
            'device_id': tokens['device_id'],
            'child_id': ids['child'],
            'type': 'domain_query',
            'subject': 'video.example.org',
            'duration_sec': 600,
            'policy_id': str(policy.policy_id),
        },
        'attribution_category': 'entertainment',
    }]
    assert client.post('/api/v1/events/batch', headers=bearer(tokens), json={
        'batch_id': str(uuid4()), 'device_id': tokens['device_id'], 'child_id': ids['child'], 'events': events,
    }).status_code == 200
    after_budget = client.get('/api/v1/extension/policy', headers=headers).json()
    assert after_budget['policy_hash'] != snapshot['policy_hash']
    video_rule = next(r for r in after_budget['domain_rules'] if r['domain'] == 'video.example.org')
    assert video_rule['action'] == 'expired'

    # Cross-language parity: Python DomainFilter vs browser-extension/policy_eval.js on the exact same corpus.
    def used_seconds(category, domain):
        if domain == 'video.example.org':
            return 600.0
        if category == DomainCategory.ENTERTAINMENT:
            return 600.0
        return 0.0

    py_filter = DomainFilter(policy, school_portals=policy.nt6_allowlist.school_portals, used_seconds=used_seconds)
    corpus = [
        'tongdai111.vn', 'sub.tongdai111.vn', '111.vn', 'vietsi.net', 'school.example', 'portal.school.example',
        'example.com', 'www.example.com', 'sub.example.com', 'ok.example.com', 'deep.ok.example.com',
        'notexample.com', 'dns.google', 'sub.dns.google', 'video.example.org', 'sub.video.example.org',
        'roblox.com', 'www.roblox.com', 'khanacademy.org', 'fresh-unknown.example',
    ]
    eval_path = Path(__file__).resolve().parents[2] / 'browser-extension' / 'policy_eval.js'
    script = (
        f"const mod = require({json.dumps(str(eval_path))});"
        "const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));"
        "const out = {};"
        "for (const host of input.corpus) {"
        "  const d = mod.evaluateNavigationDecision('https://' + host + '/path?q=1', input.snapshot, {nowMs: Date.parse('2026-12-01T12:00:00Z')});"
        "  out[host] = {blocked: d.blocked, exempt: d.exempt};"
        "}"
        "process.stdout.write(JSON.stringify(out));"
    )
    node_exe = shutil.which('node')
    assert node_exe is not None, (
        'Missing test prerequisite: `node` (Node.js 20+) was not found on PATH. '
        'The Python DomainFilter <-> browser-extension/policy_eval.js parity test requires Node.js 20+. '
        'Install Node.js 20+ (e.g. `winget install OpenJS.NodeJS.LTS`), reopen the terminal, and rerun pytest.'
    )
    proc = subprocess.run(
        [node_exe, '-e', script],
        input=json.dumps({'snapshot': after_budget, 'corpus': corpus}),
        text=True, capture_output=True, check=True,
    )
    js_results = json.loads(proc.stdout)
    for host in corpus:
        py = py_filter.decision(host)
        assert js_results[host] == {'blocked': py.blocked, 'exempt': py.exempt}, (host, py, js_results[host])
    assert js_results['tongdai111.vn'] == {'blocked': False, 'exempt': True}
    assert js_results['sub.tongdai111.vn'] == {'blocked': False, 'exempt': True}
    assert js_results['111.vn'] == {'blocked': True, 'exempt': False}
    assert js_results['vietsi.net'] == {'blocked': True, 'exempt': False}


def test_enroll_endpoint_enforces_ip_rate_limit(server):
    client, _, _ = server
    for _ in range(20):
        resp = client.post('/api/v1/enroll', json={'code': 'AAAA2222', 'fingerprint': 'fp-test'})
        assert resp.status_code == 401
    assert client.post('/api/v1/enroll', json={'code': 'AAAA2222', 'fingerprint': 'fp-test'}).status_code == 429


def test_f3_unlock_request_emitted_once_zero_duration_and_excluded_from_usage(server):
    client, _, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)

    # Before any policy is published, a child appeal is recorded in v1_requests without fabricating an F3 policy_id.
    early_id = str(uuid4())
    appeal_before = {
        'request_id': early_id, 'session_id': str(uuid4()), 'kind': 'request_more_time',
    }
    assert client.post('/api/v1/agent/appeals', headers=bearer(tokens), json=appeal_before).status_code == 200
    assert client.get(f"/api/v1/children/{ids['child']}/events", headers=parent).json() == []

    # After policy v1 is published, both tray appeal (with retry) and web child request emit deduplicated unlock_request events.
    policy = publish(client, ids, tokens, parent)['policy']
    req_id = str(uuid4())
    appeal = {
        'request_id': req_id, 'session_id': str(uuid4()), 'kind': 'appeal_block',
        'target_type': 'domain', 'subject': 'sub.blocked.example',
    }
    assert client.post('/api/v1/agent/appeals', headers=bearer(tokens), json=appeal).status_code == 200
    assert client.post('/api/v1/agent/appeals', headers=bearer(tokens), json=appeal).status_code == 200

    # Child web dashboard request also emits one unlock_request event.
    child_res = child_login(client, tokens)
    assert child_res.status_code == 200
    csrf = {'X-CSRF-Token': child_res.json()['csrf_token']}
    assert client.post(f"/api/v1/children/{ids['child']}/requests", headers=csrf,
                       json={'reason': 'Xin thêm giờ cho bài tập'}).status_code == 201

    events = client.get(f"/api/v1/children/{ids['child']}/events", headers=login(client)).json()
    unlock_events = [e for e in events if e['type'] == 'unlock_request']
    assert len(unlock_events) == 2
    assert all(e['subject'] == 'mmt-agent.exe' and e['duration_sec'] == 0 and e['policy_id'] == policy['policy_id'] for e in unlock_events)

    # Zero contribution to report usage or blocked counts.
    rep = client.get(f"/api/v1/children/{ids['child']}/reports?days=1", headers=login(client)).json()
    assert rep['blocked_attempts'] == 0
    assert rep['daily'][0]['overall_seconds'] == 0
    assert rep['daily'][0]['domain_seconds'] == 0
    assert rep['daily'][0]['app_seconds'] == 0
