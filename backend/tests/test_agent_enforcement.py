"""F1/F2 acceptance logic with deterministic clocks and fake OS/UI adapters."""
import hashlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import psutil
import pytest

from agent.app_enforcer import AppEnforcer, AppTiming, ExecutableHashes, IdentityFault
from agent.counter_store import CounterStore
from agent.enforcement_worker import EnforcementWorker, VisibilityUnavailable
from agent.time_enforcer import SessionObservation, TimeEnforcer, TimePolicy
from agent.tray_notices import TrayNotices
from shared.contracts.policy import AppRule


MONDAY = datetime(2026, 11, 30, 2, tzinfo=timezone.utc)  # Monday 09:00 VN
ACTIVE = SessionObservation(True, 0)


def counter(*, quota=3600, weekend=7200, bitmap="1" * 336, start=MONDAY, observation=ACTIVE, monotonic=0):
    return TimeEnforcer.provision(TimePolicy(quota, weekend, bitmap), start,
                                  monotonic=monotonic, observation=observation)


def tick(engine, second, observation=ACTIVE, wall=None):
    return engine.tick(monotonic=second, wall_time=wall or MONDAY + timedelta(seconds=second),
                       observation=observation)


def test_five_minute_idle_cutoff_including_exact_boundary():
    engine = counter()
    for second in range(1, 361):
        tick(engine, second, SessionObservation(True, second))
    assert engine.state.used_seconds == 300
    tick(engine, 361, ACTIVE)
    tick(engine, 362, ACTIVE)
    assert engine.state.used_seconds == 301


def test_idle_boundary_is_clipped_within_sampling_interval():
    engine = counter(observation=SessionObservation(True, 298))
    tick(engine, 5, SessionObservation(True, 303))
    assert engine.state.used_seconds == 2


def test_locked_sessions_and_sleep_gaps_do_not_count():
    engine = counter()
    tick(engine, 1, SessionObservation(False, 0))
    tick(engine, 2, SessionObservation(False, 0))
    tick(engine, 3, ACTIVE)
    tick(engine, 4, ACTIVE)
    tick(engine, 3604, ACTIVE)
    assert engine.state.used_seconds == 1


def test_three_hour_rollback_never_restores_quota_and_emits_once():
    engine = counter()
    tick(engine, 1)
    result = tick(engine, 2, wall=MONDAY - timedelta(hours=3) + timedelta(seconds=2))
    assert result.clock_fault.kind == "clock_rollback"
    assert result.remaining_seconds == 3598
    assert engine.state.trusted_time == MONDAY + timedelta(seconds=2)
    result = tick(engine, 3, wall=MONDAY - timedelta(hours=3) + timedelta(seconds=3))
    assert result.clock_fault is None
    assert result.remaining_seconds == 3597


def test_forward_wall_clock_cannot_create_a_fresh_day():
    engine = counter()
    tick(engine, 1, wall=MONDAY + timedelta(days=10))
    assert engine.state.period == "2026-11-30"
    assert engine.state.used_seconds == 1


def test_10_5_1_minute_warnings_and_final_60_seconds_are_the_grace():
    engine = counter(quota=660)
    warnings = []
    for second in range(1, 661):
        result = tick(engine, second)
        if result.warnings:
            warnings.append((second, result.warnings))
        assert result.lock_reason == ("quota" if second == 660 else None)
    assert warnings == [(60, (600,)), (360, (300,)), (600, (60,))]
    assert result.remaining_seconds == 0


def test_three_minute_quota_locks_at_180_without_extra_grace():
    engine = counter(quota=180)
    warnings = []
    for second in range(1, 181):
        result = tick(engine, second)
        warnings.extend(result.warnings)
    assert warnings == [60]
    assert result.lock_reason == "quota"
    assert engine.state.used_seconds == 180


def test_warnings_rearm_after_additional_time_grant_and_quota_increase():
    # 1. 3-minute base quota -> 1m warning -> +15m grant (+900s) -> 10m, 5m, 1m warnings all fire.
    engine = counter(quota=180)
    grant = [0]
    engine.remaining_override = lambda: max(0, 180 + grant[0] - engine.state.used_seconds)
    before = []
    for second in range(1, 125):
        before.extend(tick(engine, second).warnings)
    assert before == [60]
    grant[0] = 900
    after = []
    for second in range(125, 1081):
        res = tick(engine, second)
        after.extend(res.warnings)
    assert after == [600, 300, 60]
    assert res.lock_reason == "quota"

    # 2. Policy quota increase after all 10/5/1m warnings re-arms all three thresholds cleanly.
    engine2 = counter(quota=660)
    w_first = []
    for second in range(1, 611):
        w_first.extend(tick(engine2, second).warnings)
    assert w_first == [600, 300, 60]
    engine2.policy = TimePolicy(1500, 7200, "1" * 336)
    w_second = []
    for second in range(611, 1501):
        res2 = tick(engine2, second)
        w_second.extend(res2.warnings)
    assert w_second == [600, 300, 60]
    assert res2.lock_reason == "quota"


@pytest.mark.parametrize("weekday", range(7))
def test_all_seven_days_use_48_half_open_slots(weekday):
    start = MONDAY + timedelta(days=weekday, minutes=29, seconds=58)
    bitmap = list("1" * 336)
    bitmap[weekday * 48 + 19] = "0"  # 09:30, local time
    engine = counter(bitmap="".join(bitmap), start=start)
    def sample(second):
        return engine.tick(monotonic=second, wall_time=start + timedelta(seconds=second), observation=ACTIVE)
    assert sample(0).schedule_warning
    assert not sample(1).schedule_warning
    assert sample(1).lock_reason is None
    assert sample(2).lock_reason == "schedule"


def test_weekend_quota_and_trusted_midnight_rollover():
    friday = datetime(2026, 12, 4, 16, 59, 58, tzinfo=timezone.utc)
    engine = counter(quota=60, weekend=120, start=friday)
    engine.state.used_seconds = 55
    result = engine.tick(monotonic=4, wall_time=friday + timedelta(seconds=4), observation=ACTIVE)
    assert engine.state.period == "2026-12-05"
    assert engine.state.used_seconds == 2
    assert result.remaining_seconds == 118


def test_restart_preserves_usage_warnings_and_freezes_ambiguous_rollover(tmp_path):
    protection = SimpleNamespace(protect=lambda value: b"sealed:" + value,
                                 unprotect=lambda value: value.removeprefix(b"sealed:"))
    store = CounterStore(tmp_path / "counter.bin", protection)
    engine = counter(quota=660)
    for second in range(1, 61):
        tick(engine, second)
    store.save(engine.state)
    restored = TimeEnforcer(engine.policy, store.load(), monotonic=0, observation=ACTIVE)
    assert restored.state.used_seconds == 60
    assert restored.state.warned == {600}
    result = restored.tick(monotonic=86400, wall_time=MONDAY + timedelta(days=1), observation=ACTIVE)
    assert result.clock_fault.kind == "untrusted_reboot_time"
    assert restored.state.period == "2026-11-30"
    assert restored.state.used_seconds == 60
    assert result.warnings == ()
    restored.reconcile_time(MONDAY + timedelta(days=2))
    restored.tick(monotonic=86401, wall_time=MONDAY + timedelta(days=2, seconds=1), observation=ACTIVE)
    assert restored.state.period == "2026-12-02"
    assert restored.state.used_seconds == 1


def test_missing_or_corrupt_state_does_not_silently_provision_quota(tmp_path):
    store = CounterStore(tmp_path / "missing", SimpleNamespace(unprotect=lambda x: x))
    with pytest.raises(FileNotFoundError):
        store.load()
    store.path.write_bytes(b"invalid")
    with pytest.raises(ValueError):
        store.load()


@pytest.mark.parametrize("bitmap", ["1" * 335, "1" * 337, "x" * 336])
def test_reject_invalid_bitmap(bitmap):
    with pytest.raises(ValueError):
        counter(bitmap=bitmap)


class Process:
    def __init__(self, path, name=None):
        self.path = path
        self._name = name or path.name
        self.terminated = False

    def name(self):
        return self._name

    def exe(self):
        return str(self.path)

    def terminate(self):
        self.terminated = True


