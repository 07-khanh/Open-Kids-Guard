"""Milestones 9–10: durable queues, trusted rollover and scoped attribution."""
import asyncio
import json
from pathlib import Path
from datetime import datetime, timedelta, timezone
from uuid import uuid4, uuid5, NAMESPACE_URL

import pytest

from agent.browser_timing import BrowserTiming
from agent.local_cache import LocalCache, QueuePressure
from agent.local_recovery import recover
from agent.service_cli import DevelopmentProtection
from agent.time_enforcer import TimeEnforcer, TimePolicy, SessionObservation
from agent.trusted_clock import TrustedClock
from shared.contracts.events import SecurityEvent, ClockTamperEvent, ActivityEvent
from shared.contracts.policy import sign_policy, Policy, DomainRule, DomainCategory
from shared.quota_period import advance
from test_agent_service import cache, setup_engine, command, enrolled_engine, NOW
from test_server_core import server, login, enroll, publish, bearer, policy_data


def test_thirty_day_retention_preserves_counters_and_critical_evidence(cache):
    cache.maintain(NOW)
    cache.put('counter', {'used_seconds': 1234})
    cache.put('usage', {'2026-11-30': 1234})
    cache.enqueue('activity', {'type': 'app_stop'})
    cache.enqueue('security', {'type': 'clock_rollback'})
    cache.enqueue('appeal', {'reason': 'private'})
    cache.enqueue('ack', {'status': 'applied'})
    cache.maintain(NOW + timedelta(days=30, seconds=-1))
    assert len(cache.rows('activity')) == len(cache.rows('security')) == 1
    cache.maintain(NOW + timedelta(days=30))
    assert not cache.rows('activity') and not cache.rows('security') and not cache.rows('appeal')
    assert cache.rows('ack')
    assert cache.get('counter')['used_seconds'] == 1234
    assert cache.get('usage')['2026-11-30'] == 1234
    assert cache.get('collection_gaps') == {'activity:retention': 1, 'security:retention': 1,
        'critical:clock_rollback:retention': 1, 'appeal:retention': 1}
    cache.maintain(NOW)  # wall/anchor rollback cannot restore records or renew ages
    assert not cache.rows('security')


def test_queue_capacity_reserves_critical_space_and_size_is_reclaimed(cache):
    assert cache.max_bytes == 100 * 1024 * 1024
    cache.max_bytes = 10000
    accepted = 0
    while True:
        try:
            cache.enqueue('activity', {'type': 'domain_query', 'subject': 'safe.example'})
            accepted += 1
        except QueuePressure:
            break
    assert accepted > 0
    critical = cache.enqueue('security', {'type': 'clock_rollback'})
    assert cache.rows('security')[0][0] == critical
    assert cache.get('collection_gaps')['activity:admission'] == 1
    assert cache.db.execute('SELECT bytes FROM queue_size').fetchone()[0] <= 10000
    cache.discard([critical] + [key for key, _ in cache.rows('activity')])
    assert cache.db.execute('SELECT bytes FROM queue_size').fetchone()[0] == 0


def test_queue_volume_sample(cache):
    event = ActivityEvent(ts=NOW, device_id=uuid4(), child_id=uuid4(), type='domain_query',
        subject='safe.example', duration_sec=1, policy_id=uuid4())
    cache.maintain(NOW)
    for _ in range(1000):
        cache.activity(event)
    charged = cache.db.execute('SELECT bytes FROM queue_size').fetchone()[0]
    sealed = cache.db.execute('SELECT sum(length(value)) FROM outbox').fetchone()[0]
    assert sealed < charged < 1000 * 1500
    print(f'Queue sizing: 1000 F3 intervals: sealed={sealed}, charged={charged}; '
          f'30 days at 1 interval/sec={charged * 2592} bytes; '
          f'ordinary capacity={int(cache.max_bytes * .9) // (charged // 1000)} intervals')


def test_full_collection_queue_cannot_drop_command_receipts(cache):
    engine, _, _, _ = setup_engine(cache)
    cache.max_bytes = 1
    async def exercise():
        value = command(engine, 'unlock')
        ack = await engine.commands.apply(value)
        cache.enqueue('ack', ack.model_dump(mode='json'), ack.command_id)
        assert cache.rows('ack')[0][1]['status'] == 'applied'
        assert cache.get('command:' + str(ack.command_id))['ack']['status'] == 'applied'
        cache.discard([ack.command_id])
        assert not cache.rows('ack')
    asyncio.run(exercise())


