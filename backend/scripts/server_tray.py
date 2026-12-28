"""Managed HTTPS server lifecycle and System Tray Controller for OGK-Server.

Provides a familiar desktop control center for parents across Windows/macOS/Linux
(with native Win32 notification-area tray icon on Windows):
- Start, Stop, and Restart the mandatory HTTPS OGK-Server process cleanly.
- Open Parent Dashboard, view running status, current LAN URLs, and basic
  non-secret household device counts (children, enrolled, online).
- View redacted diagnostics and SAN-mismatch alerts.
- Configure per-user Windows startup (HKCU Run, least-privileged).
- Clearly separates closing the control window (keeps server running in background)
  from stopping the server or exiting the application (requires confirmation).
"""
from __future__ import annotations

import argparse
import os
import socket
import ssl
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

from agent.startup_diagnostics import sanitize_diagnostic_text
from backend.scripts.server_preflight import (
    check_port_available,
    check_server_cert_trusted_windows,
    get_windows_autostart,
    install_server_cert_current_user_windows,
    read_cert_fingerprints,
    read_server_runtime_summary,
    run_server_preflight,
    set_windows_autostart,
)
from backend.scripts.setup_server import (
    _serve_command,
    default_state_dir,
    ensure_household_server,
    format_fingerprint,
    inspect_server_state,
)

SERVER_LOG_MAX_BYTES = 2 * 1024 * 1024
HEALTH_POLL_INTERVAL_MS = 10_000


def format_safety_code(hex_digest: str) -> str:
    cleaned = ''.join(ch for ch in str(hex_digest or '').upper() if ch in '0123456789ABCDEF')
    if len(cleaned) < 16:
        return ''
    prefix = cleaned[:16]
    return ' · '.join(prefix[i:i + 4] for i in range(0, 16, 4))


def _open_server_runtime_log(state_dir: Path, *, max_bytes: int = SERVER_LOG_MAX_BYTES):
    """Open rotating disk log file for child server stdout/stderr (never uses OS pipes)."""
    logs_dir = Path(state_dir).resolve() / 'logs'
    logs_dir.mkdir(parents=True, exist_ok=True)
    if os.name != 'nt':
        try:
            logs_dir.chmod(0o700)
        except OSError:
            pass
    log_path = logs_dir / 'server-runtime.log'
    backup_path = logs_dir / 'server-runtime.log.1'
    try:
        if log_path.is_file() and log_path.stat().st_size >= max_bytes:
            try:
                if backup_path.exists():
                    backup_path.unlink()
                log_path.replace(backup_path)
            except OSError:
                pass
    except OSError:
        pass
    fh = open(log_path, 'ab')
    try:
        banner = f'\n--- OGK-Server launch {datetime.now(timezone.utc).isoformat()} ---\n'.encode('utf-8')
        fh.write(banner)
        fh.flush()
    except OSError:
        pass
    return log_path, fh


def _read_redacted_log_tail(log_path: Path | None, *, max_lines: int = 40, max_bytes: int = 8192) -> str:
    """Read and sanitize the tail of server-runtime.log for diagnostics or error messages."""
    if not log_path:
        return ''
    path = Path(log_path)
    if not path.is_file():
        return ''
    try:
        size = path.stat().st_size
        with open(path, 'rb') as fh:
            if size > max_bytes:
                fh.seek(size - max_bytes)
            raw = fh.read(max_bytes)
        text = raw.decode('utf-8', errors='replace')
        lines = text.splitlines()[-max_lines:]
        return sanitize_diagnostic_text('\n'.join(lines).strip())
    except OSError:
        return ''


def probe_server_health(
    port: int,
    cert_path: Path,
    *,
    timeout_seconds: float = 3.0,
    request_path: str = '/parent/',
) -> tuple[bool, str]:
    """Perform a genuine TLS 1.2+ and HTTP application-level health check on localhost."""
    path = Path(cert_path)
    if not path.is_file():
        return False, f'Không tìm thấy chứng chỉ TLS: {path}'
    timeout = max(0.5, float(timeout_seconds))
    try:
        ssl_ctx = ssl.create_default_context(cafile=str(path))
        ssl_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        with socket.create_connection(('127.0.0.1', int(port)), timeout=timeout) as raw:
            raw.settimeout(timeout)
            with ssl_ctx.wrap_socket(raw, server_hostname='127.0.0.1') as tls_sock:
                tls_sock.settimeout(timeout)
                req = (
                    f'HEAD {request_path} HTTP/1.1\r\n'
                    f'Host: 127.0.0.1:{int(port)}\r\n'
                    'Connection: close\r\n\r\n'
                ).encode('ascii')
                tls_sock.sendall(req)
                chunk = tls_sock.recv(512)
        if not chunk:
            return False, 'Máy chủ đóng kết nối mà không trả về phản hồi HTTP.'
        first_line = chunk.split(b'\r\n', 1)[0].decode('latin1', errors='replace').strip()
        parts = first_line.split()
        if len(parts) >= 2 and parts[0].startswith('HTTP/1.') and parts[1].isdigit():
            code = int(parts[1])
            if code in {200, 204, 301, 302, 304, 307, 308}:
                return True, f'HTTPS TLS 1.2+ phản hồi bình thường (HTTP {code}) trên cổng {port}'
            return False, f'Máy chủ trả về mã HTTP bất thường: {code}'
        return False, f'Phản hồi HTTPS không hợp lệ: {sanitize_diagnostic_text(first_line[:120])}'
    except (OSError, ssl.SSLError) as exc:
        return False, sanitize_diagnostic_text(str(exc))


