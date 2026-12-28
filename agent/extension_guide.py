"""Guided Browser Extension Setup Assistant for Chrome and Microsoft Edge.

Locates the bundled extension directory shipped with OGK-Agent (never requiring
parents to download source files from GitHub) and guides parents through:
1. Locating the bundled extension folder.
2. Installing in Google Chrome or Microsoft Edge (Load unpacked).
3. Pinning the OpenGuard Kids icon to the browser toolbar.
4. Opening Góc của con (pre-filled with device_id) and connecting the extension.
5. Verifying the green "Đang bảo vệ" status badge.
6. Reconnecting cleanly after browser restart or 12-hour session expiry.

Preserves chrome.storage.session credential isolation; never attempts or promises
unsupported silent extension sideloading on unmanaged home Windows PCs.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

from agent.service_platform import data_directory
from agent.setup_wizard import (
    install_local_cert_explicit,
    is_cert_trusted_in_windows_stores,
    is_windows_admin,
    read_ca_windows_sha1,
)


def inspect_browser_cert_trust(
    data_dir: Path | None = None,
    *,
    run_cmd=subprocess.run,
    is_windows_override: bool | None = None,
) -> dict:
    """Read-only inspection of whether the enrolled family CA cert is trusted by Windows browsers."""
    on_windows = (os.name == 'nt') if is_windows_override is None else bool(is_windows_override)
    target = Path(data_dir) if data_dir is not None else data_directory()
    ca_path = target / 'trust' / 'ca.pem'
    if not on_windows:
        return {'status': 'not_applicable', 'ca_path': str(ca_path), 'fingerprint': ''}
    try:
        if not ca_path.is_file():
            return {'status': 'missing_cert', 'ca_path': str(ca_path), 'fingerprint': ''}
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes
        cert = x509.load_pem_x509_certificate(ca_path.read_bytes())
        fp_hex = cert.fingerprint(hashes.SHA256()).hex()
        fp_colon = ':'.join(fp_hex[i:i + 2] for i in range(0, len(fp_hex), 2))
    except PermissionError:
        return {'status': 'needs_admin', 'ca_path': str(ca_path), 'fingerprint': ''}
    except Exception:
        return {'status': 'unknown', 'ca_path': str(ca_path), 'fingerprint': ''}

    trusted = is_cert_trusted_in_windows_stores(
        ca_path,
        run_cmd=run_cmd,
        is_windows_override=on_windows,
    )
    return {
        'status': 'trusted' if trusted else 'untrusted',
        'ca_path': str(ca_path),
        'fingerprint': fp_colon,
    }


def find_bundled_extension_dir(*, extra_roots: list[Path] | None = None) -> Path | None:
    """Locate the offline bundled browser-extension folder containing manifest.json."""
    candidates: list[Path] = []
    if extra_roots:
        candidates.extend(Path(r) for r in extra_roots)
    if getattr(sys, 'frozen', False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / 'extension')
        meipass = getattr(sys, '_MEIPASS', None)
        if meipass:
            candidates.append(Path(meipass) / 'extension')
            candidates.append(Path(meipass) / 'browser-extension')
    if os.name == 'nt':
        prog_files = Path(os.environ.get('ProgramFiles') or r'C:\Program Files')
        candidates.append(prog_files / 'OGK-Agent' / 'extension')
    repo_root = Path(__file__).resolve().parents[1]
    candidates.append(repo_root / 'browser-extension')

    for folder in candidates:
        try:
            resolved = folder.resolve()
            if (resolved / 'manifest.json').is_file() and (resolved / 'worker.js').is_file():
                return resolved
        except OSError:
            continue
    return None


def build_child_portal_url(data_dir: Path | None = None) -> str:
    """Build the pre-filled HTTPS /child/?device_id=<uuid> URL from service.json if enrolled."""
    target = Path(data_dir) if data_dir is not None else data_directory()
    cfg_path = target / 'service.json'
    if not cfg_path.is_file():
        return ''
    try:
        cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
        parsed = urlsplit(str(cfg.get('server_url') or ''))
        dev_id = str(cfg.get('identity', {}).get('device_id') or '').strip()
        if parsed.scheme == 'https' and parsed.netloc:
            base = f'https://{parsed.netloc}/child/'
            return f'{base}?device_id={dev_id}' if dev_id else base
    except Exception:
        pass
    return ''


def open_folder_in_file_manager(folder: Path) -> bool:
    target = Path(folder).resolve()
    if not target.is_dir():
        return False
    try:
        if os.name == 'nt':
            os.startfile(str(target))  # type: ignore[attr-defined]
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', str(target)])
        else:
            subprocess.Popen(['xdg-open', str(target)])
        return True
    except Exception:
        return False


def launch_extension_guide(
    *,
    extension_dir: Path | None = None,
    data_dir: Path | None = None,
    child_url: str | None = None,
) -> int:
    """Launch the guided Browser Extension setup dialog (OpenGuard Kids design tokens)."""
    from agent.ui_theme import (
        COLORS,
        FONTS,
        apply_brand_icon,
        configure_ttk_styles,
        draw_brand_shield,
        enable_windows_dpi_awareness,
        make_button,
        make_card,
    )
    enable_windows_dpi_awareness()
    import tkinter as tk
    from tkinter import messagebox, ttk

    ext_path = Path(extension_dir).resolve() if extension_dir else find_bundled_extension_dir()
    if data_dir is not None:
        target_data_dir: Path | None = Path(data_dir)
    else:
        try:
            target_data_dir = data_directory()
        except OSError:
            target_data_dir = None
    portal_url = child_url if child_url is not None else (build_child_portal_url(target_data_dir) if target_data_dir else '')

    root = tk.Tk()
    root.title('OpenGuard Kids — Hướng dẫn cài đặt Tiện ích Trình duyệt')
    root.geometry('760x660')
    root.minsize(660, 560)
    root.configure(bg=COLORS['canvas'])
    apply_brand_icon(tk, root)
    configure_ttk_styles(root)

    # Header
    header = tk.Frame(root, bg=COLORS['surface'], padx=22, pady=12)
    header.pack(fill='x')
    tk.Frame(root, bg=COLORS['border'], height=1).pack(fill='x')
    draw_brand_shield(tk, header, size=32, bg=COLORS['surface']).pack(side='left', padx=(0, 12))
    head_text = tk.Frame(header, bg=COLORS['surface'])
    head_text.pack(side='left')
    tk.Label(head_text, text='Cài đặt Tiện ích Trình duyệt (Chrome / Edge)', font=FONTS['title'],
             fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w')
    tk.Label(head_text, text='Bổ sung chặn trang trong bộ nhớ đệm, hiển thị lý do chặn rõ ràng và thống kê tên miền đang xem',
             font=FONTS['caption'], fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(anchor='w')

    # Scrollable body
    outer = tk.Frame(root, bg=COLORS['canvas'])
    outer.pack(fill='both', expand=True)
    canvas = tk.Canvas(outer, bg=COLORS['canvas'], highlightthickness=0, bd=0)
    sb = ttk.Scrollbar(outer, orient='vertical', command=canvas.yview, style='OGK.Vertical.TScrollbar')
    body = tk.Frame(canvas, bg=COLORS['canvas'], padx=20, pady=14)
    win_id = canvas.create_window((0, 0), window=body, anchor='nw')
    canvas.configure(yscrollcommand=sb.set)
    canvas.pack(side='left', fill='both', expand=True)
    sb.pack(side='right', fill='y')
    body.bind('<Configure>', lambda _e: canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>', lambda e: canvas.itemconfigure(win_id, width=e.width))

    # Card 1: Bundled folder locator
    loc_card = make_card(tk, body, padx=16, pady=12)
    loc_card.pack(fill='x', pady=(0, 10))
    tk.Label(loc_card, text='Bước 1 · Thư mục tiện ích đã đóng gói sẵn trên máy tính này', font=FONTS['section'],
             fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 6))
    path_str = str(ext_path) if ext_path else 'Chưa tìm thấy thư mục tiện ích (tải OGK-Browser-Extension.zip từ trang /kids/).'
    tk.Label(loc_card, text=path_str, font=FONTS['mono'], fg=COLORS['primary'] if ext_path else COLORS['danger_ink'],
             bg=COLORS['subtle'], padx=10, pady=7, wraplength=640, justify='left').pack(fill='x', pady=(0, 8))

    btn_row = tk.Frame(loc_card, bg=COLORS['surface'])
    btn_row.pack(anchor='w')
    if ext_path:
        make_button(tk, btn_row, 'Mở thư mục tiện ích', lambda: open_folder_in_file_manager(ext_path),
                    variant='primary', padx=12, pady=6).pack(side='left', padx=(0, 8))

        def copy_ext_path() -> None:
            root.clipboard_clear()
            root.clipboard_append(str(ext_path))
            messagebox.showinfo('Đã sao chép', f'Đã sao chép đường dẫn thư mục tiện ích:\n{ext_path}')

        make_button(tk, btn_row, 'Sao chép đường dẫn', copy_ext_path, variant='outline', padx=12, pady=6).pack(side='left')

    # Card 2: Separate Microsoft Edge / Google Chrome step selector
    steps_card = make_card(tk, body, padx=16, pady=12)
    steps_card.pack(fill='x', pady=(0, 10))
    tk.Label(steps_card, text='Bước 2–3 · Cài tiện ích lên trình duyệt và ghim biểu tượng', font=FONTS['section'],
             fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 6))

    browser_choice = {'name': 'edge'}
    browser_bar = tk.Frame(steps_card, bg=COLORS['surface'])
    browser_bar.pack(anchor='w', pady=(0, 8))
    browser_steps_host = tk.Frame(steps_card, bg=COLORS['surface'])
    browser_steps_host.pack(fill='x')

    BROWSER_STEPS = {
        'edge': [
            '1. Mở Microsoft Edge, gõ edge://extensions vào thanh địa chỉ rồi nhấn Enter.',
            '2. Bật công tắc "Developer mode" (Chế độ nhà phát triển) ở cột bên trái.',
            '3. Nhấn "Load unpacked" (Tải tiện ích đã giải nén) và chọn đúng thư mục ở Bước 1 (thư mục chứa tệp manifest.json).',
            '4. Nhấn biểu tượng mảnh ghép (Extensions) trên thanh công cụ Edge và bật biểu tượng con mắt để luôn hiện chiếc khiên OpenGuard Kids.',
        ],
        'chrome': [
            '1. Mở Google Chrome, gõ chrome://extensions vào thanh địa chỉ rồi nhấn Enter.',
            '2. Bật công tắc "Developer mode" (Chế độ dành cho nhà phát triển) ở góc trên bên phải.',
            '3. Nhấn "Load unpacked" (Tải tiện ích đã giải nén) và chọn đúng thư mục ở Bước 1 (thư mục chứa tệp manifest.json).',
            '4. Nhấn biểu tượng mảnh ghép (Extensions) trên thanh công cụ Chrome rồi nhấn nút Ghim (Pin) cạnh "OpenGuard Kids".',
        ],
    }

    def render_browser_steps() -> None:
        for w in browser_bar.winfo_children():
            w.destroy()
        for w in browser_steps_host.winfo_children():
            w.destroy()
        make_button(
            tk, browser_bar, 'Microsoft Edge',
            lambda: (browser_choice.__setitem__('name', 'edge'), render_browser_steps()),
            variant='primary' if browser_choice['name'] == 'edge' else 'outline',
            padx=12, pady=4,
        ).pack(side='left', padx=(0, 8))
        make_button(
            tk, browser_bar, 'Google Chrome',
            lambda: (browser_choice.__setitem__('name', 'chrome'), render_browser_steps()),
            variant='primary' if browser_choice['name'] == 'chrome' else 'outline',
            padx=12, pady=4,
        ).pack(side='left')
        for line in BROWSER_STEPS[browser_choice['name']]:
            tk.Label(browser_steps_host, text=line, font=FONTS['body'], fg=COLORS['text_primary'],
                     bg=COLORS['surface'], wraplength=650, justify='left').pack(anchor='w', pady=2)

    render_browser_steps()

    # Card 3: Connect to Góc của con & verify status
    conn_card = make_card(tk, body, padx=16, pady=12)
    conn_card.pack(fill='x', pady=(0, 10))
    tk.Label(conn_card, text='Bước 4–5 · Tin cậy HTTPS trình duyệt, kết nối Góc của con & Kiểm tra trạng thái', font=FONTS['section'],
             fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 6))

    # Browser HTTPS trust status (Windows prerequisite for MV3 Service Worker HTTPS sync)
    if os.name == 'nt':
        trust_box = tk.Frame(conn_card, bg=COLORS['subtle'], padx=12, pady=8,
                             highlightthickness=1, highlightbackground=COLORS['border_subtle'])
        trust_box.pack(fill='x', pady=(0, 8))
        trust_lbl = tk.Label(trust_box, text='', font=FONTS['body_bold'], bg=COLORS['subtle'],
                             wraplength=630, justify='left')
        trust_lbl.pack(anchor='w')
        trust_hint = tk.Label(trust_box, text='', font=FONTS['caption'], fg=COLORS['text_secondary'],
                              bg=COLORS['subtle'], wraplength=630, justify='left')
        trust_hint.pack(anchor='w', pady=(2, 0))
        trust_btn_host = tk.Frame(trust_box, bg=COLORS['subtle'])
        trust_btn_host.pack(anchor='w', pady=(6, 0))

        def refresh_trust_panel() -> None:
            for w in trust_btn_host.winfo_children():
                w.destroy()
            info = inspect_browser_cert_trust(target_data_dir)
            st = info.get('status')
            if st == 'trusted':
                trust_box.configure(bg=COLORS['success_soft'], highlightbackground=COLORS['success_border'])
                trust_lbl.configure(text='✓ Chứng chỉ HTTPS gia đình đã được Windows & Chrome/Edge tin cậy',
                                    fg=COLORS['success_ink'], bg=COLORS['success_soft'])
                trust_hint.configure(text='Trình duyệt và tiện ích có thể kết nối trực tiếp tới máy chủ gia đình.',
                                     bg=COLORS['success_soft'])
                trust_btn_host.configure(bg=COLORS['success_soft'])
            elif st == 'untrusted':
                trust_box.configure(bg=COLORS['amber_soft'], highlightbackground=COLORS['amber_border'])
                trust_lbl.configure(text='⚠ Trình duyệt chưa tin cậy chứng chỉ HTTPS gia đình',
                                    fg=COLORS['amber_ink'], bg=COLORS['amber_soft'])
                trust_hint.configure(
                    text=(
                        'Nếu bỏ qua bước này khi cài Agent, Edge/Chrome sẽ báo "Not secure" và tiện ích trình duyệt sẽ không đồng bộ được HTTPS '
                        '(bộ lọc DNS hệ thống vẫn hoạt động bình thường). Phụ huynh cần xác nhận dấu vân tay SHA-256 rồi cài tin cậy chứng chỉ và khởi động lại trình duyệt.'
                    ),
                    bg=COLORS['amber_soft'],
                )
                trust_btn_host.configure(bg=COLORS['amber_soft'])

                def do_trust_from_guide() -> None:
                    if not is_windows_admin():
                        messagebox.showwarning(
                            'Cần quyền Quản trị viên',
                            'Hãy chạy lại "Hướng dẫn Tiện ích" hoặc "Thiết lập OpenGuard Kids" bằng quyền Administrator để cài chứng chỉ gia đình vào kho tin cậy Windows.',
                        )
                        return
                    fp = str(info.get('fingerprint') or '')
                    sha1_win = read_ca_windows_sha1(Path(info['ca_path']))
                    sha1_line = f'\n\nMã Windows Thumbprint (SHA-1): {sha1_win}' if sha1_win else ''
                    if not messagebox.askyesno(
                        'Xác nhận tin cậy chứng chỉ gia đình',
                        'Chỉ tiếp tục nếu bạn đã đối chiếu dấu vân tay SHA-256 dưới đây khớp với màn hình Bảng điều khiển Phụ huynh:\n\n'
                        f'{fp}{sha1_line}\n\n'
                        'Lưu ý: Windows hiển thị mã SHA-1 còn OpenGuard Kids hiển thị SHA-256 của cùng một chứng chỉ.\n'
                        'Cài chứng chỉ này vào kho tin cậy Windows (trình gỡ cài đặt sẽ tự xóa khi gỡ OGK)?',
                    ):
                        return
                    try:
                        install_local_cert_explicit(
                            Path(info['ca_path']),
                            data_dir=target_data_dir,
                            fingerprint_confirmed=True,
                        )
                        messagebox.showinfo(
                            'Đã tin cậy chứng chỉ',
                            'Đã cài chứng chỉ HTTPS gia đình vào Windows.\nHãy đóng hoàn toàn rồi mở lại Microsoft Edge / Chrome trước khi nhấn "Tiện ích" trên Góc của con.',
                        )
                        refresh_trust_panel()
                    except Exception as exc:
                        messagebox.showerror('Không thể cài chứng chỉ', str(exc))

                make_button(
                    tk, trust_btn_host, 'Tin cậy chứng chỉ gia đình trên Windows…',
                    do_trust_from_guide, variant='primary', padx=12, pady=5,
                ).pack(side='left')
            elif st == 'needs_admin':
                trust_box.configure(bg=COLORS['amber_soft'], highlightbackground=COLORS['amber_border'])
                trust_lbl.configure(text='Chưa kiểm tra được chứng chỉ (cần quyền Quản trị viên)',
                                    fg=COLORS['amber_ink'], bg=COLORS['amber_soft'])
                trust_hint.configure(
                    text='Nếu Edge/Chrome báo "Not secure" hoặc tiện ích báo lỗi HTTPS, phụ huynh hãy mở hướng dẫn này bằng quyền Administrator để tin cậy chứng chỉ gia đình.',
                    bg=COLORS['amber_soft'],
                )
                trust_btn_host.configure(bg=COLORS['amber_soft'])
            else:
                trust_lbl.configure(text='Chưa tìm thấy chứng chỉ máy chủ gia đình trong cấu hình Agent.',
                                    fg=COLORS['text_secondary'], bg=COLORS['subtle'])
                trust_hint.configure(text='Hãy hoàn tất ghép đôi thiết bị bằng Trình thiết lập OpenGuard Kids trước.',
                                     bg=COLORS['subtle'])

        refresh_trust_panel()

    conn_steps = [
        '1. Đảm bảo phụ huynh đã đặt mã PIN 6–12 chữ số cho thiết bị này trên Bảng điều khiển Phụ huynh.',
        '2. Mở Góc của con trên trình duyệt, đăng nhập bằng mã PIN thiết bị, sau đó nhấn nút "Tiện ích" trên thanh công cụ.',
        '3. Nhấn vào biểu tượng chiếc khiên OpenGuard Kids trên thanh công cụ trình duyệt: nhãn xanh "Đang bảo vệ" xác nhận tiện ích đã kết nối thành công.',
    ]
    for line in conn_steps:
        tk.Label(conn_card, text=line, font=FONTS['body'], fg=COLORS['text_primary'],
                 bg=COLORS['surface'], wraplength=650, justify='left').pack(anchor='w', pady=2)

    if portal_url:
        c_row = tk.Frame(conn_card, bg=COLORS['surface'])
        c_row.pack(anchor='w', pady=(8, 0))
        make_button(tk, c_row, 'Mở Góc của con (đã điền sẵn thiết bị)', lambda: webbrowser.open(portal_url),
                    variant='soft', padx=12, pady=6).pack(side='left')

    # Card 4: Reconnect after browser restart / 12-hour expiry
    note_card = make_card(tk, body, padx=16, pady=12)
    note_card.pack(fill='x')
    tk.Label(note_card, text='Bước 6 · Khi khởi động lại trình duyệt hoặc hết hạn phiên 12 giờ', font=FONTS['section'],
             fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 4))
    tk.Label(
        note_card,
        text=(
            '• Khi nào hoàn tất thực sự? Khi biểu tượng chiếc khiên hiển thị nhãn xanh "Đang bảo vệ · Đã đồng bộ quy tắc" (có kèm số phiên bản quy tắc).\n'
            '• Sau khi khởi động lại trình duyệt hoặc hết phiên 12 giờ: mã xác thực chỉ lưu trong bộ nhớ phiên nên tiện ích sẽ hiện "Chưa kết nối". Nhấn biểu tượng tiện ích → "Mở Góc của con" → nhập mã PIN.\n'
            '• Nếu địa chỉ IP máy chủ gia đình thay đổi: nhấn biểu tượng tiện ích → "Đổi địa chỉ máy chủ đã lưu", rồi kết nối lại từ trang Góc của con mới.\n'
            '• Lưu ý quan trọng: Bảo vệ cốt lõi của OpenGuard Kids Agent (lọc DNS & đếm thời gian trên máy tính) vẫn hoạt động độc lập kể cả khi tiện ích chưa kết nối.'
        ),
        font=FONTS['caption'], fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=650, justify='left',
    ).pack(anchor='w')

    # Footer
    tk.Frame(root, bg=COLORS['border'], height=1).pack(fill='x')
    footer = tk.Frame(root, bg=COLORS['surface'], padx=20, pady=10)
    footer.pack(fill='x')
    make_button(tk, footer, 'Đóng hướng dẫn', root.destroy, variant='primary', padx=16, pady=6).pack(side='right')

    root.mainloop()
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Guided Chrome/Edge browser extension setup assistant.')
    parser.add_argument('--extension-dir', type=Path, help='Path to bundled browser-extension directory')
    parser.add_argument('--data-dir', type=Path, help='Agent data directory (to pre-fill Góc của con URL)')
    args = parser.parse_args(argv)
    return launch_extension_guide(extension_dir=args.extension_dir, data_dir=args.data_dir)


if __name__ == '__main__':
    raise SystemExit(main())
