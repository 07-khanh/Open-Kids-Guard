"""Windows-only APIs are lazy imports. Core tests inject adapters on any OS.

WindowsSession must run in the interactive companion, not session 0. The service
receives observations through authenticated IPC in the service/IPC milestone.
"""
import ctypes
import os
from pathlib import Path

import psutil

from agent.time_enforcer import SessionObservation


class WindowsSession:
    def __init__(self):
        if os.name != "nt":
            raise OSError("Windows interactive session required")

    def observe(self):
        from ctypes import wintypes
        import pywintypes
        import win32api
        import win32con
        import win32service

        class LastInput(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        last = LastInput()
        last.cbSize = ctypes.sizeof(last)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last)):
            raise ctypes.WinError()
        idle = ((win32api.GetTickCount() - last.dwTime) & 0xFFFFFFFF) / 1000
        # OpenInputDesktop alone succeeds on some locked desktops; require switch
        # permission to establish that this is the unlocked interactive desktop.
        try:
            desktop = win32service.OpenInputDesktop(0, False, win32con.DESKTOP_SWITCHDESKTOP)
        except (OSError, pywintypes.error):
            return SessionObservation(False, idle)
        try:
            switch = ctypes.windll.user32.SwitchDesktop
            switch.argtypes = [wintypes.HANDLE]
            switch.restype = wintypes.BOOL
            unlocked = bool(switch(int(desktop)))
        finally:
            desktop.CloseDesktop()
        return SessionObservation(unlocked, idle)

    def lock(self):
        if not ctypes.windll.user32.LockWorkStation():
            raise ctypes.WinError()


class WindowsProcesses:
    def __init__(self, session_id):
        if os.name != "nt" or session_id <= 0:
            raise ValueError("explicit interactive Windows session required")
        self.session_id = session_id

    def __call__(self):
        import pywintypes
        import win32ts
        for process in psutil.process_iter():
            try:
                if process.pid != os.getpid() and win32ts.ProcessIdToSessionId(process.pid) == self.session_id:
                    # SYSTEM processes (e.g. secure-desktop/emergency components)
                    # must not be app-rule targets even inside an interactive session.
                    if process.username().casefold() not in {"nt authority\\system", "nt authority\\local service", "nt authority\\network service"}:
                        yield process
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError, pywintypes.error):
                continue


class WindowsProtectedFiles:
    """Service-account DPAPI, plus protected SYSTEM/Admin-only directory ACL.

    Use a dedicated installation directory; never apply this to a user's folder.
    No machine-wide DPAPI flag: ciphertext is bound to the service account.
    """
    def __init__(self, directory):
        if os.name != "nt":
            raise OSError("Windows DPAPI required")
        import win32security
        import ntsecuritycon
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        acl = win32security.ACL()
        for sid_type in (win32security.WinLocalSystemSid, win32security.WinBuiltinAdministratorsSid):
            sid = win32security.CreateWellKnownSid(sid_type, None)
            acl.AddAccessAllowedAceEx(win32security.ACL_REVISION_DS, 3, ntsecuritycon.FILE_ALL_ACCESS, sid)
        win32security.SetNamedSecurityInfo(str(self.directory), win32security.SE_FILE_OBJECT,
            win32security.DACL_SECURITY_INFORMATION | win32security.PROTECTED_DACL_SECURITY_INFORMATION,
            None, None, acl, None)

    def protect(self, value):
        import win32crypt
        return win32crypt.CryptProtectData(value, "MMT counter", None, None, None, 0)

    def unprotect(self, value):
        import win32crypt
        return win32crypt.CryptUnprotectData(value, None, None, None, 0)[1]
