"""Phase 5A Step 1 regression tests:
- P5-P0-02: AppInventoryCollector thread safety, lock-free disk I/O, observed_names <= 16,
  immutable snapshots, and race-safe peek_if_changed / mark_uploaded.
- P5-P1-01: Authoritative heartbeat-owned online state, outbox_loop isolation, per-endpoint
  HTTP 422/409 semantics & encrypted quarantine, and heartbeat vs policy-sync separation.
- P5-P2-01: Local add_15m grant consistency across missing/stale snapshots, post-grant
  disconnect, server snapshot reconciliation (no double-counting), and period rollover.
- P5-P2-04: Bounded AccessDenied/OSError fault cooldown in AppEnforcer.scan().
"""
from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path
import threading
import time
from types import SimpleNamespace
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import httpx
import psutil
import pytest

from agent.app_enforcer import AppEnforcer, ExecutableHashes
from agent.app_inventory import AppInventoryCollector, MAX_INVENTORY_ITEMS, MAX_OBSERVED_NAMES
from agent.domain_filter import defaults_6_11
from agent.local_cache import LocalCache
from agent.loopback import CompanionBridge
from agent.service_platform import issue_session
from agent.sync_engine import SyncEngine
from agent.time_enforcer import SessionObservation, TimeEnforcer, TimePolicy
from agent.trusted_clock import TrustedClock
from backend.app.core_schemas import AppInventoryReport
from shared.contracts.commands import HeartbeatResponse, QuotaSnapshot
from shared.contracts.events import ActivityEvent, SecurityEvent
from shared.contracts.policy import Policy, SignedPolicyEnvelope, policy_signing_bytes


NOW = datetime(2026, 6, 15, 10, 0, tzinfo=timezone.utc)


class _NoopProtection:
    def protect(self, data: bytes) -> bytes:
        return data

    def unprotect(self, data: bytes) -> bytes:
        return data


def _make_cache(tmp_path: Path) -> LocalCache:
    return LocalCache(tmp_path / 'cache', _NoopProtection())


def _signed_policy(identity: dict, key: Ed25519PrivateKey, version: int = 1,
                   *, weekday_seconds: int = 3600, weekend_seconds: int = 7200) -> dict:
    policy = Policy(
        policy_id=uuid4(),
        policy_version=version,
        parent_id=identity['parent_id'],
        child_id=identity['child_id'],
        device_id=identity['device_id'],
        issued_at=NOW,
        expires_at=NOW + timedelta(days=7),
        key_id='sign-v1',
        timezone='Asia/Ho_Chi_Minh',
        daily_quotas={'weekday_seconds': weekday_seconds, 'weekend_seconds': weekend_seconds},
        weekly_schedule='1' * 336,
        category_rules=defaults_6_11(),
        safesearch=(
            {'provider': 'google', 'query_domains': ('www.google.com',), 'cname': 'forcesafesearch.google.com'},
            {'provider': 'bing', 'query_domains': ('www.bing.com',), 'cname': 'strict.bing.com'},
        ),
        nt6_allowlist={'school_portals': ('school.example',), 'hotline_domain': 'tongdai111.vn', 'os_emergency': True},
    )
    sig = base64.b64encode(key.sign(policy_signing_bytes(policy))).decode('ascii')
    return SignedPolicyEnvelope(signature=sig, policy=policy).model_dump(mode='json')


def _make_engine(tmp_path: Path, *, weekday_seconds: int = 3600, retry_seconds: float = 0.05,
                 heartbeat_seconds: float = 0.25, outbox_interval_seconds: float = 0.05):
    cache = _make_cache(tmp_path)
    key = Ed25519PrivateKey.generate()
    identity = {
        'parent_id': str(uuid4()),
        'child_id': str(uuid4()),
        'device_id': str(uuid4()),
    }
    clock = TrustedClock(cache, boot_id='boot-p5a1', elapsed=lambda: 0.0)
    clock.reconcile(NOW)
    counter = TimeEnforcer.provision(
        TimePolicy(weekday_seconds, 7200, '1' * 336, 'Asia/Ho_Chi_Minh'),
        NOW,
        monotonic=0.0,
        observation=SessionObservation(True, 0),
    )
    bridge = CompanionBridge(issue_session(1, 'S-1-5-21-1'), monotonic=lambda: 0.0)
    bridge.icon_visible = True
    bridge.last_seen = 0.0
    bridge.foreground_app = 'notepad.exe'
    cache.put('tokens', {'access_token': 'acc-1', 'refresh_token': 'ref-1'})
    diag: list[tuple[str, dict]] = []
    effects: list[tuple[str, str]] = []

    async def on_command(cmd, status):
        effects.append((cmd.action, status))

    engine = SyncEngine(
        cache=cache,
        clock=clock,
        transport=SimpleNamespace(),
        identity=identity,
        keys={'sign-v1': key.public_key()},
        counter=counter,
        bridge=bridge,
        on_policy=lambda _pol: None,
        on_command=on_command,
        diagnostic_log=lambda ev, **kw: diag.append((ev, kw)),
        retry_seconds=retry_seconds,
        heartbeat_seconds=heartbeat_seconds,
        fallback_heartbeat_seconds=heartbeat_seconds,
        outbox_interval_seconds=outbox_interval_seconds,
        urgent_flush_debounce_seconds=0.0,
    )
    env = _signed_policy(identity, key, version=1, weekday_seconds=weekday_seconds)
    engine.accept_policy(env)
    return engine, cache, key, identity, diag, effects