def rule(name, digest, action="block"):
    return AppRule(process_name=name, sha256=digest, action=action)


def test_renamed_notepad_to_game_is_blocked_by_enrolled_hash(tmp_path):
    original = tmp_path / "notepad.exe"
    original.write_bytes(b"enrolled executable")
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    renamed = original.rename(tmp_path / "game.exe")
    process = Process(renamed)
    events, notices = [], []
    AppEnforcer([rule("notepad.exe", digest)]).scan([process], blocked=events.append, notice=notices.append)
    assert process.terminated, notices
    assert events == ["game.exe"]  # basename only, no local path
    assert notices[0].name == "game.exe"
    assert notices[0].author == "Phụ huynh"


def test_name_or_hash_block_wins_over_allow_and_familiar_filename(tmp_path):
    path = tmp_path / "notepad.exe"
    path.write_bytes(b"different executable")
    process = Process(path)
    enforcer = AppEnforcer([rule("notepad.exe", "0" * 64, "allow"),
                            rule("NOTEPAD.EXE", "1" * 64)])
    enforcer.scan([process], blocked=lambda _: None, notice=lambda _: None)
    assert process.terminated


def test_trusted_emergency_identity_precedes_app_block(tmp_path):
    path = tmp_path / "emergency.exe"
    path.write_bytes(b"trusted emergency tool")
    digest = ExecutableHashes().digest(path)
    process = Process(path)
    AppEnforcer([rule(path.name, digest)], emergency_hashes={digest}).scan(
        [process], blocked=lambda _: pytest.fail("emergency blocked"), notice=lambda _: None)
    assert not process.terminated


def test_cache_invalidates_on_rewrite_and_atomic_replacement(tmp_path):
    path = tmp_path / "game.exe"
    path.write_bytes(b"old")
    hashes = ExecutableHashes()
    old = hashes.digest(path)
    assert hashes.digest(path) == old
    path.write_bytes(b"new")
    assert hashes.digest(path) != old
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"newest")
    replacement.replace(path)
    assert hashes.digest(path) == hashlib.sha256(b"newest").hexdigest()


def test_executable_hash_cache_hits_settled_files_and_rejects_same_tick_rewrite(tmp_path, monkeypatch):
    import os

    path = tmp_path / "game.exe"
    path.write_bytes(b"old")
    # Pin clock to the file's mtime to simulate Windows NTFS 15.6ms tick granularity.
    mtime_ns = path.stat().st_mtime_ns
    clock = [mtime_ns]
    reads = []
    real_digest = hashlib.file_digest

    def counted_digest(stream, algorithm):
        reads.append(algorithm)
        return real_digest(stream, algorithm)

    monkeypatch.setattr(hashlib, "file_digest", counted_digest)
    hashes = ExecutableHashes(clock_ns=lambda: clock[0])

    # Within the timestamp-granularity window, same-size rewrite with identical mtime must not return stale digest.
    first = hashes.digest(path)
    path.write_bytes(b"new")
    os.utime(path, ns=(mtime_ns, mtime_ns))
    second = hashes.digest(path)
    assert second == hashlib.sha256(b"new").hexdigest() != first

    # Once wall clock advances past the granularity window, steady-state file hits cache without re-reading.
    clock[0] = mtime_ns + ExecutableHashes.RACY_WINDOW_NS + 1
    assert hashes.digest(path) == second
    reads_after_populate = len(reads)
    assert hashes.digest(path) == second
    assert len(reads) == reads_after_populate

    # Wall-clock rollback never trusts a cached digest.
    clock[0] -= 10
    assert hashes.digest(path) == second
    assert len(reads) == reads_after_populate + 1

    # Atomic replacement with preserved old mtime still invalidates via inode/file-id change.
    clock[0] = mtime_ns + ExecutableHashes.RACY_WINDOW_NS + 10
    assert hashes.digest(path) == second
    replacement = tmp_path / "replacement.exe"
    replacement.write_bytes(b"rep")
    os.utime(replacement, ns=(mtime_ns, mtime_ns))
    replacement.replace(path)
    assert hashes.digest(path) == hashlib.sha256(b"rep").hexdigest()


def test_executable_hash_handles_windows_findfirstfile_zero_identity_fallback(tmp_path, monkeypatch):
    path = tmp_path / "game.exe"
    path.write_bytes(b"enrolled executable")
    real_stat = path.__class__.stat

    def fallback_stat(self, *args, **kwargs):
        result = real_stat(self, *args, **kwargs)
        if self == path:
            return SimpleNamespace(
                st_dev=0, st_ino=0, st_size=result.st_size,
                st_mtime_ns=result.st_mtime_ns, st_ctime_ns=result.st_ctime_ns,
                st_birthtime_ns=getattr(result, "st_birthtime_ns", result.st_ctime_ns),
            )
        return result

    monkeypatch.setattr(path.__class__, "stat", fallback_stat)
    assert ExecutableHashes().digest(path) == hashlib.sha256(b"enrolled executable").hexdigest()


def test_unreadable_identity_and_termination_failure_are_visible(tmp_path):
    notices = []
    process = Process(tmp_path / "missing.exe")
    AppEnforcer().scan([process], blocked=lambda _: pytest.fail("false blocked event"), notice=notices.append)
    assert notices
    assert not process.terminated
    path = tmp_path / "game.exe"
    path.write_bytes(b"game")
    process = Process(path)
    def deny():
        raise psutil.AccessDenied(123)
    process.terminate = deny
    notices.clear()
    AppEnforcer([rule(path.name, "0" * 64)]).scan([process], blocked=lambda _: pytest.fail("false success"), notice=notices.append)
    assert notices


def worker(tmp_path, quota=180, app_rules=(), monotonic=0):
    engine = counter(quota=quota, monotonic=monotonic)
    policy = SimpleNamespace(daily_quotas=SimpleNamespace(weekday_seconds=quota, weekend_seconds=7200),
        weekly_schedule="1" * 336, timezone="Asia/Ho_Chi_Minh", expires_at=MONDAY + timedelta(days=7),
        device_id=uuid4(), child_id=uuid4(), policy_id=uuid4(), app_rules=app_rules)
    events, security, notices, locks = [], [], [], []
    tray = SimpleNamespace(visible=lambda: True, recover=lambda: None, notice=notices.append)
    store = CounterStore(tmp_path / "counter", SimpleNamespace(protect=lambda value: value))
    instance = EnforcementWorker(policy=policy, counter=engine, store=store,
        session=SimpleNamespace(observe=lambda: ACTIVE, lock=lambda: locks.append(True)),
        processes=lambda: [], activity_sink=events.append, security_sink=security.append, tray=tray)
    return instance, events, security, notices, locks


def test_worker_persists_emits_exact_f3_and_security_separately_and_locks(tmp_path):
    instance, events, security, notices, locks = worker(tmp_path)
    for second in range(1, 181):
        instance.step(monotonic=second, wall_time=MONDAY - timedelta(hours=3) + timedelta(seconds=second))
    assert len(security) == 1
    assert security[0].type == "clock_rollback"
    assert [event.type for event in events] == ["quota_warning", "locked"]
    assert locks == [True]
    assert all(set(event.model_dump()) == {"ts", "device_id", "child_id", "type", "subject", "duration_sec", "policy_id"} for event in events)
    assert instance.store.path.exists()
    assert notices


def test_worker_block_event_and_notice(tmp_path):
    path = tmp_path / "game.exe"
    path.write_bytes(b"blocked")
    instance, events, _, notices, _ = worker(tmp_path, app_rules=[rule("notepad.exe", ExecutableHashes().digest(path))])
    process = Process(path)
    instance.processes = lambda: [process]
    instance.step(monotonic=1, wall_time=MONDAY + timedelta(seconds=1))
    assert events[0].type == "blocked_app"
    assert events[0].subject == "game.exe"
    assert notices[0].name == "game.exe"