def test_retention_clock_survives_cache_restart(cache):
    cache.maintain(NOW)
    cache.enqueue('security', {'type': 'enforcement_fault'})
    directory = Path(cache.db.execute('PRAGMA database_list').fetchone()[2]).parent
    other = LocalCache(directory, DevelopmentProtection(directory))
    try:
        other.maintain(NOW + timedelta(days=30))
        assert not other.rows('security')
        assert other.get('collection_gaps')['critical:enforcement_fault:retention'] == 1
    finally:
        other.close()


def test_security_upload_retry_conflict_binding_and_retention(server, cache, monkeypatch):
    from app import core_models as m
    from app.services import core
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    envelope = publish(client, ids, tokens, parent)
    engine = enrolled_engine(cache, client, ids, tokens, envelope)
    instant = core.stamp()
    event = ClockTamperEvent(security_event_id=uuid4(), ts=instant,
        device_id=tokens['device_id'], child_id=ids['child'], policy_id=envelope['policy']['policy_id'],
        type='clock_rollback', reason_code='clock_rollback', previous_wall_time=instant,
        observed_wall_time=instant-timedelta(hours=3), elapsed_monotonic_sec=1).model_dump(mode='json')
    cache.enqueue('security', event, event['security_event_id'])
    payload = {'events': [event]}
    path = '/api/v1/security/batch'
    assert client.post(path, headers=bearer(tokens), json=payload).status_code == 200
    asyncio.run(engine.upload())  # server already accepted; lost receipt is safe
    assert not cache.rows('security')
    with sessions() as db:
        row = db.get(m.SecurityRecord, event['security_event_id'])
        assert db.query(m.SecurityRecord).count() == 1
        assert 'previous_wall_time' in row.document
        assert db.query(m.Activity).count() == 0
    conflict = {**event, 'elapsed_monotonic_sec': 2}
    assert client.post(path, headers=bearer(tokens), json={'events': [conflict]}).status_code == 409
    foreign = {**event, 'security_event_id': str(uuid4()), 'child_id': ids['sibling']}
    assert client.post(path, headers=bearer(tokens), json={'events': [foreign]}).status_code == 403
    assert client.post(path, headers=bearer(tokens), json={'events': [event, event]}).status_code == 422
    monkeypatch.setattr(core, 'stamp', lambda: instant+timedelta(days=30))
    assert client.post(path, headers=bearer(tokens), json=payload).status_code == 422


def test_collection_gap_upload_is_cumulative_and_deduplicated(server, cache):
    from app import core_models as m
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    engine = enrolled_engine(cache, client, ids, tokens, publish(client, ids, tokens, parent))
    cache.put('collection_gaps', {'security:retention': 3, 'critical:clock_rollback:retention': 2})
    asyncio.run(engine.upload())
    asyncio.run(engine.upload())
    with sessions() as db:
        value = json.loads(db.get(m.CollectionHealth, tokens['device_id']).document)
        assert value == cache.get('collection_gaps')


@pytest.mark.parametrize('fresh_policy', [False, True])
def test_local_parent_recovery_preserves_consumption_and_never_renews_expired_policy(cache, fresh_policy):
    engine, elapsed, _, key = setup_engine(cache)
    engine.counter.state.used_seconds = 1234
    cache.put('counter', engine.counter.state.dump())
    instant = NOW + timedelta(days=8)
    rebooted = TrustedClock(cache, elapsed=lambda: 10, boot_id='recovery-boot')
    assert rebooted.uncertain
    request = {'trusted_time': instant.isoformat()}
    if fresh_policy:
        policy = engine.policy.model_copy(update={'policy_id': uuid4(), 'policy_version': 2,
            'issued_at': instant, 'expires_at': instant + timedelta(days=7)})
        request['policy'] = sign_policy(policy, key).model_dump(mode='json')
    recover(cache, rebooted, {'identity': engine.identity}, {'lab': key.public_key()}, request)
    assert not rebooted.uncertain
    assert cache.get('counter')['used_seconds'] == 1234
    assert cache.get('local_recovery_boot') == 'recovery-boot'
    assert rebooted.expired(Policy.model_validate(
        cache.get('policy')['policy'])) is not fresh_policy
    assert cache.rows('security')[0][1]['type'] == 'local_recovery'
    with pytest.raises(ValueError, match='backwards'):
        recover(cache, rebooted, {'identity': engine.identity}, {'lab': key.public_key()},
                {'trusted_time': NOW.isoformat()})