def _http_error(status_code: int, detail: str, method: str = 'POST', url: str = 'https://lan.local/api/v1/test') -> httpx.HTTPStatusError:
    req = httpx.Request(method, url)
    resp = httpx.Response(status_code, json={'detail': detail}, request=req)
    return httpx.HTTPStatusError(f'HTTP {status_code}', request=req, response=resp)


def _add_15m_command(engine: SyncEngine, sequence: int = 1, *, issued_at: datetime = NOW) -> dict:
    return {
        'command_id': str(uuid4()),
        'device_id': engine.identity['device_id'],
        'child_id': engine.identity['child_id'],
        'sequence': sequence,
        'action': 'add_15m',
        'issued_at': issued_at.isoformat(),
        'expires_at': (issued_at + timedelta(minutes=10)).isoformat(),
        'period_id': str(engine.period_id()),
    }


# ---------------------------------------------------------------------------
# P5-P0-02: AppInventoryCollector thread safety & contract enforcement
# ---------------------------------------------------------------------------


def test_p5_p0_02_observed_names_capped_to_backend_contract_and_immutable_snapshot():
    sha = 'a' * 64
    collector = AppInventoryCollector(installed_provider=lambda: [], pe_name_provider=lambda _: 'Demo App')
    names = [f'alias_{i:02d}.exe' for i in range(25)]
    collector.observe_running([(name, sha, None) for name in names])

    snap = collector.snapshot()
    assert len(snap) == 1
    item = snap[0]
    assert len(item['observed_names']) == MAX_OBSERVED_NAMES == 16
    assert item['process_name'] in item['observed_names']

    # Validate directly against real backend Pydantic schema (max_length=16).
    report = AppInventoryReport.model_validate({'apps': snap})
    assert len(report.apps) == 1
    assert len(report.apps[0].observed_names) <= 16

    # Mutating returned snapshot must NOT affect internal collector state.
    snap[0]['display_name'] = 'MUTATED'
    snap[0]['observed_names'].append('injected.exe')
    snap2 = collector.snapshot()
    assert snap2[0]['display_name'] != 'MUTATED'
    assert 'injected.exe' not in snap2[0]['observed_names']


def test_p5_p0_02_peek_upload_mark_uploaded_preserves_concurrent_updates():
    sha1 = '1' * 64
    sha2 = '2' * 64
    collector = AppInventoryCollector(installed_provider=lambda: [], pe_name_provider=lambda _: None)
    collector.observe_running([('app_one.exe', sha1, None)])

    pending1 = collector.peek_if_changed()
    assert pending1 is not None
    items1, sig1 = pending1
    assert [i['sha256'] for i in items1] == [sha1]

    # Concurrent update arrives while upload of sig1 is in flight.
    collector.observe_running([('app_two.exe', sha2, None)])

    # Upload of sig1 completes and calls mark_uploaded(sig1).
    collector.mark_uploaded(sig1)

    # Concurrent update MUST NOT be lost.
    pending2 = collector.peek_if_changed()
    assert pending2 is not None
    items2, sig2 = pending2
    assert {i['sha256'] for i in items2} == {sha1, sha2}

    collector.mark_uploaded(sig2)
    assert collector.peek_if_changed() is None


def test_p5_p0_02_lock_not_held_during_slow_disk_and_pe_probes(tmp_path):
    bin_path = tmp_path / 'sample.exe'
    bin_path.write_bytes(b'MZ-demo-binary')
    scan_entered = threading.Event()
    release_scan = threading.Event()

    def slow_installed_provider():
        scan_entered.set()
        release_scan.wait(timeout=3.0)
        return [('sample.exe', 'Sample App', bin_path)]

    collector = AppInventoryCollector(
        installed_provider=slow_installed_provider,
        pe_name_provider=lambda _: None,
    )
    collector.observe_running([('known.exe', 'b' * 64, None)])

    scan_thread = threading.Thread(target=lambda: collector.scan_installed(force=True))
    scan_thread.start()
    assert scan_entered.wait(timeout=2.0)

    try:
        # Both snapshot() and observe_running() must complete promptly without blocking on disk scan.
        t0 = time.monotonic()
        snap = collector.snapshot()
        collector.observe_running([('known.exe', 'b' * 64, None)])
        elapsed = time.monotonic() - t0
        assert len(snap) == 1
        assert elapsed < 0.5
    finally:
        release_scan.set()
        scan_thread.join(timeout=3.0)
    assert not scan_thread.is_alive()
    assert len(collector.snapshot()) == 2


