"""F2 executable identity and process enforcement; no network or GUI imports."""
import hashlib
import os
import time
from dataclasses import dataclass
from pathlib import Path

import psutil


class IdentityFault(OSError):
    pass


class ExecutableHashes:
    """Cache by path + file identity; mutation while reading fails visibly.

    Stat-only cache hits require a nonzero filesystem identity and a write
    timestamp strictly older than the filesystem timestamp granularity window
    (preventing stale hits when a file is rewritten in-place with the same size
    inside one Windows NTFS/FAT clock tick) without clock rollback.
    """
    RACY_WINDOW_NS = 2_000_000_000

    def __init__(self, *, clock_ns=time.time_ns, racy_window_ns=RACY_WINDOW_NS):
        self._cache = {}
        self._clock_ns = clock_ns
        self._racy_window_ns = racy_window_ns

    @staticmethod
    def signature(stat):
        return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)

    @staticmethod
    def _has_identity(sig):
        return bool(sig[0] and sig[1])

    def _cacheable(self, sig, now_ns):
        return self._has_identity(sig) and now_ns - sig[3] >= self._racy_window_ns

    def digest(self, filename):
        path = Path(filename)
        try:
            now_ns = self._clock_ns()
            before = self.signature(path.stat())
            key = os.path.normcase(str(path.absolute()))
            cached = self._cache.get(key)
            if (cached and cached[0] == before
                    and now_ns >= cached[2]
                    and self._cacheable(before, cached[2])):
                return cached[1]
            with path.open("rb") as stream:
                opened = self.signature(os.fstat(stream.fileno()))
                if self._has_identity(before):
                    if opened != before:
                        raise IdentityFault("executable_changed")
                elif opened[2:] != before[2:]:
                    raise IdentityFault("executable_changed")
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
                if self.signature(os.fstat(stream.fileno())) != opened:
                    raise IdentityFault("executable_changed")
            after = self.signature(path.stat())
            if self._has_identity(after):
                if after != opened:
                    raise IdentityFault("executable_changed")
            elif after[2:] != opened[2:]:
                raise IdentityFault("executable_changed")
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


class AppEnforcer:
    def __init__(self, rules=(), *, hashes=None, emergency_hashes=frozenset()):
        self.rules = tuple(rules)
        self.hashes = hashes or ExecutableHashes()
        # Trusted installation identities only; policy cannot replace exemptions.
        self.emergency_hashes = frozenset(emergency_hashes)
        self.fault = lambda: None

    def decision(self, name, digest):
        if digest in self.emergency_hashes:
            return None
        for rule in self.rules:
            if rule.action in {"block", "ask"} and (rule.process_name.casefold() == name.casefold() or rule.sha256 == digest):
                return AppDecision(name, "Ứng dụng bị chặn theo quy tắc của phụ huynh")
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
