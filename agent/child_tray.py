"""Unprivileged user-session companion. Only local session credentials are read.

Win32 notification icon and Tk run on the interactive thread. Polling uses a
background thread; visibility and session observations come from the GUI thread.
"""
import argparse
import os
import queue
import threading
import time
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import httpx

from agent.design_tokens import TERMINOLOGY as _TERMS
from agent.ui_theme import (
    COLORS,
    FONTS,
    QuotaProgressBar,
    StatusPill,
    apply_brand_icon,
    configure_ttk_styles,
    draw_brand_shield,
    enable_windows_dpi_awareness,
    make_button,
    make_card,
    set_button_enabled,
)
from shared.contracts.ipc import LocalSession


_AUDIT_ACTIONS = dict(_TERMS['audit']['actions'])
_ACTOR_ROLES = dict(_TERMS['audit']['roles'])

_ACTIVITY_TYPES = {
    'app_start': 'Mở ứng dụng',
    'app_stop': 'Dùng ứng dụng',
    'domain_query': 'Truy cập web',
    'blocked_app': 'Chặn ứng dụng',
    'blocked_domain': 'Chặn trang web',
    'quota_warning': 'Nhắc sắp hết giờ',
    'locked': 'Khóa máy',
    'unlock_request': 'Gửi yêu cầu',
    'override_granted': 'Thêm giờ / Mở khóa',
}

_REQUEST_STATUSES = dict(_TERMS['requests']['childStatuses'])
_CMD_ACTIONS = dict(_TERMS['commands']['actions'])


def is_safe_child_dashboard_url(url: str | None) -> bool:
    """Allow only explicit HTTPS /child/ URLs with optional UUID device_id selector."""
    if not url or not isinstance(url, str):
        return False
    parsed = urlsplit(url.strip())
    if parsed.scheme != 'https' or not parsed.netloc or parsed.username or parsed.password or parsed.fragment:
        return False
    if parsed.path not in {'/child', '/child/'}:
        return False
    if parsed.query:
        params = parse_qs(parsed.query, strict_parsing=True)
        if set(params.keys()) - {'device_id'}:
            return False
        values = params.get('device_id', [])
        if len(values) != 1:
            return False
        try:
            UUID(values[0])
        except ValueError:
            return False
    return True


def _fmt_local_ts(raw_ts, tz_name='Asia/Ho_Chi_Minh'):
    if not raw_ts:
        return '—'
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