def test_p5_p0_02_multithreaded_stress_no_runtime_error(tmp_path):
    files = []
    for idx in range(12):
        p = tmp_path / f'tool_{idx}.exe'
        p.write_bytes(f'binary-content-{idx}'.encode())
        files.append((f'tool_{idx}.exe', f'Tool {idx}', p))

    shared_hashes = ExecutableHashes()
    collector = AppInventoryCollector(
        hashes=shared_hashes,
        installed_provider=lambda: files,
        pe_name_provider=lambda p: f'PE {p.stem}',
        scan_interval_seconds=0.0,
    )
    errors: list[BaseException] = []
    stop = threading.Event()

    def writer_running():
        try:
            for step in range(250):
                batch = [
                    (f'proc_{(step + j) % 240}.exe', f'{(step + j) % 240:064x}', str(files[j % len(files)][2]))
                    for j in range(5)
                ]
                collector.observe_running(batch)
        except BaseException as exc:
            errors.append(exc)

    def writer_installed():
        try:
            for _ in range(80):
                collector.scan_installed(force=True)
        except BaseException as exc:
            errors.append(exc)

    def reader_uploader():
        try:
            while not stop.is_set():
                snap = collector.snapshot()
                assert len(snap) <= MAX_INVENTORY_ITEMS
                for entry in snap:
                    assert len(entry['observed_names']) <= MAX_OBSERVED_NAMES
                pending = collector.peek_if_changed()
                if pending is not None:
                    _, sig = pending
                    collector.mark_uploaded(sig)
        except BaseException as exc:
            errors.append(exc)

    threads = [
        threading.Thread(target=writer_running),
        threading.Thread(target=writer_running),
        threading.Thread(target=writer_installed),
        threading.Thread(target=reader_uploader),
    ]
    for t in threads:
        t.start()
    for t in threads[:3]:
        t.join(timeout=15.0)
    stop.set()
    threads[3].join(timeout=5.0)

    assert not errors, f'Concurrent access errors: {errors!r}'
    final_snap = collector.snapshot()
    assert len(final_snap) <= MAX_INVENTORY_ITEMS
    AppInventoryReport.model_validate({'apps': final_snap})


# ---------------------------------------------------------------------------
# P5-P1-01: Online/offline state consistency & per-endpoint 422/409 handling
# ---------------------------------------------------------------------------