def verify_server_tls_ready(port: int, cert_path: Path, *, timeout_seconds: float = 12.0) -> tuple[bool, str]:
    """Wait until the managed HTTPS server passes genuine TLS 1.2+ and HTTP readiness checks."""
    deadline = time.monotonic() + max(0.5, float(timeout_seconds))
    last_err = 'timeout'
    while time.monotonic() < deadline:
        remaining = max(0.5, min(2.0, deadline - time.monotonic()))
        ok, detail = probe_server_health(port, cert_path, timeout_seconds=remaining)
        if ok:
            return True, detail
        last_err = detail
        time.sleep(0.3)
    return False, f'Máy chủ chưa phản hồi HTTPS trên cổng {port}: {last_err}'


class ManagedServerProcess:
    """Lifecycle controller for the child HTTPS OGK-Server process (never kills unrelated PIDs)."""

    def __init__(self, *, state_dir: Path, port: int = 8008, hosts: list[str] | None = None):
        self.state_dir = Path(state_dir).resolve()
        self.port = int(port)
        self.hosts = hosts
        self._proc: subprocess.Popen | None = None
        self._lock = threading.RLock()
        self.info: dict | None = None
        self.last_error: str = ''
        self.started_at: str | None = None
        self.log_path: Path = self.state_dir / 'logs' / 'server-runtime.log'
        self._starting: bool = False
        self.health_state: str = 'stopped'  # 'stopped' | 'starting' | 'healthy' | 'unresponsive' | 'error'
        self.health_detail: str = 'Máy chủ hiện đang tắt.'
        self.last_health_check_at: str | None = None

    def is_running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def is_healthy(self) -> bool:
        with self._lock:
            return self.is_running() and self.health_state == 'healthy'

    def status_label(self) -> str:
        with self._lock:
            if self._starting:
                return 'starting'
            if self.is_running():
                return self.health_state if self.health_state in {'healthy', 'unresponsive', 'starting'} else 'healthy'
            if self.last_error:
                return 'error'
            return 'stopped'

    def check_health(self, *, timeout_seconds: float = 3.0, probe_fn=probe_server_health) -> dict:
        """Run a genuine application-level HTTPS health check without assuming PID == healthy."""
        with self._lock:
            if self._starting:
                return {
                    'state': 'starting',
                    'detail': 'Đang khởi động máy chủ HTTPS…',
                    'checked_at': self.last_health_check_at,
                }
            proc = self._proc
            info = self.info
            if proc is None or proc.poll() is not None:
                exit_code = proc.poll() if proc is not None else None
                if proc is not None and exit_code is not None and not self.last_error:
                    tail = _read_redacted_log_tail(self.log_path, max_lines=6, max_bytes=1024)
                    self.last_error = f'Tiến trình máy chủ đã dừng đột ngột (mã thoát {exit_code}).' + (
                        f' {tail}' if tail else ''
                    )
                self._proc = None
                self.health_state = 'error' if self.last_error else 'stopped'
                self.health_detail = self.last_error or 'Máy chủ hiện đang tắt.'
                self.last_health_check_at = datetime.now(timezone.utc).isoformat()
                return {
                    'state': self.health_state,
                    'detail': self.health_detail,
                    'checked_at': self.last_health_check_at,
                }
            cert_path = Path(info['cert_path']) if info and info.get('cert_path') else (self.state_dir / 'tls' / 'cert.pem')

        ok, detail = probe_fn(self.port, cert_path, timeout_seconds=timeout_seconds)
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self.last_health_check_at = now_iso
            if not self.is_running():
                self.health_state = 'error' if self.last_error else 'stopped'
                self.health_detail = self.last_error or 'Máy chủ hiện đang tắt.'
            elif ok:
                self.health_state = 'healthy'
                self.health_detail = detail
            else:
                self.health_state = 'unresponsive'
                self.health_detail = (
                    f'Tiến trình máy chủ còn chạy nhưng không phản hồi HTTPS trên cổng {self.port} ({detail}). '
                    'Hãy nhấn "Khởi động lại" hoặc "Xuất chẩn đoán".'
                )
            return {
                'state': self.health_state,
                'detail': self.health_detail,
                'checked_at': self.last_health_check_at,
            }

    def start(self, *, info: dict | None = None, wait_ready_seconds: float = 12.0) -> tuple[bool, str]:
        with self._lock:
            if self.is_running():
                return True, f'Máy chủ đang chạy trên cổng {self.port}.'

            self._starting = True
            self.health_state = 'starting'
            self.health_detail = f'Đang khởi động máy chủ HTTPS trên cổng {self.port}…'

            port_res = check_port_available(self.port)
            if not port_res.available:
                self._starting = False
                self.last_error = port_res.detail
                self.health_state = 'error'
                self.health_detail = port_res.detail
                return False, port_res.detail

            if info is None:
                st = inspect_server_state(self.state_dir)
                if st['state'] != 'ready':
                    self._starting = False
                    self.last_error = 'Máy chủ chưa hoàn tất thiết lập ban đầu.'
                    self.health_state = 'error'
                    self.health_detail = self.last_error
                    return False, self.last_error
                info = ensure_household_server(state_dir=self.state_dir, hosts=self.hosts, port=self.port)
            self.info = info

            cmd = _serve_command(cert_path=info['cert_path'], key_path=info['key_path'], port=self.port)
            launch_env = {**info['env'], 'MMT_HTTPS_PORT': str(self.port)}
            try:
                log_path, log_fh = _open_server_runtime_log(self.state_dir)
                self.log_path = log_path
            except OSError as exc:
                self._starting = False
                self.last_error = sanitize_diagnostic_text(str(exc))
                self.health_state = 'error'
                self.health_detail = self.last_error
                return False, f'Không mở được tệp nhật ký máy chủ: {self.last_error}'

            kwargs: dict = {
                'env': launch_env,
                'stdin': subprocess.DEVNULL,
                'stdout': log_fh,
                'stderr': subprocess.STDOUT,
            }
            if os.name == 'nt':
                kwargs['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

            try:
                self._proc = subprocess.Popen(cmd, **kwargs)
            except OSError as exc:
                self._starting = False
                self.last_error = sanitize_diagnostic_text(str(exc))
                self._proc = None
                self.health_state = 'error'
                self.health_detail = self.last_error
                return False, f'Không khởi động được tiến trình máy chủ: {self.last_error}'
            finally:
                try:
                    log_fh.close()
                except OSError:
                    pass

        ok, detail = verify_server_tls_ready(self.port, Path(info['cert_path']), timeout_seconds=wait_ready_seconds)
        with self._lock:
            self._starting = False
            self.last_health_check_at = datetime.now(timezone.utc).isoformat()
            if not ok:
                log_tail = _read_redacted_log_tail(self.log_path, max_lines=8, max_bytes=1200)
                self.stop()
                self.last_error = log_tail[-400:] if log_tail else detail
                self.health_state = 'error'
                self.health_detail = self.last_error
                return False, f'{detail}{(" — " + log_tail[-300:]) if log_tail else ""}'
            self.last_error = ''
            self.health_state = 'healthy'
            self.health_detail = detail
            self.started_at = datetime.now(timezone.utc).isoformat()
            return True, detail

    def stop(self, *, timeout_seconds: float = 6.0) -> bool:
        with self._lock:
            proc = self._proc
            self._proc = None
            self._starting = False
            self.health_state = 'stopped'
            self.health_detail = 'Máy chủ hiện đang tắt.'
        if proc is None:
            return True
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=timeout_seconds)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    pass
            except OSError:
                pass
        return True

    def restart(self, *, wait_ready_seconds: float = 12.0) -> tuple[bool, str]:
        self.stop()
        return self.start(info=self.info, wait_ready_seconds=wait_ready_seconds)


