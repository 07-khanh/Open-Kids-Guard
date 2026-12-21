"""Unprivileged user-session companion. Only local session credentials are read.

Win32 notification icon and Tk run on the interactive thread. Polling uses a
background thread; visibility and session observations come from the GUI thread.
"""
import argparse
import json
import os
import queue
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx

from shared.contracts.ipc import LocalSession


class Win32Icon:
    def __init__(self, show):
        import win32api
        import win32con
        import win32gui
        self.gui, self.con, self.show = win32gui, win32con, show
        self.callback = win32con.WM_USER + 20
        self.taskbar = win32gui.RegisterWindowMessage('TaskbarCreated')
        cls = win32gui.WNDCLASS()
        cls.hInstance = win32api.GetModuleHandle(None)
        cls.lpszClassName = 'OGKChildTray-' + str(uuid4())
        cls.lpfnWndProc = self.message
        atom = win32gui.RegisterClass(cls)
        self.hwnd = win32gui.CreateWindow(atom, 'OGK-Agent — Child companion', 0, 0, 0, 0, 0, 0, 0, cls.hInstance, None)
        self.icon = win32gui.LoadIcon(0, win32con.IDI_INFORMATION)
        self.added = False
        self.ensure()

    def message(self, hwnd, message, wparam, lparam):
        if message == self.taskbar:
            self.added = False
            self.ensure()
        elif message == self.callback and lparam in (self.con.WM_LBUTTONUP, self.con.WM_RBUTTONUP):
            self.show()
        return self.gui.DefWindowProc(hwnd, message, wparam, lparam)

    def ensure(self):
        self.gui.PumpWaitingMessages()
        if not self.gui.FindWindow('Shell_TrayWnd', None):
            self.added = False
            return False
        try:
            self.gui.Shell_NotifyIcon(self.gui.NIM_MODIFY if self.added else self.gui.NIM_ADD,
                (self.hwnd, 1, self.gui.NIF_ICON | self.gui.NIF_MESSAGE | self.gui.NIF_TIP,
                 self.callback, self.icon, 'OGK-Agent — Xem thời gian và quy tắc'))
            self.added = True
            # Check the actual notification-area icon rather than Tk visibility.
            import ctypes
            from ctypes import wintypes
            class Identifier(ctypes.Structure):
                _fields_ = [('cbSize', wintypes.DWORD), ('hWnd', wintypes.HWND),
                            ('uID', wintypes.UINT), ('guidItem', ctypes.c_byte * 16)]
            identity = Identifier()
            identity.cbSize, identity.hWnd, identity.uID = ctypes.sizeof(identity), self.hwnd, 1
            rect = wintypes.RECT()
            ok = ctypes.windll.shell32.Shell_NotifyIconGetRect(ctypes.byref(identity), ctypes.byref(rect)) == 0
            if not ok:
                self.gui.Shell_NotifyIcon(self.gui.NIM_DELETE, (self.hwnd, 1))
                self.added = False
            return ok
        except Exception:
            self.added = False
            return False

    def close(self):
        if self.added:
            self.gui.Shell_NotifyIcon(self.gui.NIM_DELETE, (self.hwnd, 1))
        self.gui.DestroyWindow(self.hwnd)