def test_p5_p1_01_heartbeat_ok_outbox_422_keeps_online_quarantines_and_drains_queue(tmp_path):
    engine, cache, _key, identity, diag, _ = _make_engine(tmp_path)
    pol_id = engine.policy.policy_id
    bad_pol_id = uuid4()

    # 1. Enqueue 1 bad (422) + 1 good activity event.
    bad_act = ActivityEvent(
        ts=NOW, device_id=identity['device_id'], child_id=identity['child_id'],
        type='app_stop', subject='old.exe', duration_sec=10, policy_id=bad_pol_id,
    )
    good_act = ActivityEvent(
        ts=NOW, device_id=identity['device_id'], child_id=identity['child_id'],
        type='app_stop', subject='good.exe', duration_sec=20, policy_id=pol_id,
    )
    bad_act_id = cache.activity(bad_act)
    good_act_id = cache.activity(good_act)

    # 2. Enqueue 1 expired (422) + 1 valid security event.
    bad_sec = SecurityEvent(
        security_event_id=uuid4(), ts=NOW - timedelta(days=35),
        device_id=identity['device_id'], child_id=identity['child_id'],
        policy_id=pol_id, type='clock_rollback', reason_code='old',
    )
    good_sec = SecurityEvent(
        security_event_id=uuid4(), ts=NOW,
        device_id=identity['device_id'], child_id=identity['child_id'],
        policy_id=pol_id, type='clock_rollback', reason_code='fresh',
    )
    cache.enqueue('security', bad_sec.model_dump(mode='json'), bad_sec.security_event_id)
    cache.enqueue('security', good_sec.model_dump(mode='json'), good_sec.security_event_id)

    # 3. Enqueue 1 invalid (422) + 1 valid appeal.
    bad_appeal_id = str(uuid4())
    good_appeal_id = str(uuid4())
    cache.enqueue('appeal', {'request_id': bad_appeal_id, 'kind': 'bad'}, bad_appeal_id)
    cache.enqueue('appeal', {'request_id': good_appeal_id, 'kind': 'request_more_time'}, good_appeal_id)

    # 4. Attach app inventory that server rejects with 422.
    inv = AppInventoryCollector(installed_provider=lambda: [], pe_name_provider=lambda _: None)
    inv.observe_running([('demo.exe', 'c' * 64, None)])
    engine.app_inventory = inv

    accepted_activity_ids: list[str] = []
    accepted_security_ids: list[str] = []
    accepted_appeal_ids: list[str] = []
    online_samples: list[bool] = []

    class Transport:
        async def request(self, method, path, *, token=None, json=None):
            if path == 'heartbeat':
                return HeartbeatResponse(
                    device_id=identity['device_id'], child_id=identity['child_id'],
                    server_time=NOW, latest_policy_version=1,
                    quota=QuotaSnapshot(period_id=engine.period_id(), day=NOW.date(),
                                        limit_seconds=3600, used_seconds=0, remaining_seconds=3600),
                ).model_dump(mode='json')
            if path == 'events/batch':
                if any(item['event']['policy_id'] == str(bad_pol_id) for item in json['events']):
                    raise _http_error(422, 'Unknown device policy')
                for item in json['events']:
                    accepted_activity_ids.append(item['idempotency_key'])
                return {
                    'batch_id': json['batch_id'],
                    'receipts': [{'idempotency_key': i['idempotency_key'], 'status': 'accepted'} for i in json['events']],
                }
            if path == 'security/batch':
                if any(ev['security_event_id'] == str(bad_sec.security_event_id) for ev in json['events']):
                    raise _http_error(422, 'Security event outside retention window')
                ids = [ev['security_event_id'] for ev in json['events']]
                accepted_security_ids.extend(ids)
                return {'accepted': ids}
            if path == 'agent/appeals':
                if json['request_id'] == bad_appeal_id:
                    raise _http_error(422, 'Invalid appeal payload')
                accepted_appeal_ids.append(json['request_id'])
                return {'request_id': json['request_id'], 'status': 'queued'}
            if path == 'agent/app-inventory':
                raise _http_error(422, 'Invalid inventory schema')
            if path.startswith('agent/transparency/'):
                return []
            if path == 'agent/status':
                return {'device_id': identity['device_id'], 'child_id': identity['child_id'],
                        'server_time': NOW.isoformat(), 'quota_reset': None}
            if path == 'policy':
                return cache.get('policy')
            return {}

    engine.transport = Transport()

    async def exercise():
        await engine.cycle(include_uploads=False)
        assert engine.online is True
        hb_task = asyncio.create_task(engine.heartbeat_loop())
        out_task = asyncio.create_task(engine.outbox_loop())
        try:
            for _ in range(12):
                await asyncio.sleep(0.03)
                online_samples.append(engine.online)
        finally:
            engine.wiped = True
            engine.wakeup.set()
            engine.notify_outbox()
            hb_task.cancel()
            out_task.cancel()
            await asyncio.gather(hb_task, out_task, return_exceptions=True)

    asyncio.run(exercise())

    # Engine stayed online continuously despite outbox 422s.
    assert online_samples and all(online_samples)
    # Valid items were all delivered and not head-of-line blocked.
    assert accepted_activity_ids == [good_act_id]
    assert accepted_security_ids == [str(good_sec.security_event_id)]
    assert accepted_appeal_ids == [good_appeal_id]
    assert cache.rows('activity') == []
    assert cache.rows('security') == []
    assert cache.rows('appeal') == []

    # Invalid items were quarantined (NOT silently deleted) and preserve idempotency & retention.
    assert [k for k, _ in cache.rows('quarantine:activity')] == [bad_act_id]
    assert [k for k, _ in cache.rows('quarantine:security')] == [str(bad_sec.security_event_id)]
    assert [k for k, _ in cache.rows('quarantine:appeal')] == [bad_appeal_id]
    q_counts = cache.get('quarantined_events') or {}
    assert q_counts.get('activity:http_422') == 1
    assert q_counts.get('security:http_422') == 1
    assert q_counts.get('appeal:http_422') == 1
    # Re-enqueuing same delivery_id with same payload is idempotent (no duplicate row).
    assert cache.enqueue('activity', bad_act.model_dump(mode='json'), bad_act_id) == bad_act_id
    assert cache.rows('activity') == []
    # Standard 30-day retention prunes quarantined entries cleanly.
    cache.maintain(NOW + timedelta(days=31))
    assert cache.rows('quarantine:activity') == []
    assert cache.rows('quarantine:security') == []
    assert cache.rows('quarantine:appeal') == []
    # Redacted diagnostics recorded without tokens or domains.
    assert any(ev == 'outbox_item_quarantined' for ev, _ in diag)
    assert any(ev == 'outbox_inventory_rejected' for ev, _ in diag)


