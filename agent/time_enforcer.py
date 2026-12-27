"""Platform-independent F1 counter. Wall time is diagnostic, never authority.

An anchor must originate from trusted provisioning/server time. Persist every tick
before applying effects. A new process cannot reuse an old monotonic reading: it
retains usage and freezes day rollover until trusted reconciliation.
"""
from contextlib import contextmanager
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from shared.quota_period import advance


@dataclass(frozen=True)
class TimePolicy:
    weekday_seconds: int
    weekend_seconds: int
    weekly_schedule: str
    timezone: str = "Asia/Ho_Chi_Minh"

    def __post_init__(self):
        if any(type(x) is not int or x < 0 for x in (self.weekday_seconds, self.weekend_seconds)):
            raise ValueError("quotas must be nonnegative integer seconds")
        if len(self.weekly_schedule) != 336 or set(self.weekly_schedule) - {"0", "1"}:
            raise ValueError("schedule must contain exactly 336 bits")
        ZoneInfo(self.timezone)


@dataclass(frozen=True)
class SessionObservation:
    unlocked: bool
    idle_seconds: float

    def __post_init__(self):
        if not 0 <= self.idle_seconds < float("inf"):
            raise ValueError("invalid idle time")


@dataclass
class CounterState:
    trusted_time: datetime
    period: str
    used_seconds: float = 0
    warned: set[int] = field(default_factory=set)
    rollover_trusted: bool = True
    schedule_warned: str | None = None
    reset_state: dict | None = None

    def dump(self):
        return {"trusted_time": self.trusted_time.isoformat(), "period": self.period,
                "used_seconds": self.used_seconds, "warned": sorted(self.warned),
                "schedule_warned": self.schedule_warned, "reset_state": self.reset_state}

    @classmethod
    def restore(cls, value):
        anchor = datetime.fromisoformat(value["trusted_time"])
        if anchor.tzinfo is None or not 0 <= value["used_seconds"] < float("inf"):
            raise ValueError("invalid persisted counter")
        # Offline process/reboot duration is ambiguous. Never mint a new day.
        return cls(anchor, value["period"], value["used_seconds"], set(value["warned"]),
                   False, value.get("schedule_warned"), value.get('reset_state'))


@dataclass(frozen=True)
class ClockFault:
    kind: str
    previous: datetime
    observed: datetime
    elapsed: int


@dataclass(frozen=True)
class TickResult:
    remaining_seconds: float
    warnings: tuple[int, ...]
    schedule_warning: bool
    lock_reason: str | None
    clock_fault: ClockFault | None


