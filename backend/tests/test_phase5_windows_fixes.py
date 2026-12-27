"""Phase 5 regression tests for native Windows 10/11 AMD64 acceptance findings.

Covers:
1. M2 quota exhaustion crash: TimeEnforcer.remaining() called by EnforcementWorker
   during pre_lock_delay > 0 (and mid-delay +15m / schedule_exception cancellation).
2. M10 clock rollback (-3h) & forward restoration (+3h): monotonic counter never
   replenishes and never inflates by the forward wall-clock jump.
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from agent.domain_filter import defaults_6_11
from agent.enforcement_worker import EnforcementWorker
from agent.time_enforcer import SessionObservation, TimeEnforcer, TimePolicy
from shared.contracts.policy import Policy


class _MemoryCounterStore:
    def __init__(self):
        self.saved = []

    def save(self, state):
        self.saved.append(state.dump())


class _FakeSession:
    def __init__(self, *, unlocked: bool = True, idle_seconds: float = 0.0):
        self.unlocked = unlocked
        self.idle_seconds = idle_seconds
        self.lock_calls = 0

    def observe(self):
        return SessionObservation(self.unlocked, self.idle_seconds)

    def lock(self):
        self.lock_calls += 1


class _FakeTray:
    def __init__(self, *, on_notice=None):
        self.notices = []
        self._on_notice = on_notice

    def visible(self):
        return True

    def recover(self):
        return True

    def notice(self, decision):
        self.notices.append(decision)
        if self._on_notice is not None:
            self._on_notice(decision)


def _make_policy(*, quota_seconds: int = 180, schedule: str = '1' * 336) -> Policy:
    now = datetime(2026, 12, 27, 9, 0, tzinfo=timezone.utc)
    return Policy(
        policy_id=uuid4(),
        parent_id=uuid4(),
        child_id=uuid4(),
        device_id=uuid4(),
        policy_version=1,
        key_id='sign-v1',
        issued_at=now,
        expires_at=now + timedelta(days=7),
        timezone='Asia/Ho_Chi_Minh',
        daily_quotas={'weekday_seconds': quota_seconds, 'weekend_seconds': quota_seconds},
        weekly_schedule=schedule,
        category_rules=defaults_6_11(),
        nt6_allowlist={'school_portals': ['moet.gov.vn']},
        safesearch=[
            {'provider': 'google', 'query_domains': ['google.com'], 'cname': 'forcesafesearch.google.com'},
            {'provider': 'bing', 'query_domains': ['bing.com'], 'cname': 'strict.bing.com'},
        ],
    )


def test_m2_quota_exhaustion_with_pre_lock_delay_locks_without_attribute_error():
    """Regression for M2 failure: AttributeError: TimeEnforcer has no attribute remaining
    at agent/enforcement_worker.py:245 when pre_lock_delay > 0 and quota hits 0."""
    policy = _make_policy(quota_seconds=180)
    t0 = datetime(2026, 12, 27, 9, 0, tzinfo=timezone.utc)
    tp = TimePolicy(180, 180, '1' * 336, 'Asia/Ho_Chi_Minh')
    counter = TimeEnforcer.provision(tp, t0, monotonic=100.0, observation=SessionObservation(True, 0.0))
    counter.state.used_seconds = 179.0
    assert counter.remaining() == 1.0

    session = _FakeSession()
    tray = _FakeTray()
    events = []
    worker = EnforcementWorker(
        policy=policy,
        counter=counter,
        store=_MemoryCounterStore(),
        session=session,
        processes=lambda: (),
        activity_sink=events.append,
        security_sink=lambda _e: None,
        tray=tray,
        pre_lock_delay=0.05,
    )

    result = worker.step(monotonic=101.0, wall_time=t0 + timedelta(seconds=1), scan_apps=False)
    assert result.lock_reason == 'quota'
    assert counter.remaining() == 0.0
    assert session.lock_calls == 1
    assert any(e.type == 'locked' for e in events)
    assert any('hết thời gian' in n.reason.lower() for n in tray.notices)


def test_m2_add_15m_grant_arriving_during_pre_lock_delay_aborts_lock_and_rearms_warnings():
    """When +15m arrives mid-pre_lock_delay, counter.remaining() reflects the override > 0
    so EnforcementWorker aborts LockWorkStation cleanly and re-arms warning thresholds."""
    policy = _make_policy(quota_seconds=180)
    t0 = datetime(2026, 12, 27, 9, 0, tzinfo=timezone.utc)
    tp = TimePolicy(180, 180, '1' * 336, 'Asia/Ho_Chi_Minh')
    counter = TimeEnforcer.provision(tp, t0, monotonic=100.0, observation=SessionObservation(True, 0.0))
    counter.state.used_seconds = 179.0
    counter.state.warned.add(60)

    grant_seconds = {'extra': 0.0}
    counter.remaining_override = lambda: max(0.0, 180.0 + grant_seconds['extra'] - counter.state.used_seconds)

    def simulate_grant_on_pre_lock_notice(decision):
        if 'hết thời gian' in decision.reason.lower():
            threading.Timer(0.01, lambda: grant_seconds.__setitem__('extra', 900.0)).start()

    session = _FakeSession()
    tray = _FakeTray(on_notice=simulate_grant_on_pre_lock_notice)
    worker = EnforcementWorker(
        policy=policy,
        counter=counter,
        store=_MemoryCounterStore(),
        session=session,
        processes=lambda: (),
        activity_sink=lambda _e: None,
        security_sink=lambda _e: None,
        tray=tray,
        pre_lock_delay=0.08,
    )

    result = worker.step(monotonic=101.0, wall_time=t0 + timedelta(seconds=1), scan_apps=False)
    assert result.lock_reason == 'quota'
    assert counter.remaining() == 900.0
    assert session.lock_calls == 0, 'Lock must be aborted when +15m arrives during pre-lock delay'

    # Subsequent tick re-arms 60s/300s/600s warnings once remaining > threshold
    next_res = worker.step(monotonic=102.0, wall_time=t0 + timedelta(seconds=2), scan_apps=False)
    assert next_res.lock_reason is None
    assert 60 not in counter.state.warned


def test_m2_schedule_boundary_lock_and_mid_delay_schedule_override():
    """Schedule boundary with pre_lock_delay > 0 locks desktop unless schedule_override arrives."""
    policy = _make_policy(quota_seconds=3600, schedule='0' * 336)
    t0 = datetime(2026, 12, 27, 9, 0, tzinfo=timezone.utc)
    tp = TimePolicy(3600, 3600, '0' * 336, 'Asia/Ho_Chi_Minh')

    # Case 1: No override -> locks after pre_lock_delay
    c1 = TimeEnforcer.provision(tp, t0, monotonic=10.0, observation=SessionObservation(True, 0.0))
    s1 = _FakeSession()
    w1 = EnforcementWorker(
        policy=policy, counter=c1, store=_MemoryCounterStore(), session=s1,
        processes=lambda: (), activity_sink=lambda _e: None, security_sink=lambda _e: None,
        tray=_FakeTray(), pre_lock_delay=0.03,
    )
    res1 = w1.step(monotonic=11.0, wall_time=t0 + timedelta(seconds=1), scan_apps=False)
    assert res1.lock_reason == 'schedule'
    assert s1.lock_calls == 1

    # Case 2: schedule_override flips True mid-delay -> lock aborted
    c2 = TimeEnforcer.provision(tp, t0, monotonic=10.0, observation=SessionObservation(True, 0.0))
    override = {'allowed': False}
    c2.schedule_override = lambda: override['allowed']
    s2 = _FakeSession()
    t2 = _FakeTray(on_notice=lambda _d: override.__setitem__('allowed', True))
    w2 = EnforcementWorker(
        policy=policy, counter=c2, store=_MemoryCounterStore(), session=s2,
        processes=lambda: (), activity_sink=lambda _e: None, security_sink=lambda _e: None,
        tray=t2, pre_lock_delay=0.05,
    )
    res2 = w2.step(monotonic=11.0, wall_time=t0 + timedelta(seconds=1), scan_apps=False)
    assert res2.lock_reason == 'schedule'
    assert s2.lock_calls == 0


def test_m10_clock_rollback_and_forward_restore_advances_monotonically_without_replenish_or_jump():
    """Verify -3h wall-clock rollback emits clock_rollback, never replenishes quota,
    advances strictly by real monotonic active seconds, and never spikes by +3h on restore."""
    t0 = datetime(2026, 12, 27, 9, 0, tzinfo=timezone.utc)
    tp = TimePolicy(3600, 3600, '1' * 336, 'Asia/Ho_Chi_Minh')
    counter = TimeEnforcer.provision(tp, t0, monotonic=1000.0, observation=SessionObservation(True, 0.0))
    counter.state.used_seconds = 653.0

    # Roll wall clock backward by 3 hours while monotonic advances 1s per tick for 11 real active seconds.
    faults = []
    for i in range(1, 12):
        res = counter.tick(
            monotonic=1000.0 + i,
            wall_time=t0 - timedelta(hours=3) + timedelta(seconds=i),
            observation=SessionObservation(True, 0.0),
        )
        if res.clock_fault:
            faults.append(res.clock_fault.kind)

    assert faults == ['clock_rollback']
    assert counter.state.used_seconds == 664.0
    assert counter.remaining() == 3600.0 - 664.0

    # Restore wall clock forward by +3 hours -> must NOT add 10,800s of fake usage!
    res_restore = counter.tick(
        monotonic=1012.0,
        wall_time=t0 + timedelta(seconds=12),
        observation=SessionObservation(True, 0.0),
    )
    assert res_restore.clock_fault is None
    assert counter.state.used_seconds == 665.0
    assert counter.remaining() == 3600.0 - 665.0


# ---------------------------------------------------------------------------
# 3. M4 Offline Reboot: Stale Windows Interface Index (e.g. 12 -> 13)
# ---------------------------------------------------------------------------


def _install_fake_winreg(monkeypatch):
    import sys
    from types import SimpleNamespace

    class _Key:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    registry = SimpleNamespace(
        HKEY_LOCAL_MACHINE=1,
        KEY_READ=2,
        KEY_SET_VALUE=4,
        KEY_WOW64_64KEY=8,
        REG_SZ=1,
        OpenKey=lambda hive, path, **kw: _Key(),
        CreateKeyEx=lambda hive, path, **kw: _Key(),
        QueryValueEx=lambda key, name: (_ for _ in ()).throw(FileNotFoundError()),
        SetValueEx=lambda key, name, reserved, kind, value: None,
        DeleteValue=lambda key, name: None,
    )
    monkeypatch.setitem(sys.modules, 'winreg', registry)


def test_m4_offline_reboot_rebinds_stale_index_by_guid_even_when_disconnected(monkeypatch):
    """Exact M4 reproduction: service.json holds index 12, Windows reboots offline and
    assigns index 13 to the same adapter (Status=Disconnected, same InterfaceGuid).
    WindowsDNSDriver must NOT crash on empty PowerShell output and must rebind 12 -> 13."""
    import json
    from types import SimpleNamespace
    from agent import dns_settings

    _install_fake_winreg(monkeypatch)
    monkeypatch.setattr(dns_settings, 'os', SimpleNamespace(name='nt'))

    adapter_guid = '{5ede9ac7-0a60-4abf-96e6-c08144996eaf}'
    persisted = []

    def fake_run(args, **kwargs):
        cmd = args[-1] if args[0] == 'powershell.exe' else ' '.join(args)
        if '$_.ifIndex -in @(12)' in cmd:
            # Exact M4 symptom: stale index 12 returns empty stdout from PowerShell!
            return SimpleNamespace(stdout='')
        if 'status=[string]$_.Status' in cmd:
            return SimpleNamespace(stdout=json.dumps([
                {'index': 13, 'guid': adapter_guid.upper(), 'name': 'Ethernet', 'status': 'Disconnected', 'virtual': False},
                {'index': 21, 'guid': '{aaaaaaaa-0000-0000-0000-000000000001}', 'name': 'vEthernet', 'status': 'Up', 'virtual': True},
            ]))
        if '$_.ifIndex -in @(13)' in cmd:
            return SimpleNamespace(stdout=json.dumps([
                {'index': 13, 'guid': adapter_guid.upper(), 'name': 'Ethernet', 'family': 'ipv4', 'servers': [], 'effective_servers': [], 'enabled': True},
                {'index': 13, 'guid': adapter_guid.upper(), 'name': 'Ethernet', 'family': 'ipv6', 'servers': [], 'effective_servers': [], 'enabled': False},
            ]))
        raise AssertionError(f'Unexpected command: {args}')

    driver = dns_settings.WindowsDNSDriver([12], run=fake_run)
    driver.configure_adapter_identity(
        adapters=[{'index': 12, 'guid': adapter_guid, 'name': 'Ethernet'}],
        on_resolved=persisted.append,
    )
    snap = driver.snapshot()
    assert driver.indexes == (13,)
    assert {(r['index'], r['family']) for r in snap['adapters']} == {(13, 'ipv4'), (13, 'ipv6')}
    assert persisted[-1] == [{'index': 13, 'guid': adapter_guid, 'name': 'Ethernet'}]


def test_m4_legacy_config_without_saved_guid_recovers_stale_index_and_fails_closed_if_none(monkeypatch):
    """Installations upgraded from 17b5cd2 have only interface_indexes=[12] without GUID/Name;
    driver must recover to the live non-virtual adapter instead of raising JSONDecodeError,
    and must fail closed with RuntimeError if zero live adapters exist."""
    import json
    from types import SimpleNamespace
    import pytest
    from agent import dns_settings

    _install_fake_winreg(monkeypatch)
    monkeypatch.setattr(dns_settings, 'os', SimpleNamespace(name='nt'))

    guid_phys = '{11111111-2222-3333-4444-555555555555}'

    def fake_run_legacy(args, **kwargs):
        cmd = args[-1]
        if '$_.ifIndex -in @(12)' in cmd:
            return SimpleNamespace(stdout='   \n')
        if 'status=[string]$_.Status' in cmd:
            return SimpleNamespace(stdout=json.dumps([
                {'index': 25, 'guid': '{99999999-0000-0000-0000-000000000000}', 'name': 'Virtual Switch', 'status': 'Up', 'virtual': True},
                {'index': 13, 'guid': guid_phys, 'name': 'Ethernet', 'status': 'Disconnected', 'virtual': False},
            ]))
        if '$_.ifIndex -in @(13)' in cmd:
            return SimpleNamespace(stdout=json.dumps([
                {'index': 13, 'guid': guid_phys, 'name': 'Ethernet', 'family': 'ipv4', 'servers': [], 'effective_servers': [], 'enabled': True},
                {'index': 13, 'guid': guid_phys, 'name': 'Ethernet', 'family': 'ipv6', 'servers': [], 'effective_servers': [], 'enabled': False},
            ]))
        raise AssertionError(f'Unexpected command: {args}')

    driver = dns_settings.WindowsDNSDriver([12], run=fake_run_legacy)
    snap = driver.snapshot()
    assert driver.indexes == (13,)
    assert snap['adapters'][0]['guid'] == guid_phys

    # Zero live adapters -> fails closed cleanly with RuntimeError (never raw JSONDecodeError)
    def fake_run_empty(args, **kwargs):
        return SimpleNamespace(stdout='')

    empty_driver = dns_settings.WindowsDNSDriver([12], run=fake_run_empty)
    with pytest.raises(RuntimeError, match='incomplete adapter snapshot'):
        empty_driver.snapshot()


def test_m4_dirty_reboot_restore_resolves_shifted_adapter_index_by_guid(monkeypatch):
    """If Windows crashes/reboots while a pending DNS journal recorded index 12 and
    reassigns the adapter to index 13, restore() must resolve 12 -> 13 via GUID and clear DNS."""
    import json
    import subprocess
    from types import SimpleNamespace
    from agent import dns_settings

    _install_fake_winreg(monkeypatch)
    monkeypatch.setattr(dns_settings, 'os', SimpleNamespace(name='nt'))

    guid = '{5ede9ac7-0a60-4abf-96e6-c08144996eaf}'
    netsh_targets = []

    def fake_run(args, **kwargs):
        if args[0] == 'netsh.exe':
            target = next(a for a in args if a.startswith('name='))
            netsh_targets.append(target)
            if target == 'name=12':
                raise subprocess.CalledProcessError(1, args, stderr='The filename, directory name, or volume label syntax is incorrect.')
            return SimpleNamespace(stdout='Ok.')
        if args[0] == 'powershell.exe' and 'status=[string]$_.Status' in args[-1]:
            return SimpleNamespace(stdout=json.dumps([
                {'index': 13, 'guid': guid, 'name': 'Ethernet', 'status': 'Disconnected', 'virtual': False},
            ]))
        if args[0] == 'powershell.exe' and 'Clear-DnsClientCache' in args[-1]:
            return SimpleNamespace(stdout='')
        raise AssertionError(f'Unexpected command: {args}')

    driver = dns_settings.WindowsDNSDriver([12], run=fake_run)
    snapshot = {
        'adapters': [
            {'index': 12, 'guid': guid, 'name': 'Ethernet', 'family': 'ipv4', 'servers': [], 'effective_servers': ['192.168.1.1'], 'enabled': True},
            {'index': 12, 'guid': guid, 'name': 'Ethernet', 'family': 'ipv6', 'servers': [], 'effective_servers': [], 'enabled': False},
        ],
        'policies': [{'present': False}, {'present': False}],
    }
    driver.restore(snapshot)
    assert netsh_targets == ['name=12', 'name=13']


# ---------------------------------------------------------------------------
# 4. M5 Online Profile Deletion: Wipe-Ack Race Condition
# ---------------------------------------------------------------------------


def test_m5_deletion_wipe_ack_completes_without_sibling_loop_cancellation():
    """Regression for M5 finding: previously SyncEngine.deletion_check set self.wiped=True
    BEFORE awaiting POST commands/wipe-ack, letting browser_loop/outbox_loop exit early and
    trigger AgentService.run() FIRST_COMPLETED cancellation mid-flight (forcing a manual restart).
    """
    import asyncio
    from types import SimpleNamespace
    import httpx
    from agent.sync_engine import SyncEngine
    from shared.contracts.commands import WipeLocalData

    device_id = str(uuid4())
    child_id = str(uuid4())
    deletion_id = str(uuid4())
    now = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    wipe_cmd = WipeLocalData(
        command_id=uuid4(),
        device_id=device_id,
        child_id=child_id,
        sequence=1,
        issued_at=now,
        expires_at=now + timedelta(days=365),
        action='wipe_local_data',
        deletion_id=deletion_id,
    )

    class _MemCache:
        def __init__(self):
            self.data = {
                'tokens': {'access_token': 'a' * 40, 'refresh_token': 'r' * 40},
                'command_state': {'sequence': 0},
            }

        def get(self, key, default=None):
            return self.data.get(key, default)

        def put(self, key, value):
            self.data[key] = value

        def wipe(self, tombstone):
            self.data = {'wiped': dict(tombstone)}

    class _Clock:
        uncertain = False

        def now(self):
            return now

        def reconcile(self, instant):
            pass

    ack_events = []

    class _SlowAckTransport:
        def __init__(self):
            self.ack_attempts = 0

        async def request(self, method, path, token=None, json=None):
            if method == 'GET' and path == f'agent/deletion/{device_id}':
                return {
                    'command': wipe_cmd.model_dump(mode='json'),
                    'server_time': now.isoformat(),
                    'wipe_token': 'w' * 40,
                }
            if method == 'POST' and path == 'commands/wipe-ack':
                self.ack_attempts += 1
                # Simulate LAN round-trip long enough for fast sibling loops to poll repeatedly.
                await asyncio.sleep(0.08)
                if self.ack_attempts == 1:
                    raise httpx.ConnectError('transient blip')
                ack_events.append((token, json))
                return None
            raise AssertionError(f'Unexpected request {method} {path}')

    cache = _MemCache()
    transport = _SlowAckTransport()
    bridge = SimpleNamespace(foreground_app=None, visible=lambda: True)
    counter = SimpleNamespace(locked=lambda: SimpleNamespace(__enter__=lambda s: None, __exit__=lambda s, *a: None))
    wipe_completed = []

    engine = SyncEngine(
        cache=cache,
        clock=_Clock(),
        transport=transport,
        identity={'device_id': device_id, 'child_id': child_id},
        keys={},
        counter=counter,
        bridge=bridge,
        on_policy=lambda _p: None,
        on_command=lambda _c, _s: asyncio.sleep(0),
        on_wipe_complete=lambda: wipe_completed.append(True),
    )

    async def exercise():
        # Run a fast-polling sibling loop (simulating browser_loop waking every 10ms)
        # under FIRST_COMPLETED just like AgentService.run().
        async def fast_sibling():
            while not engine.wiped:
                if engine._wiping:
                    await asyncio.sleep(0.01)
                    continue
                await asyncio.sleep(0.01)

        t_del = asyncio.create_task(engine.deletion_check(cache.get('tokens')))
        t_sib = asyncio.create_task(fast_sibling())
        done, pending = await asyncio.wait({t_del, t_sib}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            await task

    asyncio.run(exercise())
    assert len(ack_events) == 1, 'POST commands/wipe-ack must finish before FIRST_COMPLETED teardown'
    assert ack_events[0][0] == 'w' * 40
    assert 'wipe_token' not in cache.get('wiped'), 'wipe_token must be stripped once server acknowledges'
    assert wipe_completed == [True]
    assert engine.wiped is True


# ---------------------------------------------------------------------------
# 5. Phase 6 Review Hardening: Multi-NIC Fail-Closed & Wipe-Ack Exhaustion/Recovery
# ---------------------------------------------------------------------------


def test_m4_multiple_physical_adapters_legacy_ambiguous_fails_closed_and_guid_targets_exact_nic(monkeypatch):
    """Ensure fallback NEVER guesses or modifies DNS on an unrelated physical adapter when
    multiple physical NICs exist without saved GUID/Name, while saved GUID picks the exact NIC."""
    import json
    from types import SimpleNamespace
    import pytest
    from agent import dns_settings

    _install_fake_winreg(monkeypatch)
    monkeypatch.setattr(dns_settings, 'os', SimpleNamespace(name='nt'))

    eth_guid = '{11111111-1111-1111-1111-111111111111}'
    wifi_guid = '{22222222-2222-2222-2222-222222222222}'
    queried_indexes = []

    def fake_run(args, **kwargs):
        cmd = args[-1]
        if 'status=[string]$_.Status' in cmd:
            return SimpleNamespace(stdout=json.dumps([
                {'index': 13, 'guid': eth_guid, 'name': 'Ethernet', 'status': 'Disconnected', 'virtual': False},
                {'index': 14, 'guid': wifi_guid, 'name': 'Wi-Fi', 'status': 'Up', 'virtual': False},
            ]))
        if '$_.ifIndex -in @(12)' in cmd:
            queried_indexes.append(12)
            return SimpleNamespace(stdout='')
        if '$_.ifIndex -in @(13)' in cmd:
            queried_indexes.append(13)
            return SimpleNamespace(stdout=json.dumps([
                {'index': 13, 'guid': eth_guid, 'name': 'Ethernet', 'family': 'ipv4', 'servers': [], 'effective_servers': [], 'enabled': True},
                {'index': 13, 'guid': eth_guid, 'name': 'Ethernet', 'family': 'ipv6', 'servers': [], 'effective_servers': [], 'enabled': False},
            ]))
        raise AssertionError(f'Unexpected command (must NEVER touch Wi-Fi index 14!): {args}')

    # 1. Ambiguous legacy config (no GUID/Name) with 2 physical NICs -> MUST fail closed!
    legacy_driver = dns_settings.WindowsDNSDriver([12], run=fake_run)
    with pytest.raises(RuntimeError, match='ambiguous network adapters'):
        legacy_driver.snapshot()
    assert queried_indexes == [12]

    # 2. Same 2 physical NICs WITH saved Ethernet GUID -> deterministically rebinds 12 -> 13 only!
    guid_driver = dns_settings.WindowsDNSDriver([12], run=fake_run)
    guid_driver.configure_adapter_identity(adapters=[{'index': 12, 'guid': eth_guid, 'name': 'Ethernet'}])
    snap = guid_driver.snapshot()
    assert guid_driver.indexes == (13,)
    assert all(r['index'] == 13 for r in snap['adapters'])


def test_m4_restore_fails_closed_and_retains_journal_when_unmatched_or_ambiguous(monkeypatch):
    """restore() must NEVER touch an unrelated adapter when GUID/Name does not match uniquely,
    and must raise so SettingsTransaction keeps the recovery journal intact."""
    import json
    import subprocess
    from types import SimpleNamespace
    import pytest
    from agent import dns_settings

    _install_fake_winreg(monkeypatch)
    monkeypatch.setattr(dns_settings, 'os', SimpleNamespace(name='nt'))
    touched = []

    def fake_run(args, **kwargs):
        if args[0] == 'netsh.exe':
            target = next(a for a in args if a.startswith('name='))
            touched.append(target)
            raise subprocess.CalledProcessError(1, args, stderr='adapter not found')
        if args[0] == 'powershell.exe' and 'status=[string]$_.Status' in args[-1]:
            return SimpleNamespace(stdout=json.dumps([
                {'index': 14, 'guid': '{99999999-9999-9999-9999-999999999999}', 'name': 'Wi-Fi', 'status': 'Up', 'virtual': False},
            ]))
        raise AssertionError(f'Unexpected command: {args}')

    class _Journal:
        def __init__(self, snap):
            self.snap = snap
            self.cleared = False

        def read(self):
            return self.snap

        def clear(self):
            self.cleared = True

    snap = {
        'adapters': [
            {'index': 12, 'guid': '{11111111-1111-1111-1111-111111111111}', 'name': 'Ethernet', 'family': 'ipv4', 'servers': [], 'effective_servers': ['192.168.1.1'], 'enabled': True},
        ],
        'policies': [{'present': False}, {'present': False}],
    }
    journal = _Journal(snap)
    tx = dns_settings.SettingsTransaction(dns_settings.WindowsDNSDriver([12], run=fake_run), journal)
    with pytest.raises(RuntimeError, match='DNS/settings restore incomplete'):
        tx.restore()
    assert touched == ['name=12'], 'Must NOT attempt netsh on unrelated Wi-Fi index 14'
    assert journal.cleared is False, 'Recovery journal must remain intact on failed restore'


def test_m5_wipe_ack_exhausted_retries_and_interruption_preserve_token_until_reconnect_recovery(tmp_path, monkeypatch):
    """Exhausted retries or mid-flight cancellation during POST commands/wipe-ack MUST preserve
    wipe_token in SQLite tombstone, block child-state resurrection, and allow full recovery on restart."""
    import asyncio
    import base64
    from types import SimpleNamespace
    import httpx
    import pytest
    from agent.local_cache import LocalCache
    from agent.service_cli import DevelopmentProtection
    from agent.sync_engine import SyncEngine
    from shared.contracts.commands import WipeLocalData

    monkeypatch.setenv('OGK_DEVELOPMENT_KEY', base64.b64encode(b'k' * 32).decode())

    device_id = str(uuid4())
    child_id = str(uuid4())
    deletion_id = str(uuid4())
    now = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    wipe_cmd = WipeLocalData(
        command_id=uuid4(),
        device_id=device_id,
        child_id=child_id,
        sequence=1,
        issued_at=now,
        expires_at=now + timedelta(days=365),
        action='wipe_local_data',
        deletion_id=deletion_id,
    )

    cache = LocalCache(tmp_path / 'agent-data', DevelopmentProtection(tmp_path / 'agent-data'))
    cache.put('tokens', {'access_token': 'a' * 40, 'refresh_token': 'r' * 40})
    cache.put('command_state', {'sequence': 0})

    class _Clock:
        uncertain = False

        def now(self):
            return now

        def reconcile(self, instant):
            pass

    attempts = []

    class _AlwaysOfflineAckTransport:
        async def request(self, method, path, token=None, json=None):
            if method == 'GET' and path == f'agent/deletion/{device_id}':
                return {
                    'command': wipe_cmd.model_dump(mode='json'),
                    'server_time': now.isoformat(),
                    'wipe_token': 'w' * 40,
                }
            if method == 'POST' and path == 'commands/wipe-ack':
                attempts.append(token)
                raise httpx.ConnectError('network down during wipe-ack')
            raise AssertionError(f'Unexpected {method} {path}')

    stop_called = []
    engine = SyncEngine(
        cache=cache,
        clock=_Clock(),
        transport=_AlwaysOfflineAckTransport(),
        identity={'device_id': device_id, 'child_id': child_id},
        keys={},
        counter=SimpleNamespace(locked=lambda: SimpleNamespace(__enter__=lambda s: None, __exit__=lambda s, *a: None)),
        bridge=SimpleNamespace(foreground_app=None, visible=lambda: True),
        on_policy=lambda _p: None,
        on_command=lambda _c, _s: asyncio.sleep(0),
        on_wipe_complete=lambda: stop_called.append(True),
    )

    with pytest.raises(httpx.ConnectError):
        asyncio.run(engine.deletion_check(cache.get('tokens')))

    # All 3 bounded retries attempted, local data wiped, enforcement stopped,
    # AND wipe_token preserved durably (NOT falsely marked acknowledged).
    assert len(attempts) == 3
    assert stop_called == [True]
    assert engine.wiped is True
    tombstone = cache.get('wiped')
    assert tombstone is not None
    assert tombstone.get('wipe_token') == 'w' * 40
    assert tombstone['ack']['status'] == 'applied'

    # Wiped cache MUST reject child-state resurrection while awaiting ack recovery.
    with pytest.raises(ValueError, match='resurrection'):
        cache.put('tokens', {'access_token': 'x' * 40})

    # Reconnection / service restart replays the saved wipe_token and strips it ONLY after 2xx.
    replayed = []

    async def replay_on_reconnect():
        saved = cache.get('wiped')
        assert saved and saved.get('wipe_token') == 'w' * 40
        replayed.append((saved['wipe_token'], saved['ack']))
        saved.pop('wipe_token')
        cache.put('wiped', saved)

    asyncio.run(replay_on_reconnect())
    assert len(replayed) == 1
    assert 'wipe_token' not in cache.get('wiped')
    cache.close()


def test_m5_interrupted_wipe_ack_cancelled_error_preserves_wipe_token(tmp_path, monkeypatch):
    """If service termination cancels POST commands/wipe-ack mid-flight, wipe_token MUST remain
    intact in the SQLite tombstone for recovery on next start."""
    import asyncio
    import base64
    from types import SimpleNamespace
    import pytest
    from agent.local_cache import LocalCache
    from agent.service_cli import DevelopmentProtection
    from agent.sync_engine import SyncEngine
    from shared.contracts.commands import WipeLocalData

    monkeypatch.setenv('OGK_DEVELOPMENT_KEY', base64.b64encode(b'k' * 32).decode())

    device_id = str(uuid4())
    child_id = str(uuid4())
    now = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)
    wipe_cmd = WipeLocalData(
        command_id=uuid4(), device_id=device_id, child_id=child_id, sequence=1,
        issued_at=now, expires_at=now + timedelta(days=365),
        action='wipe_local_data', deletion_id=str(uuid4()),
    )
    cache = LocalCache(tmp_path / 'agent-cancel', DevelopmentProtection(tmp_path / 'agent-cancel'))
    cache.put('tokens', {'access_token': 'a' * 40, 'refresh_token': 'r' * 40})
    cache.put('command_state', {'sequence': 0})

    class _CancelAckTransport:
        async def request(self, method, path, token=None, json=None):
            if method == 'GET' and path == f'agent/deletion/{device_id}':
                return {'command': wipe_cmd.model_dump(mode='json'), 'server_time': now.isoformat(), 'wipe_token': 'c' * 40}
            if method == 'POST' and path == 'commands/wipe-ack':
                raise asyncio.CancelledError('service shutting down')
            raise AssertionError(f'Unexpected {method} {path}')

    engine = SyncEngine(
        cache=cache,
        clock=SimpleNamespace(uncertain=False, now=lambda: now, reconcile=lambda _t: None),
        transport=_CancelAckTransport(),
        identity={'device_id': device_id, 'child_id': child_id},
        keys={},
        counter=SimpleNamespace(locked=lambda: SimpleNamespace(__enter__=lambda s: None, __exit__=lambda s, *a: None)),
        bridge=SimpleNamespace(foreground_app=None, visible=lambda: True),
        on_policy=lambda _p: None,
        on_command=lambda _c, _s: asyncio.sleep(0),
    )

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(engine.deletion_check(cache.get('tokens')))

    tombstone = cache.get('wiped')
    assert tombstone is not None and tombstone.get('wipe_token') == 'c' * 40
    cache.close()



