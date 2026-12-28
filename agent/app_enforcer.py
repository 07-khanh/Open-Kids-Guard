"""F2 executable identity and process enforcement; no network or GUI imports."""
import hashlib
import os
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import psutil
from shared.contracts.base import process_name as _validate_process_name


def canonical_process_subject(name: str | None, fallback: str | None = None) -> str:
    """Return a valid ProcessName for notices/events, preferring enrolled rule names."""
    for candidate in (name, fallback):
        if isinstance(candidate, str) and candidate:
            try:
                return _validate_process_name(candidate)
            except ValueError:
                pass
    if isinstance(name, str) and name:
        base = name.replace("\\", "/").rsplit("/", 1)[-1]
        stem = base[:-4] if base.lower().endswith(".exe") else base
        cleaned = re.sub(r"[^A-Za-z0-9_. +()-]+", "_", stem).lstrip(". +()-")
        if cleaned:
            candidate = cleaned[:123] + ".exe"
            try:
                return _validate_process_name(candidate)
            except ValueError:
                pass
    return "unknown-app.exe"


class IdentityFault(OSError):
    def __init__(self, message, *, stage=None, expected=None, actual=None):
        super().__init__(message)
        self.stage = stage
        self.expected = expected
        self.actual = actual


class ExecutableHashes:
    """Cache by path + file identity; mutation while reading fails visibly.

    Stat-only cache hits require a nonzero filesystem identity and a write
    timestamp strictly older than the filesystem timestamp granularity window
    (preventing stale hits when a file is rewritten in-place with the same size
    inside one Windows NTFS/FAT clock tick) without clock rollback.

    On Windows (CPython 3.12+/3.13), os.stat() reports CreationTime in
    st_ctime_ns whereas os.fstat() reports NTFS ChangeTime in st_ctime_ns; both
    report CreationTime in st_birthtime_ns. Cross-API path checks therefore use
    st_birthtime_ns on Windows while handle-to-handle checks still verify
    st_ctime_ns (NTFS ChangeTime) to catch in-place modification during hashing.
    """
    RACY_WINDOW_NS = 2_000_000_000
    POSIX_FIELDS = ("dev", "ino", "size", "mtime_ns", "ctime_ns")
    WINDOWS_FIELDS = ("dev", "ino", "size", "mtime_ns", "birthtime_ns")
    HANDLE_FIELDS = ("dev", "ino", "size", "mtime_ns", "ctime_ns", "birthtime_ns")

    def __init__(self, *, clock_ns=time.time_ns, racy_window_ns=RACY_WINDOW_NS,
                 use_birthtime=None):
        self._cache = {}
        self._lock = threading.RLock()
        self._clock_ns = clock_ns
        self._racy_window_ns = racy_window_ns
        self._use_birthtime = (os.name == "nt") if use_birthtime is None else bool(use_birthtime)
        self._path_fields = self.WINDOWS_FIELDS if self._use_birthtime else self.POSIX_FIELDS

    def is_cached(self, filename) -> bool:
        key = os.path.normcase(str(Path(filename).absolute()))
        with self._lock:
            return key in self._cache

    def _path_signature(self, stat):
        if self._use_birthtime:
            creation_ns = getattr(stat, "st_birthtime_ns", stat.st_ctime_ns)
            return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, creation_ns)
        return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)

    @staticmethod
    def _handle_signature(stat):
        return (
            stat.st_dev,
            stat.st_ino,
            stat.st_size,
            stat.st_mtime_ns,
            stat.st_ctime_ns,
            getattr(stat, "st_birthtime_ns", None),
        )

    @staticmethod
    def signature(stat):
        return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)

    @staticmethod
    def _changed(stage, fields, expected, actual):
        expected_map = dict(zip(fields, expected))
        actual_map = dict(zip(fields, actual))
        diff = ", ".join(
            f"{field}: {expected_map[field]} != {actual_map[field]}"
            for field in fields
            if expected_map[field] != actual_map[field]
        )
        return IdentityFault(
            f"executable_changed ({stage}; {diff}; expected={expected_map}; actual={actual_map})",
            stage=stage,
            expected=expected_map,
            actual=actual_map,
        )

    @staticmethod
    def _has_identity(sig):
        return bool(sig[0] and sig[1])

    def _cacheable(self, sig, now_ns):
        return self._has_identity(sig) and now_ns - sig[3] >= self._racy_window_ns

    def digest(self, filename):
        path = Path(filename)
        try:
            now_ns = self._clock_ns()
            before = self._path_signature(path.stat())
            key = os.path.normcase(str(path.absolute()))
            with self._lock:
                cached = self._cache.get(key)
            if (cached and cached[0] == before
                    and now_ns >= cached[2]
                    and self._cacheable(before, cached[2])):
                return cached[1]
            with path.open("rb") as stream:
                opened_stat = os.fstat(stream.fileno())
                opened = self._path_signature(opened_stat)
                opened_handle = self._handle_signature(opened_stat)
                if self._has_identity(before):
                    if opened != before:
                        raise self._changed("before_stat->opened_fstat", self._path_fields, before, opened)
                elif opened[2:] != before[2:]:
                    raise self._changed("before_stat->opened_fstat", self._path_fields, before, opened)
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
                after_handle = self._handle_signature(os.fstat(stream.fileno()))
                if after_handle != opened_handle:
                    raise self._changed("opened_fstat->after_fstat", self.HANDLE_FIELDS, opened_handle, after_handle)
            after = self._path_signature(path.stat())
            if self._has_identity(after):
                if after != opened:
                    raise self._changed("opened_fstat->after_stat", self._path_fields, opened, after)
            elif after[2:] != opened[2:]:
                raise self._changed("opened_fstat->after_stat", self._path_fields, opened, after)
        except IdentityFault:
            raise
        except OSError as exc:
            raise IdentityFault("executable_identity_unavailable") from exc
        cached_at = self._clock_ns()
        with self._lock:
            if self._cacheable(opened, cached_at):
                self._cache[key] = opened, digest, cached_at
            else:
                self._cache.pop(key, None)
        return digest