def build_server_diagnostics(state_dir: Path, port: int, manager: ManagedServerProcess | None = None) -> str:
    """Produce a redacted diagnostic report safe for parent troubleshooting."""
    target = Path(state_dir).resolve()
    st = inspect_server_state(target)
    pre = run_server_preflight(state_dir=target, port=port)
    summary = read_server_runtime_summary(target)
    cert_path = target / 'tls' / 'cert.pem'
    trust_status = check_server_cert_trusted_windows(cert_path)
    log_path = manager.log_path if manager else (target / 'logs' / 'server-runtime.log')
    lines = [
        'OpenGuard Kids Server — Redacted Diagnostic Report',
        '==================================================',
        f'Timestamp       : {datetime.now(timezone.utc).isoformat()}',
        f'Platform        : {sys.platform} ({os.name})',
        f'Frozen Bundle   : {bool(getattr(sys, "frozen", False))}',
        f'Install State   : {st["state"]}',
        f'Server Health   : {manager.status_label() if manager else "not_managed"} (port {port})',
        f'Health Detail   : {manager.health_detail if manager else "n/a"}',
        f'Browser Trust   : {trust_status}',
        f'Runtime Log     : {log_path}',
        f'Household Stats : children={summary["children"]}, devices={summary["devices"]}, online={summary["online_devices"]}',
        f'LAN Adapters    : {", ".join(f"{a.name}={a.ip}" for a in pre.adapters)}',
        f'Loopback Only   : {pre.loopback_only}',
        f'Firewall Status : {pre.firewall_status}',
        f'UDP 8890 Ready  : {pre.discovery_port_available}',
        f'SAN Mismatch    : {", ".join(pre.san_mismatch) if pre.san_mismatch else "none"}',
    ]
    if pre.warnings:
        lines.append('')
        lines.append('Warnings:')
        for w in pre.warnings:
            lines.append(f'  - {w}')
    if manager and manager.last_error:
        lines.append('')
        lines.append(f'Last Error: {sanitize_diagnostic_text(manager.last_error)}')
    log_tail = _read_redacted_log_tail(log_path, max_lines=40, max_bytes=8192)
    if log_tail:
        lines.append('')
        lines.append('Recent Runtime Log (redacted):')
        lines.append(log_tail)
    return sanitize_diagnostic_text('\n'.join(lines) + '\n')


