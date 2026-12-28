"""Explicit Windows service/session boundaries; lazy pywin32 imports."""
import ctypes
import json
import os
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from shared.contracts.ipc import LocalSession


def boot_clock():
    if os.name == 'nt':
        # SystemBootEnvironmentInformation contains an actual boot GUID, not
        # wall time minus uptime (which changes when the child edits the clock).
        buffer = ctypes.create_string_buffer(32)
        result = ctypes.windll.ntdll.NtQuerySystemInformation(90, buffer, len(buffer), None)
        if result != 0:
            raise OSError('unable to establish Windows boot identity')
        tick = ctypes.windll.kernel32.GetTickCount64
        tick.restype = ctypes.c_ulonglong
        return lambda: tick() / 1000, buffer.raw[:16].hex()
    if Path('/proc/sys/kernel/random/boot_id').exists():
        return lambda: time.clock_gettime(time.CLOCK_BOOTTIME), Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    # Diagnostic runner only; a new process intentionally treats boot time as
    # ambiguous on unsupported platforms rather than renewing cached validity.
    return time.monotonic, secrets.token_hex(16)


def data_directory():
    if os.name != 'nt':
        raise OSError('specify --data-dir for cross-platform diagnostics')
    return Path(os.environ.get('ProgramData', r'C:\ProgramData')) / 'OGK-Agent'


def active_session():
    import pywintypes
    import win32api
    import win32con
    import win32security
    import win32ts
    session_id = win32ts.WTSGetActiveConsoleSessionId()
    if session_id == 0xFFFFFFFF:
        raise RuntimeError('no interactive session; enforcement disabled')
    try:
        token = win32ts.WTSQueryUserToken(session_id)
    except pywintypes.error as exc:
        if getattr(exc, 'winerror', None) in (1008, 2):
            raise RuntimeError('no interactive session; enforcement disabled') from exc
        raise
    try:
        sid = win32security.ConvertSidToStringSid(win32security.GetTokenInformation(token, win32security.TokenUser)[0])
        return session_id, sid
    finally:
        token.Close()


def session_shell_ready(session_id: int) -> bool:
    """Return True once the Windows interactive session has a desktop shell (explorer.exe).

    Prevents launching the tray companion prematurely during initial user-profile
    provisioning before Shell_TrayWnd exists, while keeping pre-login standby
    unenforced (NT1 compliant).
    """
    if os.name != 'nt':
        return True
    if session_id <= 0:
        return False
    import psutil
    import pywintypes
    import win32ts
    for proc in psutil.process_iter(['name']):
        try:
            name = (proc.info.get('name') or '').casefold()
            if name == 'explorer.exe' and win32ts.ProcessIdToSessionId(proc.pid) == session_id:
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError, pywintypes.error):
            continue
    return False


def issue_session(session_id, sid):
    return LocalSession(session_id=uuid4(), windows_session_id=session_id, user_sid=sid,
        issued_at=datetime.now(timezone.utc), token=secrets.token_urlsafe(32))


class WindowsHandoff:
    """Separate token handoff: intended SID read-only, SYSTEM/Admin full access.

    The main cache directory never grants child access. A fresh session/token is
    generated every service start; the file is removed on first valid heartbeat.
    """
    def __init__(self, directory, session):
        import win32security as security
        import ntsecuritycon
        self.directory = Path(directory)
        from agent.platform_adapters import WindowsProtectedFiles
        WindowsProtectedFiles(self.directory.parent)
        self.directory.mkdir(parents=True, exist_ok=True)
        acl = security.ACL()
        for kind in (security.WinLocalSystemSid, security.WinBuiltinAdministratorsSid):
            acl.AddAccessAllowedAceEx(security.ACL_REVISION_DS, 3, ntsecuritycon.FILE_ALL_ACCESS,
                                      security.CreateWellKnownSid(kind, None))
        acl.AddAccessAllowedAceEx(security.ACL_REVISION_DS, 3, ntsecuritycon.FILE_GENERIC_READ | ntsecuritycon.FILE_GENERIC_EXECUTE,
                                  security.ConvertStringSidToSid(session.user_sid))
        security.SetNamedSecurityInfo(str(self.directory), security.SE_FILE_OBJECT,
            security.DACL_SECURITY_INFORMATION | security.PROTECTED_DACL_SECURITY_INFORMATION,
            None, None, acl, None)
        self.path = self.directory / 'session.json'
        self.path.write_text(json.dumps({**session.model_dump(mode='json'),
            'token': session.token.get_secret_value()}), encoding='utf-8')

    def pickup(self):
        self.path.unlink(missing_ok=True)

    def close(self):
        self.pickup()


def launch_companion(session_id, handoff, *, working_directory, python_executable=None):
    import win32con
    import win32process
    import win32profile
    import win32ts
    try:
        # Preload DLLs used by stop_companion before Windows OS shutdown tears down loaders.
        import pywintypes  # noqa: F401
        import win32event  # noqa: F401
    except ImportError:
        pass
    token = win32ts.WTSQueryUserToken(session_id)
    environment = None
    try:
        environment = win32profile.CreateEnvironmentBlock(token, False)
        startup = win32process.STARTUPINFO()
        startup.lpDesktop = r'winsta0\default'
        arguments = ([sys.executable, '--companion'] if getattr(sys, 'frozen', False) else
                     [python_executable or sys.executable, '-m', 'agent.child_tray'])
        command = subprocess.list2cmdline([*arguments, '--handoff', str(handoff)])
        # Suppress the extra console window for frozen console=True binaries while
        # keeping the mandatory Win32 notification-area icon and Tk dialogs visible.
        creation_flags = win32con.CREATE_UNICODE_ENVIRONMENT | getattr(win32con, 'CREATE_NO_WINDOW', 0x08000000)
        process, thread, _, _ = win32process.CreateProcessAsUser(token, None, command, None, None, False,
            creation_flags, environment, str(working_directory), startup)
        thread.Close()
        return process
    finally:
        token.Close()


def stop_companion(process, *, wait_ms=2000):
    """Wait briefly for the companion to exit cleanly, then terminate any orphan."""
    if process is None:
        return
    try:
        if os.name == 'nt':
            try:
                import pywintypes
                import win32event
                import win32process
                state = win32event.WaitForSingleObject(process, wait_ms)
                if state == win32event.WAIT_TIMEOUT:
                    win32process.TerminateProcess(process, 0)
                    win32event.WaitForSingleObject(process, 1000)
            except (ImportError, OSError):
                pass
            except Exception as exc:
                if type(exc).__name__ != 'error':
                    raise
    finally:
        process.Close()
