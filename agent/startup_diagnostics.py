"""Protected, secret-redacted startup diagnostics for OGK-Agent.

Captures failure stage, safe environment/presence flags, redacted exception
details and formatted traceback without logging credentials, bootstrap payloads,
encryption keys, or other secrets. Never invokes DPAPI or modifies cache/config.
"""
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import traceback

LOG_FILENAME = 'startup-diagnostics.log'
MAX_LOG_BYTES = 64 * 1024
KEEP_LOG_BYTES = 32 * 1024
MAX_SUMMARY_DETAIL = 220
MAX_SUBPROCESS_STDERR = 2000

_DIAG_LOCK = threading.Lock()
_PROTECTED_DIRS: set[str] = set()

_SENSITIVE_FIELD_RE = re.compile(
    r'(?i)(["\']?(?:access_token|refresh_token|wipe_token|token|password|pin|'
    r'pairing_code|secret|private_key|data_key|signing_key|cache_key|signature|'
    r'authorization|cookie|csrf(?:_token)?|mmt_data_key|mmt_signing_key|'
    r'ogk_development_key)["\']?\s*[:=]\s*)'
    r'("[^"]*"|\'[^\']*\'|[^\s,}\]]+)'
)
_BEARER_RE = re.compile(r'(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+')
_PEM_PRIVATE_RE = re.compile(
    r'-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?-----END [^-]*PRIVATE KEY-----'
)
_HEX64_RE = re.compile(r'\b[0-9a-fA-F]{64}\b')
_PADDED_B64_RE = re.compile(r'(?<![A-Za-z0-9_\\/.:-])[A-Za-z0-9+/_-]{22,}==?(?![A-Za-z0-9_])')
_OPAQUE_TOKEN_RE = re.compile(r'(?<![\\/\w.-])[A-Za-z0-9+/_-]{32,}(?![\\/\w.-])')
_UUID_RE = re.compile(r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')


def _redact_opaque(match: re.Match[str]) -> str:
    value = match.group(0)
    if _UUID_RE.match(value):
        return value
    # Preserve plain snake_case / CamelCase Python identifiers (no digits or +/=/-).
    if value.replace('_', '').isalpha():
        return value
    has_digit = any(ch.isdigit() for ch in value)
    has_alpha = any(ch.isalpha() for ch in value)
    if has_digit and has_alpha:
        return '<redacted>'
    return value


def sanitize_diagnostic_text(text: str) -> str:
    """Redact credentials, keys, signatures, and opaque tokens from text."""
    if not text:
        return ''
    cleaned = _PEM_PRIVATE_RE.sub('<redacted-private-key>', text)
    cleaned = _BEARER_RE.sub(r'\1 <redacted>', cleaned)
    cleaned = _SENSITIVE_FIELD_RE.sub(r'\1<redacted>', cleaned)
    cleaned = _PADDED_B64_RE.sub('<redacted>', cleaned)
    cleaned = _HEX64_RE.sub('<redacted-hex>', cleaned)
    cleaned = _OPAQUE_TOKEN_RE.sub(_redact_opaque, cleaned)
    return cleaned


def _cause_chain(exc: BaseException) -> list[str]:
    names: list[str] = []
    seen: set[int] = {id(exc)}
    current = exc.__cause__ or exc.__context__
    while current is not None and id(current) not in seen and len(names) < 6:
        seen.add(id(current))
        names.append(type(current).__name__)
        current = current.__cause__ or current.__context__
    return names


def _walk_exceptions(exc: BaseException) -> list[BaseException]:
    found: list[BaseException] = []
    seen: set[int] = set()
    stack: list[BaseException] = [exc]
    while stack and len(found) < 20:
        current = stack.pop(0)
        if id(current) in seen:
            continue
        seen.add(id(current))
        found.append(current)
        if isinstance(current, BaseExceptionGroup):
            stack.extend(current.exceptions)
        if current.__cause__ is not None:
            stack.append(current.__cause__)
        if current.__context__ is not None:
            stack.append(current.__context__)
    return found


def _format_subprocess_details(exc: BaseException) -> list[str]:
    lines: list[str] = []
    for item in _walk_exceptions(exc):
        if isinstance(item, subprocess.CalledProcessError):
            cmd = item.cmd
            exe = Path(cmd[0]).name if isinstance(cmd, (list, tuple)) and cmd else str(cmd or '')
            raw_stderr = item.stderr.decode('utf-8', errors='replace') if isinstance(item.stderr, bytes) else (item.stderr or '')
            raw_stdout = item.output.decode('utf-8', errors='replace') if isinstance(item.output, bytes) else (item.output or '')
            stderr = sanitize_diagnostic_text(raw_stderr).strip()
            stdout = sanitize_diagnostic_text(raw_stdout).strip()
            if len(stderr) > MAX_SUBPROCESS_STDERR:
                stderr = stderr[:MAX_SUBPROCESS_STDERR - 3] + '...'
            if len(stdout) > MAX_SUBPROCESS_STDERR:
                stdout = stdout[:MAX_SUBPROCESS_STDERR - 3] + '...'
            lines.append(f'  - command: {sanitize_diagnostic_text(exe)} exit_code={item.returncode}')
            if stderr:
                lines.append(f'    stderr: {stderr}')
            elif stdout:
                lines.append(f'    stdout: {stdout}')
            else:
                lines.append('    stderr: (empty)')
    return lines


def _ensure_protected_dir(directory: Path) -> None:
    key = str(directory)
    if key in _PROTECTED_DIRS and directory.exists():
        return
    if os.name == 'nt':
        from agent.platform_adapters import WindowsProtectedFiles
        # Sets SYSTEM + Administrators protected DACL only; never invokes DPAPI.
        WindowsProtectedFiles(directory)
    else:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory.chmod(0o700)
    _PROTECTED_DIRS.add(key)


def _append_bounded(path: Path, entry: str) -> None:
    encoded = entry.encode('utf-8', errors='replace')
    with _DIAG_LOCK:
        existing = b''
        if path.exists():
            try:
                if path.stat().st_size + len(encoded) > MAX_LOG_BYTES:
                    data = path.read_bytes()
                    tail = data[-KEEP_LOG_BYTES:]
                    newline = tail.find(b'\n')
                    if newline != -1:
                        tail = tail[newline + 1:]
                    existing = b'[earlier diagnostic entries truncated]\n' + tail
            except OSError:
                existing = b''
        if existing:
            flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
            payload = existing + encoded
        else:
            flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
            payload = encoded
        mode = 0o600 if os.name != 'nt' else 0o666
        fd = os.open(path, flags, mode)
        try:
            stream = os.fdopen(fd, 'wb')
        except BaseException:
            os.close(fd)
            raise
        with stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if os.name != 'nt':
            try:
                path.chmod(0o600)
            except OSError:
                pass


class StartupTracker:
    """Tracks ordered startup stages and writes redacted failure diagnostics."""

    def __init__(self, initial_stage: str = 'service_init'):
        self.stage = initial_stage
        self.completed: list[str] = []

    def mark(self, stage: str) -> None:
        if stage != self.stage:
            if self.stage and self.stage not in self.completed:
                self.completed.append(self.stage)
            self.stage = stage

    def format_event_summary(self, exc: BaseException, *, log_path: Path | None = None) -> str:
        exc_type = type(exc).__name__
        detail = ' '.join(sanitize_diagnostic_text(str(exc)).split())
        if len(detail) > MAX_SUMMARY_DETAIL:
            detail = detail[:MAX_SUMMARY_DETAIL - 3] + '...'
        parts = [f'OGK-Agent stopped at stage={self.stage}: {exc_type}']
        if detail:
            parts[0] += f': {detail}'
        causes = _cause_chain(exc)
        meta: list[str] = []
        if causes:
            meta.append('cause=' + '->'.join(causes))
        if isinstance(exc, BaseExceptionGroup):
            sub_desc = []
            for sub in _walk_exceptions(exc)[1:]:
                if isinstance(sub, subprocess.CalledProcessError):
                    sub_desc.append(f'{type(sub).__name__}(exit={sub.returncode})')
                elif not isinstance(sub, BaseExceptionGroup):
                    sub_desc.append(type(sub).__name__)
                if len(sub_desc) >= 3:
                    break
            if sub_desc:
                meta.append('sub=' + ','.join(sub_desc))
        if log_path is not None:
            meta.append(f'diagnostics={log_path}')
        if meta:
            parts.append('(' + '; '.join(meta) + ')')
        return ' '.join(parts)

    def format_report(self, exc: BaseException, *, data_dir: Path) -> str:
        causes = _cause_chain(exc)
        redacted_msg = ' '.join(sanitize_diagnostic_text(str(exc)).split())
        raw_tb = ''.join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        redacted_tb = sanitize_diagnostic_text(raw_tb).rstrip()
        subprocess_lines = _format_subprocess_details(exc)
        presence = {
            name: (data_dir / name).exists()
            for name in ('service.json', 'bootstrap.json', 'cache.key', 'agent.sqlite3')
        }
        lines = [
            '=== OGK-Agent Startup Failure Diagnostic ===',
            f'timestamp_utc: {datetime.now(timezone.utc).isoformat()}',
            f'pid: {os.getpid()}',
            f'frozen: {bool(getattr(sys, "frozen", False))}',
            f'is_main_thread: {threading.current_thread() is threading.main_thread()}',
            f'stdio_none: stdin={sys.stdin is None} stdout={sys.stdout is None} stderr={sys.stderr is None}',
            f'stage: {self.stage}',
            f'stages_completed: {", ".join(self.completed) if self.completed else "(none)"}',
            f'data_dir: {data_dir}',
            'files_present: ' + ' '.join(f'{k}={v}' for k, v in presence.items()),
            f'exception_type: {type(exc).__name__}',
            f'cause_chain: {" -> ".join(causes) if causes else "(none)"}',
            f'message: {redacted_msg or "(empty)"}',
        ]
        if subprocess_lines:
            lines.append('subprocess_errors:')
            lines.extend(subprocess_lines)
        lines.extend([
            'traceback:',
            redacted_tb,
            '',
        ])
        return '\n'.join(lines)

    def record_failure(self, exc: BaseException, *, data_dir: Path) -> tuple[str, Path | None]:
        data_dir = Path(data_dir)
        log_path: Path | None = None
        try:
            _ensure_protected_dir(data_dir)
            target = data_dir / LOG_FILENAME
            report = self.format_report(exc, data_dir=data_dir)
            _append_bounded(target, report)
            log_path = target
        except Exception:
            log_path = None
        return self.format_event_summary(exc, log_path=log_path), log_path


class ProtectedDiagnosticLogHandler(logging.Handler):
    """Console-less redacted log handler writing bounded entries into data_dir.

    Never touches sys.stdout/sys.stderr and never invokes DPAPI.
    """

    def __init__(self, data_dir: Path, *, level: int = logging.WARNING):
        super().__init__(level=level)
        self.data_dir = Path(data_dir)
        formatter = logging.Formatter('%(asctime)sZ %(levelname)s %(name)s: %(message)s', '%Y-%m-%dT%H:%M:%S')
        formatter.converter = time.gmtime
        self.setFormatter(formatter)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            rendered = sanitize_diagnostic_text(self.format(record))
            _ensure_protected_dir(self.data_dir)
            _append_bounded(self.data_dir / LOG_FILENAME, rendered + '\n')
        except Exception:
            # Never emit to sys.stderr (which is None under Windows SCM).
            pass


def record_runtime_event(data_dir: Path | None, event: str, **fields) -> None:
    """Append a bounded, secret-redacted runtime diagnostic line without stdio/DPAPI.

    Callers must pass only fixed structural codes/counters (never queried domain
    names, URLs, credentials, or child free-text).
    """
    if data_dir is None:
        return
    try:
        target_dir = Path(data_dir)
        _ensure_protected_dir(target_dir)
        ts = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        parts = [f'event={event}']
        for key, value in fields.items():
            if value is not None:
                parts.append(f'{key}={value}')
        line = sanitize_diagnostic_text(f'{ts} INFO agent.dns_runtime: ' + ' '.join(parts))
        _append_bounded(target_dir / LOG_FILENAME, line + '\n')
    except Exception:
        # Never raise into networking/enforcement loops or touch sys.stderr.
        pass


def configure_ipc_logging(data_dir: Path | None = None, *, level: int = logging.WARNING) -> logging.Handler:
    """Route Uvicorn service warnings/errors safely without console streams.

    Disables uvicorn.access completely and prevents fallback to logging.lastResort
    (which writes to sys.stderr and fails when sys.stderr is None).
    """
    handler: logging.Handler = (
        ProtectedDiagnosticLogHandler(data_dir, level=level)
        if data_dir is not None
        else logging.NullHandler()
    )
    for name in ('uvicorn', 'uvicorn.error', 'uvicorn.asgi'):
        logger = logging.getLogger(name)
        logger.handlers = [handler]
        logger.setLevel(level)
        logger.propagate = False
    access = logging.getLogger('uvicorn.access')
    access.handlers = [logging.NullHandler()]
    access.setLevel(logging.CRITICAL + 1)
    access.propagate = False
    return handler