def test_per_app_daily_limit_enforces_persists_survives_rename_and_resets_next_day(tmp_path):
    class MemoryCache(dict):
        def get(self, key, default=None):
            return super().get(key, default)
        def put(self, key, value):
            self[key] = value

    game = tmp_path / "game.exe"
    game.write_bytes(b"limited game binary")
    study = tmp_path / "study.exe"
    study.write_bytes(b"unlimited study binary")
    game_hash = ExecutableHashes().digest(game)
    study_hash = ExecutableHashes().digest(study)

    app_rules = [
        AppRule(process_name="game.exe", sha256=game_hash, action="allow", daily_limit_seconds=2),
        AppRule(process_name="study.exe", sha256=study_hash, action="allow", daily_limit_seconds=None),
    ]
    instance, events, _, notices, _ = worker(tmp_path, quota=3600, app_rules=app_rules)
    cache = MemoryCache()
    instance.app_timing = AppTiming(cache)
    game_proc = Process(game)
    study_proc = Process(study)
    instance.processes = lambda: [game_proc, study_proc]
    instance.foreground = lambda: "game.exe"

    # First active second: app_start recorded and 1s charged (< 2s limit -> still allowed).
    instance.step(monotonic=1, wall_time=MONDAY + timedelta(seconds=1))
    assert not game_proc.terminated and not study_proc.terminated

    # Second active second charges game.exe to its exact 2s limit -> terminated with explanation; study.exe untouched.
    instance.step(monotonic=2, wall_time=MONDAY + timedelta(seconds=2))
    assert game_proc.terminated
    assert not study_proc.terminated
    assert any(e.type == "blocked_app" and e.subject == "game.exe" for e in events)
    assert any(n.name == "game.exe" and "hết thời gian" in n.reason for n in notices)

    # Renaming the exhausted binary cannot bypass its enrolled daily budget.
    renamed = game.rename(tmp_path / "disguised.exe")
    disguised_proc = Process(renamed)
    instance.processes = lambda: [disguised_proc]
    instance.scan_apps()
    assert disguised_proc.terminated

    # Next trusted day resets the per-app daily budget.
    next_day = MONDAY + timedelta(days=1)
    instance.counter.reconcile_time(next_day)
    instance.step(monotonic=3, wall_time=next_day, scan_apps=False)
    fresh_proc = Process(renamed)
    instance.processes = lambda: [fresh_proc]
    instance.scan_apps()
    assert not fresh_proc.terminated


def test_worker_refuses_hidden_companion_and_persistence_failure(tmp_path):
    instance, events, _, _, locks = worker(tmp_path)
    instance.tray.visible = lambda: False
    with pytest.raises(VisibilityUnavailable):
        instance.step(monotonic=1, wall_time=MONDAY)
    assert instance.counter.state.used_seconds == 0
    instance.tray.visible = lambda: True
    instance.store.save = lambda _: (_ for _ in ()).throw(OSError("disk full"))
    with pytest.raises(OSError):
        instance.step(monotonic=1, wall_time=MONDAY)
    assert not locks and not events


