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
from agent.app_enforcer import AppDecision, AppEnforcer
from agent.time_enforcer import TimePolicy


class VisibilityUnavailable(RuntimeError):
    pass


class EnforcementWorker:
    def __init__(self, *, policy, counter, store, session, processes, activity_sink,
                 security_sink, tray, emergency_hashes=frozenset(), restrictions_active=lambda: True,
                 foreground=lambda: None, clock_uncertain=lambda: False, pre_lock_delay=0.0):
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
            emergency_hashes=emergency_hashes,
            used_seconds=lambda name: self.app_timing.used(self.counter.state.period, name) if self.app_timing else 0,
        )
        self._expired_notice = False
        self._stopped = False
        self._stop_event = threading.Event()
        self.restrictions_active = restrictions_active
        self.foreground = foreground
        self.clock_uncertain = clock_uncertain
        self.pre_lock_delay = max(0.0, float(pre_lock_delay))
        self._foreground = None
        self._fraction = 0
        self.browser_timing = None
        self.app_timing = None
        self.domain_activity_sink = None

    def event(self, kind, subject="mmt-agent.exe"):
        self.activity_sink(ActivityEvent(ts=self.counter.state.trusted_time,
            device_id=self.policy.device_id, child_id=self.policy.child_id,
            type=kind, subject=subject, duration_sec=0, policy_id=self.policy.policy_id))

    def step(self, *, monotonic, wall_time, scan_apps=True):
        if not self.tray.visible():
            raise VisibilityUnavailable("visible companion required")
        observation = self.session.observe()
        previous_used, previous_period = self.counter.state.used_seconds, self.counter.state.period
        result = self.counter.tick(monotonic=monotonic, wall_time=wall_time, observation=observation)
        self.store.save(self.counter.state)
        if fault := result.clock_fault:
            self.security_sink(ClockTamperEvent(security_event_id=uuid4(),
                ts=self.counter.state.trusted_time, device_id=self.policy.device_id,
                child_id=self.policy.child_id, policy_id=self.policy.policy_id,
                type=fault.kind, reason_code=fault.kind,
                previous_wall_time=fault.previous, observed_wall_time=fault.observed,
                elapsed_monotonic_sec=fault.elapsed))
        if not self.restrictions_active() or self.counter.state.trusted_time >= self.policy.expires_at:
            if not self._expired_notice:
                reason = (
                    "Chưa đồng bộ được thời gian sau khi khởi động lại: tạm ngưng hạn chế chờ kết nối máy chủ hoặc khôi phục tại máy"
                    if self.clock_uncertain() and self.counter.state.trusted_time < self.policy.expires_at
                    else "Chính sách hết hạn: đã tạm ngưng hạn chế"
                )
                self.tray.notice(AppDecision("mmt-agent.exe", reason))
                self._expired_notice = True
            return result
        self._expired_notice = False
        name = self.foreground() if observation.unlocked and observation.idle_seconds < 300 else None
        domain = self.browser_timing.active(name) if self.browser_timing else None
        target = ('domain', domain) if domain else ('app', name)
        if target != self._foreground or previous_period != self.counter.state.period:
            self._fraction = 0
            if name and not domain:
                self.event('app_start', name)
        elif name:
            self._fraction += max(0, self.counter.state.used_seconds - previous_used)
            if seconds := int(self._fraction):
                event = ActivityEvent(ts=self.counter.state.trusted_time,
                    device_id=self.policy.device_id, child_id=self.policy.child_id,
                    type='domain_query' if domain else 'app_stop',
                    subject=self.browser_timing.table.registrable(domain) if domain else name,
                    duration_sec=seconds, policy_id=self.policy.policy_id)
                if domain and self.domain_activity_sink:
                    self.domain_activity_sink(event, self.browser_timing.category(self.policy, domain))
                else:
                    self.activity_sink(event)
                self._fraction -= seconds
            delta = max(0, self.counter.state.used_seconds - previous_used)
            if domain:
                self.browser_timing.add(self.policy, self.counter.state.period, domain, delta)
            elif self.app_timing and delta:
                self.app_timing.add(self.counter.state.period, name, delta)
        self._foreground = target
        for seconds in result.warnings:
            self.tray.notice(AppDecision("mmt-agent.exe", f"Còn {seconds // 60} phút. Hãy lưu bài trước khi hết giờ."))
            self.event("quota_warning")
        if result.schedule_warning:
            self.tray.notice(AppDecision("mmt-agent.exe", "Còn 1 phút trước khung giờ nghỉ. Hãy lưu bài."))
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
            if not self._stopped and self.tray.visible() and self.restrictions_active():
                self.session.lock()
                self.event("locked")
        if scan_apps:
            self.scan_apps()
        return result

    def scan_apps(self):
        def permitted():
            return (not self._stopped and self.tray.visible() and
                    self.restrictions_active() and
                    self.counter.state.trusted_time < self.policy.expires_at)
        if permitted():
            self.apps.scan(self.processes(), blocked=lambda name: self.event("blocked_app", name),
                           notice=self.tray.notice, permitted=permitted)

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