def test_p5_p1_01_heartbeat_ok_outbox_timeout_and_503_verify_connectivity_without_false_offline(tmp_path):
    engine, cache, _key, identity, diag, _ = _make_engine(
        tmp_path, retry_seconds=0.04, heartbeat_seconds=10.0, outbox_interval_seconds=0.04,
    )
    ev = ActivityEvent(
        ts=NOW, device_id=identity['device_id'], child_id=identity['child_id'],
        type='app_stop', subject='study.exe', duration_sec=15, policy_id=engine.policy.policy_id,
    )
    delivery_id = cache.activity(ev)

    batch_attempts = 0
    heartbeat_calls = 0

    class Transport:
        async def request(self, method, path, *, token=None, json=None):
            nonlocal batch_attempts, heartbeat_calls
            if path == 'heartbeat':
                heartbeat_calls += 1
                return HeartbeatResponse(
                    device_id=identity['device_id'], child_id=identity['child_id'],
                    server_time=NOW, latest_policy_version=1,
                    quota=QuotaSnapshot(period_id=engine.period_id(), day=NOW.date(),
                                        limit_seconds=3600, used_seconds=0, remaining_seconds=3600),
                ).model_dump(mode='json')
            if path == 'events/batch':
                batch_attempts += 1
                if batch_attempts == 1:
                    raise httpx.ReadTimeout('transient batch timeout')
                if batch_attempts == 2:
                    raise _http_error(503, 'Service temporarily busy')
                return {
                    'batch_id': json['batch_id'],
                    'receipts': [{'idempotency_key': i['idempotency_key'], 'status': 'accepted'} for i in json['events']],
                }
            if path.startswith('agent/transparency/'):
                return []
            if path == 'agent/status':
                return {'device_id': identity['device_id'], 'child_id': identity['child_id'],
                        'server_time': NOW.isoformat(), 'quota_reset': None}
            if path == 'policy':
                return cache.get('policy')
            return {}

    engine.transport = Transport()
    online_seen: list[bool] = []

    async def exercise():
        await engine.cycle(include_uploads=False)
        assert engine.online is True
        hb_task = asyncio.create_task(engine.heartbeat_loop())
        out_task = asyncio.create_task(engine.outbox_loop())
        try:
            deadline = time.monotonic() + 2.0
            while cache.rows('activity') and time.monotonic() < deadline:
                online_seen.append(engine.online)
                await asyncio.sleep(0.02)
        finally:
            engine.wiped = True
            engine.wakeup.set()
            engine.notify_outbox()
            hb_task.cancel()
            out_task.cancel()
            await asyncio.gather(hb_task, out_task, return_exceptions=True)

    asyncio.run(exercise())

    assert batch_attempts >= 3
    assert heartbeat_calls >= 2, 'outbox timeout/503 must wake heartbeat_loop to verify connectivity'
    assert online_seen and all(online_seen), 'transient outbox timeout/503 must not flip Tray offline when heartbeat succeeds'
    assert cache.rows('activity') == []
    assert cache.rows('quarantine:activity') == []
    assert any(ev == 'outbox_network_error' for ev, _ in diag)
    assert delivery_id not in [k for k, _ in cache.rows('activity')]


def test_p5_p1_01_http_409_distinguishes_recoverable_from_true_conflict(tmp_path):
    engine, cache, _key, identity, diag, _ = _make_engine(tmp_path)
    conflict_appeal_id = str(uuid4())
    recoverable_appeal_id = str(uuid4())
    cache.enqueue('appeal', {'request_id': conflict_appeal_id, 'kind': 'request_more_time'}, conflict_appeal_id)
    cache.enqueue('appeal', {'request_id': recoverable_appeal_id, 'kind': 'request_more_time'}, recoverable_appeal_id)

    conflict_sec = SecurityEvent(
        security_event_id=uuid4(), ts=NOW,
        device_id=identity['device_id'], child_id=identity['child_id'],
        policy_id=engine.policy.policy_id, type='clock_rollback', reason_code='dup-conflict',
    )
    recoverable_sec = SecurityEvent(
        security_event_id=uuid4(), ts=NOW,
        device_id=identity['device_id'], child_id=identity['child_id'],
        policy_id=engine.policy.policy_id, type='clock_rollback', reason_code='transient-409',
    )
    cache.enqueue('security', conflict_sec.model_dump(mode='json'), conflict_sec.security_event_id)
    cache.enqueue('security', recoverable_sec.model_dump(mode='json'), recoverable_sec.security_event_id)

    recoverable_ready = False
    accepted_appeals: list[str] = []
    accepted_sec: list[str] = []

    class Transport:
        async def request(self, method, path, *, token=None, json=None):
            if path == 'agent/appeals':
                rid = json['request_id']
                if rid == conflict_appeal_id:
                    raise _http_error(409, 'Request ID conflict')
                if rid == recoverable_appeal_id and not recoverable_ready:
                    raise _http_error(409, 'Publish a policy before appeals')
                accepted_appeals.append(rid)
                return {'request_id': rid, 'status': 'queued'}
            if path == 'security/batch':
                ev_ids = [ev['security_event_id'] for ev in json['events']]
                if str(conflict_sec.security_event_id) in ev_ids:
                    raise _http_error(409, 'Security event ID conflict')
                if str(recoverable_sec.security_event_id) in ev_ids and not recoverable_ready:
                    raise _http_error(409, 'Temporary state transition in progress')
                accepted_sec.extend(ev_ids)
                return {'accepted': ev_ids}
            return {}

    engine.transport = Transport()
    engine.online = True

    # First pass: true conflicts are quarantined; recoverable 409 items stay in outbox.
    asyncio.run(engine.upload())
    assert engine.online is True
    assert [k for k, _ in cache.rows('quarantine:appeal')] == [conflict_appeal_id]
    assert [k for k, _ in cache.rows('quarantine:security')] == [str(conflict_sec.security_event_id)]
    assert [k for k, _ in cache.rows('appeal')] == [recoverable_appeal_id]
    assert [k for k, _ in cache.rows('security')] == [str(recoverable_sec.security_event_id)]
    assert engine._outbox_deferred is True
    assert any(ev == 'outbox_item_deferred' for ev, _ in diag)

    # Second pass after server state recovers: deferred items upload cleanly.
    recoverable_ready = True
    asyncio.run(engine.upload())
    assert accepted_appeals == [recoverable_appeal_id]
    assert accepted_sec == [str(recoverable_sec.security_event_id)]
    assert cache.rows('appeal') == []
    assert cache.rows('security') == []
    assert engine._outbox_deferred is False


