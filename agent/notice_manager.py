"""Single non-modal companion block-notice manager.

Guarantees at most one explanation window is open at any time, reuses/updates
it without stealing focus, deduplicates repeated domain/reason/author/policy
notices, suppresses identical dismissed block notices for 60 seconds, keeps a
bounded recent-block history, and reports honest display dispositions.
"""
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


DEFAULT_DISMISS_COOLDOWN_SECONDS = 60.0
DEFAULT_HISTORY_LIMIT = 50
VISIBLE_HISTORY_ROWS = 6
SYSTEM_SUBJECT = 'mmt-agent.exe'


@dataclass(frozen=True)
class NoticeResult:
    displayed: bool
    disposition: str  # 'displayed' | 'updated' | 'deduplicated' | 'suppressed' | 'failed'
    window_created: bool = False
    window_updated: bool = False


def notice_key(body: dict) -> tuple[str, str, str, str]:
    """Canonical deduplication key across A/AAAA, IPv4/IPv6, retries and policy versions."""
    explanation = body.get('explanation') or {}
    subject = str(explanation.get('subject') or body.get('name') or '').strip().lower()
    reason = str(body.get('reason') or '').strip()
    author = str(body.get('author') or '').strip()
    policy_id = str(explanation.get('policy_id') or '').strip()
    return (subject, reason, author, policy_id)


def is_block_notice(body: dict) -> bool:
    """True for domain/app block explanations; False for critical system/service notices."""
    subject = str((body.get('explanation') or {}).get('subject') or body.get('name') or '').strip().lower()
    return bool(subject) and subject != SYSTEM_SUBJECT


def format_notice_copy(body: dict) -> tuple[str, str]:
    """Format DNS-accurate, non-misleading headline and detail text.

    DNS queries do not establish user navigation (browsers prefetch/preconnect
    while typing), so domain notices state that a connection to the domain was
    blocked rather than claiming the child navigated to a page.
    """
    explanation = body.get('explanation') or {}
    subject = str(explanation.get('subject') or body.get('name') or SYSTEM_SUBJECT)
    reason = str(body.get('reason') or '')
    author = str(body.get('author') or 'Phụ huynh')
    target_type = explanation.get('target_type')
    if subject.lower() == SYSTEM_SUBJECT:
        headline = 'Thông báo từ OGK-Agent'
        detail = f'{reason}\n\nNguồn: {author}'
        return headline, detail
    if target_type == 'app' or subject.lower().endswith('.exe'):
        headline = f'Ứng dụng bị chặn: {subject}'
        detail = (
            f'Lý do: {reason}\n\n'
            f'Người đặt quy tắc: {author}\n'
            'Nếu con cần dùng cho việc học, hãy mở biểu tượng OGK-Agent ở khay hệ thống và gửi yêu cầu tới bố mẹ.'
        )
        return headline, detail
    headline = f'Kết nối tới tên miền {subject} đã bị chặn'
    detail = (
        f'Lý do: {reason}\n\n'
        f'Người đặt quy tắc: {author}\n'
        'Nếu con nghĩ đây là nhầm lẫn, hãy mở biểu tượng OGK-Agent ở khay hệ thống và chọn "Con nghĩ trang này bị chặn nhầm".\n'
        'Lưu ý: Bộ lọc DNS chặn các yêu cầu kết nối tên miền (kể cả khi trình duyệt tự tìm trước lúc đang gõ).'
    )
    return headline, detail