def _start_windows_tray_icon(*, on_show, on_open_dashboard, on_restart, on_exit):
    """Best-effort native Win32 notification-area tray icon on Windows; returns stop callable or None."""
    if os.name != 'nt':
        return None
    try:
        import win32api
        import win32con
        import win32gui
    except ImportError:
        return None

    WM_TRAY = win32con.WM_USER + 21
    ID_SHOW, ID_DASH, ID_RESTART, ID_EXIT = 1001, 1002, 1003, 1004
    hwnd_ref = {'hwnd': None}

    def wnd_proc(hwnd, msg, wparam, lparam):
        if msg == WM_TRAY:
            if lparam == win32con.WM_LBUTTONDBLCLK:
                on_show()
            elif lparam == win32con.WM_RBUTTONUP:
                menu = win32gui.CreatePopupMenu()
                win32gui.AppendMenu(menu, win32con.MF_STRING, ID_SHOW, 'Mở bảng trạng thái máy chủ')
                win32gui.AppendMenu(menu, win32con.MF_STRING, ID_DASH, 'Mở Bảng điều khiển Phụ huynh')
                win32gui.AppendMenu(menu, win32con.MF_STRING, ID_RESTART, 'Khởi động lại máy chủ')
                win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, '')
                win32gui.AppendMenu(menu, win32con.MF_STRING, ID_EXIT, 'Dừng máy chủ & Thoát')
                pos = win32gui.GetCursorPos()
                win32gui.SetForegroundWindow(hwnd)
                win32gui.TrackPopupMenu(menu, win32con.TPM_LEFTALIGN, pos[0], pos[1], 0, hwnd, None)
                win32gui.PostMessage(hwnd, win32con.WM_NULL, 0, 0)
            return 0
        if msg == win32con.WM_COMMAND:
            cmd_id = win32api.LOWORD(wparam)
            if cmd_id == ID_SHOW:
                on_show()
            elif cmd_id == ID_DASH:
                on_open_dashboard()
            elif cmd_id == ID_RESTART:
                on_restart()
            elif cmd_id == ID_EXIT:
                on_exit()
            return 0
        if msg == win32con.WM_DESTROY:
            try:
                win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (hwnd, 0))
            except Exception:
                pass
            win32gui.PostQuitMessage(0)
            return 0
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    def _tray_thread():
        try:
            wc = win32gui.WNDCLASS()
            wc.hInstance = win32api.GetModuleHandle(None)
            wc.lpszClassName = f'OGKServerTray_{os.getpid()}'
            wc.lpfnWndProc = wnd_proc
            class_atom = win32gui.RegisterClass(wc)
            hwnd = win32gui.CreateWindow(class_atom, 'OGK-Server', 0, 0, 0, 0, 0, 0, 0, wc.hInstance, None)
            hwnd_ref['hwnd'] = hwnd
            hicon = win32gui.LoadIcon(0, win32con.IDI_SHIELD)
            nid = (hwnd, 0, win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP, WM_TRAY, hicon, 'OpenGuard Kids Server')
            win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, nid)
            win32gui.PumpMessages()
        except Exception:
            pass

    threading.Thread(target=_tray_thread, daemon=True, name='OGK-Server-Win32Tray').start()

    def stop_icon():
        hwnd = hwnd_ref.get('hwnd')
        if hwnd:
            try:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass

    return stop_icon