def test_p5_p1_01_server_outage_marks_offline_and_reconnect_restores_online(tmp_path):
    engine, cache, _key, identity, _diag, _ = _make_engine(
        tmp_path, retry_seconds=0.04, heartbeat_seconds=10.0, outbox_interval_seconds=0.04,
    )
    server_up = True
    delivered: list[str] = []

    class Transport:
        async def request(self, method, path, *, token=None, json=None):
            if not server_up:
                raise httpx.ConnectError('LAN unplugged')
            if path == 'heartbeat':
                return HeartbeatResponse(
                    device_id=identity['device_id'], child_id=identity['child_id'],
                    server_time=NOW, latest_policy_version=1,
                    quota=QuotaSnapshot(period_id=engine.period_id(), day=NOW.date(),
                                        limit_seconds=3600, used_seconds=0, remaining_seconds=3600),
                ).model_dump(mode='json')
            if path == 'agent/status':
                return {'device_id': identity['device_id'], 'child_id': identity['child_id'],
                        'server_time': NOW.isoformat(), 'quota_reset': None}
            if path == 'policy':
                return cache.get('policy')
            if path == 'events/batch':
                for item in json['events']:
                    delivered.append(item['idempotency_key'])
                return {
                    'batch_id': json['batch_id'],
                    'receipts': [{'idempotency_key': i['idempotency_key'], 'status': 'accepted'} for i in json['events']],
                }
            if path.startswith('agent/transparency/'):
                return []
            return {}

    engine.transport = Transport()

    async def exercise():
        nonlocal server_up
        await engine.cycle(include_uploads=False)
        assert engine.online is True

        hb_task = asyncio.create_task(engine.heartbeat_loop())
        out_task = asyncio.create_task(engine.outbox_loop())
        try:
            # Drop server and enqueue an event -> outbox wakes heartbeat -> engine detects genuine offline.
            server_up = False
            ev = ActivityEvent(
                ts=NOW, device_id=identity['device_id'], child_id=identity['child_id'],
                type='app_stop', subject='offline.exe', duration_sec=30, policy_id=engine.policy.policy_id,
            )
            ev_id = cache.activity(ev)
            engine.notify_outbox()

            deadline = time.monotonic() + 2.0
            while engine.online and time.monotonic() < deadline:
                await asyncio.sleep(0.02)
            assert engine.online is False, 'genuine server outage must mark engine offline promptly'

            # Restore server -> heartbeat recovers online -> outbox drains queued event.
            server_up = True
            deadline = time.monotonic() + 2.0
            while (not engine.online or ev_id not in delivered) and time.monotonic() < deadline:
                await asyncio.sleep(0.02)
            assert engine.online is True
            assert ev_id in delivered
            assert cache.rows('activity') == []
        finally:
            engine.wiped = True
            engine.wakeup.set()
            engine.notify_outbox()
            hb_task.cancel()
            out_task.cancel()
            await asyncio.gather(hb_task, out_task, return_exceptions=True)

    asyncio.run(exercise())


def test_p5_p1_01_policy_sync_failure_while_server_reachable_keeps_online_and_old_policy(tmp_path):
    engine, cache, key, identity, diag, _ = _make_engine(tmp_path, retry_seconds=0.04, heartbeat_seconds=10.0)
    valid_v2 = _signed_policy(identity, key, version=2, weekday_seconds=1800)
    tampered_v2 = {**valid_v2, 'signature': base64.b64encode(b'\x00' * 64).decode('ascii')}
    serve_valid = False

    class Transport:
        async def request(self, method, path, *, token=None, json=None):
            if path == 'heartbeat':
                return HeartbeatResponse(
                    device_id=identity['device_id'], child_id=identity['child_id'],
                    server_time=NOW, latest_policy_version=2,
                    quota=QuotaSnapshot(period_id=engine.period_id(), day=NOW.date(),
                                        limit_seconds=3600, used_seconds=0, remaining_seconds=3600),
                ).model_dump(mode='json')
            if path == 'policy':
                return valid_v2 if serve_valid else tampered_v2
            if path == 'agent/status':
                return {'device_id': identity['device_id'], 'child_id': identity['child_id'],
                        'server_time': NOW.isoformat(), 'quota_reset': None}
            return {}

    engine.transport = Transport()
    engine.online = True

    # Heartbeat succeeds (server reachable), but GET /policy returns tampered signature.
    asyncio.run(engine.cycle(include_uploads=False))
    assert engine.online is True
    assert engine.policy_sync_ok is False
    assert engine.policy.policy_version == 1
    assert any(ev == 'policy_sync_failed' for ev, _ in diag)

    # Once server serves a valid signed v2, policy applies and policy_sync_ok recovers.
    serve_valid = True
    asyncio.run(engine.cycle(include_uploads=False))
    assert engine.online is True
    assert engine.policy_sync_ok is True
    assert engine.policy.policy_version == 2