def test_visibility_recovery_stops_after_fifteen_seconds_without_collecting(tmp_path, monkeypatch):
    import asyncio
    from agent import enforcement_worker

    instance, events, security, _, locks = worker(tmp_path)
    now = [0]
    recoveries = []
    instance.tray.visible = lambda: False
    instance.tray.recover = lambda: recoveries.append(now[0])

    async def sleep(seconds):
        now[0] += seconds

    monkeypatch.setattr(enforcement_worker, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(enforcement_worker, "asyncio", SimpleNamespace(to_thread=asyncio.to_thread, sleep=sleep))
    with pytest.raises(VisibilityUnavailable, match="fifteen seconds"):
        asyncio.run(instance._time_loop())
    assert recoveries == list(range(15))
    assert not events and not security and not locks
    assert instance.counter.state.used_seconds == 0


def test_expired_policy_suspends_restrictions_with_notice(tmp_path):
    instance, events, _, notices, locks = worker(tmp_path, quota=0)
    instance.policy.expires_at = MONDAY
    instance.step(monotonic=1, wall_time=MONDAY + timedelta(seconds=1))
    assert not events and not locks
    assert len(notices) == 1


def test_companion_notice_requires_actual_ui_acknowledgement():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from agent.app_enforcer import AppDecision

    ready = Event()
    shown = []
    bridge = TrayNotices(visible=lambda: True, recover=lambda: None, deliver=shown.append)
    # Signal the consumer only after the producer actually enqueues its message.
    original_put = bridge._queue.put_nowait
    def enqueue(value):
        original_put(value)
        ready.set()
    bridge._queue.put_nowait = enqueue
    with ThreadPoolExecutor() as executor:
        result = executor.submit(bridge.notice, AppDecision("game.exe", "Blocked"))
        assert ready.wait(1)
        assert not result.done()
        bridge.drain()
        result.result(timeout=1)
    assert shown[0].name == "game.exe"
    bridge = TrayNotices(visible=lambda: True, recover=lambda: None, deliver=shown.append, timeout=0)
    with pytest.raises(RuntimeError, match="did not display"):
        bridge.notice(AppDecision("game.exe", "Blocked"))


def test_slow_app_scan_does_not_delay_quota_lock_and_cancellation_stops_worker(tmp_path):
    import asyncio
    import time
    from threading import Event

    # EnforcementWorker._time_loop() ticks against real time.monotonic(); anchor the counter
    # to the same monotonic clock (as service_runtime/service_cli do) so high host uptime
    # (>4.6d weekend rollover or >7d policy expiry) does not distort the test clock.
    instance, _, _, _, locks = worker(tmp_path, quota=0, monotonic=time.monotonic())
    hashing, release, locked = Event(), Event(), Event()
    instance.session.lock = lambda: (locks.append(True), locked.set())
    def slow_scan():
        hashing.set()
        release.wait(3)
    instance.scan_apps = slow_scan

    async def exercise():
        task = asyncio.create_task(instance.run())
        try:
            assert await asyncio.to_thread(hashing.wait, 1)
            assert await asyncio.to_thread(locked.wait, 1)
            assert not release.is_set()
        finally:
            task.cancel()
            release.set()
            with pytest.raises(asyncio.CancelledError):
                await task
    asyncio.run(exercise())
    assert locks
    assert instance._stopped


def test_visibility_loss_after_hash_prevents_termination(tmp_path):
    path = tmp_path / "game.exe"
    path.write_bytes(b"blocked")
    process = Process(path)
    visibility = iter([True, False])
    AppEnforcer([rule(path.name, "0" * 64)]).scan([process],
        blocked=lambda _: pytest.fail("terminated without visibility"), notice=lambda _: None,
        permitted=lambda: next(visibility))
    assert not process.terminated


def test_same_file_change_during_hash_is_an_identity_fault(tmp_path, monkeypatch):
    path = tmp_path / "game.exe"
    path.write_bytes(b"initial")
    file_digest = hashlib.file_digest
    def mutate(stream, algorithm):
        result = file_digest(stream, algorithm)
        path.write_bytes(b"changed while reading")
        return result
    monkeypatch.setattr(hashlib, "file_digest", mutate)
    with pytest.raises(IdentityFault, match="executable_changed") as exc_info:
        ExecutableHashes().digest(path)
    fault = exc_info.value
    assert fault.stage == "opened_fstat->after_fstat"
    assert set(fault.expected) == {"dev", "ino", "size", "mtime_ns", "ctime_ns", "birthtime_ns"}
    assert set(fault.actual) == {"dev", "ino", "size", "mtime_ns", "ctime_ns", "birthtime_ns"}
    assert fault.expected["size"] == len(b"initial")
    assert fault.actual["size"] == len(b"changed while reading")
    assert "size:" in str(fault)


def test_atomic_replacement_during_hash_is_an_identity_fault(tmp_path, monkeypatch):
    path = tmp_path / "game.exe"
    path.write_bytes(b"old")
    replacement = tmp_path / "replacement.exe"
    replacement.write_bytes(b"new")
    real_stat = path.__class__.stat
    calls = 0

    def stat_with_post_close_replace(self, *args, **kwargs):
        nonlocal calls
        if self == path:
            calls += 1
            if calls == 2:
                replacement.replace(path)
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(path.__class__, "stat", stat_with_post_close_replace)
    with pytest.raises(IdentityFault, match="executable_changed") as exc_info:
        ExecutableHashes().digest(path)
    assert exc_info.value.stage == "opened_fstat->after_stat"
    assert "ino:" in str(exc_info.value)


def test_windows_stat_creation_time_vs_fstat_change_time_asymmetry(tmp_path, monkeypatch):
    import os

    path = tmp_path / "game.exe"
    path.write_bytes(b"new")
    creation_ns = 1796085807545050400
    change_ns = 1796085807547059900
    dev, ino, size = 7211069873472777972, 1125899906881319, 3

    stat_result = SimpleNamespace(
        st_dev=dev, st_ino=ino, st_size=size,
        st_mtime_ns=change_ns, st_ctime_ns=creation_ns, st_birthtime_ns=creation_ns,
    )
    fstat_result = SimpleNamespace(
        st_dev=dev, st_ino=ino, st_size=size,
        st_mtime_ns=change_ns, st_ctime_ns=change_ns, st_birthtime_ns=creation_ns,
    )
    real_stat = path.__class__.stat
    monkeypatch.setattr(path.__class__, "stat", lambda self, *a, **kw: stat_result if self == path else real_stat(self, *a, **kw))
    monkeypatch.setattr(os, "fstat", lambda fd: fstat_result)

    # Observed Windows Python 3.13 asymmetry (stat.st_ctime_ns == CreationTime, fstat.st_ctime_ns == ChangeTime) succeeds.
    hashes = ExecutableHashes(clock_ns=lambda: change_ns, use_birthtime=True)
    assert hashes.digest(path) == hashlib.sha256(b"new").hexdigest()

    # In-place ChangeTime advance during hashing still fails visibly at opened_fstat->after_fstat.
    fstat_calls = iter([
        fstat_result,
        SimpleNamespace(
            st_dev=dev, st_ino=ino, st_size=size,
            st_mtime_ns=change_ns, st_ctime_ns=change_ns + 2_000_000, st_birthtime_ns=creation_ns,
        ),
    ])
    monkeypatch.setattr(os, "fstat", lambda fd: next(fstat_calls))
    with pytest.raises(IdentityFault, match="executable_changed") as exc_info:
        ExecutableHashes(clock_ns=lambda: change_ns, use_birthtime=True).digest(path)
    assert exc_info.value.stage == "opened_fstat->after_fstat"
    assert "ctime_ns:" in str(exc_info.value)

    # Real replacement changing file ID or creation time between stat() and open() still fails visibly.
    swapped_fstat = SimpleNamespace(
        st_dev=dev, st_ino=ino + 1, st_size=size,
        st_mtime_ns=change_ns, st_ctime_ns=change_ns, st_birthtime_ns=creation_ns + 1,
    )
    monkeypatch.setattr(os, "fstat", lambda fd: swapped_fstat)
    with pytest.raises(IdentityFault, match="executable_changed") as exc_info:
        ExecutableHashes(clock_ns=lambda: change_ns, use_birthtime=True).digest(path)
    assert exc_info.value.stage == "before_stat->opened_fstat"
    assert "ino:" in str(exc_info.value) and "birthtime_ns:" in str(exc_info.value)


def test_missing_executable_reports_identity_unavailable_not_changed(tmp_path):
    with pytest.raises(IdentityFault, match="executable_identity_unavailable") as exc_info:
        ExecutableHashes().digest(tmp_path / "missing.exe")
    assert exc_info.value.stage is None


def test_non_utc_anchor_is_normalized_and_naive_anchor_rejected():
    from zoneinfo import ZoneInfo
    local = MONDAY.astimezone(ZoneInfo("Asia/Ho_Chi_Minh"))
    engine = counter(start=local)
    assert engine.state.trusted_time.tzinfo == timezone.utc
    with pytest.raises(ValueError):
        counter(start=MONDAY.replace(tzinfo=None))


def test_windows_process_adapter_scopes_child_session_and_exempts_system(monkeypatch):
    import sys
    from agent import platform_adapters

    processes = [SimpleNamespace(pid=101, username=lambda: "LAB\\child"),
                 SimpleNamespace(pid=102, username=lambda: "LAB\\other"),
                 SimpleNamespace(pid=103, username=lambda: "NT AUTHORITY\\SYSTEM")]
    monkeypatch.setitem(sys.modules, "win32ts", SimpleNamespace(ProcessIdToSessionId=lambda pid: 2 if pid == 102 else 1))
    monkeypatch.setitem(sys.modules, "pywintypes", SimpleNamespace(error=OSError))
    monkeypatch.setattr(platform_adapters.psutil, "process_iter", lambda: processes)
    adapter = object.__new__(platform_adapters.WindowsProcesses)
    adapter.session_id = 1
    assert list(adapter()) == [processes[0]]


def test_app_enforcer_explains_before_termination_and_aborts_if_notice_fails(tmp_path):
    path = tmp_path / "blocked.exe"
    path.write_bytes(b"blocked")
    digest = ExecutableHashes().digest(path)
    order = []

    class OrderedProcess(Process):
        def terminate(self):
            order.append("terminate")
            super().terminate()

    proc = OrderedProcess(path)
    AppEnforcer([rule(path.name, digest)]).scan(
        [proc],
        blocked=lambda _: order.append("blocked"),
        notice=lambda _: order.append("notice"),
    )
    assert order == ["notice", "terminate", "blocked"]
    assert proc.terminated

    proc2 = OrderedProcess(path)
    with pytest.raises(RuntimeError, match="companion lost"):
        AppEnforcer([rule(path.name, digest)]).scan(
            [proc2],
            blocked=lambda _: pytest.fail("must not emit blocked if notice failed"),
            notice=lambda _: (_ for _ in ()).throw(RuntimeError("companion lost")),
        )
    assert not proc2.terminated


def test_worker_pauses_between_lock_explanation_and_native_lock_and_aborts_on_stop(tmp_path):
    import threading
    import time

    # 1. Schedule boundary lock: explanation arrives BEFORE lock, separated by pre_lock_delay.
    start = MONDAY + timedelta(minutes=29, seconds=59)
    bitmap = list("1" * 336)
    bitmap[19] = "0"  # Monday 09:30 local time blocked
    engine = counter(quota=3600, bitmap="".join(bitmap), start=start)
    policy = SimpleNamespace(
        daily_quotas=SimpleNamespace(weekday_seconds=3600, weekend_seconds=7200),
        weekly_schedule="".join(bitmap), timezone="Asia/Ho_Chi_Minh",
        expires_at=MONDAY + timedelta(days=7), device_id=uuid4(), child_id=uuid4(),
        policy_id=uuid4(), app_rules=(),
    )
    events, notices, locks, timestamps = [], [], [], {}

    def record_notice(decision):
        notices.append(decision)
        if "khóa" in decision.reason:
            timestamps["notice"] = time.monotonic()

    def record_lock():
        timestamps["lock"] = time.monotonic()
        locks.append(True)

    tray = SimpleNamespace(visible=lambda: True, recover=lambda: None, notice=record_notice)
    store = CounterStore(tmp_path / "sched_counter", SimpleNamespace(protect=lambda value: value))
    instance = EnforcementWorker(
        policy=policy, counter=engine, store=store,
        session=SimpleNamespace(observe=lambda: ACTIVE, lock=record_lock),
        processes=lambda: [], activity_sink=events.append, security_sink=lambda _: None,
        tray=tray, pre_lock_delay=0.08,
    )
    instance.step(monotonic=1, wall_time=start + timedelta(seconds=1), scan_apps=False)
    assert locks == [True]
    assert any("Đã đến giờ nghỉ theo lịch" in n.reason and "khóa sau vài giây" in n.reason for n in notices)
    assert timestamps["lock"] - timestamps["notice"] >= 0.06
    assert any(e.type == "locked" for e in events)

    # 2. If worker stops during the pre-lock delay, wait wakes immediately and does NOT lock.
    locks.clear()
    events.clear()
    engine2 = counter(quota=3600, bitmap="".join(bitmap), start=start)
    store2 = CounterStore(tmp_path / "sched_counter2", SimpleNamespace(protect=lambda value: value))
    instance2 = EnforcementWorker(
        policy=policy, counter=engine2, store=store2,
        session=SimpleNamespace(observe=lambda: ACTIVE, lock=lambda: locks.append(True)),
        processes=lambda: [], activity_sink=events.append, security_sink=lambda _: None,
        tray=SimpleNamespace(visible=lambda: True, recover=lambda: None, notice=lambda _: None),
        pre_lock_delay=3.0,
    )

    def cancel_soon():
        time.sleep(0.05)
        instance2._stopped = True
        instance2._stop_event.set()

    canceller = threading.Thread(target=cancel_soon)
    canceller.start()
    started = time.monotonic()
    instance2.step(monotonic=1, wall_time=start + timedelta(seconds=1), scan_apps=False)
    elapsed = time.monotonic() - started
    canceller.join(timeout=1.0)
    assert elapsed < 1.0
    assert locks == []
    assert not any(e.type == "locked" for e in events)


def test_foreground_coalescing_1_hour_volume_and_rapid_switch_fractional_attribution(tmp_path):
    # 1. One full active hour (3,600s) coalesces to exactly 60 app_stop events (60x reduction).
    instance, events, _, _, _ = worker(tmp_path, quota=7200)
    instance.foreground = lambda: "study.exe"
    for second in range(1, 3601):
        instance.step(monotonic=second, wall_time=MONDAY + timedelta(seconds=second), scan_apps=False)
    instance.flush()
    stops = [e for e in events if e.type == "app_stop"]
    assert instance.counter.state.used_seconds == 3600
    assert sum(e.duration_sec for e in stops) == 3600
    assert len(stops) == 60
    assert all(e.duration_sec == 60 for e in stops)

    # 2. Rapid 1-second alternating switching preserves 100% of attributed time (0s dropped).
    for sub in ("alt1", "alt06", "idle"):
        (tmp_path / sub).mkdir()
    inst2, ev2, _, _, _ = worker(tmp_path / "alt1", quota=3600)
    fg = ["a.exe"]
    inst2.foreground = lambda: fg[0]
    for second in range(1, 21):
        fg[0] = "a.exe" if second % 2 == 1 else "b.exe"
        inst2.step(monotonic=second, wall_time=MONDAY + timedelta(seconds=second), scan_apps=False)
    inst2.flush()
    a_sec = sum(e.duration_sec for e in ev2 if e.type == "app_stop" and e.subject == "a.exe")
    b_sec = sum(e.duration_sec for e in ev2 if e.type == "app_stop" and e.subject == "b.exe")
    assert inst2.counter.state.used_seconds == 20
    assert (a_sec, b_sec) == (10, 10)

    # 3. Sub-second (0.6s) alternating switching preserves fractional carry across switches.
    inst3, ev3, _, _, _ = worker(tmp_path / "alt06", quota=3600)
    fg3 = ["a.exe"]
    inst3.foreground = lambda: fg3[0]
    for step_idx in range(1, 21):
        fg3[0] = "a.exe" if step_idx % 2 == 1 else "b.exe"
        mono = step_idx * 0.6
        inst3.step(monotonic=mono, wall_time=MONDAY + timedelta(seconds=mono), scan_apps=False)
    inst3.flush()
    a_sub = sum(e.duration_sec for e in ev3 if e.type == "app_stop" and e.subject == "a.exe")
    b_sub = sum(e.duration_sec for e in ev3 if e.type == "app_stop" and e.subject == "b.exe")
    assert round(inst3.counter.state.used_seconds, 6) == 12.0
    assert (a_sub, b_sub) == (6, 6)

    # 4. Idle clipping attributes final pre-idle delta to outgoing app before flushing.
    inst4, ev4, _, _, _ = worker(tmp_path / "idle", quota=3600)
    obs = [SessionObservation(True, 298)]
    inst4.session.observe = lambda: obs[0]
    inst4.foreground = lambda: "editor.exe"
    inst4.step(monotonic=1, wall_time=MONDAY + timedelta(seconds=1), scan_apps=False)
    obs[0] = SessionObservation(True, 303)  # 5s elapsed, 2s pre-idle active clipped
    inst4.step(monotonic=6, wall_time=MONDAY + timedelta(seconds=6), scan_apps=False)
    editor_sec = sum(e.duration_sec for e in ev4 if e.type == "app_stop" and e.subject == "editor.exe")
    assert inst4.counter.state.used_seconds == 3
    assert editor_sec == 3

    # 5. Midnight rollover flushes pre-midnight interval under previous day and attributes post-midnight separately.
    friday = datetime(2026, 12, 4, 16, 59, 55, tzinfo=timezone.utc)  # 23:59:55 VN
    eng5 = counter(quota=3600, weekend=7200, start=friday)
    pol5 = SimpleNamespace(
        daily_quotas=SimpleNamespace(weekday_seconds=3600, weekend_seconds=7200),
        weekly_schedule="1" * 336, timezone="Asia/Ho_Chi_Minh",
        expires_at=friday + timedelta(days=7), device_id=uuid4(), child_id=uuid4(),
        policy_id=uuid4(), app_rules=(),
    )
    ev5 = []
    inst5 = EnforcementWorker(
        policy=pol5, counter=eng5,
        store=CounterStore(tmp_path / "mid", SimpleNamespace(protect=lambda v: v)),
        session=SimpleNamespace(observe=lambda: ACTIVE, lock=lambda: None),
        processes=lambda: [], activity_sink=ev5.append, security_sink=lambda _: None,
        tray=SimpleNamespace(visible=lambda: True, recover=lambda: None, notice=lambda _: None),
        foreground=lambda: "night.exe",
    )
    inst5.step(monotonic=3, wall_time=friday + timedelta(seconds=3), scan_apps=False)  # 23:59:58 VN (3s)
    inst5.step(monotonic=7, wall_time=friday + timedelta(seconds=7), scan_apps=False)  # 00:00:02 VN (2s post-midnight)
    inst5.flush()
    stops5 = [e for e in ev5 if e.type == "app_stop"]
    assert len(stops5) == 2
    assert stops5[0].duration_sec == 3 and stops5[0].ts < datetime(2026, 12, 4, 17, 0, tzinfo=timezone.utc)
    assert stops5[1].duration_sec == 2 and stops5[1].ts >= datetime(2026, 12, 4, 17, 0, tzinfo=timezone.utc)


def test_multi_rename_app_budget_accumulates_by_enrolled_sha256_via_worker(tmp_path):
    """P1-3: Running copies a.exe + b.exe of an enrolled binary shares one canonical SHA-256 budget."""
    from agent.app_enforcer import AppTiming
    from agent.local_cache import LocalCache

    binary_a = tmp_path / "a.exe"
    binary_b = tmp_path / "b.exe"
    binary_a.write_bytes(b"enrolled-game-binary-v1")
    binary_b.write_bytes(b"enrolled-game-binary-v1")
    game_hash = hashlib.sha256(b"enrolled-game-binary-v1").hexdigest()

    protection = SimpleNamespace(protect=lambda v: v, unprotect=lambda v: v)
    cache = LocalCache(tmp_path / "cache", protection)
    app_timing = AppTiming(cache)
    rule = SimpleNamespace(process_name="game.exe", sha256=game_hash, action="allow", daily_limit_seconds=600, group=None)

    proc_a = Process(binary_a)
    proc_a.pid = 101
    proc_b = Process(binary_b)
    proc_b.pid = 202
    active_proc = [proc_a]
    fg_name = ["a.exe"]
    fg_pid = [101]

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    inst, events, _, notices, _ = worker(run_dir, quota=3600, app_rules=(rule,))
    inst.app_timing = app_timing
    inst.processes = lambda: list(active_proc)
    inst.foreground = lambda: fg_name[0]
    inst.foreground_pid = lambda: fg_pid[0]

    # Run copy a.exe for 400s (under 600s limit): must stay allowed.
    for tick in range(1, 101):
        inst.step(monotonic=tick * 4, wall_time=MONDAY + timedelta(seconds=tick * 4), scan_apps=False)
    inst.scan_apps()
    assert not proc_a.terminated
    assert app_timing.used_hash(inst.counter.state.period, game_hash) == 400

    # Rename/copy to b.exe and run 200s more -> total 600s hits enrolled limit and terminates b.exe.
    active_proc[0] = proc_b
    fg_name[0] = "b.exe"
    fg_pid[0] = 202
    for tick in range(101, 151):
        inst.step(monotonic=tick * 4, wall_time=MONDAY + timedelta(seconds=tick * 4), scan_apps=False)
    assert app_timing.used_hash(inst.counter.state.period, game_hash) == 600
    inst.scan_apps()
    assert proc_b.terminated
    assert any(e.type == "blocked_app" and e.subject == "b.exe" for e in events)
    assert any("hết thời gian" in n.reason for n in notices)
    # Neither full paths nor window titles are persisted in local app_usage cache.
    stored = cache.get("app_usage", {})
    assert str(tmp_path) not in str(stored)
    cache.close()


def test_shared_desktop_app_group_budgets_enforce_independent_counters(tmp_path):
    """P2-1: Two enrolled game binaries share one 45-min games group budget while study stays unlimited."""
    from agent.app_enforcer import AppTiming
    from agent.local_cache import LocalCache

    study_bin = tmp_path / "study1.exe"
    game1_bin = tmp_path / "game1.exe"
    game2_bin = tmp_path / "renamed_game2.exe"
    study_bin.write_bytes(b"study-binary")
    game1_bin.write_bytes(b"game-one-binary")
    game2_bin.write_bytes(b"game-two-binary")
    study_hash = hashlib.sha256(b"study-binary").hexdigest()
    game1_hash = hashlib.sha256(b"game-one-binary").hexdigest()
    game2_hash = hashlib.sha256(b"game-two-binary").hexdigest()

    protection = SimpleNamespace(protect=lambda v: v, unprotect=lambda v: v)
    cache = LocalCache(tmp_path / "grp-cache", protection)
    app_timing = AppTiming(cache)
    rules = (
        SimpleNamespace(process_name="study1.exe", sha256=study_hash, action="allow", daily_limit_seconds=None, group="study"),
        SimpleNamespace(process_name="game1.exe", sha256=game1_hash, action="allow", daily_limit_seconds=None, group="games"),
        SimpleNamespace(process_name="game2.exe", sha256=game2_hash, action="allow", daily_limit_seconds=None, group="games"),
    )
    group_rules = (
        SimpleNamespace(group="study", daily_limit_seconds=None),
        SimpleNamespace(group="games", daily_limit_seconds=2700),  # 45 minutes shared
    )
    proc_study = Process(study_bin)
    proc_game1 = Process(game1_bin)
    proc_game2 = Process(game2_bin)
    proc_study.pid, proc_game1.pid, proc_game2.pid = 10, 20, 30

    eng = counter(quota=10000, weekend=10000)
    pol = SimpleNamespace(
        daily_quotas=SimpleNamespace(weekday_seconds=10000, weekend_seconds=10000),
        weekly_schedule="1" * 336, timezone="Asia/Ho_Chi_Minh",
        expires_at=MONDAY + timedelta(days=7), device_id=uuid4(), child_id=uuid4(),
        policy_id=uuid4(), app_rules=rules, app_group_rules=group_rules,
    )
    events, notices = [], []
    running = [proc_study]
    fg = [("study1.exe", 10)]
    inst = EnforcementWorker(
        policy=pol, counter=eng,
        store=CounterStore(tmp_path / "grp-run", SimpleNamespace(protect=lambda v: v)),
        session=SimpleNamespace(observe=lambda: ACTIVE, lock=lambda: None),
        processes=lambda: list(running),
        activity_sink=events.append, security_sink=lambda _: None,
        tray=SimpleNamespace(visible=lambda: True, recover=lambda: None, notice=notices.append),
        foreground=lambda: fg[0][0], foreground_pid=lambda: fg[0][1],
    )
    inst.app_timing = app_timing

    # 1. Study group runs 3000s (unlimited group -> never blocks, games counter stays 0).
    t = 0
    for _ in range(750):
        t += 4
        inst.step(monotonic=t, wall_time=MONDAY + timedelta(seconds=t), scan_apps=False)
    inst.scan_apps()
    assert not proc_study.terminated
    assert app_timing.used_group(inst.counter.state.period, "study") == 3000
    assert app_timing.used_group(inst.counter.state.period, "games") == 0

    # 2. game1.exe runs 1500s -> allowed (1500 < 2700).
    running[:] = [proc_study, proc_game1]
    fg[0] = ("game1.exe", 20)
    for _ in range(375):
        t += 4
        inst.step(monotonic=t, wall_time=MONDAY + timedelta(seconds=t), scan_apps=False)
    inst.scan_apps()
    assert not proc_game1.terminated
    assert app_timing.used_group(inst.counter.state.period, "games") == 1500

    # 3. Renamed copy of game2.exe runs 1200s -> shared games pool reaches 2700s -> both games blocked, study unaffected!
    running[:] = [proc_study, proc_game1, proc_game2]
    fg[0] = ("renamed_game2.exe", 30)
    for _ in range(300):
        t += 4
        inst.step(monotonic=t, wall_time=MONDAY + timedelta(seconds=t), scan_apps=False)
    assert app_timing.used_group(inst.counter.state.period, "games") == 2700
    inst.scan_apps()
    assert proc_game1.terminated and proc_game2.terminated
    assert not proc_study.terminated
    assert any("Nhóm ứng dụng (games)" in n.reason for n in notices)
    cache.close()


def test_time_enforcer_lock_remains_stable_and_serializes_concurrent_access(tmp_path):
    """F-P0-03 regression: _tick_locked must never replace self._lock, and concurrent
    policy/reconciliation/save operations must serialize cleanly under the same RLock."""
    import threading
    import time

    enforcer = TimeEnforcer.provision(TimePolicy(3600, 3600, "1" * 336), MONDAY, monotonic=0.0, observation=ACTIVE)
    original_lock = enforcer._lock
    for step in range(1, 5):
        enforcer.tick(monotonic=float(step), wall_time=MONDAY + timedelta(seconds=step), observation=ACTIVE)
        assert enforcer._lock is original_lock, "TimeEnforcer._lock was overwritten during tick()"

    # Verify real mutual exclusion: a second thread calling reconcile_time / update_policy /
    # reconcile_server_state must wait while tick() holds the lock.
    entered = threading.Event()
    release = threading.Event()
    reconcile_finished = threading.Event()
    errors = []

    def slow_remaining():
        entered.set()
        release.wait(timeout=2.0)
        with enforcer.locked():
            return max(0.0, enforcer.policy.weekday_seconds - enforcer.state.used_seconds)

    enforcer.remaining_override = slow_remaining
    t_tick = threading.Thread(
        target=lambda: enforcer.tick(monotonic=5.0, wall_time=MONDAY + timedelta(seconds=5), observation=ACTIVE)
    )
    t_tick.start()
    assert entered.wait(timeout=2.0)

    def concurrent_updater():
        try:
            enforcer.update_policy(TimePolicy(7200, 7200, "1" * 336))
            enforcer.reconcile_server_state(
                instant=MONDAY + timedelta(seconds=6),
                reset_state=enforcer.state.reset_state,
                usage_by_day={},
                store=CounterStore(tmp_path / "sync-lock", SimpleNamespace(protect=lambda v: v)),
            )
        except Exception as exc:  # pragma: no cover
            errors.append(exc)
        finally:
            reconcile_finished.set()

    t_upd = threading.Thread(target=concurrent_updater)
    t_upd.start()
    # While tick holds the lock, concurrent_updater MUST NOT finish.
    assert not reconcile_finished.wait(timeout=0.12), "Concurrent mutation bypassed TimeEnforcer._lock"
    release.set()
    t_tick.join(timeout=2.0)
    t_upd.join(timeout=2.0)
    assert not errors
    assert reconcile_finished.is_set()
    assert enforcer._lock is original_lock
    assert enforcer.policy.weekday_seconds == 7200


def test_renamed_blocked_executable_with_special_or_unicode_chars_still_terminates_without_crashing(tmp_path):
    """F-P0-02 regression: renaming a SHA-256-blocked binary to characters outside
    ProcessName (e.g., '#game.exe', 'tròchơi.exe', >127 chars) must still terminate
    the process and emit valid notices/events without crashing EnforcementWorker."""
    from shared.contracts.ipc import BlockExplanation

    payload = b"roblox-blocked-binary"
    digest = hashlib.sha256(payload).hexdigest()
    long_name = ("g" * 130) + ".exe"
    files = {}
    for bad_name in ("#game.exe", "tròchơi.exe", long_name):
        p = tmp_path / bad_name
        p.write_bytes(payload)
        proc_obj = Process(p, name=bad_name)
        proc_obj.pid = 100 + len(files)
        files[bad_name] = proc_obj

    eng = TimeEnforcer.provision(TimePolicy(3600, 3600, "1" * 336), MONDAY, monotonic=0.0, observation=ACTIVE)
    pol = SimpleNamespace(
        daily_quotas=SimpleNamespace(weekday_seconds=3600, weekend_seconds=3600),
        weekly_schedule="1" * 336, timezone="Asia/Ho_Chi_Minh",
        expires_at=MONDAY + timedelta(days=7), device_id=uuid4(), child_id=uuid4(),
        policy_id=uuid4(),
        app_rules=(AppRule(process_name="roblox.exe", sha256=digest, action="block"),),
        app_group_rules=(),
    )
    events, notices = [], []

    def strict_notice(decision):
        # Mirror CompanionBridge.send() validating BlockExplanation.subject against ProcessName.
        explanation = BlockExplanation(
            explanation_id=uuid4(), session_id=uuid4(), target_type="app",
            subject=decision.name, reason_code="parent_rule",
            rule_author="parent", policy_id=pol.policy_id,
        )
        notices.append(explanation)

    inst = EnforcementWorker(
        policy=pol, counter=eng,
        store=CounterStore(tmp_path / "bad-names", SimpleNamespace(protect=lambda v: v)),
        session=SimpleNamespace(observe=lambda: ACTIVE, lock=lambda: None),
        processes=lambda: list(files.values()),
        activity_sink=events.append, security_sink=lambda _: None,
        tray=SimpleNamespace(visible=lambda: True, recover=lambda: None, notice=strict_notice),
    )
    inst.scan_apps()
    for bad_name, proc in files.items():
        assert proc.terminated, f"Blocked binary renamed to {bad_name!r} was not terminated"
    blocked_events = [e for e in events if e.type == "blocked_app"]
    assert len(blocked_events) == 3
    assert all(e.subject == "roblox.exe" for e in blocked_events)
    assert len(notices) == 3
    assert all(n.subject == "roblox.exe" for n in notices)


def test_per_app_budget_cannot_be_bypassed_by_special_char_filename_via_foreground_pid(tmp_path):
    """F-P0-02 adjacent regression: renaming a budgeted binary to '#tròchơi.exe' must still
    charge its enrolled SHA-256 budget via foreground_pid and terminate on exhaustion."""
    from agent.app_enforcer import AppTiming
    from agent.local_cache import LocalCache
    from shared.contracts.ipc import BlockExplanation

    payload = b"budgeted-game-binary"
    digest = hashlib.sha256(payload).hexdigest()
    renamed = tmp_path / "#tròchơi.exe"
    renamed.write_bytes(payload)
    proc = Process(renamed, name="#tròchơi.exe")
    proc.pid = 4242

    cache = LocalCache(tmp_path / "special-budget", SimpleNamespace(protect=lambda v: v, unprotect=lambda v: v))
    app_timing = AppTiming(cache)
    eng = TimeEnforcer.provision(TimePolicy(7200, 7200, "1" * 336), MONDAY, monotonic=0.0, observation=ACTIVE)
    pol = SimpleNamespace(
        daily_quotas=SimpleNamespace(weekday_seconds=7200, weekend_seconds=7200),
        weekly_schedule="1" * 336, timezone="Asia/Ho_Chi_Minh",
        expires_at=MONDAY + timedelta(days=7), device_id=uuid4(), child_id=uuid4(),
        policy_id=uuid4(),
        app_rules=(AppRule(process_name="game.exe", sha256=digest, action="allow", daily_limit_seconds=600),),
        app_group_rules=(),
    )
    events, notices = [], []

    def strict_notice(decision):
        notices.append(BlockExplanation(
            explanation_id=uuid4(), session_id=uuid4(), target_type="app",
            subject=decision.name, reason_code="parent_rule",
            rule_author="parent", policy_id=pol.policy_id,
        ))

    inst = EnforcementWorker(
        policy=pol, counter=eng,
        store=CounterStore(tmp_path / "special-budget-store", SimpleNamespace(protect=lambda v: v)),
        session=SimpleNamespace(observe=lambda: ACTIVE, lock=lambda: None),
        processes=lambda: [proc],
        activity_sink=events.append, security_sink=lambda _: None,
        tray=SimpleNamespace(visible=lambda: True, recover=lambda: None, notice=strict_notice),
        foreground=lambda: None,  # ChildTray omits invalid ProcessName, but sends foreground_pid
        foreground_pid=lambda: 4242,
    )
    inst.app_timing = app_timing

    t = 0
    for _ in range(150):
        t += 4
        inst.step(monotonic=t, wall_time=MONDAY + timedelta(seconds=t), scan_apps=False)
    assert app_timing.used_hash(inst.counter.state.period, digest) == 600
    inst.scan_apps()
    assert proc.terminated
    assert any(e.type == "blocked_app" and e.subject == "game.exe" for e in events)
    assert any(n.subject == "game.exe" for n in notices)
    cache.close()


def test_ux08_worker_emits_verified_sha256_for_blocked_and_renamed_app(tmp_path):
    original = tmp_path / "putty.exe"
    renamed = tmp_path / "test-app.exe"
    payload = b"putty-binary-payload-v1"
    original.write_bytes(payload)
    renamed.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()

    pol = SimpleNamespace(
        daily_quotas=SimpleNamespace(weekday_seconds=3600, weekend_seconds=3600),
        weekly_schedule="1" * 336, timezone="Asia/Ho_Chi_Minh",
        expires_at=MONDAY + timedelta(days=7), device_id=uuid4(), child_id=uuid4(),
        policy_id=uuid4(),
        app_rules=(AppRule(process_name="putty.exe", sha256=digest, action="block"),),
        app_group_rules=(),
    )
    eng = TimeEnforcer.provision(TimePolicy(3600, 3600, "1" * 336), MONDAY, monotonic=0, observation=ACTIVE)
    proc_orig = Process(original, name="putty.exe")
    proc_renamed = Process(renamed, name="test-app.exe")
    emitted_with_sha = []
    fallback_events = []

    inst = EnforcementWorker(
        policy=pol, counter=eng,
        store=CounterStore(tmp_path / "ux08-store", SimpleNamespace(protect=lambda v: v)),
        session=SimpleNamespace(observe=lambda: ACTIVE, lock=lambda: None),
        processes=lambda: [proc_orig, proc_renamed],
        activity_sink=fallback_events.append, security_sink=lambda _: None,
        tray=SimpleNamespace(visible=lambda: True, recover=lambda: None, notice=lambda _: None),
    )
    inst.app_activity_sink = lambda ev, sha: emitted_with_sha.append((ev, sha))
    inst.scan_apps()

    assert proc_orig.terminated and proc_renamed.terminated
    assert fallback_events == []
    assert [(ev.type, ev.subject, sha) for ev, sha in emitted_with_sha] == [
        ("blocked_app", "putty.exe", digest),
        ("blocked_app", "test-app.exe", digest),
    ]


def test_ux07_app_inventory_discovers_running_and_installed_apps_safely_without_paths(tmp_path):
    from agent.app_inventory import AppInventoryCollector, is_protected_system_executable

    putty = tmp_path / "putty.exe"
    putty_copy = tmp_path / "test-app.exe"
    other_ver = tmp_path / "v2" / "putty.exe"
    other_ver.parent.mkdir(parents=True, exist_ok=True)
    putty.write_bytes(b"putty-v1-bytes")
    putty_copy.write_bytes(b"putty-v1-bytes")
    other_ver.write_bytes(b"putty-v2-different-bytes")
    sha_v1 = hashlib.sha256(b"putty-v1-bytes").hexdigest()
    sha_v2 = hashlib.sha256(b"putty-v2-different-bytes").hexdigest()

    # Protected OS/OGK executables are always excluded from parent-facing discovery.
    assert is_protected_system_executable("ogk-agent.exe") is True
    assert is_protected_system_executable("svchost.exe") is True
    assert is_protected_system_executable("explorer.exe") is True
    assert is_protected_system_executable("putty.exe") is False

    collector = AppInventoryCollector(
        installed_provider=lambda: [
            ("putty.exe", "PuTTY SSH Client", putty),
            ("svchost.exe", "Service Host", tmp_path / "svchost.exe"),
            ("putty.exe", "C:\\Secret\\Users\\Kid\\putty.exe", other_ver),
        ],
        pe_name_provider=lambda _p: None,
    )
    assert collector.scan_installed(force=True) is True
    # Running renamed binary sharing sha_v1 merges cleanly under sha_v1 without duplicating.
    assert collector.observe_running([
        ("test-app.exe", sha_v1, str(putty_copy)),
        ("explorer.exe", "c" * 64, r"C:\Windows\explorer.exe"),
    ]) is True

    items = collector.consume_if_changed()
    assert items is not None
    # Unchanged second consume returns None (no redundant uploads).
    assert collector.consume_if_changed() is None

    by_sha = {i["sha256"]: i for i in items}
    assert set(by_sha.keys()) == {sha_v1, sha_v2}
    assert by_sha[sha_v1]["display_name"] == "PuTTY SSH Client"
    assert by_sha[sha_v1]["source"] == "both"
    assert by_sha[sha_v1]["observed_names"] == ["putty.exe", "test-app.exe"]
    # Path-like display name is sanitized to friendly name (never leaks filesystem path).
    assert "\\" not in by_sha[sha_v2]["display_name"] and "/" not in by_sha[sha_v2]["display_name"]
    assert by_sha[sha_v2]["display_name"] == "PuTTY"

    # Real Windows PE edge cases caught during ARM64 2-VM integration verification:
    # single-backslash vendor strings (e.g. Microsoft\App), Defender/servicing/Package Cache binaries,
    # and retry preservation when peek_if_changed() is not yet marked uploaded.
    from agent.app_inventory import sanitize_display_name
    assert "\\" not in sanitize_display_name(r"Microsoft\SomeApp", "someapp.exe")
    assert sanitize_display_name("Microsoft\ufffd Windows\ufffd Operating System", "cooltool.exe") == "Cooltool"
    assert is_protected_system_executable("MpDefenderCoreService.exe") is True
    assert is_protected_system_executable("TrustedInstaller.exe", r"C:\Windows\servicing\TrustedInstaller.exe") is True
    assert is_protected_system_executable("VC_redist.arm64.exe", r"C:\ProgramData\Package Cache\{abc}\VC_redist.arm64.exe") is True
    # Phase 4B: legacy Windows inbox stubs & VM guest utilities excluded without hiding legitimate Microsoft user apps.
    for noise_exe in ("IEDIAGCMD.EXE", "IEXPLORE.EXE", "TabTip.exe", "wab.exe", "wabmig.exe",
                      "StoreDesktopExtension.exe", "qemu-ga.exe", "vdagent.exe", "spice-webdavd.exe"):
        assert is_protected_system_executable(noise_exe) is True, noise_exe
    for user_ms_exe in ("msedge.exe", "winword.exe", "excel.exe", "code.exe", "notepad.exe", "mspaint.exe", "calc.exe"):
        assert is_protected_system_executable(user_ms_exe) is False, user_ms_exe
    peek1 = collector.peek_if_changed(force=True)
    assert peek1 is not None
    # Still pending if mark_uploaded() was not called (transient upload failure must retry).
    peek2 = collector.peek_if_changed(force=False)
    assert peek2 is not None
    collector.mark_uploaded(peek2[1])
    assert collector.peek_if_changed(force=False) is None


def test_ux09_schedule_advance_5m_1m_warnings_and_one_time_live_tightening_grace():
    """UX-09: emit 5-min and 1-min schedule warnings, grant a one-time non-repeatable
    60s monotonic save-work grace on live schedule tightening, and preserve immediate lock
    for already-disallowed startup slots and locked sessions."""
    from agent.notice_manager import classify_notice

    # 1. Advance 5-minute + 1-minute warnings before 09:30 blocked slot (Monday).
    start = MONDAY + timedelta(minutes=24, seconds=59)  # 09:24:59 local
    bitmap = list("1" * 336)
    bitmap[19] = "0"  # Monday 09:30 blocked
    engine = counter(bitmap="".join(bitmap), start=start)

    r0 = engine.tick(monotonic=0, wall_time=start, observation=ACTIVE)
    assert not r0.schedule_warning_5m and not r0.schedule_warning and r0.lock_reason is None

    r1 = engine.tick(monotonic=1, wall_time=start + timedelta(seconds=1), observation=ACTIVE)  # 09:25:00
    assert r1.schedule_warning_5m is True and r1.schedule_warning is False and r1.lock_reason is None

    r2 = engine.tick(monotonic=2, wall_time=start + timedelta(seconds=2), observation=ACTIVE)
    assert r2.schedule_warning_5m is False and r2.schedule_warning is False

    r_1m = engine.tick(monotonic=241, wall_time=start + timedelta(seconds=241), observation=ACTIVE)  # 09:29:00
    assert r_1m.schedule_warning is True and r_1m.schedule_warning_5m is False and r_1m.lock_reason is None

    r_lock = engine.tick(monotonic=301, wall_time=start + timedelta(seconds=301), observation=ACTIVE)  # 09:30:00
    assert r_lock.lock_reason == "schedule"

    # 2. Live schedule tightening on an active unlocked session -> one-time 60s monotonic grace.
    live = counter(bitmap="1" * 336, start=MONDAY)
    live.tick(monotonic=10, wall_time=MONDAY + timedelta(seconds=10), observation=ACTIVE)
    closed = TimePolicy(5400, 7200, "0" * 336, "Asia/Ho_Chi_Minh")
    live.update_policy(closed)

    # First tick after tightening: emits grace warning once, does not lock yet.
    g1 = live.tick(monotonic=11, wall_time=MONDAY + timedelta(seconds=11), observation=ACTIVE)
    assert g1.schedule_grace_warning is True
    assert g1.lock_reason is None

    # Wall-clock rollback during grace cannot extend monotonic 60s deadline.
    g2 = live.tick(monotonic=69, wall_time=MONDAY - timedelta(hours=2), observation=ACTIVE)
    assert g2.schedule_grace_warning is False
    assert g2.lock_reason is None

    # At monotonic 70 (10 + 60s): locks immediately.
    g3 = live.tick(monotonic=70, wall_time=MONDAY + timedelta(seconds=70), observation=ACTIVE)
    assert g3.lock_reason == "schedule"

    # Non-repeatable: toggling schedule open and closed again in the same slot grants NO second grace!
    live.update_policy(TimePolicy(5400, 7200, "1" * 336, "Asia/Ho_Chi_Minh"))
    live.tick(monotonic=71, wall_time=MONDAY + timedelta(seconds=71), observation=ACTIVE)
    live.update_policy(closed)
    g4 = live.tick(monotonic=72, wall_time=MONDAY + timedelta(seconds=72), observation=ACTIVE)
    assert g4.schedule_grace_warning is False
    assert g4.lock_reason == "schedule"

    # 3. Already-disallowed startup slot -> NO grace (immediate schedule lock).
    cold = counter(bitmap="0" * 336, start=MONDAY)
    cold_res = cold.tick(monotonic=1, wall_time=MONDAY + timedelta(seconds=1), observation=ACTIVE)
    assert cold_res.schedule_grace_warning is False
    assert cold_res.lock_reason == "schedule"

    # 4. Grace notification classifies cleanly into child-friendly schedule warning without domain history.
    info = classify_notice({
        "name": "mmt-agent.exe",
        "reason": "Lịch sử dụng vừa được bố mẹ cập nhật — máy sẽ khóa sau 1 phút để con kịp lưu bài.",
    })
    assert info["headline"] == "Sắp đến giờ nghỉ theo lịch"
    assert info["show_domain_history"] is False



