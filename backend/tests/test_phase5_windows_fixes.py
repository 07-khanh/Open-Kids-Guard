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