def test_p5_p1_01_secure_transport_bounds_keepalive_below_server_timeout(tmp_path):
    from agent.secure_transport import SecureTransport
    from backend.scripts.lab_tls import generate as generate_lab_tls

    tls_dir = tmp_path / 'tls'
    trust = generate_lab_tls(tls_dir, ['localhost', '127.0.0.1'])
    transport = SecureTransport(
        'https://127.0.0.1:8008/api/v1',
        cafile=str(tls_dir / 'cert.pem'),
        pins=trust['tls_pins'],
    )
    try:
        pool = transport.client._transport._pool
        assert pool._keepalive_expiry is not None
        assert 0 < pool._keepalive_expiry <= 10.0
    finally:
        asyncio.run(transport.close())


# ---------------------------------------------------------------------------
# P5-P2-01: Local grants consistency across enforcement & Child Tray
# ---------------------------------------------------------------------------


def test_p5_p2_01_local_grant_missing_snapshot_consistent_with_tray(tmp_path):
    engine, cache, _key, _identity, _diag, _ = _make_engine(tmp_path, weekday_seconds=3600)
    engine.counter.state.used_seconds = 3500
    cache.put('quota', None)  # e.g., cleared after local recovery

    cmd = _add_15m_command(engine, sequence=1, issued_at=NOW)
    ack = asyncio.run(engine.commands.apply(cmd))
    assert ack.status == 'applied'

    # Both enforcement remaining() and Tray daily_limit_seconds() include +900s.
    assert engine.daily_limit_seconds() == 4500
    assert engine.remaining() == 1000


def test_p5_p2_01_local_grant_stale_snapshot_and_disconnect_after_grant(tmp_path):
    engine, cache, _key, identity, diag, _ = _make_engine(tmp_path, weekday_seconds=3600)
    engine.counter.state.used_seconds = 3500

    # Initial heartbeat at T0 saves snapshot with limit=3600, used=3500, remaining=100.
    class OnlineThenOffline:
        def __init__(self):
            self.fail_heartbeat = False

        async def request(self, method, path, *, token=None, json=None):
            if path == 'heartbeat':
                if self.fail_heartbeat:
                    raise httpx.ConnectError('network dropped right after WSS grant')
                return HeartbeatResponse(
                    device_id=identity['device_id'], child_id=identity['child_id'],
                    server_time=NOW, latest_policy_version=1,
                    quota=QuotaSnapshot(period_id=engine.period_id(), day=NOW.date(),
                                        limit_seconds=3600, used_seconds=3500, remaining_seconds=100),
                ).model_dump(mode='json')
            if path == 'commands/ack':
                raise httpx.ConnectError('network dropped right after WSS grant')
            return {}

    transport = OnlineThenOffline()
    engine.transport = transport
    asyncio.run(engine.quota_heartbeat())
    assert engine.daily_limit_seconds() == 3600
    assert engine.remaining() == 100

    # Network drops right after WSS delivers add_15m issued at T0 + 10s.
    transport.fail_heartbeat = True
    cmd = _add_15m_command(engine, sequence=2, issued_at=NOW + timedelta(seconds=10))
    engine.clock.reconcile(NOW + timedelta(seconds=10))
    ack = asyncio.run(engine.deliver(cmd))
    assert ack.status == 'applied'
    assert any(ev == 'post_grant_heartbeat_deferred' for ev, _ in diag)

    # Stale snapshot + unreflected grant -> +900s honored consistently on both paths.
    assert engine.daily_limit_seconds() == 4500
    assert engine.remaining() == 1000

    # Further local usage still reduces remaining accurately (does not weaken limit).
    engine.counter.state.used_seconds = 3550
    assert engine.remaining() == 950

    # Overspent snapshot case: limit=3600, used=3700 (overspent 100s) + 900 grant -> 800 remaining (not 900).
    snap = cache.get('quota')
    snap['used_seconds'] = 3700
    snap['remaining_seconds'] = 0
    snap['local_baseline'] = 3550
    cache.put('quota', snap)
    assert engine.remaining() == 800