def test_recovery_rejects_tampering_and_policy_rollback(cache):
    engine, elapsed, _, key = setup_engine(cache)
    cache.put('counter', engine.counter.state.dump())
    request = {'trusted_time': NOW.isoformat(), 'policy': cache.get('policy')}
    request['policy']['policy']['weekly_schedule'] = '0'*336
    with pytest.raises(ValueError):
        recover(cache, engine.clock, {'identity': engine.identity}, {'lab': key.public_key()}, request)
    assert cache.get('counter')['used_seconds'] == 0
    assert cache.get('local_recovery_boot') is None


@pytest.mark.parametrize('instants,allowed', [
    (['2026-11-01T05:45:00+00:00', '2026-11-01T06:45:00+00:00'], [True, True]),
    (['2026-03-08T06:59:59+00:00', '2026-03-08T07:00:00+00:00'], [True, False]),
])
def test_dst_repeated_and_skipped_slots_and_period_ids(server, monkeypatch, instants, allowed):
    from app.services import core
    client, sessions, ids = server
    # Sunday 01:30 allowed; missing 02:00–03:00 never occurs in spring.
    bits = ['0'] * 336
    bits[6*48+3] = '1'
    policy = TimePolicy(5400, 5400, ''.join(bits), 'America/New_York')
    periods = []
    for text, is_allowed in zip(instants, allowed):
        instant = datetime.fromisoformat(text)
        counter = TimeEnforcer.provision(policy, instant, monotonic=0, observation=SessionObservation(True, 0))
        result = counter.tick(monotonic=0, wall_time=instant, observation=SessionObservation(True, 0))
        assert (result.lock_reason is None) == is_allowed
        monkeypatch.setattr(core, 'stamp', lambda: instant)
        with sessions.begin() as db:
            period, day = core.quota_period(ids['child'], policy.timezone, db)
        assert period == str(uuid5(NAMESPACE_URL, f"mmt-quota:{ids['child']}:{counter.state.period}"))
        assert day.isoformat() == counter.state.period
        periods.append(period)
    assert len(set(periods)) == 1


@pytest.mark.parametrize('new_zone', ['Pacific/Kiritimati', 'America/Los_Angeles'])
def test_prospective_timezone_change_preserves_day_usage_and_server_period(server, monkeypatch, new_zone):
    from app.services import core
    from agent.time_enforcer import CounterState
    client, sessions, ids = server
    instant = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)
    policy = TimePolicy(5400, 5400, '1'*336, 'UTC')
    counter = TimeEnforcer.provision(policy, instant, monotonic=0, observation=SessionObservation(True, 0))
    counter.state.used_seconds = 1234
    monkeypatch.setattr(core, 'stamp', lambda: instant)
    with sessions.begin() as db:
        original, _ = core.quota_period(ids['child'], 'UTC', db)
    counter.policy = TimePolicy(5400, 5400, '1'*336, new_zone)
    # Reload persists the old reset boundary and cannot renew a quota.
    saved = CounterState.restore(counter.state.dump())
    saved.rollover_trusted = True
    counter = TimeEnforcer(counter.policy, saved, monotonic=0, observation=SessionObservation(True, 0))
    counter.tick(monotonic=1, wall_time=instant+timedelta(seconds=1), observation=SessionObservation(True, 0))
    assert counter.state.used_seconds == 1235 and counter.state.period == '2026-11-30'
    with sessions.begin() as db:
        assert core.quota_period(ids['child'], new_zone, db)[0] == original
    boundary = datetime(2026, 12, 1, tzinfo=timezone.utc)
    counter.reconcile_time(boundary)
    counter.tick(monotonic=1, wall_time=boundary, observation=SessionObservation(True, 0))
    monkeypatch.setattr(core, 'stamp', lambda: boundary)
    with sessions.begin() as db:
        period, day = core.quota_period(ids['child'], new_zone, db)
    assert day.isoformat() == counter.state.period
    assert period == str(uuid5(NAMESPACE_URL, f"mmt-quota:{ids['child']}:{counter.state.period}"))
    assert counter.state.used_seconds == (0 if new_zone == 'Pacific/Kiritimati' else 1235)


