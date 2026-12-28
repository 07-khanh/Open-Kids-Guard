"""Composable service worker for F1/F2; explicit trusted inputs, no startup I/O.

Not a Windows service installer or a replacement for the legacy network loop.
The host supplies authenticated policy/session observations and durable event and
tray sinks; credentials never enter this module. Run blocking adapters off the
network event loop. Sampling deadline is one second; any gap >5s is not usage.
"""
import asyncio
import threading
import time
from datetime import datetime, timezone
from uuid import uuid4

from shared.contracts.events import ActivityEvent, ClockTamperEvent
from agent.app_enforcer import AppDecision, AppEnforcer, canonical_process_subject
from agent.time_enforcer import TimePolicy


class VisibilityUnavailable(RuntimeError):
    pass


class EnforcementWorker:
    def __init__(self, *, policy, counter, store, session, processes, activity_sink,
                 security_sink, tray, emergency_hashes=frozenset(), restrictions_active=lambda: True,
                 foreground=lambda: None, foreground_pid=lambda: None, clock_uncertain=lambda: False,
                 pre_lock_delay=0.0, interval_flush_seconds=60.0):
        """policy must already be verified against provisioned keys/device binding.

        tray exposes visible(), recover(), and notice(AppDecision); notice must
        wait for interactive display acknowledgement and fail if unavailable.
        session provides observe()/lock() (lock must target that same session).
        """
        expected = TimePolicy(policy.daily_quotas.weekday_seconds,
                              policy.daily_quotas.weekend_seconds,
                              policy.weekly_schedule, policy.timezone)
        if counter.policy != expected:
            raise ValueError("counter/policy mismatch")
        self.policy, self.counter, self.store = policy, counter, store
        self.session, self.processes, self.tray = session, processes, tray
        self.activity_sink, self.security_sink = activity_sink, security_sink
        self.apps = AppEnforcer(
            policy.app_rules,
            group_rules=getattr(policy, "app_group_rules", ()),
            emergency_hashes=emergency_hashes,
            used_seconds=lambda name: self.app_timing.used(self._current_period(), name) if self.app_timing else 0,
            used_hash=lambda digest: self.app_timing.used_hash(self._current_period(), digest) if self.app_timing else 0,
            used_group=lambda group: self.app_timing.used_group(self._current_period(), group) if self.app_timing else 0,
        )
        self._expired_notice = False
        self._stopped = False
        self._stop_event = threading.Event()
        self.restrictions_active = restrictions_active
        self.foreground = foreground
        self.foreground_pid = foreground_pid
        self.clock_uncertain = clock_uncertain
        self.pre_lock_delay = max(0.0, float(pre_lock_delay))
        self.interval_flush_seconds = max(1.0, float(interval_flush_seconds))
        self._foreground = None
        self._foreground_digest_cache = None
        self._active_seconds = 0.0
        self._pending_fraction = {}
        self.browser_timing = None
        self.app_timing = None
        self.domain_activity_sink = None
        self.app_activity_sink = None
        self.app_inventory = None
        self.on_inventory_changed = None

    def _current_period(self):
        with self.counter.locked():
            return self.counter.state.period

    def _current_trusted_time(self):
        with self.counter.locked():
            return self.counter.state.trusted_time

    def event(self, kind, subject="mmt-agent.exe"):
        safe_subject = canonical_process_subject(subject) if kind in {"app_start", "app_stop", "blocked_app"} else subject
        self.activity_sink(ActivityEvent(ts=self._current_trusted_time(),
            device_id=self.policy.device_id, child_id=self.policy.child_id,
            type=kind, subject=safe_subject, duration_sec=0, policy_id=self.policy.policy_id))

    def _resolve_foreground_digest(self, name, *, pid=None):
        if pid is None:
            pid = self.foreground_pid()
        if not name and pid is None:
            return None
        key = (pid, name.casefold() if name else "")
        cached = self._foreground_digest_cache
        if cached is not None and cached[0] == key and cached[1] is not None:
            return cached[1]
        digest = self.apps.resolve_digest(name, pid=pid, processes=self.processes)
        self._foreground_digest_cache = (key, digest)
        return digest

    def _charge_local_budget(self, target, period, delta):
        if not target or delta <= 0:
            return
        kind, value = target
        if kind == 'domain' and self.browser_timing:
            self.browser_timing.add(self.policy, period, value, delta)
        elif kind == 'app' and self.app_timing:
            digest = self._resolve_foreground_digest(value)
            self.app_timing.add(period, value, delta, digest=digest, rules=self.policy.app_rules)

    def _emit_app_event(self, kind, subject, *, duration_sec=0, ts=None, app_sha256=None):
        event = ActivityEvent(
            ts=ts or self._current_trusted_time(),
            device_id=self.policy.device_id,
            child_id=self.policy.child_id,
            type=kind,
            subject=canonical_process_subject(subject),
            duration_sec=duration_sec,
            policy_id=self.policy.policy_id,
        )
        norm_sha = app_sha256.lower() if isinstance(app_sha256, str) and len(app_sha256) == 64 else None
        if self.app_activity_sink is not None and norm_sha is not None:
            self.app_activity_sink(event, norm_sha)
        else:
            self.activity_sink(event)

    def _emit_interval(self, target, seconds, *, ts):
        if not target or seconds <= 0:
            return
        kind, value = target
        if kind == 'domain':
            if not self.browser_timing:
                return
            subject = self.browser_timing.table.registrable(value)
            if not subject:
                return
            event = ActivityEvent(
                ts=ts, device_id=self.policy.device_id, child_id=self.policy.child_id,
                type='domain_query', subject=subject, duration_sec=seconds,
                policy_id=self.policy.policy_id,
            )
            if self.domain_activity_sink:
                self.domain_activity_sink(event, self.browser_timing.category(self.policy, value))
            else:
                self.activity_sink(event)
        else:
            digest = self._resolve_foreground_digest(value)
            self._emit_app_event('app_stop', value, duration_sec=seconds, ts=ts, app_sha256=digest)

    def flush(self, *, ts=None, clear_carry=False):
        """Emit any buffered foreground whole seconds while preserving sub-second carry."""
        target = self._foreground
        if target is not None:
            total = self._active_seconds + self._pending_fraction.pop(target, 0.0)
            whole = int(total + 1e-9)
            remainder = max(0.0, total - whole)
            if whole > 0:
                self._emit_interval(target, whole, ts=ts or self._current_trusted_time())
            self._active_seconds = 0.0
            if not clear_carry and remainder > 1e-9:
                if len(self._pending_fraction) >= 64:
                    oldest = next(iter(self._pending_fraction))
                    del self._pending_fraction[oldest]
                self._pending_fraction[target] = remainder
        if clear_carry:
            self._pending_fraction.clear()

    def step(self, *, monotonic, wall_time, scan_apps=True):
        if not self.tray.visible():
            raise VisibilityUnavailable("visible companion required")
        observation = self.session.observe()
        with self.counter.locked():
            previous_used = self.counter.state.used_seconds
            previous_period = self.counter.state.period
            previous_trusted = self.counter.state.trusted_time
            result = self.counter.tick(monotonic=monotonic, wall_time=wall_time, observation=observation)
            self.store.save(self.counter.state)
            current_used = self.counter.state.used_seconds
            current_period = self.counter.state.period
            current_trusted = self.counter.state.trusted_time
        if fault := result.clock_fault:
            self.security_sink(ClockTamperEvent(security_event_id=uuid4(),
                ts=current_trusted, device_id=self.policy.device_id,
                child_id=self.policy.child_id, policy_id=self.policy.policy_id,
                type=fault.kind, reason_code=fault.kind,
                previous_wall_time=fault.previous, observed_wall_time=fault.observed,
                elapsed_monotonic_sec=fault.elapsed))
        if not self.restrictions_active() or current_trusted >= self.policy.expires_at:
            self.flush(ts=previous_trusted)
            self._foreground = None
            if not self._expired_notice:
                reason = (
                    "Chưa đồng bộ được thời gian sau khi khởi động lại: tạm ngưng hạn chế chờ kết nối máy chủ hoặc khôi phục tại máy"
                    if self.clock_uncertain() and current_trusted < self.policy.expires_at
                    else "Chính sách hết hạn: đã tạm ngưng hạn chế"
                )
                self.tray.notice(AppDecision("mmt-agent.exe", reason))
                self._expired_notice = True
            return result
        self._expired_notice = False
        period_changed = previous_period != current_period
        if period_changed:
            # Flush pre-midnight interval under the previous trusted timestamp and
            # clear sub-second carry so yesterday's remainder never bleeds into today.
            self.flush(ts=previous_trusted, clear_carry=True)
            self._foreground = None
            delta = max(0.0, current_used)
        else:
            delta = max(0.0, current_used - previous_used)
        name = self.foreground() if observation.unlocked and observation.idle_seconds < 300 else None
        if not name and observation.unlocked and observation.idle_seconds < 300:
            fg_pid = self.foreground_pid()
            if fg_pid is not None:
                fg_digest = self._resolve_foreground_digest(None, pid=fg_pid)
                name = self.apps.enrolled_name_for_digest(fg_digest)
        domain = self.browser_timing.active(name) if self.browser_timing else None
        target = ('domain', domain) if domain else (('app', name) if name else None)
        if target is None:
            if self._foreground is not None:
                if delta > 0:
                    # Attribute clipped pre-idle/pre-lock delta to the active target before flushing.
                    self._charge_local_budget(self._foreground, current_period, delta)
                    self._active_seconds += delta
                self.flush(ts=current_trusted)
                self._foreground = None
                self._foreground_digest_cache = None
        else:
            if target != self._foreground:
                if self._foreground is not None:
                    self.flush(ts=current_trusted)
                self._foreground = target
                self._foreground_digest_cache = None
                if target[0] == 'app':
                    self.event('app_start', target[1])
            if delta > 0:
                self._charge_local_budget(target, current_period, delta)
                self._active_seconds += delta
                if self._active_seconds + self._pending_fraction.get(target, 0.0) >= self.interval_flush_seconds:
                    self.flush(ts=current_trusted)
        for seconds in result.warnings:
            self.tray.notice(AppDecision("mmt-agent.exe", f"Còn {seconds // 60} phút. Hãy lưu bài trước khi hết giờ."))
            self.event("quota_warning")
        if result.schedule_warning_5m:
            self.tray.notice(AppDecision("mmt-agent.exe", "Còn 5 phút trước khung giờ nghỉ theo lịch. Hãy chuẩn bị lưu bài."))
            self.event("quota_warning")
        if result.schedule_warning:
            self.tray.notice(AppDecision("mmt-agent.exe", "Còn 1 phút trước khung giờ nghỉ. Hãy lưu bài."))
            self.event("quota_warning")
        if result.schedule_grace_warning:
            self.tray.notice(AppDecision("mmt-agent.exe", "Lịch sử dụng vừa được bố mẹ cập nhật — máy sẽ khóa sau 1 phút để con kịp lưu bài."))
            self.event("quota_warning")
        if result.lock_reason and observation.unlocked:
            # Explain before native locking; pause briefly (<=3s, within the 5s
            # schedule/urgent lock deadline) so the child can read the non-modal
            # explanation before LockWorkStation blanks the desktop.
            reason = (
                "Đã đến giờ nghỉ theo lịch. Máy sẽ khóa sau vài giây."
                if result.lock_reason == "schedule"
                else "Đã hết thời gian hôm nay. Máy sẽ khóa sau vài giây."
            )
            self.tray.notice(AppDecision("mmt-agent.exe", reason))
            if self.pre_lock_delay > 0:
                if self._stop_event.wait(self.pre_lock_delay):
                    return result
                if not self.session.observe().unlocked:
                    return result
                # Re-check lock eligibility in case +15m or schedule_exception arrived mid-delay.
                if result.lock_reason == "schedule" and self.counter.schedule_override():
                    return result
                if result.lock_reason == "quota" and self.counter.remaining() > 0:
                    return result
            if not self._stopped and self.tray.visible() and self.restrictions_active():
                self.flush(ts=self._current_trusted_time())
                self._foreground = None
                self.session.lock()
                self.event("locked")
        if scan_apps:
            self.scan_apps()
        return result

    def _observe_inventory(self, observations):
        if self.app_inventory is None:
            return
        changed = self.app_inventory.observe_running(observations)
        if changed and self.on_inventory_changed is not None:
            self.on_inventory_changed()

    def scan_apps(self):
        def permitted():
            return (not self._stopped and self.tray.visible() and
                    self.restrictions_active() and
                    self._current_trusted_time() < self.policy.expires_at)
        if permitted():
            self.apps.scan(
                self.processes(),
                blocked=lambda name: self.event("blocked_app", name),
                on_blocked_identity=lambda name, digest: self._emit_app_event("blocked_app", name, app_sha256=digest),
                on_observed=self._observe_inventory if self.app_inventory is not None else None,
                notice=self.tray.notice,
                permitted=permitted,
            )

    async def run(self):
        """Host cancels/awaits this task on service stop; errors stop enforcement.

        Bounded visibility recovery suspends all collection/enforcement. No GUI
        work or executable hashing runs on the networking asyncio loop.
        """
        try:
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(self._time_loop())
                tasks.create_task(self._app_loop())
        finally:
            # asyncio cannot interrupt a file read in a worker thread. Guard
            # termination after each hash so cancellation never leaves enforcement
            # running silently in a surviving executor thread.
            self._stopped = True
            self._stop_event.set()
            try:
                self.flush()
            except Exception:
                pass

    async def _app_loop(self):
        while True:
            await asyncio.to_thread(self.scan_apps)
            await asyncio.sleep(1)

    async def _time_loop(self):
        missing_since = None
        while True:
            started = time.monotonic()
            if not await asyncio.to_thread(self.tray.visible):
                missing_since = missing_since if missing_since is not None else started
                if started - missing_since >= 15:
                    raise VisibilityUnavailable("companion recovery exceeded fifteen seconds")
                await asyncio.to_thread(self.tray.recover)
            else:
                missing_since = None
                await asyncio.to_thread(self.step, monotonic=started,
                                        wall_time=datetime.now(timezone.utc), scan_apps=False)
            await asyncio.sleep(max(0, 1 - (time.monotonic() - started)))