def test_p5_p2_01_server_snapshot_with_grant_never_double_counts_and_rollover_clears_grant(tmp_path):
    engine, cache, _key, identity, _diag, _ = _make_engine(tmp_path, weekday_seconds=3600)
    engine.counter.state.used_seconds = 100
    grant_issued = NOW + timedelta(seconds=5)
    cmd = _add_15m_command(engine, sequence=1, issued_at=grant_issued)

    class ServerWithGrant:
        async def request(self, method, path, *, token=None, json=None):
            if path == 'heartbeat':
                return HeartbeatResponse(
                    device_id=identity['device_id'], child_id=identity['child_id'],
                    server_time=grant_issued + timedelta(seconds=2), latest_policy_version=1,
                    quota=QuotaSnapshot(period_id=engine.period_id(), day=NOW.date(),
                                        limit_seconds=4500, used_seconds=100, remaining_seconds=4400),
                    commands=[cmd],
                ).model_dump(mode='json')
            return {}

    engine.transport = ServerWithGrant()
    engine.online = True
    engine.clock.reconcile(grant_issued + timedelta(seconds=2))

    # 1. Command delivered inside HeartbeatResponse whose snapshot already includes +900s.
    asyncio.run(engine.cycle(include_uploads=False))
    assert engine.daily_limit_seconds() == 4500
    assert engine.remaining() == 4400

    # 2. Additional follow-up heartbeat still never double-counts.
    asyncio.run(engine.quota_heartbeat())
    assert engine.daily_limit_seconds() == 4500
    assert engine.remaining() == 4400

    # 3. Rollover to a new quota period strictly excludes yesterday's grant.
    next_day = (datetime.fromisoformat(engine.counter.state.period).date() + timedelta(days=1))
    with engine.counter.locked():
        engine.counter.state.period = next_day.isoformat()
        engine.counter.state.used_seconds = 0
    expected_base = 7200 if next_day.weekday() >= 5 else 3600
    assert engine.daily_limit_seconds() == expected_base
    assert engine.remaining() == expected_base


# ---------------------------------------------------------------------------
# P5-P2-04: Bounded AccessDenied / OSError cooldown in AppEnforcer.scan()
# ---------------------------------------------------------------------------


class _FailingProc:
    def __init__(self, pid: int, exc_cls=psutil.AccessDenied, create_ts: float = 1000.0):
        self.pid = pid
        self._exc_cls = exc_cls
        self._create_ts = create_ts

    def create_time(self):
        return self._create_ts

    def name(self):
        return 'protected.exe'

    def exe(self):
        raise self._exc_cls(self.pid)


class _BlockedProc:
    def __init__(self, path: Path, pid: int = 999):
        self.path = path
        self.pid = pid
        self.terminated = False

    def name(self):
        return self.path.name

    def exe(self):
        return str(self.path)

    def terminate(self):
        self.terminated = True


def test_p5_p2_04_access_denied_first_fault_immediate_throttled_then_reemits_on_persistence(tmp_path):
    now = [0.0]
    game_path = tmp_path / 'game.exe'
    game_path.write_bytes(b'game-binary')
    game_hash = ExecutableHashes().digest(game_path)
    rule = SimpleNamespace(action='block', process_name='game.exe', sha256=game_hash,
                           daily_limit_seconds=None, group=None)

    enforcer = AppEnforcer([rule], fault_cooldown_seconds=60.0, monotonic=lambda: now[0])
    faults = []
    notices = []
    blocked = []
    enforcer.fault = lambda: faults.append(now[0])
    failing = _FailingProc(pid=42)

    # First occurrence at t=0 emits fault + notice immediately.
    enforcer.scan([failing], blocked=blocked.append, notice=notices.append)
    assert len(faults) == 1
    assert len(notices) == 1

    # Repeated 1 Hz scans during cooldown window do NOT storm faults or notices.
    for sec in range(1, 60):
        now[0] = float(sec)
        enforcer.scan([failing], blocked=blocked.append, notice=notices.append)
    assert len(faults) == 1
    assert len(notices) == 1

    # Blocked app enforcement remains completely unaffected during fault cooldown.
    now[0] = 10.0
    game = _BlockedProc(game_path, pid=1001)
    enforcer.scan([failing, game], blocked=blocked.append, notice=notices.append)
    assert game.terminated is True
    assert blocked == ['game.exe']
    assert len(notices) == 2  # 1 fault notice + 1 game block notice

    # Persistent fault after cooldown expires (>=60s) re-emits so failures are never hidden.
    now[0] = 60.0
    enforcer.scan([failing], blocked=blocked.append, notice=notices.append)
    assert len(faults) == 2
    assert len(notices) == 3


def test_p5_p2_04_fault_cooldown_state_remains_strictly_bounded():
    now = [0.0]
    enforcer = AppEnforcer(fault_cooldown_seconds=60.0, monotonic=lambda: now[0], max_fault_entries=32)
    faults = []
    notices = []
    enforcer.fault = lambda: faults.append(now[0])

    # 200 distinct failing PIDs within one window must never exceed max_fault_entries.
    procs = [_FailingProc(pid=1000 + i, exc_cls=OSError) for i in range(200)]
    enforcer.scan(procs, blocked=lambda _: None, notice=notices.append)
    assert len(enforcer._fault_last_at) <= 32
    assert len(notices) == 1  # Generic fault notice coalesced across same-tick failing processes.

    # Once cooldown passes and scan runs cleanly, expired entries prune to zero.
    now[0] = 65.0
    enforcer.scan([], blocked=lambda _: None, notice=notices.append)
    assert enforcer._fault_last_at == {}
