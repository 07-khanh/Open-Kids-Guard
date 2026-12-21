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


_AUDIT_ACTIONS = {
    'policy_changed': 'Cập nhật quy tắc sử dụng',
    'override_granted': 'Tặng thêm giờ / Ngoại lệ lịch',
    'command_issued': 'Gửi lệnh điều khiển',
    'request_reviewed': 'Phản hồi yêu cầu của con',
    'device_enrolled': 'Ghép đôi thiết bị mới',
    'device_revoked': 'Thu hồi quyền thiết bị',
    'credentials_reset': 'Đặt lại mã PIN / mật khẩu',
    'role_changed': 'Thay đổi vai trò',
    'child_created': 'Tạo hồ sơ trẻ',
    'pairing_created': 'Tạo mã ghép đôi',
    'data_deleted': 'Xóa dữ liệu hồ sơ',
}

_ACTOR_ROLES = {
    'parent': 'Phụ huynh',
    'child-view': 'Trẻ em',
    'admin': 'Quản trị viên',
}

_ACTIVITY_TYPES = {
    'app_start': 'Mở ứng dụng',
    'app_stop': 'Dùng ứng dụng',
    'domain_query': 'Truy cập tên miền',
    'blocked_app': 'Bị chặn ứng dụng',
    'blocked_domain': 'Bị chặn tên miền',
    'quota_warning': 'Cảnh báo sắp hết giờ',
    'locked': 'Khóa máy',
    'unlock_request': 'Gửi yêu cầu tới bố mẹ',
    'override_granted': 'Được cấp thêm giờ / mở khóa',
}

_REQUEST_STATUSES = {
    'pending': 'Đang chờ bố mẹ phản hồi',
    'approved': 'Bố mẹ đã đồng ý',
    'denied': 'Bố mẹ chưa đồng ý',
    'answered': 'Bố mẹ đã phản hồi',
}

_CMD_ACTIONS = {
    'lock_now': 'Khóa máy ngay',
    'unlock': 'Mở khóa thủ công',
    'add_15m': 'Cộng thêm 15 phút',
    'schedule_exception': 'Ngoại lệ khung giờ',
    'reply': 'Phản hồi văn bản',
    'deny': 'Từ chối',
    'allow_domain': 'Mở khóa tên miền',
    'allow_app': 'Cho phép ứng dụng',
}


def _fmt_local_ts(raw_ts, tz_name='Asia/Ho_Chi_Minh'):
    if not raw_ts:
        return 'Chưa rõ thời gian'
    try:
        from zoneinfo import ZoneInfo
        zone = ZoneInfo(tz_name or 'Asia/Ho_Chi_Minh')
        if isinstance(raw_ts, (int, float)):
            dt = datetime.fromtimestamp(raw_ts, tz=timezone.utc)
        else:
            dt = datetime.fromisoformat(str(raw_ts).replace('Z', '+00:00'))
        return dt.astimezone(zone).strftime('%H:%M %d/%m/%Y')
    except Exception:
        return str(raw_ts)


def _fmt_duration(seconds):
    total = max(0, int(round(seconds or 0)))
    if total >= 60:
        mins, rem = divmod(total, 60)
        return f'{mins} phút {rem} giây' if rem else f'{mins} phút'
    return f'{total} giây'


def format_activity_entry(row, tz_name='Asia/Ho_Chi_Minh'):
    """Format one activity row in child-friendly Vietnamese (no raw enum jargon)."""
    stamp = _fmt_local_ts(row.get('ts'), tz_name)
    kind = _ACTIVITY_TYPES.get(row.get('type'), str(row.get('type') or ''))
    subject = row.get('subject') or ''
    dur = int(row.get('duration_sec') or 0)
    suffix = f' · {_fmt_duration(dur)}' if dur > 0 else ''
    return f'[{stamp}] {kind}: {subject}{suffix}'


def format_audit_entry(row, tz_name='Asia/Ho_Chi_Minh'):
    """Format one audit row in readable Vietnamese without dumping raw JSON/UUIDs."""
    stamp = _fmt_local_ts(row.get('ts'), tz_name)
    action = row.get('action') or ''
    action_label = _AUDIT_ACTIONS.get(action, action)
    role = _ACTOR_ROLES.get((row.get('actor') or {}).get('role'), 'Hệ thống')
    before = row.get('before') or {}
    after = row.get('after') or {}
    detail = action_label
    if action == 'policy_changed' and isinstance(after.get('policy'), dict):
        new_pol = after['policy']
        old_pol = before.get('policy') if isinstance(before.get('policy'), dict) else None
        ver = f"v{old_pol.get('policy_version')} -> v{new_pol.get('policy_version')}" if old_pol else f"v{new_pol.get('policy_version')}"
        quotas = new_pol.get('daily_quotas') or {}
        wd = round((quotas.get('weekday_seconds') or 0) / 60)
        we = round((quotas.get('weekend_seconds') or 0) / 60)
        detail = f'Chính sách {ver} (Ngày thường {wd} phút, Cuối tuần {we} phút)'
    elif action == 'override_granted':
        if after.get('grant_seconds'):
            detail = f"Tặng thêm +{round(after['grant_seconds'] / 60)} phút vào quỹ hôm nay"
        elif after.get('schedule_expires_at'):
            detail = f"Cho phép dùng ngoài lịch tới {_fmt_local_ts(after['schedule_expires_at'], tz_name)}"
    elif action == 'command_issued' and after.get('command_action'):
        detail = f"Lệnh: {_CMD_ACTIONS.get(after['command_action'], after['command_action'])}"
    elif action == 'request_reviewed':
        st = _REQUEST_STATUSES.get(after.get('request_status'), str(after.get('request_status') or ''))
        act = after.get('command_action')
        detail = f"{st} ({_CMD_ACTIONS.get(act, act)})" if act else st
    return f'[{stamp}] {action_label}\nNgười thực hiện: {role}\nChi tiết: {detail}'


