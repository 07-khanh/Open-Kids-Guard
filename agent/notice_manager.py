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
                 now_utc=lambda: datetime.now(timezone.utc)):
        self.tk = tk_module
        self.root = root
        self.monotonic = monotonic
        self.dismiss_cooldown_seconds = dismiss_cooldown_seconds
        self.now_utc = now_utc
        self.window = None
        self.active_key = None
        self.active_body = None
        self.active_count = 0
        self.dismissed_until: dict[tuple[str, str, str, str], float] = {}
        self.recent_history: deque[dict] = deque(maxlen=history_limit)
        self._headline_var = None
        self._detail_var = None
        self._history_var = None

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
        ts = self.now_utc().strftime('%H:%M:%S')
        subject = key[0]
        if self.recent_history and self.recent_history[-1]['key'] == key:
            entry = self.recent_history[-1]
            entry['count'] += 1
            entry['ts'] = ts
            return
        self.recent_history.append({
            'key': key,
            'subject': subject,
            'reason': key[1],
            'author': key[2],
            'policy_id': key[3],
            'count': 1,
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
        self._history_var.set(self._format_history_text())

    def _create_window(self) -> None:
        popup = self.tk.Toplevel(self.root)
        popup.title('OpenGuard Kids — Giải thích')
        if hasattr(popup, 'configure'):
            popup.configure(bg='#f4f9fc')
        popup.attributes('-topmost', True)
        popup.protocol('WM_DELETE_WINDOW', self.dismiss)
        self._headline_var = self.tk.StringVar(value='')
        self._detail_var = self.tk.StringVar(value='')
        self._history_var = self.tk.StringVar(value='')
        self.tk.Label(popup, textvariable=self._headline_var, wraplength=480,
                      font=('Segoe UI', 12, 'bold'), fg='#0f4c75', bg='#f4f9fc',
                      padx=20, pady=12).pack(anchor='w')
        self.tk.Label(popup, textvariable=self._detail_var, wraplength=480,
                      font=('Segoe UI', 10), fg='#132a3e', bg='#f4f9fc',
                      justify='left', padx=20, pady=4).pack(anchor='w')
        self.tk.Label(popup, textvariable=self._history_var, wraplength=480,
                      font=('Segoe UI', 9), fg='#4b6478', bg='#f4f9fc',
                      justify='left', padx=20, pady=8).pack(anchor='w')
        self.tk.Button(popup, text='Đã hiểu', command=self.dismiss,
                       font=('Segoe UI', 10, 'bold'), bg='#0d7490', fg='#ffffff',
                       padx=18, pady=6).pack(pady=12)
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