class TimeEnforcer:
    def __init__(self, policy, state, *, monotonic, observation):
        if state.trusted_time.tzinfo is None:
            raise ValueError("trusted anchor must be timezone aware")
        state.trusted_time = state.trusted_time.astimezone(timezone.utc)
        self.policy, self.state = policy, state
        self._mono, self._observation = monotonic, observation
        self._lock = threading.RLock()
        self._wall = None
        self._rollback = False
        self._reboot_reported = state.rollover_trusted
        self.remaining_override = None
        self.schedule_override = lambda: False
        if self.state.reset_state is None:
            self.state.reset_state = advance(None, self.state.trusted_time, self.policy.timezone)
            self.state.reset_state['day'] = self.state.period

    @classmethod
    def provision(cls, policy, trusted_time, *, monotonic, observation):
        if trusted_time.tzinfo is None:
            raise ValueError("trusted anchor must be timezone aware")
        local = trusted_time.astimezone(ZoneInfo(policy.timezone))
        return cls(policy, CounterState(trusted_time, local.date().isoformat()),
                   monotonic=monotonic, observation=observation)

    @contextmanager
    def locked(self):
        with self._lock:
            yield

    def update_policy(self, policy):
        with self._lock:
            self.policy = policy

    def _remaining_locked(self) -> float:
        quota_day = datetime.fromisoformat(self.state.period).weekday()
        quota = self.policy.weekend_seconds if quota_day >= 5 else self.policy.weekday_seconds
        remaining = max(0.0, float(quota - self.state.used_seconds))
        if self.remaining_override is not None:
            remaining = max(0.0, float(self.remaining_override()))
        return remaining

    def remaining(self) -> float:
        """Thread-safe current remaining daily quota in seconds (honoring remaining_override)."""
        with self._lock:
            return self._remaining_locked()

    def save(self, store):
        with self._lock:
            store.save(self.state)

    def reconcile_time(self, trusted_time):
        """Only authenticated server/local-parent recovery may call this method."""
        with self._lock:
            if trusted_time.tzinfo is None or trusted_time < self.state.trusted_time:
                raise ValueError("trusted time cannot move backwards")
            self.state.trusted_time = trusted_time.astimezone(timezone.utc)
            self.state.rollover_trusted = True

    def reconcile_server_state(self, *, instant, reset_state, usage_by_day, store=None):
        """Atomically apply server trusted time, quota reset state, tick, and save."""
        with self._lock:
            self.reconcile_time(max(instant, self.state.trusted_time))
            if reset_state:
                day = reset_state['day']
                if day != self.state.period:
                    recorded = (usage_by_day or {}).get(day, 0)
                    carry = self.state.used_seconds if day < self.state.period else 0
                    self.state.used_seconds = max(recorded, carry)
                    self.state.period = day
                    self.state.warned.clear()
                self.state.reset_state = reset_state
            result = self._tick_locked(
                monotonic=self._mono,
                wall_time=instant,
                observation=SessionObservation(False, 300),
            )
            if store is not None:
                store.save(self.state)
            return result

    def tick(self, *, monotonic, wall_time, observation):
        with self._lock:
            if monotonic is None:
                monotonic = self._mono
            return self._tick_locked(monotonic=monotonic, wall_time=wall_time, observation=observation)

    def _tick_locked(self, *, monotonic, wall_time, observation):
        if wall_time.tzinfo is None:
            raise ValueError("wall time must be aware")
        elapsed = monotonic - self._mono
        if not 0 <= elapsed < float("inf"):
            raise ValueError("monotonic clock moved backwards or is invalid")
        start = self.state.trusted_time
        end = start + timedelta(seconds=elapsed)
        expected_wall = self._wall + timedelta(seconds=elapsed) if self._wall else start + timedelta(seconds=elapsed)
        backward = (expected_wall - wall_time).total_seconds() > 2
        fault = None
        if backward and not self._rollback:
            fault = ClockFault("clock_rollback", expected_wall, wall_time, int(elapsed))
        if not self._reboot_reported:
            fault = ClockFault("untrusted_reboot_time", start, wall_time, int(elapsed))
            self._reboot_reported = True
        self._rollback = backward
        # Anchor wall diagnostics to high water so a sustained rollback emits once.
        self._wall = max(expected_wall, wall_time)

        # Bracket unlocked observations. Gaps >5s represent sleep/stalled sampling,
        # not measured activity. Clip at the exact idle deadline within the tick.
        active = 0.0
        previous = self._observation
        if elapsed <= 5 and previous.unlocked and observation.unlocked:
            if observation.idle_seconds >= previous.idle_seconds:
                active = min(elapsed, max(0, 300 - previous.idle_seconds))
            elif observation.idle_seconds < 300:  # input during this interval
                active = elapsed if previous.idle_seconds < 300 else min(elapsed, observation.idle_seconds)

        zone = ZoneInfo(self.policy.timezone)
        # Split activity at local midnight; never carry yesterday's use into today.
        cursor = start
        while cursor < end:
            local = cursor.astimezone(zone)
            boundary = datetime.fromisoformat(self.state.reset_state['reset_at'])
            if boundary <= cursor:
                self.state.reset_state = advance(self.state.reset_state, cursor, self.policy.timezone)
                boundary = datetime.fromisoformat(self.state.reset_state['reset_at'])
            stop = min(end, boundary)
            period = self.state.reset_state['day']
            if self.state.rollover_trusted and period > self.state.period:
                self.state.period, self.state.used_seconds = period, 0
                self.state.warned.clear()
            self.state.used_seconds += max(0, min(active, (stop - start).total_seconds()) - (cursor - start).total_seconds())
            cursor = stop
        local = end.astimezone(zone)
        if self.state.rollover_trusted:
            self.state.reset_state = advance(self.state.reset_state, end, self.policy.timezone)
        if self.state.rollover_trusted and self.state.reset_state['day'] > self.state.period:
            self.state.period, self.state.used_seconds = self.state.reset_state['day'], 0
            self.state.warned.clear()
        # During ambiguous reboot retain both the budget period and its quota type.
        quota_day = datetime.fromisoformat(self.state.period).weekday()
        quota = self.policy.weekend_seconds if quota_day >= 5 else self.policy.weekday_seconds
        remaining = self._remaining_locked()
        # Re-arm any warning threshold once a grant or quota increase lifts remaining above it,
        # and evaluate thresholds against the effective budget (base quota + grants).
        effective_quota = max(quota, self.state.used_seconds + remaining)
        for threshold in (600, 300, 60):
            if remaining > threshold:
                self.state.warned.discard(threshold)
        warnings = tuple(t for t in (600, 300, 60) if 0 < remaining <= t <= effective_quota and t not in self.state.warned)
        self.state.warned.update(warnings)
        slot = local.weekday() * 48 + local.hour * 2 + local.minute // 30
        allowed = self.policy.weekly_schedule[slot] == "1" or self.schedule_override()
        # Schedule warning in the last sixty seconds of an allowed slot.
        seconds_in_slot = (local.minute % 30) * 60 + local.second + local.microsecond / 1e6
        boundary_id = local.strftime("%Y-%m-%dT%H:") + str(local.minute // 30)
        next_local = (end + timedelta(seconds=1800 - seconds_in_slot)).astimezone(zone)
        next_slot = next_local.weekday() * 48 + next_local.hour * 2 + next_local.minute // 30
        schedule_warning = (allowed and not self.schedule_override() and seconds_in_slot >= 1740 and
                            self.policy.weekly_schedule[next_slot] == "0" and
                            self.state.schedule_warned != boundary_id)
        if schedule_warning:
            self.state.schedule_warned = boundary_id
        self.state.trusted_time = end
        self._mono, self._observation = monotonic, observation
        return TickResult(remaining, warnings, schedule_warning,
                          "schedule" if not allowed else "quota" if remaining == 0 else None, fault)