def _fmt_remaining_hero(seconds):
    total_mins = max(0, int(seconds or 0) // 60)
    hrs, mins = divmod(total_mins, 60)
    if hrs > 0:
        return f'{hrs} giờ {mins} phút' if mins else f'{hrs} giờ'
    return f'{mins} phút'


def _audit_detail(row, tz_name='Asia/Ho_Chi_Minh'):
    action = row.get('action') or ''
    action_label = _AUDIT_ACTIONS.get(action, action)
    before = row.get('before') or {}
    after = row.get('after') or {}
    if action == 'policy_changed' and isinstance(after.get('policy'), dict):
        new_pol = after['policy']
        old_pol = before.get('policy') if isinstance(before.get('policy'), dict) else None
        ver = f"v{old_pol.get('policy_version')} → v{new_pol.get('policy_version')}" if old_pol else f"v{new_pol.get('policy_version')}"
        quotas = new_pol.get('daily_quotas') or {}
        wd = round((quotas.get('weekday_seconds') or 0) / 60)
        we = round((quotas.get('weekend_seconds') or 0) / 60)
        return f'Chính sách {ver} (Ngày thường {wd} phút, Cuối tuần {we} phút)'
    if action == 'override_granted':
        if after.get('grant_seconds'):
            return f"Tặng thêm +{round(after['grant_seconds'] / 60)} phút"
        if after.get('schedule_expires_at'):
            return f"Mở ngoài lịch tới {_fmt_local_ts(after['schedule_expires_at'], tz_name)}"
    if action == 'command_issued' and after.get('command_action'):
        return _CMD_ACTIONS.get(after['command_action'], after['command_action'])
    if action == 'request_reviewed':
        st = _REQUEST_STATUSES.get(after.get('request_status'), str(after.get('request_status') or ''))
        act = after.get('command_action')
        return f"{st} ({_CMD_ACTIONS.get(act, act)})" if act else st
    return action_label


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
    detail = _audit_detail(row, tz_name)
    return f'[{stamp}] {action_label}\nNgười thực hiện: {role}\nChi tiết: {detail}'


def format_request_entry(row, tz_name='Asia/Ho_Chi_Minh'):
    """Format one child request + parent reply row in plain Vietnamese."""
    status = _REQUEST_STATUSES.get(row.get('status'), _REQUEST_STATUSES.get('pending', 'Đang chờ bố mẹ'))
    sent = _fmt_local_ts(row.get('created_at'), tz_name) if row.get('created_at') else ''
    header = f'[{sent}] {status}' if sent else status
    feedback = row.get('feedback') or 'Chưa có phản hồi'
    return f"{header}\nYêu cầu của con: {row.get('reason', '')}\nPhản hồi: {feedback}"


def _request_timestamp_key(row) -> float:
    raw = row.get('created_at') if isinstance(row, dict) else None
    if raw is None or raw == '':
        return 0.0
    if isinstance(raw, (int, float)):
        return float(raw) / 1000.0 if raw > 1e12 else float(raw)
    try:
        return datetime.fromisoformat(str(raw).replace('Z', '+00:00')).timestamp()
    except Exception:
        return 0.0


def _format_request_transparency_rows(rows, tz_name='Asia/Ho_Chi_Minh'):
    """Format request rows newest-first (consistent with Parent Web & Child Web)."""
    ordered = sorted(
        list(enumerate(rows or ())),
        key=lambda pair: (_request_timestamp_key(pair[1]), -pair[0]),
        reverse=True,
    )
    return [
        (
            _fmt_local_ts(r.get('created_at'), tz_name) if r.get('created_at') else '—',
            _REQUEST_STATUSES.get(r.get('status'), 'Đang chờ'),
            r.get('reason') or '',
            r.get('feedback') or 'Chưa có phản hồi',
        )
        for _idx, r in ordered
    ]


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
        self.hwnd = win32gui.CreateWindow(atom, 'OpenGuard Kids — Góc của con', 0, 0, 0, 0, 0, 0, 0, cls.hInstance, None)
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
                 self.callback, self.icon, 'OpenGuard Kids — Góc của con'))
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
        enable_windows_dpi_awareness()
        import tkinter as tk
        self.tk, self.session, self.diagnostic = tk, session, diagnostic
        self.root = tk.Tk()
        self.root.title('OpenGuard Kids — Góc của con')
        self.root.geometry('520x580')
        self.root.minsize(460, 500)
        self.root.configure(bg=COLORS['canvas'])
        apply_brand_icon(tk, self.root)
        configure_ttk_styles(self.root)

        self.child_dashboard_url = None
        self.daily_limit_seconds = None
        self.online = False
        self.service_connected = False

        # Top header bar (white surface, brand shield + live status pill)
        header = tk.Frame(self.root, bg=COLORS['surface'], padx=20, pady=14)
        header.pack(fill='x')
        tk.Frame(self.root, bg=COLORS['border'], height=1).pack(fill='x')

        brand_left = tk.Frame(header, bg=COLORS['surface'])
        brand_left.pack(side='left')
        draw_brand_shield(tk, brand_left, size=30, bg=COLORS['surface']).pack(side='left', padx=(0, 10))
        title_col = tk.Frame(brand_left, bg=COLORS['surface'])
        title_col.pack(side='left')
        tk.Label(title_col, text='OpenGuard Kids', font=FONTS['brand'],
                 fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w')
        tk.Label(title_col, text='Góc của con', font=FONTS['caption'],
                 fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(anchor='w')

        self.conn_pill = StatusPill(tk, header, 'Đang kết nối…', 'neutral')
        self.conn_pill.label.pack(side='right', pady=2)

        # Scroll-safe main container
        body = tk.Frame(self.root, bg=COLORS['canvas'], padx=20, pady=16)
        body.pack(fill='both', expand=True)

        # 1. Hero remaining-time card
        hero_card = make_card(tk, body, padx=20, pady=18)
        hero_card.pack(fill='x', pady=(0, 14))
        tk.Label(hero_card, text='THỜI GIAN CÒN LẠI HÔM NAY', font=FONTS['card_label'],
                 fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(anchor='w')
        self.hero_value = tk.StringVar(value='—')
        self.hero_label = tk.Label(hero_card, textvariable=self.hero_value, font=FONTS['hero'],
                                   fg=COLORS['primary'], bg=COLORS['surface'])
        self.hero_label.pack(anchor='w', pady=(4, 2))
        self.status = tk.StringVar(value='Đang kết nối với dịch vụ…')
        self.status_label = tk.Label(hero_card, textvariable=self.status, wraplength=440,
                                     font=FONTS['caption'], fg=COLORS['text_secondary'],
                                     bg=COLORS['surface'], justify='left')
        self.status_label.pack(anchor='w', pady=(0, 10))
        self.progress = QuotaProgressBar(tk, hero_card, height=8, bg=COLORS['surface'])
        self.progress.canvas.pack(fill='x')

        # 2. Prominent 2-column child actions
        action_row = tk.Frame(body, bg=COLORS['canvas'])
        action_row.pack(fill='x', pady=(0, 14))
        action_row.columnconfigure(0, weight=1, uniform='actions')
        action_row.columnconfigure(1, weight=1, uniform='actions')

        self.btn_more_time = make_button(
            tk, action_row, 'Xin thêm giờ', lambda: self.appeal(False),
            variant='soft_success', padx=14, pady=12,
        )
        self.btn_more_time.grid(row=0, column=0, sticky='ew', padx=(0, 6))

        self.btn_appeal = make_button(
            tk, action_row, 'Báo chặn nhầm', lambda: self.appeal(True),
            variant='soft', padx=14, pady=12,
        )
        self.btn_appeal.grid(row=0, column=1, sticky='ew', padx=(6, 0))

        # 3. Clean list card for offline-available transparency reports
        report_card = make_card(tk, body, padx=16, pady=14)
        report_card.pack(fill='x', pady=(0, 14))
        tk.Label(report_card, text='BÁO CÁO & LỊCH SỬ', font=FONTS['card_label'],
                 fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 8))

        report_items = [
            ('events', 'Hôm nay em đã dùng gì'),
            ('audit', 'Nhật ký thay đổi quy tắc'),
            ('requests', 'Yêu cầu và phản hồi'),
        ]
        for idx, (kind, label) in enumerate(report_items):
            if idx > 0:
                tk.Frame(report_card, bg=COLORS['border_subtle'], height=1).pack(fill='x', pady=2)
            row_btn = make_button(
                tk,
                report_card,
                f'{label}   ›',
                lambda kind=kind, label=label: self.report(kind, label),
                variant='row',
                padx=8,
                pady=10,
                anchor='w',
                font=FONTS['body_bold'],
            )
            row_btn.pack(fill='x')

        # 4. Optional shortcut to child web dashboard (enabled only when online + valid HTTPS URL)
        footer = tk.Frame(body, bg=COLORS['canvas'])
        footer.pack(fill='x', side='bottom')
        self.web_btn = make_button(
            tk, footer, 'Mở trang web chi tiết  ↗', self.open_web_dashboard,
            variant='outline', padx=14, pady=9,
        )
        self.web_btn.pack(fill='x')
        set_button_enabled(self.web_btn, False)
        self.web_hint = tk.StringVar(value='Khả dụng khi kết nối máy chủ gia đình')
        tk.Label(footer, textvariable=self.web_hint, font=FONTS['caption'],
                 fg=COLORS['text_muted'], bg=COLORS['canvas']).pack(anchor='center', pady=(6, 0))

        self.timezone = 'Asia/Ho_Chi_Minh'
        self.icon = None if diagnostic else Win32Icon(lambda: (self.root.deiconify(), self.root.lift()))
        self.root.protocol('WM_DELETE_WINDOW', self.root.destroy if diagnostic else self.root.withdraw)
        from agent.notice_manager import BlockNoticeManager
        self.notices = BlockNoticeManager(
            tk, self.root, timezone_name=self.timezone, on_action=self._handle_notice_action,
        )
        self.incoming, self.outgoing = queue.Queue(), queue.Queue()
        self.outgoing_ready = threading.Event()
        self.stopped = threading.Event()
        self.sample_lock = threading.Lock()
        self.sample = None
        self.sample_at = 0
        self._last_visible = False
        self.received_messages = set()
        self.reports = {'events': [], 'audit': [], 'requests': []}
        if not diagnostic:
            from agent.platform_adapters import WindowsSession
            self.desktop = WindowsSession()
        else:
            self.desktop = None

    def _sync_web_shortcut(self):
        if not hasattr(self, 'web_btn'):
            return
        available = self.online and self.service_connected and is_safe_child_dashboard_url(self.child_dashboard_url)
        set_button_enabled(self.web_btn, available)
        if available:
            self.web_hint.set('Xem biểu đồ chi tiết trên trình duyệt')
        elif not self.service_connected:
            self.web_hint.set('Đang chờ kết nối dịch vụ')
        else:
            self.web_hint.set('Ngoại tuyến — các tính năng chính vẫn hoạt động bình thường')

    def open_web_dashboard(self):
        if not (self.online and self.service_connected and is_safe_child_dashboard_url(self.child_dashboard_url)):
            return
        try:
            webbrowser.open(self.child_dashboard_url, new=2)
        except Exception:
            pass

    def _enqueue_outgoing(self, method, path, body):
        self.outgoing.put((method, path, body))
        if ready := getattr(self, 'outgoing_ready', None):
            ready.set()

    def _handle_notice_action(self, action_kind: str, subject: str | None = None):
        if action_kind == 'appeal_domain':
            self.root.deiconify()
            self.root.lift()
            self.appeal(True, initial_domain=subject)
        elif action_kind == 'request_more_time':
            self.appeal(False)
        elif action_kind == 'open_tray':
            self.root.deiconify()
            self.root.lift()

    def _prompt_domain_dialog(self, initial_domain: str | None = None):
        """Clean styled modal dialog for entering a blocked domain name."""
        tk = self.tk
        dialog = tk.Toplevel(self.root)
        dialog.title('Báo chặn nhầm')
        dialog.configure(bg=COLORS['canvas'])
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        apply_brand_icon(tk, dialog)

        result = {'value': None}
        card = make_card(tk, dialog, padx=20, pady=18)
        card.pack(fill='both', expand=True, padx=16, pady=16)

        tk.Label(card, text='Báo trang web bị chặn nhầm', font=FONTS['section'],
                 fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w')
        tk.Label(card, text='Nhập tên miền (ví dụ: school.example):', font=FONTS['caption'],
                 fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(anchor='w', pady=(4, 10))

        entry_var = tk.StringVar(value=(initial_domain or '').strip().lower())
        entry = tk.Entry(
            card, textvariable=entry_var, font=FONTS['body'], width=36,
            bg=COLORS['subtle'], fg=COLORS['text_primary'], relief='flat', bd=0,
            highlightthickness=1, highlightbackground=COLORS['border_strong'],
            highlightcolor=COLORS['primary'],
        )
        entry.pack(fill='x', ipady=7)
        entry.focus_set()

        err_var = tk.StringVar(value='')
        tk.Label(card, textvariable=err_var, font=FONTS['caption'],
                 fg=COLORS['danger_ink'], bg=COLORS['surface']).pack(anchor='w', pady=(6, 10))

        btn_row = tk.Frame(card, bg=COLORS['surface'])
        btn_row.pack(fill='x')

        def submit(_event=None):
            raw = entry_var.get().strip().lower()
            if not raw:
                err_var.set('Vui lòng nhập tên miền.')
                return
            from shared.contracts.ipc import ChildAppeal
            try:
                ChildAppeal.model_validate({
                    'request_id': str(uuid4()),
                    'session_id': str(self.session.session_id),
                    'kind': 'appeal_block',
                    'target_type': 'domain',
                    'subject': raw,
                })
            except ValueError:
                err_var.set('Chỉ nhập tên miền hợp lệ, ví dụ: school.example')
                return
            result['value'] = raw
            dialog.destroy()

        make_button(tk, btn_row, 'Gửi yêu cầu', submit, variant='primary', padx=16, pady=8).pack(side='right')
        make_button(tk, btn_row, 'Hủy', dialog.destroy, variant='outline', padx=14, pady=8).pack(side='right', padx=(0, 8))
        dialog.bind('<Return>', submit)
        dialog.bind('<Escape>', lambda _e: dialog.destroy())
        self.root.wait_window(dialog)
        return result['value']

    def appeal(self, blocked, *, initial_domain: str | None = None):
        body = dict(request_id=str(uuid4()), session_id=str(self.session.session_id),
                    kind='appeal_block' if blocked else 'request_more_time')
        if blocked:
            subject = self._prompt_domain_dialog(initial_domain=initial_domain)
            if not subject:
                return
            body.update(target_type='domain', subject=subject)
        from shared.contracts.ipc import ChildAppeal
        ChildAppeal.model_validate(body)
        self._enqueue_outgoing('POST', '/v1/tray/appeals', body)

    def _show_toast_dialog(self, title: str, message: str):
        tk = self.tk
        dlg = tk.Toplevel(self.root)
        dlg.title(title)
        dlg.configure(bg=COLORS['canvas'])
        dlg.resizable(False, False)
        dlg.transient(self.root)
        apply_brand_icon(tk, dlg)
        card = make_card(tk, dlg, padx=20, pady=18)
        card.pack(fill='both', expand=True, padx=16, pady=16)
        tk.Label(card, text=title, font=FONTS['section'],
                 fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w')
        tk.Label(card, text=message, font=FONTS['body'], wraplength=340, justify='left',
                 fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(anchor='w', pady=(6, 14))
        make_button(tk, card, 'Đã hiểu', dlg.destroy, variant='primary', padx=18, pady=7).pack(anchor='e')
        dlg.bind('<Escape>', lambda _e: dlg.destroy())

    def report(self, kind, title):
        from tkinter import ttk
        tk = self.tk
        window = tk.Toplevel(self.root)
        window.title(f'OpenGuard Kids — {title}')
        window.geometry('720x460')
        window.minsize(540, 360)
        window.configure(bg=COLORS['canvas'])
        apply_brand_icon(tk, window)

        top = tk.Frame(window, bg=COLORS['surface'], padx=20, pady=12)
        top.pack(fill='x')
        tk.Frame(window, bg=COLORS['border'], height=1).pack(fill='x')
        tk.Label(top, text=title, font=FONTS['title'],
                 fg=COLORS['text_primary'], bg=COLORS['surface']).pack(side='left')
        make_button(tk, top, 'Đóng', window.destroy, variant='outline', padx=12, pady=6).pack(side='right')

        card = make_card(tk, window, padx=12, pady=12)
        card.pack(fill='both', expand=True, padx=16, pady=14)

        rows = self.reports[kind]
        if kind == 'events':
            from zoneinfo import ZoneInfo
            zone = ZoneInfo(self.timezone)
            today = datetime.now(zone).date()
            rows = [
                row for row in rows
                if datetime.fromisoformat(row['ts'].replace('Z', '+00:00')).astimezone(zone).date() == today
            ]
            columns = (
                ('ts', 'Thời điểm', 135),
                ('type', 'Hoạt động', 145),
                ('subject', 'Ứng dụng / Trang web', 240),
                ('dur', 'Thời lượng', 110),
            )
            values = [
                (
                    _fmt_local_ts(r.get('ts'), self.timezone),
                    _ACTIVITY_TYPES.get(r.get('type'), str(r.get('type') or '')),
                    r.get('subject') or '—',
                    _fmt_duration(r.get('duration_sec')) if int(r.get('duration_sec') or 0) > 0 else '—',
                )
                for r in reversed(rows)
            ]
        elif kind == 'audit':
            columns = (
                ('ts', 'Thời điểm', 135),
                ('actor', 'Người thực hiện', 115),
                ('action', 'Thao tác', 155),
                ('detail', 'Chi tiết', 260),
            )
            values = [
                (
                    _fmt_local_ts(r.get('ts'), self.timezone),
                    _ACTOR_ROLES.get((r.get('actor') or {}).get('role'), 'Hệ thống'),
                    _AUDIT_ACTIONS.get(r.get('action'), str(r.get('action') or '')),
                    _audit_detail(r, self.timezone),
                )
                for r in reversed(rows)
            ]
        else:
            columns = (
                ('ts', 'Thời điểm', 135),
                ('status', 'Trạng thái', 110),
                ('reason', 'Yêu cầu', 210),
                ('feedback', 'Phản hồi', 210),
            )
            values = _format_request_transparency_rows(rows, self.timezone)

        if not values:
            tk.Label(card, text='Chưa có dữ liệu.', font=FONTS['body'],
                     fg=COLORS['text_secondary'], bg=COLORS['surface'], pady=48).pack(expand=True)
            return

        tree_frame = tk.Frame(card, bg=COLORS['surface'])
        tree_frame.pack(fill='both', expand=True)
        tree = ttk.Treeview(
            tree_frame,
            columns=[c[0] for c in columns],
            show='headings',
            style='OGK.Treeview',
        )
        scroll = ttk.Scrollbar(tree_frame, orient='vertical', command=tree.yview, style='OGK.Vertical.TScrollbar')
        tree.configure(yscrollcommand=scroll.set)
        for col_id, heading, width in columns:
            tree.heading(col_id, text=heading, anchor='w')
            tree.column(col_id, width=width, minwidth=80, anchor='w', stretch=True)
        for item in values:
            tree.insert('', 'end', values=item)
        tree.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        window.bind('<Escape>', lambda _e: window.destroy())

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
                        except httpx.HTTPStatusError as exc:
                            if exc.response.status_code == 403:
                                raise
                            if path.endswith('/appeals'):
                                # Surface queue pressure (503) or rejection visibly without
                                # infinitely re-queuing ahead of /v1/tray/heartbeat.
                                self.incoming.put(('appeal_failed', exc.response.status_code))
                                continue
                            if 400 <= exc.response.status_code < 500:
                                continue
                            self.outgoing.put((method, path, body))
                            raise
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
                    if last_report == 0.0 or now - last_report > 15:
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

    def _update_quota_display(self, body: dict):
        self.service_connected = True
        source = body.get('source')
        locked = bool(body.get('locked'))
        rem_sec = max(0, int(body.get('remaining_seconds') or 0))
        self.online = (source == 'online_shared')

        if source == 'expired_fail_open':
            self.hero_value.set('Tạm ngưng hạn chế')
            self.hero_label.configure(fg=COLORS['amber_ink'])
            self.status.set('Chính sách đã hết hạn ngoại tuyến.')
            self.conn_pill.set('Hết hạn', 'offline')
            self.progress.set(0.0, 'warn')
        else:
            self.hero_value.set(_fmt_remaining_hero(rem_sec))
            limit = self.daily_limit_seconds
            if isinstance(limit, int) and limit > 0:
                rem_ratio = max(0.0, min(1.0, rem_sec / limit))
                used_pct = int(round((1.0 - rem_ratio) * 100))
                level = 'high' if (locked or rem_sec <= 60 or used_pct >= 90) else ('warn' if used_pct >= 75 else 'ok')
                self.progress.set(rem_ratio, level)
                limit_mins = max(0, limit // 60)
                rem_mins = rem_sec // 60
                detail = f'Còn {rem_mins} / {limit_mins} phút'
            else:
                level = 'high' if (locked or rem_sec <= 60) else 'ok'
                self.progress.set(1.0 if rem_sec > 0 else 0.0, level)
                detail = f'Còn {rem_sec // 60} phút hôm nay'

            if locked:
                self.hero_label.configure(fg=COLORS['danger_ink'])
                self.conn_pill.set('Đang khóa', 'danger')
                self.status.set(f'{detail} · Thiết bị đang khóa')
            elif self.online:
                self.hero_label.configure(fg=COLORS['danger_ink'] if level == 'high' else (COLORS['amber_ink'] if level == 'warn' else COLORS['primary']))
                self.conn_pill.set('Đang kết nối', 'online')
                self.status.set(detail)
            else:
                self.hero_label.configure(fg=COLORS['amber_ink'] if level != 'high' else COLORS['danger_ink'])
                self.conn_pill.set('Ngoại tuyến', 'offline')
                self.status.set(f'{detail} · Chế độ ngoại tuyến')

        self._sync_web_shortcut()

    def _process_incoming(self, visible):
        while True:
            try:
                kind, body = self.incoming.get_nowait()
            except queue.Empty:
                return True
            if kind == 'remaining':
                self._update_quota_display(body)
            elif kind in self.reports:
                self.reports[kind] = body
            elif kind == 'context':
                self.timezone = body.get('timezone') or self.timezone
                self.notices.set_timezone(self.timezone)
                url = body.get('child_dashboard_url')
                self.child_dashboard_url = url if is_safe_child_dashboard_url(url) else None
                limit = body.get('daily_limit_seconds')
                self.daily_limit_seconds = int(limit) if isinstance(limit, (int, float)) and limit > 0 else None
                self._sync_web_shortcut()
            elif kind == 'appeal_queued':
                self._show_toast_dialog('Đã gửi yêu cầu', 'Yêu cầu đang chờ bố mẹ phản hồi.')
            elif kind == 'appeal_failed':
                if body == 503:
                    self._show_toast_dialog(
                        'Chưa gửi được yêu cầu',
                        'Hàng đợi ngoại tuyến trên máy đang đầy. Vui lòng thử lại sau khi kết nối lại với máy phụ huynh.',
                    )
                else:
                    self._show_toast_dialog(
                        'Chưa gửi được yêu cầu',
                        'Không thể gửi yêu cầu lúc này. Vui lòng thử lại sau.',
                    )
            elif kind == 'offline':
                self.service_connected = False
                self.online = False
                self.hero_value.set('—')
                self.hero_label.configure(fg=COLORS['text_secondary'])
                self.conn_pill.set('Mất kết nối', 'danger')
                self.status.set('Không kết nối được với dịch vụ. Đang thử lại…')
                self.progress.set(0.0, 'warn')
                self._sync_web_shortcut()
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
                    fg_pid = int(pid)
                    try:
                        foreground_app = TypeAdapter(ProcessName).validate_python(psutil.Process(pid).name())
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