def launch_server_tray(
    *,
    state_dir: Path | None = None,
    port: int = 8008,
    manager: ManagedServerProcess | None = None,
    auto_start: bool = True,
    preview_mode: bool = False,
) -> int:
    """Launch the Server Control Window & System Tray Controller."""
    from agent.ui_theme import (
        COLORS,
        FONTS,
        StatusPill,
        apply_brand_icon,
        configure_ttk_styles,
        draw_brand_shield,
        enable_windows_dpi_awareness,
        make_button,
        make_card,
        set_button_enabled,
    )
    enable_windows_dpi_awareness()
    import tkinter as tk
    from tkinter import filedialog, messagebox

    target_dir = Path(state_dir).resolve() if state_dir is not None else default_state_dir()
    srv = manager or ManagedServerProcess(state_dir=target_dir, port=port)

    root = tk.Tk()
    root.title('OpenGuard Kids Server — Trung tâm điều khiển')
    root.geometry('760x660')
    root.minsize(640, 520)
    root.configure(bg=COLORS['canvas'])
    apply_brand_icon(tk, root)
    configure_ttk_styles(root)

    from tkinter import ttk

    autostart_var = tk.BooleanVar(value=get_windows_autostart())
    status_detail_var = tk.StringVar(value='Đang kiểm tra trạng thái máy chủ…')
    local_url_var = tk.StringVar(value=f'https://localhost:{srv.port}/parent/')
    lan_url_var = tk.StringVar(value=f'https://127.0.0.1:{srv.port}/parent/')
    kids_url_var = tk.StringVar(value=f'https://127.0.0.1:{srv.port}/kids/')
    fp_var = tk.StringVar(value='—')
    sha256_full_var = tk.StringVar(value='SHA-256: —')
    sha1_win_var = tk.StringVar(value='Windows Thumbprint (SHA-1): —')
    trust_var = tk.StringVar(value='Đang kiểm tra…')
    stats_var = tk.StringVar(value='Chưa có dữ liệu hộ gia đình.')
    san_warn_var = tk.StringVar(value='')
    copy_feedback_var = tk.StringVar(value='')
    busy_ref = {'busy': False, 'probing': False, 'closed': False, 'tech_open': False}
    tray_stop_ref = {'stop': None}

    def safe_after(fn) -> None:
        if busy_ref['closed']:
            return
        try:
            root.after(0, fn)
        except Exception:
            pass

    def copy_to_clipboard(text: str, label: str) -> None:
        val = str(text or '').strip()
        if not val or val == '—':
            return
        try:
            root.clipboard_clear()
            root.clipboard_append(val)
            copy_feedback_var.set(f'✓ Đã sao chép {label}: {val}')
            root.after(4500, lambda: copy_feedback_var.set(''))
        except Exception:
            copy_feedback_var.set(f'{label}: {val}')

    # Header
    header = tk.Frame(root, bg=COLORS['surface'], padx=20, pady=12)
    header.pack(fill='x')
    tk.Frame(root, bg=COLORS['border'], height=1).pack(fill='x')
    draw_brand_shield(tk, header, size=32, bg=COLORS['surface']).pack(side='left', padx=(0, 12))
    head_text = tk.Frame(header, bg=COLORS['surface'])
    head_text.pack(side='left')
    tk.Label(head_text, text='OpenGuard Kids Server', font=FONTS['title'],
             fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w')
    tk.Label(head_text, text='Máy chủ gia đình HTTPS · chạy ngầm an toàn trong mạng nội bộ', font=FONTS['caption'],
             fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(anchor='w')

    pill_holder = tk.Frame(header, bg=COLORS['surface'])
    pill_holder.pack(side='right')
    status_pill = StatusPill(tk, pill_holder, 'Đã dừng', tone='neutral')
    status_pill.pack()

    # DPI-safe scrollable body (prevents text clipping on 125%-150% Windows scaling)
    outer = tk.Frame(root, bg=COLORS['canvas'])
    outer.pack(fill='both', expand=True)
    canvas = tk.Canvas(outer, bg=COLORS['canvas'], highlightthickness=0, bd=0)
    sb = ttk.Scrollbar(outer, orient='vertical', command=canvas.yview, style='OGK.Vertical.TScrollbar')
    body = tk.Frame(canvas, bg=COLORS['canvas'], padx=20, pady=14)
    win_id = canvas.create_window((0, 0), window=body, anchor='nw')
    canvas.configure(yscrollcommand=sb.set)
    canvas.pack(side='left', fill='both', expand=True)
    sb.pack(side='right', fill='y')

    wrappable_labels: list[tuple[tk.Label, int]] = []

    def _on_canvas_resize(event) -> None:
        canvas.itemconfigure(win_id, width=event.width)
        inner_w = max(360, event.width - 76)
        for lbl, reserve in wrappable_labels:
            try:
                lbl.configure(wraplength=max(220, inner_w - reserve))
            except Exception:
                pass

    body.bind('<Configure>', lambda _e: canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>', _on_canvas_resize)

    # Card 1: Connection & Trust Overview
    info_card = make_card(tk, body, padx=16, pady=12)
    info_card.pack(fill='x', pady=(0, 10))
    tk.Label(info_card, text='Trạng thái & Địa chỉ truy cập', font=FONTS['section'],
             fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 4))
    status_detail_lbl = tk.Label(info_card, textvariable=status_detail_var, font=FONTS['body_bold'],
                                 fg=COLORS['primary'], bg=COLORS['surface'], wraplength=640, justify='left')
    status_detail_lbl.pack(anchor='w', pady=(0, 8))
    wrappable_labels.append((status_detail_lbl, 20))

    # Distinct Local vs LAN URL rows with direct Copy actions
    url_rows = (
        ('Trên máy này (Phụ huynh):', local_url_var, 'địa chỉ máy này'),
        ('Mạng LAN (máy khác):', lan_url_var, 'địa chỉ LAN'),
        ('Cài máy con (/kids/):', kids_url_var, 'liên kết cài đặt máy con'),
    )
    for lbl_txt, var, copy_lbl in url_rows:
        row = tk.Frame(info_card, bg=COLORS['surface'])
        row.pack(fill='x', pady=3)
        tk.Label(row, text=lbl_txt, width=23, anchor='w', font=FONTS['caption'],
                 fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(side='left')
        val_lbl = tk.Label(row, textvariable=var, font=FONTS['mono'], fg=COLORS['text_primary'],
                           bg=COLORS['subtle'], padx=8, pady=3, anchor='w')
        val_lbl.pack(side='left', fill='x', expand=True, padx=(0, 8))
        make_button(
            tk, row, 'Sao chép',
            lambda v=var, c=copy_lbl: copy_to_clipboard(v.get(), c),
            variant='outline', padx=8, pady=2,
        ).pack(side='right')

    copy_fb_lbl = tk.Label(info_card, textvariable=copy_feedback_var, font=FONTS['caption'],
                           fg=COLORS['success_ink'], bg=COLORS['surface'], wraplength=620, justify='left')
    copy_fb_lbl.pack(anchor='w', pady=(2, 4))
    wrappable_labels.append((copy_fb_lbl, 20))

    tk.Frame(info_card, bg=COLORS['border_subtle'], height=1).pack(fill='x', pady=(4, 6))

    for lbl_txt, var in (
        ('Mã đối chiếu chứng chỉ:', fp_var),
        ('Tin cậy HTTPS trình duyệt:', trust_var),
        ('Hộ gia đình hiện tại:', stats_var),
    ):
        row = tk.Frame(info_card, bg=COLORS['surface'])
        row.pack(fill='x', pady=2)
        tk.Label(row, text=lbl_txt, width=23, anchor='w', font=FONTS['caption'],
                 fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(side='left')
        v_lbl = tk.Label(row, textvariable=var, font=FONTS['body_bold'] if var is fp_var else FONTS['body'],
                         fg=COLORS['primary'] if var is fp_var else COLORS['text_primary'],
                         bg=COLORS['surface'], wraplength=420, justify='left', anchor='w')
        v_lbl.pack(side='left', fill='x', expand=True)
        wrappable_labels.append((v_lbl, 190))

    san_lbl = tk.Label(info_card, textvariable=san_warn_var, font=FONTS['caption'],
                       fg=COLORS['amber_ink'], bg=COLORS['surface'], wraplength=640, justify='left')
    san_lbl.pack(anchor='w', pady=(4, 0))
    wrappable_labels.append((san_lbl, 20))

    # Secondary collapsible technical certificate details (SHA-256 & Windows SHA-1)
    tech_frame = tk.Frame(info_card, bg=COLORS['subtle'], padx=10, pady=8,
                          highlightthickness=1, highlightbackground=COLORS['border_subtle'])
    sha256_lbl = tk.Label(tech_frame, textvariable=sha256_full_var, font=FONTS['mono'],
                          fg=COLORS['text_primary'], bg=COLORS['subtle'], wraplength=600, justify='left')
    sha256_lbl.pack(anchor='w')
    wrappable_labels.append((sha256_lbl, 40))
    sha1_lbl = tk.Label(tech_frame, textvariable=sha1_win_var, font=FONTS['mono'],
                        fg=COLORS['text_secondary'], bg=COLORS['subtle'], wraplength=600, justify='left')
    sha1_lbl.pack(anchor='w', pady=(2, 4))
    wrappable_labels.append((sha1_lbl, 40))
    tech_btns = tk.Frame(tech_frame, bg=COLORS['subtle'])
    tech_btns.pack(anchor='w')
    make_button(
        tk, tech_btns, 'Sao chép SHA-256 đầy đủ',
        lambda: copy_to_clipboard(sha256_full_var.get().replace('SHA-256: ', ''), 'vân tay SHA-256'),
        variant='outline', padx=8, pady=2,
    ).pack(side='left')

    def toggle_tech_details() -> None:
        busy_ref['tech_open'] = not busy_ref['tech_open']
        if busy_ref['tech_open']:
            tech_toggle_btn.configure(text='▼ Ẩn chi tiết chứng chỉ (SHA-256 / SHA-1 Windows)')
            tech_frame.pack(fill='x', pady=(4, 0))
        else:
            tech_toggle_btn.configure(text='▶ Xem chi tiết chứng chỉ (SHA-256 & mã SHA-1 Windows)')
            tech_frame.pack_forget()

    tech_toggle_btn = tk.Button(
        info_card,
        text='▶ Xem chi tiết chứng chỉ (SHA-256 & mã SHA-1 Windows)',
        command=toggle_tech_details,
        font=FONTS['caption'], fg=COLORS['primary'], bg=COLORS['surface'],
        bd=0, relief='flat', cursor='hand2', anchor='w',
    )
    tech_toggle_btn.pack(anchor='w', pady=(6, 0))

    # Card 2: Primary Actions
    ctrl_card = make_card(tk, body, padx=16, pady=12)
    ctrl_card.pack(fill='x', pady=(0, 10))
    tk.Label(ctrl_card, text='Điều khiển máy chủ', font=FONTS['section'],
             fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 8))

    def open_dashboard() -> None:
        webbrowser.open(f'https://localhost:{srv.port}/parent/')

    def _cert_path_for_trust() -> Path:
        if srv.info and srv.info.get('cert_path'):
            return Path(srv.info['cert_path'])
        return target_dir / 'tls' / 'cert.pem'

    def do_trust_browser_cert() -> None:
        if os.name != 'nt':
            messagebox.showinfo('Tin cậy chứng chỉ HTTPS', 'Trên macOS/Linux, hãy thêm cert.pem từ thư mục public-trust vào kho chứng chỉ hệ thống nếu muốn tắt cảnh báo trình duyệt.')
            return
        cert_path = _cert_path_for_trust()
        if not cert_path.is_file():
            messagebox.showerror('Chưa có chứng chỉ', 'Không tìm thấy tệp chứng chỉ TLS gia đình.')
            return
        fps = read_cert_fingerprints(cert_path)
        sha1_note = (
            f"\n• Mã Thumbprint (SHA-1) hiển thị trên hộp thoại Windows:\n  {fps['sha1_grouped']}\n"
            f"• Vân tay đầy đủ (SHA-256) của OpenGuard Kids:\n  {fps['sha256_colon']}\n"
            if fps['sha1_grouped'] else ''
        )
        if not messagebox.askyesno(
            'Tin cậy chứng chỉ HTTPS cho trình duyệt?',
            'Thêm chứng chỉ OpenGuard Kids Family Server vào kho CurrentUser\\Root để Microsoft Edge/Chrome tin cậy HTTPS trên máy tính này?\n'
            f'{sha1_note}\n'
            'Lưu ý: Hộp thoại Security Warning của Windows hiển thị mã SHA-1 còn OpenGuard Kids hiển thị SHA-256 của cùng một chứng chỉ. '
            'Sau khi nhấn Yes ở đây, hãy đối chiếu mã SHA-1 rồi chọn "Yes" (Có) trên hộp thoại Windows.',
        ):
            return
        set_button_enabled(trust_cert_btn, False)

        def _worker():
            try:
                install_server_cert_current_user_windows(cert_path, explicit_consent=True)
                def _ok():
                    messagebox.showinfo(
                        'Đã tin cậy chứng chỉ HTTPS',
                        'Đã cài đặt và xác minh chứng chỉ trong CurrentUser\\Root.\n\n'
                        'Nếu Microsoft Edge hoặc Chrome đang mở sẵn, hãy đóng hoàn toàn trình duyệt rồi mở lại để hiển thị khóa bảo mật HTTPS.',
                    )
                    refresh_view()
                safe_after(_ok)
            except Exception as exc:
                err_msg = sanitize_diagnostic_text(str(exc))
                def _fail():
                    set_button_enabled(trust_cert_btn, True)
                    messagebox.showerror('Chưa tin cậy được chứng chỉ', err_msg)
                safe_after(_fail)

        threading.Thread(target=_worker, daemon=True).start()

    def refresh_view() -> None:
        if busy_ref['closed']:
            return
        running = srv.is_running()
        health = srv.status_label()
        if health == 'starting':
            status_pill.set('Đang khởi động…', tone='warning')
            status_detail_lbl.configure(fg=COLORS['amber_ink'])
            status_detail_var.set(srv.health_detail or f'Đang khởi động máy chủ HTTPS trên cổng {srv.port}…')
        elif health == 'healthy':
            status_pill.set('Đang chạy (HTTPS)', tone='success')
            status_detail_lbl.configure(fg=COLORS['success_ink'])
            status_detail_var.set(srv.health_detail or f'Máy chủ HTTPS phản hồi bình thường trên cổng {srv.port}.')
        elif health == 'unresponsive':
            status_pill.set('Không phản hồi (HTTPS)', tone='danger')
            status_detail_lbl.configure(fg=COLORS['danger_ink'])
            status_detail_var.set(
                srv.health_detail
                or f'Tiến trình máy chủ còn chạy nhưng không phản hồi HTTPS trên cổng {srv.port}. Hãy nhấn "Khởi động lại".'
            )
        elif health == 'error':
            status_pill.set('Gặp lỗi', tone='danger')
            status_detail_lbl.configure(fg=COLORS['danger_ink'])
            status_detail_var.set(f'Lỗi: {srv.last_error}')
        else:
            status_pill.set('Đã dừng', tone='neutral')
            status_detail_lbl.configure(fg=COLORS['text_secondary'])
            status_detail_var.set('Máy chủ hiện đang tắt. Nhấn "Khởi động máy chủ" để bật lại.')

        local_url_var.set(f'https://localhost:{srv.port}/parent/')
        info = srv.info
        if info:
            lan_ip = info.get('lan_ip') or '127.0.0.1'
            lan_url_var.set(f'https://{lan_ip}:{srv.port}/parent/')
            kids_url_var.set(f'https://{lan_ip}:{srv.port}/kids/')
            sc = format_safety_code(info.get('certificate_sha256') or '')
            fp_var.set(sc or info.get('certificate_fingerprint') or '—')
            if info.get('san_mismatch'):
                san_warn_var.set(
                    f'Cảnh báo: IP LAN mới ({", ".join(info["san_mismatch"])}) chưa có trong chứng chỉ TLS. '
                    'Hãy cố định IP trên router DHCP hoặc xoay vòng chứng chỉ.'
                )
            else:
                san_warn_var.set('')

        cert_p = _cert_path_for_trust()
        fps = read_cert_fingerprints(cert_p)
        sha256_full_var.set(f'SHA-256: {fps["sha256_colon"]}' if fps['sha256_colon'] else 'SHA-256: —')
        sha1_win_var.set(
            f'Windows Thumbprint (SHA-1): {fps["sha1_grouped"]}' if fps['sha1_grouped'] else 'Windows Thumbprint (SHA-1): —'
        )
        cert_trust = check_server_cert_trusted_windows(cert_p)
        if cert_trust == 'trusted':
            trust_var.set('Đã tin cậy (CurrentUser\\Root)')
            set_button_enabled(trust_cert_btn, False)
        elif cert_trust == 'not_trusted':
            trust_var.set('Chưa tin cậy — trình duyệt sẽ hiện "Not secure"')
            set_button_enabled(trust_cert_btn, True)
        elif cert_trust == 'not_applicable':
            trust_var.set('Tùy chọn theo hệ điều hành')
            set_button_enabled(trust_cert_btn, False)
        else:
            trust_var.set('Chưa xác minh được')
            set_button_enabled(trust_cert_btn, os.name == 'nt')

        summary = read_server_runtime_summary(target_dir)
        if summary['provisioned'] and (summary['children'] > 0 or summary['devices'] > 0):
            stats_var.set(
                f'{summary["children"]} hồ sơ trẻ · {summary["devices"]} thiết bị đã ghép đôi · '
                f'{summary["online_devices"]} đang trực tuyến'
            )
        elif summary['provisioned']:
            stats_var.set('0 hồ sơ trẻ · 0 thiết bị (mở Bảng điều khiển Phụ huynh để tạo hồ sơ đầu tiên).')
        else:
            stats_var.set('Chưa khởi tạo cơ sở dữ liệu hộ gia đình.')

        set_button_enabled(start_btn, not running and not busy_ref['busy'])
        set_button_enabled(stop_btn, running and not busy_ref['busy'])
        set_button_enabled(restart_btn, not busy_ref['busy'])

    def schedule_health_poll() -> None:
        if preview_mode or busy_ref['closed']:
            return

        def _tick() -> None:
            if busy_ref['closed']:
                return
            if not busy_ref['busy'] and not busy_ref['probing'] and srv.is_running():
                busy_ref['probing'] = True

                def _probe_worker() -> None:
                    try:
                        srv.check_health(timeout_seconds=3.0)
                    finally:
                        busy_ref['probing'] = False
                        safe_after(refresh_view)

                threading.Thread(target=_probe_worker, daemon=True, name='OGK-Server-HealthProbe').start()
            elif not busy_ref['busy']:
                refresh_view()
            try:
                root.after(HEALTH_POLL_INTERVAL_MS, _tick)
            except Exception:
                pass

        try:
            root.after(HEALTH_POLL_INTERVAL_MS, _tick)
        except Exception:
            pass

    def do_start() -> None:
        if busy_ref['busy']:
            return
        busy_ref['busy'] = True
        status_detail_var.set('Đang khởi động máy chủ HTTPS…')
        refresh_view()

        def worker():
            ok, msg = srv.start()
            def done():
                busy_ref['busy'] = False
                if not ok:
                    messagebox.showerror('Không khởi động được máy chủ', msg)
                refresh_view()
            safe_after(done)

        threading.Thread(target=worker, daemon=True).start()

    def do_stop() -> None:
        if busy_ref['busy']:
            return
        if not messagebox.askyesno(
            'Dừng máy chủ OpenGuard Kids?',
            'Khi dừng máy chủ, thiết bị của con vẫn giữ bộ quy tắc đã lưu ngoại tuyến nhưng sẽ không đồng bộ được thay đổi mới.\n\nBạn có chắc chắn muốn dừng?',
        ):
            return
        srv.stop()
        refresh_view()

    def do_restart() -> None:
        if busy_ref['busy']:
            return
        busy_ref['busy'] = True
        status_detail_var.set('Đang khởi động lại máy chủ HTTPS…')
        refresh_view()

        def worker():
            ok, msg = srv.restart()
            def done():
                busy_ref['busy'] = False
                if not ok:
                    messagebox.showerror('Khởi động lại thất bại', msg)
                refresh_view()
            safe_after(done)

        threading.Thread(target=worker, daemon=True).start()

    def open_diagnostics() -> None:
        diag_text = build_server_diagnostics(target_dir, srv.port, srv)
        out = filedialog.asksaveasfilename(
            title='Lưu báo cáo chẩn đoán máy chủ (đã ẩn bí mật)',
            defaultextension='.txt',
            initialfile='ogk-server-diagnostics.txt',
            filetypes=[('Text', '*.txt')],
        )
        if out:
            Path(out).write_text(diag_text, encoding='utf-8')
            messagebox.showinfo('Đã lưu chẩn đoán', f'Đã xuất báo cáo chẩn đoán an toàn tại:\n{out}')

    row_top = tk.Frame(ctrl_card, bg=COLORS['surface'])
    row_top.pack(fill='x', pady=(0, 8))
    make_button(tk, row_top, 'Mở Bảng điều khiển Phụ huynh', open_dashboard, variant='primary', padx=14, pady=8).pack(side='left', padx=(0, 8))
    trust_cert_btn = make_button(tk, row_top, 'Tin cậy chứng chỉ HTTPS', do_trust_browser_cert, variant='outline', padx=12, pady=8)
    trust_cert_btn.pack(side='left', padx=(0, 8))
    make_button(tk, row_top, 'Xuất chẩn đoán', open_diagnostics, variant='outline', padx=12, pady=8).pack(side='left')

    row_ops = tk.Frame(ctrl_card, bg=COLORS['surface'])
    row_ops.pack(fill='x')
    start_btn = make_button(tk, row_ops, 'Khởi động máy chủ', do_start, variant='soft', padx=12, pady=7)
    start_btn.pack(side='left', padx=(0, 8))
    stop_btn = make_button(tk, row_ops, 'Dừng máy chủ', do_stop, variant='outline', padx=12, pady=7)
    stop_btn.pack(side='left', padx=(0, 8))
    restart_btn = make_button(tk, row_ops, 'Khởi động lại', do_restart, variant='outline', padx=12, pady=7)
    restart_btn.pack(side='left')

    # Card 3: Startup & Background Behavior
    opt_card = make_card(tk, body, padx=16, pady=12)
    opt_card.pack(fill='x')

    def toggle_autostart() -> None:
        if os.name != 'nt':
            autostart_var.set(False)
            messagebox.showinfo('Khởi động cùng hệ thống', 'Tùy chọn tự khởi động HKCU áp dụng cho máy chủ Windows. Trên macOS/Linux hãy dùng ./KhoiDong_ChaMe.sh hoặc LaunchAgent.')
            return
        try:
            set_windows_autostart(autostart_var.get())
        except Exception as exc:
            autostart_var.set(get_windows_autostart())
            messagebox.showerror('Không thể cập nhật khởi động cùng Windows', str(exc))

    tk.Checkbutton(
        opt_card,
        text='Tự động mở OpenGuard Kids Server khi đăng nhập Windows (chỉ cho tài khoản hiện tại)',
        variable=autostart_var,
        command=toggle_autostart,
        font=FONTS['body'],
        fg=COLORS['text_primary'],
        bg=COLORS['surface'],
        activebackground=COLORS['surface'],
        selectcolor=COLORS['surface'],
        wraplength=610,
        justify='left',
        anchor='w',
    ).pack(fill='x', pady=(0, 8))

    tk.Label(
        opt_card,
        text='Lưu ý: Đóng cửa sổ (nút X) sẽ chỉ ẩn bảng trạng thái xuống khay hệ thống — máy chủ gia đình vẫn tiếp tục chạy ngầm. Dùng nút "Thoát hoàn toàn" bên dưới để tắt hẳn máy chủ.',
        font=FONTS['caption'], fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=620, justify='left',
    ).pack(anchor='w', pady=(0, 10))

    def exit_completely() -> None:
        if srv.is_running():
            if not messagebox.askyesno(
                'Thoát OpenGuard Kids Server?',
                'Thoát hoàn toàn sẽ DỪNG máy chủ gia đình.\nMáy tính của con sẽ không nhận được thay đổi quy tắc mới cho tới khi bạn mở lại.\n\nBạn có chắc chắn muốn dừng máy chủ và thoát?',
            ):
                return
            srv.stop()
        busy_ref['closed'] = True
        if tray_stop_ref['stop']:
            tray_stop_ref['stop']()
        root.destroy()

    def hide_window_keep_running() -> None:
        if os.name == 'nt' and tray_stop_ref['stop'] is not None:
            root.withdraw()
        else:
            if srv.is_running():
                if messagebox.askyesno(
                    'Đóng cửa sổ điều khiển?',
                    'Nhấn Yes để thu nhỏ cửa sổ (máy chủ vẫn tiếp tục chạy).\nNhấn No để ở lại cửa sổ này.\n(Để dừng hẳn máy chủ, hãy dùng nút "Dừng máy chủ & Thoát".)',
                ):
                    root.iconify()
            else:
                exit_completely()

    make_button(tk, opt_card, 'Dừng máy chủ & Thoát hoàn toàn', exit_completely, variant='danger', padx=14, pady=7).pack(anchor='w')

    root.protocol('WM_DELETE_WINDOW', hide_window_keep_running)

    if not preview_mode:
        tray_stop_ref['stop'] = _start_windows_tray_icon(
            on_show=lambda: safe_after(lambda: (root.deiconify(), root.lift())),
            on_open_dashboard=lambda: safe_after(open_dashboard),
            on_restart=lambda: safe_after(do_restart),
            on_exit=lambda: safe_after(exit_completely),
        )
        if auto_start and not srv.is_running() and inspect_server_state(target_dir)['state'] == 'ready':
            do_start()
        schedule_health_poll()

    refresh_view()
    root.mainloop()
    busy_ref['closed'] = True
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='OpenGuard Kids Server System Tray Controller.')
    parser.add_argument('--state-dir', type=Path, help='Protected household server state directory')
    parser.add_argument('--port', type=int, default=8008, help='HTTPS port (default: 8008)')
    parser.add_argument('--no-autostart', action='store_true', help='Open control window without auto-starting server')
    args = parser.parse_args(argv)
    return launch_server_tray(
        state_dir=args.state_dir,
        port=args.port,
        auto_start=not args.no_autostart,
    )


if __name__ == '__main__':
    raise SystemExit(main())