def test_reconnect_after_timezone_change_reconciles_old_usage_before_new_period(server, cache, monkeypatch):
    from app.services import core
    from app import core_models as m
    from agent.local_cache import SQLiteCounterStore
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    envelope = publish(client, ids, tokens, parent)
    engine = enrolled_engine(cache, client, ids, tokens, envelope)
    engine.counter.state.used_seconds = 123
    old_period = str(engine.period_id())
    SQLiteCounterStore(cache).save(engine.counter.state)
    instant = core.stamp()+timedelta(days=2)
    monkeypatch.setattr(core, 'stamp', lambda: instant)
    value = policy_data(ids, tokens, 2)
    value.update(timezone='America/Los_Angeles', issued_at=instant.isoformat(),
                 expires_at=(instant+timedelta(days=7)).isoformat())
    assert client.put(f"/api/v1/devices/{tokens['device_id']}/policy", headers=parent, json=value).status_code == 200
    asyncio.run(engine.cycle())
    assert engine.policy.timezone == 'America/Los_Angeles'
    assert engine.online and str(engine.period_id()) != old_period
    assert engine.counter.state.used_seconds == 0
    with sessions() as db:
        assert db.get(m.HeartbeatUsage, (tokens['device_id'], old_period)).used_seconds == 123
        assert db.get(m.HeartbeatUsage, (tokens['device_id'], str(engine.period_id()))).used_seconds == 0


def test_authenticated_domain_pulses_are_device_scoped_minimized_and_revocable(server, monkeypatch):
    from test_pin_extension import extension
    from app.services import core_auth as auth
    client, sessions, ids = server
    parent = login(client)
    first, _ = enroll(client, ids, parent)
    second, _ = enroll(client, ids, parent)
    headers, _ = extension(client, first)
    path = '/api/v1/extension/pulse'
    assert client.post(path, headers=headers, json={'domain': 'news.example.org'}).status_code == 204
    assert client.get('/api/v1/agent/browser-domain', headers=bearer(first)).json() == {'domain': 'news.example.org'}
    assert client.get('/api/v1/agent/browser-domain', headers=bearer(second)).json() == {'domain': None}
    assert client.get('/api/v1/agent/browser-domain?browser=msedge.exe', headers=bearer(first)).json() == {'domain': None}
    for bad in ({'domain': 'https://private.example/path'}, {'domain': 'example.org', 'duration_sec': 50},
                {'domain': 'example.org', 'device_id': second['device_id']}):
        assert client.post(path, headers=headers, json=bad).status_code == 422
    assert client.get('/api/v1/agent/browser-domain', headers=headers).status_code == 401
    assert client.post(path, headers=bearer(first), json={'domain': 'example.org'}).status_code == 401
    instant = auth.now()
    monkeypatch.setattr(auth, 'now', lambda: instant+11)
    assert client.get('/api/v1/agent/browser-domain', headers=bearer(first)).json() == {'domain': None}


