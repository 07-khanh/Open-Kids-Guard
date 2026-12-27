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
    portal_url = child_url if child_url is not None else build_child_portal_url(data_dir)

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

    # Card 2: Chrome / Edge installation & pinning
    steps_card = make_card(tk, body, padx=16, pady=12)
    steps_card.pack(fill='x', pady=(0, 10))
    tk.Label(steps_card, text='Bước 2–3 · Cài vào Chrome hoặc Microsoft Edge và ghim lên thanh công cụ', font=FONTS['section'],
             fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 6))
    instructions = [
        '1. Mở trình duyệt của con và gõ vào thanh địa chỉ: chrome://extensions (Chrome) hoặc edge://extensions (Microsoft Edge).',
        '2. Bật công tắc "Chế độ dành cho nhà phát triển" (Developer mode) ở góc trên/trái.',
        '3. Nhấn "Tải tiện ích đã giải nén" (Load unpacked) rồi dán hoặc chọn thư mục tiện ích ở Bước 1.',
        '4. Nhấn biểu tượng mảnh ghép (Extensions) trên thanh công cụ trình duyệt và nhấn biểu tượng Ghim (Pin) cạnh "OpenGuard Kids" để luôn nhìn thấy trạng thái.',
    ]
    for line in instructions:
        tk.Label(steps_card, text=line, font=FONTS['body'], fg=COLORS['text_primary'],
                 bg=COLORS['surface'], wraplength=650, justify='left').pack(anchor='w', pady=2)

    # Card 3: Connect to Góc của con & verify status
    conn_card = make_card(tk, body, padx=16, pady=12)
    conn_card.pack(fill='x', pady=(0, 10))
    tk.Label(conn_card, text='Bước 4–5 · Kết nối với Góc của con & Kiểm tra trạng thái', font=FONTS['section'],
             fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 6))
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
            'Để bảo vệ an toàn, mã xác thực tiện ích chỉ lưu trong bộ nhớ phiên trình duyệt (tối đa 12 giờ) và không lưu lâu dài trên ổ đĩa. '
            'Khi mở lại trình duyệt, biểu tượng sẽ hiện "Chưa kết nối": hãy nhấn biểu tượng tiện ích → nhấn "Mở Góc của con để kết nối lại" rồi nhập mã PIN.\n'
            'Lưu ý: Bộ lọc DNS (127.0.0.1:53) và đếm thời gian sử dụng ở mức hệ thống vẫn luôn bảo vệ độc lập kể cả khi tiện ích chưa kết nối.'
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