class ChildTray:
    def __init__(self, session, *, diagnostic=False):
        import tkinter as tk
        self.tk, self.session, self.diagnostic = tk, session, diagnostic
        self.root = tk.Tk()
        self.root.title('OGK-Agent — Góc của con')
        self.root.geometry('560x420')
        self.status = tk.StringVar(value='Đang kết nối với OGK-Agent…')
        tk.Label(self.root, textvariable=self.status, wraplength=500, font=('Segoe UI', 14)).pack(pady=20)
        tk.Button(self.root, text='Xin thêm giờ', command=lambda: self.appeal(False)).pack(pady=5)
        tk.Button(self.root, text='Con nghĩ trang này bị chặn nhầm', command=lambda: self.appeal(True)).pack(pady=5)
        for kind, label in [('events', 'Hôm nay em đã dùng gì'), ('audit', 'Nhật ký thay đổi quy tắc'), ('requests', 'Yêu cầu và phản hồi')]:
            tk.Button(self.root, text=label, command=lambda kind=kind, label=label: self.report(kind, label)).pack(pady=5)
        self.icon = None if diagnostic else Win32Icon(lambda: (self.root.deiconify(), self.root.lift()))
        self.root.protocol('WM_DELETE_WINDOW', self.root.destroy if diagnostic else self.root.withdraw)
        from agent.notice_manager import BlockNoticeManager
        self.notices = BlockNoticeManager(tk, self.root)
        self.incoming, self.outgoing = queue.Queue(), queue.Queue()
        self.outgoing_ready = threading.Event()
        self.stopped = threading.Event()
        self.sample_lock = threading.Lock()
        self.sample = None
        self.sample_at = 0
        self._last_visible = False
        self.received_messages = set()
        self.reports = {'events': [], 'audit': [], 'requests': []}
        self.timezone = 'Asia/Ho_Chi_Minh'
        if not diagnostic:
            from agent.platform_adapters import WindowsSession
            self.desktop = WindowsSession()
        else:
            self.desktop = None

    def _enqueue_outgoing(self, method, path, body):
        self.outgoing.put((method, path, body))
        if ready := getattr(self, 'outgoing_ready', None):
            ready.set()

    def appeal(self, blocked):
        from tkinter import simpledialog, messagebox
        body = dict(request_id=str(uuid4()), session_id=str(self.session.session_id),
                    kind='appeal_block' if blocked else 'request_more_time')
        if blocked:
            subject = simpledialog.askstring('Gửi phụ huynh', 'Tên miền bị chặn (không nhập URL hoặc nội dung riêng tư):', parent=self.root)
            if not subject:
                return
            body.update(target_type='domain', subject=subject.strip().lower())
        from shared.contracts.ipc import ChildAppeal
        try:
            ChildAppeal.model_validate(body)
        except ValueError:
            messagebox.showerror('Tên miền chưa đúng', 'Chỉ nhập tên miền, ví dụ school.example.', parent=self.root)
            return
        self._enqueue_outgoing('POST', '/v1/tray/appeals', body)

    def report(self, kind, title):
        window = self.tk.Toplevel(self.root)
        window.title(title)
        text = self.tk.Text(window, width=90, height=28, wrap='word')
        text.pack(fill='both', expand=True)
        rows = self.reports[kind]
        if kind == 'events':
            from zoneinfo import ZoneInfo
            zone = ZoneInfo(self.timezone)
            today = datetime.now(zone).date()
            rows = [row for row in rows if datetime.fromisoformat(row['ts'].replace('Z', '+00:00')).astimezone(zone).date() == today]
            rendered = '\n'.join(f"{row['subject']} — {row['duration_sec']} giây ({row['type']})" for row in rows)
        elif kind == 'audit':
            rendered = '\n\n'.join(f"{row['ts']} — {row['action']}\nNgười thay đổi: {row['actor']['role']}\n"
                f"Trước: {json.dumps(row['before'], ensure_ascii=False)}\nSau: {json.dumps(row['after'], ensure_ascii=False)}" for row in rows)
        else:
            rendered = '\n\n'.join(f"{row['reason']}\nPhản hồi: {row['feedback'] or 'Đang chờ phụ huynh'}" for row in rows)
        text.insert('end', rendered or 'Chưa có dữ liệu đã đồng bộ. Dữ liệu ngoại tuyến sẽ được gửi khi kết nối lại.')
        text.configure(state='disabled')

    def poll_network(self):
        headers = {'Authorization': 'Bearer ' + self.session.token.get_secret_value(),
            'X-MMT-Session-ID': str(self.session.session_id),
            'X-MMT-Windows-Session-ID': str(self.session.windows_session_id)}
        last_heartbeat = 0.0
        last_report = 0.0
        unavailable_since = None
        ready = getattr(self, 'outgoing_ready', None)
        with httpx.Client(base_url='http://127.0.0.1:8765', headers=headers, timeout=1, trust_env=False) as client:
            while not self.stopped.is_set():
                try:
                    # Drain display receipts and appeals first for low notice latency.
                    while not self.outgoing.empty():
                        method, path, body = self.outgoing.get_nowait()
                        try:
                            response = client.request(method, path, json=body)
                            response.raise_for_status()
                        except httpx.HTTPError:
                            self.outgoing.put((method, path, body))
                            raise
                        if path.endswith('/appeals'):
                            self.incoming.put(('appeal_queued', None))
                    now = time.monotonic()
                    if last_heartbeat == 0.0 or now - last_heartbeat >= 0.25:
                        with self.sample_lock:
                            sample = self.sample if now - self.sample_at <= 2 else None
                        if sample:
                            response = client.post('/v1/tray/heartbeat', json=sample)
                            response.raise_for_status()
                            unavailable_since = None
                        response = client.get('/v1/tray/remaining-time')
                        if response.is_success:
                            self.incoming.put(('remaining', response.json()))
                        last_heartbeat = now
                    response = client.get('/v1/tray/operations')
                    if response.status_code == 200:
                        self.incoming.put(('message', response.json()))
                    if now - last_report > 15:
                        response = client.get('/v1/tray/context')
                        response.raise_for_status()
                        self.incoming.put(('context', response.json()))
                        for kind in self.reports:
                            response = client.get('/v1/tray/transparency/' + kind)
                            response.raise_for_status()
                            self.incoming.put((kind, response.json()))
                        last_report = now
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code == 403:
                        # The service invalidated/stopped this session; exit immediately
                        # instead of lingering for 15 seconds holding bundle files open.
                        self.incoming.put(('service_stopped', None))
                        return
                    self.incoming.put(('offline', None))
                    unavailable_since = unavailable_since if unavailable_since is not None else time.monotonic()
                    if time.monotonic() - unavailable_since >= 15:
                        self.incoming.put(('service_stopped', None))
                        return
                except (httpx.HTTPError, ValueError):
                    self.incoming.put(('offline', None))
                    unavailable_since = unavailable_since if unavailable_since is not None else time.monotonic()
                    if time.monotonic() - unavailable_since >= 15:
                        self.incoming.put(('service_stopped', None))
                        return
                if ready is not None:
                    ready.wait(0.05)
                    ready.clear()
                else:
                    self.stopped.wait(0.05)

    def _process_incoming(self, visible):
        from tkinter import messagebox
        while True:
            try:
                kind, body = self.incoming.get_nowait()
            except queue.Empty:
                return True
            if kind == 'remaining':
                self.status.set('Chính sách hết hạn — đã tạm ngưng hạn chế' if body['source'] == 'expired_fail_open'
                    else f"Còn {body['remaining_seconds'] // 60} phút ({'đã kết nối' if body['source'] == 'online_shared' else 'ngoại tuyến'})")
            elif kind in self.reports:
                self.reports[kind] = body
            elif kind == 'context':
                self.timezone = body['timezone']
            elif kind == 'appeal_queued':
                messagebox.showinfo('Đã ghi nhận', 'Yêu cầu đang chờ phụ huynh. Quy tắc hiện tại vẫn áp dụng.', parent=self.root)
            elif kind == 'offline':
                self.status.set('Không kết nối được với dịch vụ. Đang thử lại…')
            elif kind == 'service_stopped':
                self.notices.dismiss()
                self.root.destroy()
                return False
            elif kind == 'message' and body['message_id'] not in self.received_messages:
                if len(self.received_messages) >= 512:
                    self.received_messages.clear()
                self.received_messages.add(body['message_id'])
                current_visible = bool(self.root.winfo_viewable()) if self.diagnostic else self.icon.ensure()
                self._last_visible = current_visible
                if body['kind'] == 'native_lock':
                    success = current_visible
                    if self.desktop and current_visible:
                        self.desktop.lock()
                    else:
                        success = False
                    self._enqueue_outgoing('POST', '/v1/tray/display-receipt', {
                        'message_id': body['message_id'],
                        'displayed': success,
                        'disposition': 'displayed' if success else 'failed',
                    })
                else:
                    result = self.notices.handle(body, icon_visible=current_visible)
                    self._enqueue_outgoing('POST', '/v1/tray/display-receipt', {
                        'message_id': body['message_id'],
                        'displayed': result.displayed,
                        'disposition': result.disposition,
                    })

    def _drain_incoming(self):
        try:
            if not self._process_incoming(self._last_visible):
                return
        except Exception:
            with self.sample_lock:
                self.sample = None
            self.stopped.set()
            self.notices.dismiss()
            self.root.destroy()
            return
        self.root.after(50, self._drain_incoming)

    def gui_tick(self):
        try:
            visible = bool(self.root.winfo_viewable()) if self.diagnostic else self.icon.ensure()
            self._last_visible = visible
            observation = self.desktop.observe() if self.desktop else None
            foreground_app = None
            fg_pid = None
            if self.desktop and observation.unlocked and observation.idle_seconds < 300:
                import psutil
                from agent.monitor import foreground_pid
                from pydantic import TypeAdapter
                from shared.contracts.base import ProcessName
                if pid := foreground_pid(max_idle_ms=300000):
                    try:
                        foreground_app = TypeAdapter(ProcessName).validate_python(psutil.Process(pid).name())
                        fg_pid = int(pid)
                    except (ValueError, psutil.Error):
                        pass
            with self.sample_lock:
                self.sample = dict(session_id=str(self.session.session_id), ts=datetime.now(timezone.utc).isoformat(),
                    icon_visible=visible, unlocked=observation.unlocked if observation else False,
                    idle_seconds=observation.idle_seconds if observation else 300)
                self.sample['foreground_app'] = foreground_app
                self.sample['foreground_pid'] = fg_pid
                self.sample_at = time.monotonic()
            if not self._process_incoming(visible):
                return
        except Exception:
            # No forged visibility on Win32/Tk failures. A missing GUI sample
            # becomes stale and the service suspends then stops enforcement.
            with self.sample_lock:
                self.sample = None
            self.stopped.set()
            self.notices.dismiss()
            self.root.destroy()
            return
        self.root.after(250, self.gui_tick)

    def run(self):
        thread = threading.Thread(target=self.poll_network, daemon=True)
        thread.start()
        try:
            self.root.after(0, self.gui_tick)
            self.root.after(50, self._drain_incoming)
            self.root.mainloop()
        finally:
            self.stopped.set()
            self.outgoing_ready.set()
            self.notices.dismiss()
            thread.join(timeout=2)
            if self.icon:
                self.icon.close()


def main():
    parser = argparse.ArgumentParser(description='Visible OGK child companion (no device credentials)')
    parser.add_argument('--handoff', type=Path, required=True)
    parser.add_argument('--diagnostic', action='store_true')
    args = parser.parse_args()
    session = LocalSession.model_validate_json(args.handoff.read_text(encoding='utf-8'))
    if os.name == 'nt':
        import win32api
        import win32con
        import win32security
        import win32ts
        token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
        try:
            sid = win32security.ConvertSidToStringSid(win32security.GetTokenInformation(token, win32security.TokenUser)[0])
        finally:
            token.Close()
        if sid != session.user_sid or win32ts.ProcessIdToSessionId(os.getpid()) != session.windows_session_id:
            raise PermissionError('handoff belongs to another user/session')
    elif not args.diagnostic:
        raise OSError('Win32 tray requires Windows; use --diagnostic for a visible test window')
    ChildTray(session, diagnostic=args.diagnostic).run()


if __name__ == '__main__':
    main()