@pytest.mark.parametrize('host,registrable,category', [
    ('video.example.org', 'example.org', 'unclassified'),
    ('video.pbskids.org', 'pbskids.org', 'entertainment'),
    ('kids.nationalgeographic.com', 'nationalgeographic.com', 'education'),
])
def test_extension_pulse_to_service_sync_to_attributed_f3_upload(server, cache, host, registrable, category):
    from test_pin_extension import extension
    from test_agent_enforcement import worker, MONDAY
    from agent.local_cache import SQLiteCounterStore
    from agent.enforcement_worker import EnforcementWorker
    from types import SimpleNamespace
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    policy = publish(client, ids, tokens, parent)
    engine = enrolled_engine(cache, client, ids, tokens, policy)
    headers, _ = extension(client, tokens)
    client.cookies.clear()
    assert client.post('/api/v1/extension/pulse', headers=headers,
        json={'domain': host, 'browser': 'chrome.exe'}).status_code == 204
    engine.bridge.foreground_app = 'chrome.exe'
    engine.browser_timing = BrowserTiming(cache)
    asyncio.run(engine.poll_browser())
    assert engine.browser_timing.active('chrome.exe') == host
    assert engine.browser_timing.active('msedge.exe') is None
    engine.counter = TimeEnforcer(engine.counter.policy, engine.counter.state, monotonic=0,
        observation=SessionObservation(True, 0))
    tray = SimpleNamespace(visible=lambda: True, notice=lambda _: None)
    instance = EnforcementWorker(policy=engine.policy, counter=engine.counter, store=SQLiteCounterStore(cache),
        session=SimpleNamespace(observe=lambda: SessionObservation(True, 0), lock=lambda: None),
        processes=lambda: [], activity_sink=cache.activity, security_sink=lambda _: None,
        tray=tray, foreground=lambda: engine.bridge.foreground_app)
    instance.browser_timing = engine.browser_timing
    instance.domain_activity_sink = lambda event, category: cache.enqueue('activity', {
        'event': event.model_dump(mode='json'), 'attribution_category': category.value})
    for second in range(1, 4):
        instance.step(monotonic=second, wall_time=engine.clock.now()+timedelta(seconds=second), scan_apps=False)
    instance.flush()
    assert engine.counter.state.used_seconds == 3
    assert len(cache.rows('activity')) == 1  # Coalesced into one F3 interval instead of 3
    assert sum(row['event']['duration_sec'] for _, row in cache.rows('activity')) == 3
    assert all(row['event']['subject'] == registrable for _, row in cache.rows('activity'))
    asyncio.run(engine.upload())
    reports = client.get('/api/v1/agent/transparency/events', headers=bearer(tokens)).json()
    assert sum(row['duration_sec'] for row in reports) == 3
    assert {row['type'] for row in reports} == {'domain_query'}
    assert engine.counter.state.used_seconds == 3
    assert engine.browser_timing.used(engine.counter.state.period, DomainCategory(category), None) == 3
    # Persisted local counters, rather than query counts or child duration
    # claims, enforce category allowances even after the timing object restarts.
    from agent.domain_filter import DomainFilter
    restarted = BrowserTiming(cache)
    limited = engine.policy.model_copy(update={'category_rules': tuple(
        rule.model_copy(update={'daily_limit_seconds': 2}) if rule.category.value == category else rule
        for rule in engine.policy.category_rules)})
    filtering = DomainFilter(limited, school_portals=limited.nt6_allowlist.school_portals,
        used_seconds=lambda cat, domain: restarted.used(engine.counter.state.period, cat, domain))
    assert filtering.decision(host).blocked
    login(client)
    report = client.get(f'/api/v1/children/{ids["child"]}/reports').json()
    assert report['top_domains'] == [{'subject': registrable, 'duration_sec': 3}]
    assert report['category_seconds'][category] == 3


def test_queue_pressure_warns_visibly_and_keeps_quota_enforcement(cache):
    from agent.service_runtime import AgentService
    from agent.local_cache import SQLiteCounterStore
    from types import SimpleNamespace
    engine, elapsed, _, key = setup_engine(cache)
    cache.put('counter', engine.counter.state.dump())
    service = AgentService(cache=cache, clock=engine.clock, transport=None,
        identity=engine.identity, keys={'lab': key.public_key()}, bridge=engine.bridge,
        processes=lambda: [], dns_upstream=None, dns_port=0)
    service.bridge.visible = lambda: True
    notices = []
    service.bridge.notice = notices.append
    service.bridge.observe = lambda: SessionObservation(True, 0)
    cache.max_bytes = 1
    service.collect('activity', {'type': 'app_stop'})
    assert cache.get('queue_pressure')
    service.counter.state.used_seconds = 1200
    SQLiteCounterStore(cache).save(service.counter.state)
    async def exercise():
        task = asyncio.create_task(service.supervise())
        for _ in range(100):
            if notices:
                break
            await asyncio.sleep(.001)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    asyncio.run(exercise())
    assert notices and '30' in notices[0].reason
    assert service.active() and cache.get('counter')['used_seconds'] == 1200