@dataclass(frozen=True)
class AppDecision:
    name: str
    reason: str
    author: str = "Phụ huynh"


class AppTiming:
    """Persisted per-day foreground duration counters by basename, enrolled SHA-256, and app group."""
    def __init__(self, cache):
        self.cache = cache

    @staticmethod
    def _group_key(group):
        return group.value if hasattr(group, "value") else str(group)

    def _load(self, day):
        value = self.cache.get("app_usage", {})
        if value.get("day") != day:
            return {"day": day, "apps": {}, "hashes": {}, "groups": {}}
        value.setdefault("apps", {})
        value.setdefault("hashes", {})
        value.setdefault("groups", {})
        return value

    def add(self, day, executable, seconds, *, digest=None, rules=()):
        if not executable or seconds <= 0:
            return
        value = self._load(day)
        key = executable.casefold()
        value["apps"][key] = value["apps"].get(key, 0) + seconds
        norm_digest = digest.lower() if digest else None
        matched_hashes = set()
        matched_groups = set()
        if norm_digest:
            matched_hashes.add(norm_digest)
        for rule in rules:
            if (norm_digest and rule.sha256 == norm_digest) or rule.process_name.casefold() == key:
                matched_hashes.add(rule.sha256)
                group = getattr(rule, "group", None)
                if group is not None:
                    matched_groups.add(self._group_key(group))
        for sha in matched_hashes:
            value["hashes"][sha] = value["hashes"].get(sha, 0) + seconds
        for group_key in matched_groups:
            value["groups"][group_key] = value["groups"].get(group_key, 0) + seconds
        self.cache.put("app_usage", value)

    def used(self, day, executable):
        if not executable:
            return 0
        value = self.cache.get("app_usage", {})
        if value.get("day") != day:
            return 0
        return value.get("apps", {}).get(executable.casefold(), 0)

    def used_hash(self, day, digest):
        if not digest:
            return 0
        value = self.cache.get("app_usage", {})
        if value.get("day") != day:
            return 0
        return value.get("hashes", {}).get(digest.lower(), 0)

    def used_group(self, day, group):
        if not group:
            return 0
        value = self.cache.get("app_usage", {})
        if value.get("day") != day:
            return 0
        return value.get("groups", {}).get(self._group_key(group), 0)