def format_request_entry(row, tz_name='Asia/Ho_Chi_Minh'):
    """Format one child request + parent reply row in plain Vietnamese."""
    status = _REQUEST_STATUSES.get(row.get('status'), 'Đang chờ bố mẹ phản hồi')
    sent = _fmt_local_ts(row.get('created_at'), tz_name) if row.get('created_at') else ''
    header = f'[{sent}] {status}' if sent else status
    feedback = row.get('feedback') or 'Chưa có phản hồi từ bố mẹ'
    return f"{header}\nYêu cầu của con: {row.get('reason', '')}\nPhản hồi: {feedback}"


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
        self.root.title('OpenGuard Kids — Góc của con')
        self.root.geometry('560x470')
        self.root.configure(bg='#eef7fb')

        header = tk.Frame(self.root, bg='#0d7490', padx=18, pady=14)
        header.pack(fill='x')
        tk.Label(header, text='OpenGuard Kids — Góc của con', font=('Segoe UI', 14, 'bold'),
                 fg='#ffffff', bg='#0d7490').pack(anchor='w')
        tk.Label(header, text='Công cụ đồng hành minh bạch: con và bố mẹ luôn xem chung quy tắc và thời gian.',
                 font=('Segoe UI', 9), fg='#e0f4fa', bg='#0d7490', wraplength=500, justify='left').pack(anchor='w', pady=(2, 0))

        card = tk.Frame(self.root, bg='#ffffff', highlightbackground='#cbe0ec', highlightthickness=1, padx=16, pady=14)
        card.pack(fill='x', padx=16, pady=14)
        self.status = tk.StringVar(value='Đang kết nối với OGK-Agent…')
        tk.Label(card, textvariable=self.status, wraplength=490, font=('Segoe UI', 13, 'bold'),
                 fg='#0f4c75', bg='#ffffff', justify='left').pack(anchor='w')

        voice_frame = tk.Frame(self.root, bg='#eef7fb', padx=16)
        voice_frame.pack(fill='x', pady=(0, 8))
        tk.Label(voice_frame, text='Tiếng nói của con', font=('Segoe UI', 10, 'bold'),
                 fg='#213e56', bg='#eef7fb').pack(anchor='w', pady=(0, 6))
        tk.Button(voice_frame, text='Xin thêm giờ', command=lambda: self.appeal(False),
                  font=('Segoe UI', 10, 'bold'), bg='#0d7490', fg='#ffffff', padx=14, pady=8).pack(fill='x', pady=4)
        tk.Button(voice_frame, text='Con nghĩ trang này bị chặn nhầm', command=lambda: self.appeal(True),
                  font=('Segoe UI', 10, 'bold'), bg='#0f5c8c', fg='#ffffff', padx=14, pady=8).pack(fill='x', pady=4)

        report_frame = tk.Frame(self.root, bg='#eef7fb', padx=16)
        report_frame.pack(fill='x', pady=(6, 12))
        tk.Label(report_frame, text='Báo cáo minh bạch (giống của bố mẹ)', font=('Segoe UI', 10, 'bold'),
                 fg='#213e56', bg='#eef7fb').pack(anchor='w', pady=(0, 6))
        for kind, label in [
            ('events', 'Hôm nay em đã dùng gì'),
            ('audit', 'Nhật ký thay đổi quy tắc'),
            ('requests', 'Yêu cầu và phản hồi của bố mẹ'),
        ]:
            tk.Button(report_frame, text=label, command=lambda kind=kind, label=label: self.report(kind, label),
                      font=('Segoe UI', 10), bg='#ffffff', fg='#0f4c75', padx=12, pady=6).pack(fill='x', pady=3)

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
        window.title(f'OpenGuard Kids — {title}')
        window.configure(bg='#eef7fb')
        text = self.tk.Text(window, width=82, height=26, wrap='word', font=('Segoe UI', 10),
                            bg='#ffffff', fg='#132a3e', padx=14, pady=12)
        text.pack(fill='both', expand=True, padx=12, pady=12)
        rows = self.reports[kind]
        if kind == 'events':
            from zoneinfo import ZoneInfo
            zone = ZoneInfo(self.timezone)
            today = datetime.now(zone).date()
            rows = [row for row in rows if datetime.fromisoformat(row['ts'].replace('Z', '+00:00')).astimezone(zone).date() == today]
            rendered = '\n'.join(format_activity_entry(row, self.timezone) for row in reversed(rows))
        elif kind == 'audit':
            rendered = '\n\n'.join(format_audit_entry(row, self.timezone) for row in reversed(rows))
        else:
            rendered = '\n\n'.join(format_request_entry(row, self.timezone) for row in reversed(rows))
        text.insert('end', rendered or 'Chưa có dữ liệu đã đồng bộ. Dữ liệu ngoại tuyến sẽ được gửi khi kết nối lại với máy chủ.')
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
                if body['source'] == 'expired_fail_open':
                    self.status.set('Chính sách đã hết hạn ngoại tuyến — tạm ngưng hạn chế để đảm bảo an toàn')
                else:
                    mins = body['remaining_seconds'] // 60
                    sync_label = 'Đang kết nối máy chủ' if body['source'] == 'online_shared' else 'Đang dùng chế độ ngoại tuyến'
                    lock_note = ' · Đang khóa' if body.get('locked') else ''
                    self.status.set(f'Còn {mins} phút hôm nay ({sync_label}{lock_note})')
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