def test_idle_and_locked_browser_never_feed_domain_budgets(tmp_path, cache):
    from test_agent_enforcement import worker, MONDAY
    instance, events, _, _, _ = worker(tmp_path)
    instance.foreground = lambda: 'msedge.exe'
    instance.browser_timing = BrowserTiming(cache)
    instance.browser_timing.observe('video.example.org', 'msedge.exe')
    for observation in (SessionObservation(True, 301), SessionObservation(False, 0)):
        instance.session.observe = lambda: observation
        instance.step(monotonic=instance.counter._mono+1, wall_time=MONDAY, scan_apps=False)
    assert not cache.get('domain_usage')
    assert not any(e.type == 'domain_query' for e in events)


def test_domain_attribution_replaces_browser_and_drives_budget_without_overall_double_count(tmp_path, cache):
    from test_agent_enforcement import worker, MONDAY
    from agent.domain_filter import DomainFilter
    instance, events, _, _, _ = worker(tmp_path, quota=180)
    instance.foreground = lambda: 'chrome.exe'
    now = [0]
    timing = BrowserTiming(cache, monotonic=lambda: now[0])
    instance.browser_timing = timing
    timing.observe('video.example.org')
    from test_agent_service import signed_policy
    policy = signed_policy()[0].policy.model_copy(update={'domain_rules': (DomainRule(
        domain='example.org', category='entertainment', action='allow', daily_limit_seconds=2),)})
    instance.policy = policy
    filtering = DomainFilter(policy, school_portals=['school.example'],
        used_seconds=lambda category, domain: timing.used(instance.counter.state.period, category, domain))
    for second in range(1, 4):
        instance.step(monotonic=second, wall_time=MONDAY+timedelta(seconds=second), scan_apps=False)
    assert instance.counter.state.used_seconds == 3
    assert not any(e.subject == 'chrome.exe' for e in events)
    assert filtering.decision('video.example.org').blocked
    assert timing.used(instance.counter.state.period, DomainCategory.ENTERTAINMENT, None) == 3
    # Stale/absent extension flushes domain interval and falls back to executable attribution; overall time continues.
    now[0] = 4
    for second in range(4, 6):
        instance.step(monotonic=second, wall_time=MONDAY+timedelta(seconds=second), scan_apps=False)
    instance.flush()
    assert instance.counter.state.used_seconds == 5
    assert sum(e.duration_sec for e in events if e.type == 'domain_query') == 3
    assert sum(e.duration_sec for e in events if e.type == 'app_stop' and e.subject == 'chrome.exe') == 2
    assert sum(e.duration_sec for e in events) == 5
    assert timing.used('2099-01-01', DomainCategory.ENTERTAINMENT, None) == 0


def test_schedule_exception_api_expiry_audit_scope_and_idempotent_delivery(server, cache):
    from app import core_models as m
    client, sessions, ids = server
    parent = login(client)
    tokens, _ = enroll(client, ids, parent)
    envelope = publish(client, ids, tokens, parent)
    engine = enrolled_engine(cache, client, ids, tokens, envelope)
    path = f"/api/v1/devices/{tokens['device_id']}/commands"
    assert client.post(path, headers=parent, json={'action': 'schedule_exception'}).status_code == 422
    for instant in (engine.clock.now()-timedelta(seconds=1), engine.clock.now()+timedelta(days=8)):
        assert client.post(path, headers=parent, json={'action': 'schedule_exception', 'expires_at': instant.isoformat()}).status_code == 422
    until = engine.clock.now()+timedelta(minutes=10)
    response = client.post(path, headers=parent, json={'action': 'schedule_exception', 'expires_at': until.isoformat()})
    assert response.status_code == 200, response.text
    value = response.json()
    async def exercise():
        first = await engine.commands.apply(value)
        assert first.status == 'applied'
        assert await engine.commands.apply(value) == first
    asyncio.run(exercise())
    assert engine.schedule_allowed()
    assert not cache.get('command_state')['manual_lock'] and not cache.get('command_state')['grants']
    engine.counter.policy = TimePolicy(5400, 5400, '0'*336)
    engine.counter.schedule_override = engine.schedule_allowed
    result = engine.counter.tick(monotonic=engine.counter._mono, wall_time=engine.clock.now(), observation=SessionObservation(True, 0))
    assert result.lock_reason is None
    engine.counter.state.used_seconds = 5400
    assert engine.counter.tick(monotonic=engine.counter._mono, wall_time=engine.clock.now(), observation=SessionObservation(True, 0)).lock_reason == 'quota'
    engine.clock.reconcile(until)
    assert not engine.schedule_allowed()
    assert engine.counter.tick(monotonic=engine.counter._mono, wall_time=until, observation=SessionObservation(True, 0)).lock_reason == 'schedule'
    with sessions() as db:
        assert db.query(m.QuotaGrant).count() == 0
        rows = [json.loads(row.document) for row in db.query(m.AuditRecord)]
        assert any(row['after'] and row['after'].get('schedule_expires_at') for row in rows)