class AppEnforcer:
    DEFAULT_FAULT_COOLDOWN_SECONDS = 60.0
    DEFAULT_MAX_FAULT_ENTRIES = 256

    def __init__(self, rules=(), *, hashes=None, emergency_hashes=frozenset(),
                 used_seconds=lambda name: 0, group_rules=(),
                 used_hash=lambda digest: 0, used_group=lambda group: 0,
                 fault_cooldown_seconds=DEFAULT_FAULT_COOLDOWN_SECONDS,
                 monotonic=time.monotonic,
                 max_fault_entries=DEFAULT_MAX_FAULT_ENTRIES):
        self.rules = tuple(rules)
        self.group_rules = {
            (r.group.value if hasattr(r.group, "value") else str(r.group)): r
            for r in group_rules
        }
        self.hashes = hashes or ExecutableHashes()
        # Trusted installation identities only; policy cannot replace exemptions.
        self.emergency_hashes = frozenset(emergency_hashes)
        self.used_seconds = used_seconds
        self.used_hash = used_hash
        self.used_group = used_group
        self.fault = lambda: None
        self._pid_digests = {}
        self._name_digests = {}
        self._fault_cooldown_seconds = max(0.0, float(fault_cooldown_seconds))
        self._monotonic = monotonic
        self._max_fault_entries = max(1, int(max_fault_entries))
        self._fault_last_at: dict[tuple, float] = {}
        self._fault_notice_last_at: float | None = None

    def _fault_key(self, process, exc: Exception) -> tuple:
        pid = getattr(process, "pid", None)
        if pid is None:
            return ("obj", id(process), type(exc).__name__)
        created = None
        create_fn = getattr(process, "create_time", None)
        if callable(create_fn):
            try:
                created = round(float(create_fn()), 3)
            except Exception:
                created = None
        return ("pid", int(pid), created, type(exc).__name__)

    def _prune_fault_cooldowns(self, now_mono: float) -> None:
        if not self._fault_last_at:
            return
        cooldown = self._fault_cooldown_seconds
        if cooldown > 0:
            expired = [k for k, ts in self._fault_last_at.items() if now_mono - ts >= cooldown]
            for key in expired:
                self._fault_last_at.pop(key, None)
        overflow = len(self._fault_last_at) - self._max_fault_entries
        if overflow > 0:
            oldest = sorted(self._fault_last_at.items(), key=lambda kv: kv[1])[:overflow]
            for key, _ in oldest:
                self._fault_last_at.pop(key, None)

    def _record_scan_fault(self, process, exc: Exception, notice) -> None:
        now_mono = self._monotonic()
        self._prune_fault_cooldowns(now_mono)
        key = self._fault_key(process, exc)
        last_at = self._fault_last_at.get(key)
        cooldown = self._fault_cooldown_seconds
        should_emit_fault = (
            last_at is None
            or cooldown <= 0
            or (now_mono - last_at) >= cooldown
        )
        if not should_emit_fault:
            return
        self._fault_last_at[key] = now_mono
        if len(self._fault_last_at) > self._max_fault_entries:
            self._prune_fault_cooldowns(now_mono)
        self.fault()
        should_emit_notice = (
            self._fault_notice_last_at is None
            or cooldown <= 0
            or (now_mono - self._fault_notice_last_at) >= cooldown
        )
        if should_emit_notice:
            self._fault_notice_last_at = now_mono
            notice(AppDecision("mmt-agent.exe", "Không thể xác minh hoặc chặn ứng dụng: lỗi thực thi"))

    def resolve_digest(self, name, *, pid=None, processes=None):
        """Resolve a foreground executable's SHA-256 without storing paths."""
        key = name.casefold() if isinstance(name, str) and name else None
        if pid is not None:
            cached = self._pid_digests.get(pid)
            if cached and (key is None or cached[0] == key):
                return cached[1]
        if processes is not None:
            fallback = None
            for process in processes():
                try:
                    proc_pid = getattr(process, "pid", None)
                    proc_name = process.name()
                    if key is not None:
                        if not proc_name or proc_name.casefold() != key:
                            continue
                    elif pid is None or proc_pid != pid:
                        continue
                    filename = process.exe()
                    if not filename:
                        continue
                    digest = self.hashes.digest(filename)
                    if proc_pid is not None and proc_name:
                        self._pid_digests[proc_pid] = (proc_name.casefold(), digest)
                    if pid is not None and proc_pid == pid:
                        return digest
                    if fallback is None:
                        fallback = digest
                except (psutil.Error, OSError):
                    continue
            if fallback is not None:
                return fallback
        if key is not None:
            digests = self._name_digests.get(key)
            if digests and len(digests) == 1:
                return next(iter(digests))
        return None

    def enrolled_name_for_digest(self, digest: str | None) -> str | None:
        if not digest:
            return None
        for rule in self.rules:
            if rule.sha256 == digest:
                return rule.process_name
        return None

    def decision(self, name, digest):
        if digest in self.emergency_hashes:
            return None
        name_key = name.casefold()
        for rule in self.rules:
            if rule.action in {"block", "ask"} and (rule.process_name.casefold() == name_key or rule.sha256 == digest):
                subject = canonical_process_subject(name, fallback=rule.process_name)
                return AppDecision(subject, "Ứng dụng bị chặn theo quy tắc của phụ huynh")
        # Explicit per-app daily limits match by enrolled hash or process name
        # so renaming an enrolled executable across multiple filenames cannot
        # mint a fresh daily budget.
        matched_rules = [
            rule for rule in self.rules
            if rule.sha256 == digest or rule.process_name.casefold() == name_key
        ]
        for rule in matched_rules:
            if rule.daily_limit_seconds is None:
                continue
            names = {name_key, rule.process_name.casefold()}
            used = max(self.used_hash(rule.sha256), sum(self.used_seconds(target) for target in names))
            if used >= rule.daily_limit_seconds:
                subject = canonical_process_subject(name, fallback=rule.process_name)
                return AppDecision(subject, "Ứng dụng đã hết thời gian sử dụng hôm nay")
        # Shared desktop application-group budgets apply across all enrolled
        # binaries assigned to that group (still bounded by overall daily quota).
        for rule in matched_rules:
            group = getattr(rule, "group", None)
            if group is None:
                continue
            group_key = group.value if hasattr(group, "value") else str(group)
            group_rule = self.group_rules.get(group_key)
            if group_rule is None or group_rule.daily_limit_seconds is None:
                continue
            if self.used_group(group_key) >= group_rule.daily_limit_seconds:
                subject = canonical_process_subject(name, fallback=rule.process_name)
                return AppDecision(subject, f"Nhóm ứng dụng ({group_key}) đã hết thời gian sử dụng hôm nay")
        # Unknown programs remain allowed. A familiar filename is never proof of
        # an allow rule; explicit blocks above always win over allow identities.
        return None

    def scan(self, processes, *, blocked, notice, permitted=lambda: True,
             on_blocked_identity=None, on_observed=None):
        """Provider must scope processes to the observed child's Windows session.

        Event and tray callbacks may raise: the worker must stop on output failure.
        Only terminate the identified psutil Process (PID-reuse guarded), never
        every process sharing its name. No broad name-based termination.
        """
        seen_pids = {}
        seen_names = {}
        observed = []
        for process in processes:
            if not permitted():
                return
            try:
                name = process.name()
                filename = process.exe()
                if not filename:
                    raise IdentityFault("executable_identity_unavailable")
                digest = self.hashes.digest(filename)
                name_key = name.casefold()
                proc_pid = getattr(process, "pid", None)
                if proc_pid is not None:
                    seen_pids[proc_pid] = (name_key, digest)
                seen_names.setdefault(name_key, set()).add(digest)
                if on_observed is not None:
                    observed.append((name, digest, filename))
                decision = self.decision(name, digest)
                if decision:
                    # Recheck path/identity immediately before explaining and terminating.
                    if process.exe() != filename or self.hashes.digest(filename) != digest:
                        raise IdentityFault("executable_changed")
                    if not permitted():
                        return
                    subject = canonical_process_subject(decision.name)
                    safe_decision = (
                        decision if subject == decision.name
                        else AppDecision(subject, decision.reason, decision.author)
                    )
                    notice(safe_decision)
                    process.terminate()
                    if on_blocked_identity is not None:
                        on_blocked_identity(subject, digest)
                    else:
                        blocked(subject)
            except psutil.NoSuchProcess:
                continue
            except (psutil.AccessDenied, OSError) as exc:
                self._record_scan_fault(process, exc, notice)
                continue
        self._prune_fault_cooldowns(self._monotonic())
        self._pid_digests = seen_pids
        self._name_digests = seen_names
        if on_observed is not None and observed:
            try:
                on_observed(observed)
            except Exception:
                pass
