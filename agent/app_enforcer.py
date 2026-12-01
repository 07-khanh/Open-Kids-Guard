"""F2 executable identity and process enforcement; no network or GUI imports."""
import hashlib
import os
import time
from dataclasses import dataclass
from pathlib import Path

import psutil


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
        self._clock_ns = clock_ns
        self._racy_window_ns = racy_window_ns
        self._use_birthtime = (os.name == "nt") if use_birthtime is None else bool(use_birthtime)
        self._path_fields = self.WINDOWS_FIELDS if self._use_birthtime else self.POSIX_FIELDS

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
    """Persisted per-day foreground duration counters by executable basename."""
    def __init__(self, cache):
        self.cache = cache

    def add(self, day, executable, seconds):
        if not executable or seconds <= 0:
            return
        value = self.cache.get("app_usage", {})
        if value.get("day") != day:
            value = {"day": day, "apps": {}}
        key = executable.casefold()
        value["apps"][key] = value["apps"].get(key, 0) + seconds
        self.cache.put("app_usage", value)

    def used(self, day, executable):
        if not executable:
            return 0
        value = self.cache.get("app_usage", {})
        if value.get("day") != day:
            return 0
        return value["apps"].get(executable.casefold(), 0)


class AppEnforcer:
    def __init__(self, rules=(), *, hashes=None, emergency_hashes=frozenset(),
                 used_seconds=lambda name: 0):
        self.rules = tuple(rules)
        self.hashes = hashes or ExecutableHashes()
        # Trusted installation identities only; policy cannot replace exemptions.
        self.emergency_hashes = frozenset(emergency_hashes)
        self.used_seconds = used_seconds
        self.fault = lambda: None

    def decision(self, name, digest):
        if digest in self.emergency_hashes:
            return None
        for rule in self.rules:
            if rule.action in {"block", "ask"} and (rule.process_name.casefold() == name.casefold() or rule.sha256 == digest):
                return AppDecision(name, "Ứng dụng bị chặn theo quy tắc của phụ huynh")
        # Explicit per-app daily limits match by enrolled hash or process name
        # so renaming an enrolled executable cannot mint a fresh daily budget.
        for rule in self.rules:
            if rule.daily_limit_seconds is None:
                continue
            if rule.sha256 == digest or rule.process_name.casefold() == name.casefold():
                names = {name.casefold(), rule.process_name.casefold()}
                if sum(self.used_seconds(target) for target in names) >= rule.daily_limit_seconds:
                    return AppDecision(name, "Ứng dụng đã hết thời gian sử dụng hôm nay")
        # Unknown programs remain allowed. A familiar filename is never proof of
        # an allow rule; explicit blocks above always win over allow identities.
        return None

    def scan(self, processes, *, blocked, notice, permitted=lambda: True):
        """Provider must scope processes to the observed child's Windows session.

        Event and tray callbacks may raise: the worker must stop on output failure.
        Only terminate the identified psutil Process (PID-reuse guarded), never
        every process sharing its name. No broad name-based termination.
        """
        for process in processes:
            if not permitted():
                return
            try:
                name = process.name()
                filename = process.exe()
                if not filename:
                    raise IdentityFault("executable_identity_unavailable")
                digest = self.hashes.digest(filename)
                decision = self.decision(name, digest)
                if decision:
                    # Recheck path/identity immediately before termination.
                    if process.exe() != filename or self.hashes.digest(filename) != digest:
                        raise IdentityFault("executable_changed")
                    if not permitted():
                        return
                    process.terminate()
            except psutil.NoSuchProcess:
                continue
            except (psutil.AccessDenied, OSError):
                self.fault()
                notice(AppDecision("mmt-agent.exe", "Không thể xác minh hoặc chặn ứng dụng: lỗi thực thi"))
                continue
            if decision:
                blocked(name)
                notice(decision)