class BlockNoticeManager:
    """Manages a single non-modal explanation window and bounded block history."""

    def __init__(self, tk_module, root, *, monotonic=time.monotonic,
                 dismiss_cooldown_seconds: float = DEFAULT_DISMISS_COOLDOWN_SECONDS,
                 history_limit: int = DEFAULT_HISTORY_LIMIT,
                 now_utc=lambda: datetime.now(timezone.utc),
                 timezone_name: str | None = None):
        self.tk = tk_module
        self.root = root
        self.monotonic = monotonic
        self.dismiss_cooldown_seconds = dismiss_cooldown_seconds
        self.now_utc = now_utc
        self.timezone_name = timezone_name
        self.window = None
        self.active_key = None
        self.active_body = None
        self.active_count = 0
        self.dismissed_until: dict[tuple[str, str, str, str], float] = {}
        self.recent_history: deque[dict] = deque(maxlen=history_limit)
        self._headline_var = None
        self._detail_var = None
        self._history_var = None
        self._accent_bar = None
        self._history_box = None

    def _resolve_zone(self):
        if not self.timezone_name:
            return None
        try:
            return ZoneInfo(self.timezone_name)
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            return None

    def _format_local_time(self, dt_utc: datetime) -> str:
        if dt_utc.tzinfo is None:
            dt_utc = dt_utc.replace(tzinfo=timezone.utc)
        zone = self._resolve_zone()
        local_dt = dt_utc.astimezone(zone) if zone is not None else dt_utc.astimezone()
        return local_dt.strftime('%H:%M:%S')

    def set_timezone(self, timezone_name: str | None) -> None:
        """Update display timezone and re-render existing canonical UTC history entries."""
        self.timezone_name = timezone_name or None
        for entry in self.recent_history:
            raw_utc = entry.get('ts_utc')
            if isinstance(raw_utc, str):
                try:
                    dt_utc = datetime.fromisoformat(raw_utc.replace('Z', '+00:00'))
                    entry['ts'] = self._format_local_time(dt_utc)
                except ValueError:
                    pass
        if self._window_open() and self._history_var is not None:
            self._history_var.set(self._format_history_text())

    def _window_open(self) -> bool:
        if self.window is None:
            return False
        try:
            return bool(self.window.winfo_exists())
        except Exception:
            self.window = None
            self.active_key = None
            return False

    def _prune_cooldowns(self, now: float) -> None:
        for key, expiry in tuple(self.dismissed_until.items()):
            if now >= expiry:
                del self.dismissed_until[key]

    def _record_history(self, body: dict, key: tuple[str, str, str, str]) -> None:
        if not is_block_notice(body):
            return
        dt_utc = self.now_utc()
        if dt_utc.tzinfo is None:
            dt_utc = dt_utc.replace(tzinfo=timezone.utc)
        else:
            dt_utc = dt_utc.astimezone(timezone.utc)
        ts_utc = dt_utc.isoformat()
        ts = self._format_local_time(dt_utc)
        subject = key[0]
        if self.recent_history and self.recent_history[-1]['key'] == key:
            entry = self.recent_history[-1]
            entry['count'] += 1
            entry['ts_utc'] = ts_utc
            entry['ts'] = ts
            return
        self.recent_history.append({
            'key': key,
            'subject': subject,
            'reason': key[1],
            'author': key[2],
            'policy_id': key[3],
            'count': 1,
            'ts_utc': ts_utc,
            'ts': ts,
        })

    def _format_history_text(self) -> str:
        if not self.recent_history:
            return ''
        rows = list(self.recent_history)[-VISIBLE_HISTORY_ROWS:]
        lines = ['Các kết nối bị chặn gần đây:']
        for item in reversed(rows):
            suffix = f" (×{item['count']})" if item['count'] > 1 else ''
            lines.append(f"• [{item['ts']}] {item['subject']}{suffix} — {item['reason']}")
        return '\n'.join(lines)

    def _render_vars(self) -> None:
        if self.active_body is None:
            return
        headline, detail = format_notice_copy(self.active_body)
        if self.active_count > 1:
            headline = f'{headline} (×{self.active_count})'
        self._headline_var.set(headline)
        self._detail_var.set(detail)
        history_text = self._format_history_text()
        self._history_var.set(history_text)
        if self._accent_bar is not None:
            from agent.ui_theme import COLORS
            accent = COLORS['amber'] if is_block_notice(self.active_body) else COLORS['primary']
            try:
                self._accent_bar.configure(bg=accent)
            except Exception:
                pass
        if self._history_box is not None:
            try:
                if history_text:
                    self._history_box.pack(fill='x', pady=(10, 0))
                else:
                    self._history_box.pack_forget()
            except Exception:
                pass

    def _create_window(self) -> None:
        popup = self.tk.Toplevel(self.root)
        popup.title('OpenGuard Kids — Thông báo')
        popup.attributes('-topmost', True)
        popup.protocol('WM_DELETE_WINDOW', self.dismiss)
        self._headline_var = self.tk.StringVar(value='')
        self._detail_var = self.tk.StringVar(value='')
        self._history_var = self.tk.StringVar(value='')
        self._accent_bar = None
        self._history_box = None

        from agent.ui_theme import COLORS, FONTS, apply_brand_icon, draw_brand_shield, make_button, make_card

        # Graceful fallback for lightweight unit-test Tk fakes lacking Frame.
        if not hasattr(self.tk, 'Frame'):
            if hasattr(popup, 'configure'):
                popup.configure(bg=COLORS['canvas'])
            self.tk.Label(popup, textvariable=self._headline_var, wraplength=480,
                          font=FONTS['brand'], fg=COLORS['text_primary'], bg=COLORS['canvas'],
                          padx=20, pady=12).pack(anchor='w')
            self.tk.Label(popup, textvariable=self._detail_var, wraplength=480,
                          font=FONTS['body'], fg=COLORS['text_secondary'], bg=COLORS['canvas'],
                          justify='left', padx=20, pady=4).pack(anchor='w')
            self.tk.Label(popup, textvariable=self._history_var, wraplength=480,
                          font=FONTS['caption'], fg=COLORS['text_secondary'], bg=COLORS['canvas'],
                          justify='left', padx=20, pady=8).pack(anchor='w')
            self.tk.Button(popup, text='Đã hiểu', command=self.dismiss,
                           font=FONTS['button'], bg=COLORS['primary'], fg=COLORS['on_primary'],
                           padx=18, pady=6).pack(pady=12)
            self.window = popup
            return

        popup.configure(bg=COLORS['canvas'])
        if hasattr(popup, 'resizable'):
            popup.resizable(False, False)
        apply_brand_icon(self.tk, popup)

        # Colored top accent strip (amber for block notice, royal blue for system notice)
        self._accent_bar = self.tk.Frame(popup, bg=COLORS['primary'], height=4)
        self._accent_bar.pack(fill='x')

        card = make_card(self.tk, popup, padx=20, pady=18)
        card.pack(fill='both', expand=True, padx=16, pady=16)

        head_row = self.tk.Frame(card, bg=COLORS['surface'])
        head_row.pack(fill='x', pady=(0, 8))
        draw_brand_shield(self.tk, head_row, size=26, bg=COLORS['surface']).pack(side='left', padx=(0, 10))
        self.tk.Label(
            head_row, textvariable=self._headline_var, wraplength=430,
            font=FONTS['section'], fg=COLORS['text_primary'], bg=COLORS['surface'],
            justify='left',
        ).pack(side='left', fill='x', expand=True)

        self.tk.Label(
            card, textvariable=self._detail_var, wraplength=460,
            font=FONTS['body'], fg=COLORS['text_secondary'], bg=COLORS['surface'],
            justify='left',
        ).pack(anchor='w', pady=(2, 4))

        self._history_box = self.tk.Frame(
            card, bg=COLORS['subtle'], padx=12, pady=10,
            highlightthickness=1, highlightbackground=COLORS['border_subtle'],
        )
        self.tk.Label(
            self._history_box, textvariable=self._history_var, wraplength=436,
            font=FONTS['caption'], fg=COLORS['text_secondary'], bg=COLORS['subtle'],
            justify='left',
        ).pack(anchor='w')

        btn_row = self.tk.Frame(card, bg=COLORS['surface'])
        btn_row.pack(fill='x', pady=(14, 0))
        make_button(self.tk, btn_row, 'Đã hiểu', self.dismiss, variant='primary', padx=20, pady=8).pack(side='right')
        if hasattr(popup, 'bind'):
            popup.bind('<Escape>', lambda _e: self.dismiss())
        self.window = popup

    def dismiss(self) -> None:
        """Close the single notice window and start 60s suppression for its block key."""
        if self.active_key is not None and self.active_body is not None and is_block_notice(self.active_body):
            self.dismissed_until[self.active_key] = self.monotonic() + self.dismiss_cooldown_seconds
        win = self.window
        self.window = None
        self.active_key = None
        self.active_body = None
        self.active_count = 0
        if win is not None:
            try:
                if win.winfo_exists():
                    win.destroy()
            except Exception:
                pass

    def handle(self, body: dict, *, icon_visible: bool) -> NoticeResult:
        """Process one incoming explanation message and return an honest receipt disposition."""
        key = notice_key(body)
        now = self.monotonic()
        self._prune_cooldowns(now)
        block = is_block_notice(body)

        if not icon_visible:
            return NoticeResult(displayed=False, disposition='failed')

        self._record_history(body, key)

        # 1. Suppress identical dismissed block notices during the 60s post-dismissal window.
        if block and not self._window_open() and key in self.dismissed_until:
            return NoticeResult(displayed=False, disposition='suppressed')

        # 2. If the single window is already open: reuse/update in place without stealing focus.
        if self._window_open():
            same_notice = (self.active_key == key)
            if same_notice:
                self.active_count += 1
            else:
                self.active_key = key
                self.active_body = body
                self.active_count = 1
            self._render_vars()
            if not block:
                if hasattr(self.window, 'deiconify'):
                    self.window.deiconify()
                if hasattr(self.window, 'lift'):
                    self.window.lift()
                if hasattr(self.window, 'update'):
                    self.window.update()
            self.window.update_idletasks()
            viewable = bool(self.window.winfo_viewable())
            if not viewable:
                return NoticeResult(displayed=False, disposition='failed')
            if same_notice:
                # Explicitly report deduplication rather than pretending another window opened.
                return NoticeResult(displayed=False, disposition='deduplicated', window_updated=True)
            return NoticeResult(displayed=True, disposition='updated', window_updated=True)

        # 3. No window open: create the single non-modal window and verify rendering.
        self._create_window()
        self.active_key = key
        self.active_body = body
        self.active_count = 1
        self._render_vars()
        if not block:
            if hasattr(self.window, 'lift'):
                self.window.lift()
            if hasattr(self.window, 'update'):
                self.window.update()
        self.window.update_idletasks()
        viewable = bool(self.window.winfo_viewable())
        if not viewable:
            return NoticeResult(displayed=False, disposition='failed', window_created=True)
        return NoticeResult(displayed=True, disposition='displayed', window_created=True)