def test_schedule_exception_restart_stale_order_and_manual_lock_independence(cache):
    from agent.sync_engine import CommandProcessor
    engine, elapsed, _, _ = setup_engine(cache)
    engine.commands.visible = lambda: True
    async def exercise():
        await engine.commands.apply(command(engine, 'lock_now'))
        later = command(engine, 'schedule_exception', 10)
        later['expires_at'] = (NOW + timedelta(seconds=60)).isoformat()
        await engine.commands.apply(later)
        stale = command(engine, 'schedule_exception', 5)
        await engine.commands.apply(stale)
        assert cache.get('command_state')['manual_lock']
        assert cache.get('command_state')['schedule_until'] == later['expires_at']
        processor = CommandProcessor(cache, engine.clock, device_id=engine.identity['device_id'],
            child_id=engine.identity['child_id'], period_id=engine.period_id,
            changed=engine.commands.changed, visible=lambda: True)
        await processor.apply(later)
        assert engine.schedule_allowed()
        await processor.apply(command(engine, 'unlock', 11))
        assert not cache.get('command_state')['manual_lock'] and engine.schedule_allowed()
        elapsed[0] = 60
        assert not engine.schedule_allowed()
    asyncio.run(exercise())


def test_single_conflict_event_quarantines_without_head_of_line_blocking_uploads_or_appeals(cache):
    """F-P1-12 regression: a single server 'conflict' receipt must quarantine that row with
    durable local evidence and allow subsequent activity batches and child appeals to upload."""
    from shared.contracts.events import ActivityEvent

    engine, _, _, _ = setup_engine(cache)
    ev1 = ActivityEvent(
        ts=NOW, device_id=engine.identity['device_id'], child_id=engine.identity['child_id'],
        type='app_stop', subject='calc.exe', duration_sec=5, policy_id=engine.policy.policy_id,
    )
    ev2 = ActivityEvent(
        ts=NOW + timedelta(seconds=5), device_id=engine.identity['device_id'], child_id=engine.identity['child_id'],
        type='app_stop', subject='notepad.exe', duration_sec=7, policy_id=engine.policy.policy_id,
    )
    k1 = cache.activity(ev1)
    k2 = cache.activity(ev2)
    cache.enqueue('appeal', {'kind': 'extra_time', 'subject': '15m', 'reason': 'homework'})

    uploaded_appeals = []

    async def fake_request(method, path, body=None):
        if path == 'events/batch':
            receipts = []
            for item in body['events']:
                status = 'conflict' if item['idempotency_key'] == k1 else 'accepted'
                receipts.append({'idempotency_key': item['idempotency_key'], 'status': status})
            return {'batch_id': body['batch_id'], 'receipts': receipts}
        if path == 'agent/appeals':
            uploaded_appeals.append(body)
            return {'ok': True}
        return {}

    engine.request = fake_request
    uploaded = asyncio.run(engine.upload())
    assert uploaded is True
    assert cache.rows('activity') == [], 'Conflicted row must not remain stuck in active outbox'
    assert cache.rows('appeal') == [], 'Child appeal must not be head-of-line blocked by a conflicted activity row'
    assert len(uploaded_appeals) == 1
    quarantined = cache.get('quarantined_events') or {}
    assert quarantined.get('activity:conflict', 0) == 1

