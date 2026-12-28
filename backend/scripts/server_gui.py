"""Conventional 5-step Graphical Server Setup Wizard for OpenGuard Kids.

Eliminates manual Python, venv, CLI password, and TLS setup for non-technical
parents while preserving existing data/credentials on re-run and maintaining
every security invariant:
  1. Welcome & environment/port/network pre-flight verification.
  2. Parent administrator account initialization (preserved if existing).
  3. LAN interface selection & explicit least-privileged Private firewall option.
  4. Local HTTPS/TLS 1.2+ certificate & household public trust verification.
  5. Managed server startup, real TLS readiness verification & handoff to Tray.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

from agent.startup_diagnostics import sanitize_diagnostic_text
from backend.scripts.server_preflight import (
    check_server_cert_trusted_windows,
    configure_windows_firewall_rule,
    install_server_cert_current_user_windows,
    read_cert_fingerprints,
    run_server_preflight,
)
from backend.scripts.server_tray import (
    ManagedServerProcess,
    format_safety_code,
    launch_server_tray,
)
from backend.scripts.setup_server import (
    default_state_dir,
    ensure_household_server,
    inspect_server_state,
)


def launch_server_wizard(
    *,
    state_dir: Path | None = None,
    port: int = 8008,
    initial_step: int = 1,
    preview_mode: bool = False,
) -> int:
    """Launch the 5-step OpenGuard Kids Graphical Server Setup Wizard."""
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
    from tkinter import messagebox, ttk

    target_dir = Path(state_dir).resolve() if state_dir is not None else default_state_dir()
    state = {
        'step': max(1, min(5, int(initial_step))),
        'busy': False,
        'install_state': inspect_server_state(target_dir),
        'preflight': None,
        'provisioned_info': None,
        'selected_lan_ip': '',
        'server_manager': None,
        'server_started': False,
        'startup_msg': '',
        'handoff_to_tray': False,
        'show_pw': False,
    }

    root = tk.Tk()
    root.title('OpenGuard Kids Server — Thiết lập máy chủ gia đình')
    root.geometry('800x660')
    root.minsize(700, 560)
    root.configure(bg=COLORS['canvas'])
    apply_brand_icon(tk, root)
    configure_ttk_styles(root)

    port_var = tk.StringVar(value=str(int(port)))
    pw_var = tk.StringVar(value='')
    pw_confirm_var = tk.StringVar(value='')
    firewall_consent_var = tk.BooleanVar(value=False)
    lan_choice_var = tk.StringVar(value='')
    step_feedback_var = tk.StringVar(value='')

    def safe_after(fn) -> None:
        try:
            root.after(0, fn)
        except Exception:
            pass

    # --- Brand Header ---
    header = tk.Frame(root, bg=COLORS['surface'], padx=22, pady=12)
    header.pack(fill='x')
    draw_brand_shield(tk, header, size=32, bg=COLORS['surface']).pack(side='left', padx=(0, 12))
    head_text = tk.Frame(header, bg=COLORS['surface'])
    head_text.pack(side='left')
    tk.Label(head_text, text='OpenGuard Kids Server', font=FONTS['title'],
             fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w')
    tk.Label(head_text, text='Trình thiết lập máy chủ gia đình (5 bước · không cần cài Python hay dòng lệnh)',
             font=FONTS['caption'], fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(anchor='w')

    # --- 5-Step Progress Indicator ---
    stepper = tk.Frame(root, bg=COLORS['subtle'], padx=22, pady=9)
    stepper.pack(fill='x')
    tk.Frame(root, bg=COLORS['border'], height=1).pack(fill='x')

    STEPS = [
        (1, '1. Kiểm tra'),
        (2, '2. Tài khoản'),
        (3, '3. Mạng LAN'),
        (4, '4. Chứng chỉ'),
        (5, '5. Khởi chạy'),
    ]
    step_labels: dict[int, tk.Label] = {}
    for idx, text in STEPS:
        lbl = tk.Label(stepper, text=text, font=FONTS['caption'], padx=8, pady=5, bd=1, relief='solid')
        lbl.pack(side='left', expand=True, fill='x', padx=(0 if idx == 1 else 5, 0))
        step_labels[idx] = lbl

    def update_stepper() -> None:
        cur = state['step']
        for idx, lbl in step_labels.items():
            title = STEPS[idx - 1][1]
            if idx < cur:
                lbl.configure(text=f'✓ {title}', bg=COLORS['success_soft'], fg=COLORS['success_ink'], font=FONTS['caption'])
            elif idx == cur:
                lbl.configure(text=title, bg=COLORS['primary'], fg=COLORS['on_primary'], font=FONTS['body_bold'])
            else:
                lbl.configure(text=title, bg=COLORS['surface'], fg=COLORS['text_muted'], font=FONTS['caption'])

    # --- Scrollable Center Content ---
    outer = tk.Frame(root, bg=COLORS['canvas'])
    outer.pack(fill='both', expand=True)
    canvas = tk.Canvas(outer, bg=COLORS['canvas'], highlightthickness=0, bd=0)
    scrollbar = ttk.Scrollbar(outer, orient='vertical', command=canvas.yview, style='OGK.Vertical.TScrollbar')
    body = tk.Frame(canvas, bg=COLORS['canvas'], padx=22, pady=16)
    body_win = canvas.create_window((0, 0), window=body, anchor='nw')
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.pack(side='left', fill='both', expand=True)
    scrollbar.pack(side='right', fill='y')
    body.bind('<Configure>', lambda _e: canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>', lambda e: canvas.itemconfigure(body_win, width=e.width))

    # --- Fixed Bottom Footer ---
    tk.Frame(root, bg=COLORS['border'], height=1).pack(fill='x')
    footer = tk.Frame(root, bg=COLORS['surface'], padx=22, pady=12)
    footer.pack(fill='x')

    def on_cancel() -> None:
        if state['server_started'] and state['server_manager'] is not None:
            # Close wizard without killing a running server: hand off cleanly to Tray
            state['handoff_to_tray'] = True
            root.destroy()
            return
        root.destroy()

    cancel_btn = make_button(tk, footer, 'Đóng', on_cancel, variant='outline', padx=16, pady=7)
    cancel_btn.pack(side='left')
    next_btn = make_button(tk, footer, 'Tiếp tục →', lambda: None, variant='primary', padx=18, pady=7)
    next_btn.pack(side='right')
    back_btn = make_button(tk, footer, '← Quay lại', lambda: None, variant='outline', padx=16, pady=7)
    back_btn.pack(side='right', padx=(0, 8))

    def current_port() -> int:
        try:
            val = int(port_var.get().strip())
            if 1 <= val <= 65535:
                return val
        except ValueError:
            pass
        return 8008

    def refresh_preflight() -> None:
        state['install_state'] = inspect_server_state(target_dir)
        pre = run_server_preflight(state_dir=target_dir, port=current_port())
        state['preflight'] = pre
        lan_ips = [a.ip for a in pre.adapters if not a.is_loopback]
        if lan_ips and lan_choice_var.get() not in lan_ips:
            lan_choice_var.set(lan_ips[0])
        elif not lan_ips:
            lan_choice_var.set('127.0.0.1')

    # --- Step 1: Welcome & Environment Verification ---
    def render_step_1() -> None:
        if state['preflight'] is None:
            refresh_preflight()
        inst = state['install_state']
        pre = state['preflight']

        if inst['state'] == 'corrupt_missing_secrets':
            err_card = make_card(tk, body, padx=16, pady=14)
            err_card.pack(fill='x', pady=(0, 12))
            tk.Label(err_card, text='Phát hiện cấu hình không nhất quán (bảo vệ dữ liệu)', font=FONTS['section'],
                     fg=COLORS['danger_ink'], bg=COLORS['surface']).pack(anchor='w')
            tk.Label(err_card, text=inst['message'], font=FONTS['body'], fg=COLORS['text_secondary'],
                     bg=COLORS['surface'], wraplength=680, justify='left').pack(anchor='w', pady=(4, 0))
        elif inst['state'] == 'ready':
            ok_card = make_card(tk, body, padx=16, pady=14)
            ok_card.pack(fill='x', pady=(0, 12))
            tk.Label(ok_card, text='Đã phát hiện máy chủ OpenGuard Kids sẵn có', font=FONTS['section'],
                     fg=COLORS['success_ink'], bg=COLORS['surface']).pack(anchor='w')
            tk.Label(
                ok_card,
                text=f'Dữ liệu hộ gia đình, tài khoản phụ huynh và chứng chỉ hiện có tại {target_dir} sẽ được giữ nguyên hoàn toàn.',
                font=FONTS['body'], fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=680, justify='left',
            ).pack(anchor='w', pady=(4, 8))
            make_button(
                tk, ok_card, 'Khởi động máy chủ ngay (giữ nguyên cấu hình) →',
                lambda: (state.__setitem__('step', 4), provision_and_render_step_4()),
                variant='primary', padx=14, pady=7,
            ).pack(anchor='w')
        elif inst['state'] in {'incomplete_db', 'incomplete_tls'}:
            rec_card = make_card(tk, body, padx=16, pady=12)
            rec_card.pack(fill='x', pady=(0, 12))
            tk.Label(rec_card, text='Tiếp tục thiết lập lần đầu đang dang dở', font=FONTS['section'],
                     fg=COLORS['amber_ink'], bg=COLORS['surface']).pack(anchor='w')
            tk.Label(
                rec_card,
                text='Phát hiện lần thiết lập trước chưa hoàn tất. Trình thiết lập sẽ tiếp tục từ bước còn thiếu mà không xóa khóa bảo mật đã tạo.',
                font=FONTS['body'], fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=680, justify='left',
            ).pack(anchor='w', pady=(4, 0))

        # Environment check card
        env_card = make_card(tk, body, padx=16, pady=14)
        env_card.pack(fill='x', pady=(0, 12))
        top = tk.Frame(env_card, bg=COLORS['surface'])
        top.pack(fill='x', pady=(0, 8))
        tk.Label(top, text='Kiểm tra môi trường trước khi thiết lập', font=FONTS['section'],
                 fg=COLORS['text_primary'], bg=COLORS['surface']).pack(side='left')
        make_button(tk, top, 'Kiểm tra lại', lambda: (refresh_preflight(), render_step()),
                    variant='outline', padx=10, pady=4).pack(side='right')

        checks = [
            ('Cổng HTTPS mặc định', 'success' if pre.port_check.available else 'danger', pre.port_check.detail),
            ('Thư mục dữ liệu bảo vệ', 'success' if pre.state_dir_writable else 'danger', str(target_dir)),
            (
                'Kết nối mạng LAN gia đình',
                'warning' if pre.loopback_only else 'success',
                'Chỉ có localhost (127.0.0.1)' if pre.loopback_only else ', '.join(f'{a.name} ({a.ip})' for a in pre.adapters if not a.is_loopback),
            ),
            (
                'Dò tìm LAN tự động (UDP 8890)',
                'success' if pre.discovery_port_available else 'warning',
                'Sẵn sàng (chỉ gửi địa chỉ, không tự tin cậy)' if pre.discovery_port_available else 'Đang bận (máy con vẫn nhập URL thủ công được)',
            ),
        ]
        for label, tone, detail in checks:
            r = tk.Frame(env_card, bg=COLORS['surface'], pady=4)
            r.pack(fill='x')
            tk.Label(r, text=f'{label}: {detail}', font=FONTS['body'], fg=COLORS['text_primary'],
                     bg=COLORS['surface'], wraplength=560, justify='left').pack(side='left')
            pill_lbl = 'Đạt' if tone == 'success' else ('Lưu ý' if tone == 'warning' else 'Xung đột')
            StatusPill(tk, r, pill_lbl, tone=tone).pack(side='right')

        if not pre.port_check.available and pre.port_check.suggested_port:
            alt_row = tk.Frame(env_card, bg=COLORS['amber_soft'], padx=10, pady=8)
            alt_row.pack(fill='x', pady=(8, 0))
            tk.Label(
                alt_row,
                text=f'Cổng {pre.port_check.port} đang bận. Bạn có thể chuyển sang cổng an toàn {pre.port_check.suggested_port} (không tắt tiến trình khác):',
                font=FONTS['caption'], fg=COLORS['amber_ink'], bg=COLORS['amber_soft'], wraplength=500, justify='left',
            ).pack(side='left')
            make_button(
                tk, alt_row, f'Dùng cổng {pre.port_check.suggested_port}',
                lambda p=pre.port_check.suggested_port: (port_var.set(str(p)), refresh_preflight(), render_step()),
                variant='primary', padx=10, pady=4,
            ).pack(side='right')

        back_btn.pack_forget()
        can_proceed = pre.state_dir_writable and pre.port_check.available and inst['state'] != 'corrupt_missing_secrets'
        next_btn.configure(text='Tiếp tục →', command=lambda: (state.__setitem__('step', 2), render_step()))
        set_button_enabled(next_btn, can_proceed)

    # --- Step 2: Parent Account Initialization ---
    def render_step_2() -> None:
        inst = state['install_state']
        card = make_card(tk, body, padx=18, pady=16)
        card.pack(fill='x')

        if inst['state'] in {'ready', 'incomplete_tls'}:
            tk.Label(card, text='Tài khoản Phụ huynh đã được khởi tạo', font=FONTS['section'],
                     fg=COLORS['success_ink'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 6))
            tk.Label(
                card,
                text='Tài khoản quản trị (tên đăng nhập: parent) đã tồn tại trong cơ sở dữ liệu bảo vệ và sẽ được giữ nguyên không thay đổi.',
                font=FONTS['body'], fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=660, justify='left',
            ).pack(anchor='w')
        else:
            tk.Label(card, text='Tạo mật khẩu cho tài khoản Phụ huynh', font=FONTS['section'],
                     fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 6))
            tk.Label(
                card,
                text='Tên đăng nhập mặc định là "parent". Mật khẩu bắt buộc tối thiểu 10 ký tự và chỉ dùng để quản lý Bảng điều khiển Phụ huynh.',
                font=FONTS['body'], fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=660, justify='left',
            ).pack(anchor='w', pady=(0, 12))

            for lbl_txt, var in (('Mật khẩu phụ huynh (>= 10 ký tự):', pw_var), ('Xác nhận lại mật khẩu:', pw_confirm_var)):
                row = tk.Frame(card, bg=COLORS['surface'])
                row.pack(fill='x', pady=5)
                tk.Label(row, text=lbl_txt, width=30, anchor='w', font=FONTS['body_bold'],
                         fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(side='left')
                tk.Entry(
                    row, textvariable=var, show='' if state['show_pw'] else '*',
                    font=FONTS['body'], bg=COLORS['subtle'], fg=COLORS['text_primary'],
                    relief='flat', highlightthickness=1, highlightbackground=COLORS['border_strong'],
                ).pack(side='left', fill='x', expand=True, ipady=6)

            make_button(
                tk, card,
                'Ẩn mật khẩu' if state['show_pw'] else 'Hiện mật khẩu',
                lambda: (state.__setitem__('show_pw', not state['show_pw']), render_step()),
                variant='outline', padx=10, pady=4,
            ).pack(anchor='w', pady=(6, 0))

            if step_feedback_var.get():
                tk.Label(card, textvariable=step_feedback_var, font=FONTS['body_bold'],
                         fg=COLORS['danger_ink'], bg=COLORS['surface'], wraplength=660, justify='left').pack(anchor='w', pady=(8, 0))

        def go_step_3() -> None:
            if inst['state'] not in {'ready', 'incomplete_tls'}:
                p1, p2 = pw_var.get(), pw_confirm_var.get()
                if len(p1) < 10:
                    step_feedback_var.set('Mật khẩu phụ huynh phải có ít nhất 10 ký tự.')
                    render_step()
                    return
                if p1 != p2:
                    step_feedback_var.set('Mật khẩu xác nhận không khớp. Vui lòng nhập lại.')
                    render_step()
                    return
            step_feedback_var.set('')
            state['step'] = 3
            render_step()

        back_btn.pack(side='right', padx=(0, 8))
        back_btn.configure(command=lambda: (state.__setitem__('step', 1), render_step()))
        next_btn.configure(text='Tiếp tục →', command=go_step_3)
        set_button_enabled(next_btn, True)

    # --- Step 3: LAN Configuration & Explicit Private Firewall ---
    def render_step_3() -> None:
        if state['preflight'] is None:
            refresh_preflight()
        pre = state['preflight']
        lan_adapters = [a for a in pre.adapters if not a.is_loopback]

        net_card = make_card(tk, body, padx=18, pady=16)
        net_card.pack(fill='x', pady=(0, 12))
        tk.Label(net_card, text='Chọn địa chỉ mạng gia đình (LAN)', font=FONTS['section'],
                 fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 6))

        if not lan_adapters:
            tk.Label(
                net_card,
                text='Hiện máy tính chưa kết nối Wi-Fi hoặc dây mạng LAN (chỉ có 127.0.0.1). Bạn vẫn có thể tiếp tục thiết lập cục bộ, nhưng hãy kết nối mạng gia đình trước khi ghép đôi máy con.',
                font=FONTS['body'], fg=COLORS['amber_ink'], bg=COLORS['surface'], wraplength=660, justify='left',
            ).pack(anchor='w')
        else:
            tk.Label(
                net_card,
                text='Các máy tính của con trong cùng Wi-Fi/LAN gia đình sẽ kết nối tới địa chỉ HTTPS dưới đây:',
                font=FONTS['body'], fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=660, justify='left',
            ).pack(anchor='w', pady=(0, 8))
            for adapter in lan_adapters:
                tk.Radiobutton(
                    net_card,
                    text=f'{adapter.name}  —  https://{adapter.ip}:{current_port()}/parent/',
                    variable=lan_choice_var,
                    value=adapter.ip,
                    font=FONTS['body_bold'],
                    fg=COLORS['text_primary'],
                    bg=COLORS['surface'],
                    activebackground=COLORS['surface'],
                    selectcolor=COLORS['surface'],
                    anchor='w',
                ).pack(fill='x', pady=2)

        # Firewall card (explicit, Private profile only on Windows)
        fw_card = make_card(tk, body, padx=18, pady=14)
        fw_card.pack(fill='x')
        tk.Label(fw_card, text='Tường lửa & Cổng kết nối LAN', font=FONTS['section'],
                 fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 6))

        if os.name == 'nt':
            fw_status = pre.firewall_status
            if fw_status == 'allowed':
                tk.Label(fw_card, text=f'✓ Tường lửa Windows đã cho phép cổng TCP {current_port()} trên mạng Private (Gia đình).',
                         font=FONTS['body_bold'], fg=COLORS['success_ink'], bg=COLORS['surface']).pack(anchor='w')
            else:
                tk.Checkbutton(
                    fw_card,
                    text=f'Cho phép máy con trong mạng Private (Gia đình) kết nối tới cổng TCP {current_port()} qua Windows Firewall (không mở trên mạng công cộng Public)',
                    variable=firewall_consent_var,
                    font=FONTS['body'],
                    fg=COLORS['text_primary'],
                    bg=COLORS['surface'],
                    activebackground=COLORS['surface'],
                    selectcolor=COLORS['surface'],
                    wraplength=650,
                    justify='left',
                    anchor='w',
                ).pack(fill='x')
        else:
            tk.Label(
                fw_card,
                text=f'Đang chạy trên {sys.platform}. Nếu hệ thống có bật tường lửa, hãy cho phép kết nối LAN nội bộ tới cổng TCP {current_port()}.',
                font=FONTS['body'], fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=660, justify='left',
            ).pack(anchor='w')

        def go_step_4() -> None:
            if os.name == 'nt' and firewall_consent_var.get():
                try:
                    configure_windows_firewall_rule(current_port(), explicit_consent=True)
                except Exception as exc:
                    messagebox.showwarning(
                        'Chưa mở được tường lửa tự động',
                        f'{exc}\n\nBạn vẫn có thể tiếp tục thiết lập và mở cổng TCP {current_port()} (mạng Private) trong Windows Defender Firewall sau.',
                    )
            state['selected_lan_ip'] = lan_choice_var.get() or '127.0.0.1'
            state['step'] = 4
            provision_and_render_step_4()

        back_btn.pack(side='right', padx=(0, 8))
        back_btn.configure(command=lambda: (state.__setitem__('step', 2), render_step()))
        next_btn.configure(text='Tạo chứng chỉ & Tiếp tục →', command=go_step_4)
        set_button_enabled(next_btn, True)

    # --- Step 4: Local HTTPS & Household Trust ---
    def provision_and_render_step_4() -> None:
        if preview_mode and state['provisioned_info'] is None:
            render_step()
            return
        state['busy'] = True
        render_step()

        selected_ip = state['selected_lan_ip'] or lan_choice_var.get()
        hosts = ['localhost', '127.0.0.1']
        if selected_ip and selected_ip not in hosts:
            hosts.append(selected_ip)
        for a in (state['preflight'].adapters if state['preflight'] else ()):
            if not a.is_loopback and a.ip not in hosts:
                hosts.append(a.ip)
        pw_snapshot = pw_var.get()
        port_snapshot = current_port()

        def worker():
            try:
                info = ensure_household_server(
                    state_dir=target_dir,
                    hosts=hosts,
                    port=port_snapshot,
                    password_provider=lambda: pw_snapshot,
                )
                def ok():
                    pw_var.set('')
                    pw_confirm_var.set('')
                    state['busy'] = False
                    state['provisioned_info'] = info
                    state['install_state'] = inspect_server_state(target_dir)
                    render_step()
                safe_after(ok)
            except Exception as exc:
                msg = sanitize_diagnostic_text(str(exc))
                def fail():
                    state['busy'] = False
                    messagebox.showerror('Thiết lập máy chủ thất bại', msg)
                    state['step'] = 2
                    render_step()
                safe_after(fail)

        threading.Thread(target=worker, daemon=True).start()

    def render_step_4() -> None:
        info = state['provisioned_info']
        card = make_card(tk, body, padx=18, pady=16)
        card.pack(fill='x', pady=(0, 12))

        if state['busy']:
            tk.Label(card, text='Đang khởi tạo khóa bảo vệ và chứng chỉ HTTPS/TLS 1.2+…',
                     font=FONTS['section'], fg=COLORS['primary'], bg=COLORS['surface']).pack(anchor='w')
            set_button_enabled(next_btn, False)
            set_button_enabled(back_btn, False)
            return

        if info is None:
            tk.Label(card, text='Chứng chỉ HTTPS gia đình (chế độ xem trước)', font=FONTS['section'],
                     fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w')
            tk.Label(card, text='Hệ thống sẽ tạo cặp khóa riêng tách biệt ngoài mã nguồn và xuất thư mục public-trust chỉ chứa chứng chỉ công khai.',
                     font=FONTS['body'], fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=660, justify='left').pack(anchor='w', pady=(4, 0))
        else:
            tk.Label(card, text='Chứng chỉ HTTPS gia đình đã sẵn sàng', font=FONTS['section'],
                     fg=COLORS['success_ink'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 6))
            tk.Label(
                card,
                text=(
                    'Chứng chỉ riêng của gia đình giúp mã hóa kết nối HTTPS trong mạng nội bộ và ngăn máy lạ giả mạo máy chủ. '
                    'Khi cài đặt máy tính của con, bạn sẽ đối chiếu Mã đối chiếu nhanh và vân tay SHA-256 bên dưới.'
                ),
                font=FONTS['body'], fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=660, justify='left',
            ).pack(anchor='w', pady=(0, 10))

            sc = format_safety_code(info['certificate_sha256'])
            fps = read_cert_fingerprints(Path(info['cert_path']))
            sc_box = tk.Frame(card, bg=COLORS['primary_soft'], padx=14, pady=10,
                              highlightthickness=1, highlightbackground=COLORS['primary_outline'])
            sc_box.pack(fill='x', pady=(0, 10))
            tk.Label(sc_box, text='MÃ ĐỐI CHIẾU NHANH (16 KÝ TỰ ĐẦU — DÙNG KÈM VÂN TAY ĐẦY ĐỦ)',
                     font=FONTS['caption'], fg=COLORS['text_secondary'], bg=COLORS['primary_soft']).pack(anchor='w')
            tk.Label(sc_box, text=sc, font=('Courier', 15, 'bold'),
                     fg=COLORS['primary'], bg=COLORS['primary_soft']).pack(anchor='w')

            fp_box = tk.Frame(card, bg=COLORS['subtle'], padx=12, pady=10,
                              highlightthickness=1, highlightbackground=COLORS['border_subtle'])
            fp_box.pack(fill='x', pady=(0, 10))
            fp_head = tk.Frame(fp_box, bg=COLORS['subtle'])
            fp_head.pack(fill='x')
            tk.Label(fp_head, text='Vân tay chứng chỉ TLS đầy đủ (SHA-256):', font=FONTS['caption'],
                     fg=COLORS['text_secondary'], bg=COLORS['subtle']).pack(side='left')

            def copy_server_fp() -> None:
                root.clipboard_clear()
                root.clipboard_append(info['certificate_fingerprint'])
                messagebox.showinfo('Đã sao chép', 'Đã sao chép vân tay chứng chỉ SHA-256 đầy đủ.')

            make_button(tk, fp_head, 'Sao chép SHA-256', copy_server_fp, variant='outline', padx=8, pady=2).pack(side='right')
            tk.Label(fp_box, text=info['certificate_fingerprint'], font=FONTS['mono'],
                     fg=COLORS['text_primary'], bg=COLORS['subtle'], wraplength=640, justify='left').pack(anchor='w', pady=(4, 4))
            if fps['sha1_grouped']:
                tk.Label(
                    fp_box,
                    text=f'Mã Windows Thumbprint (SHA-1 hiển thị trong hộp thoại bảo mật Windows): {fps["sha1_grouped"]}',
                    font=FONTS['caption'], fg=COLORS['text_secondary'], bg=COLORS['subtle'], wraplength=640, justify='left',
                ).pack(anchor='w', pady=(0, 4))
            tk.Label(fp_box, text=f'Thư mục gói tin cậy công khai: {info["public_trust_dir"]}', font=FONTS['caption'],
                     fg=COLORS['text_muted'], bg=COLORS['subtle'], wraplength=640, justify='left').pack(anchor='w')

            if info.get('san_mismatch'):
                warn_box = tk.Frame(card, bg=COLORS['amber_soft'], padx=12, pady=8)
                warn_box.pack(fill='x', pady=(0, 8))
                tk.Label(
                    warn_box,
                    text=f'Cảnh báo đổi IP LAN: IP hiện tại ({", ".join(info["san_mismatch"])}) khác chứng chỉ ({", ".join(info["san_hosts"])}). Hãy cố định IP trên router DHCP hoặc xoay vòng chứng chỉ theo docs/auth-and-trust.md.',
                    font=FONTS['caption'], fg=COLORS['amber_ink'], bg=COLORS['amber_soft'], wraplength=640, justify='left',
                ).pack(anchor='w')

            if os.name == 'nt':
                cert_trust_status = check_server_cert_trusted_windows(Path(info['cert_path']))
                trust_box = tk.Frame(card, bg=COLORS['subtle'], padx=12, pady=10,
                                     highlightthickness=1, highlightbackground=COLORS['border_subtle'])
                trust_box.pack(fill='x', pady=(0, 6))
                if cert_trust_status == 'trusted':
                    tk.Label(
                        trust_box,
                        text='✓ Trình duyệt trên máy tính này đã tin cậy chứng chỉ HTTPS gia đình (CurrentUser\\Root).',
                        font=FONTS['body_bold'], fg=COLORS['success_ink'], bg=COLORS['subtle'],
                        wraplength=630, justify='left',
                    ).pack(anchor='w')
                else:
                    tk.Label(
                        trust_box,
                        text='Tin cậy HTTPS cho Microsoft Edge / Chrome trên máy tính này (khuyến nghị):',
                        font=FONTS['body_bold'], fg=COLORS['text_primary'], bg=COLORS['subtle'],
                        wraplength=630, justify='left',
                    ).pack(anchor='w', pady=(0, 4))
                    tk.Label(
                        trust_box,
                        text='Chưa cài chứng chỉ vào CurrentUser\\Root — nếu bỏ qua, trình duyệt sẽ hiện cảnh báo "Not secure". Nhấn nút bên dưới rồi chọn "Yes" trên hộp thoại Security Warning của Windows.',
                        font=FONTS['caption'], fg=COLORS['text_secondary'], bg=COLORS['subtle'],
                        wraplength=630, justify='left',
                    ).pack(anchor='w', pady=(0, 8))

                    trust_busy = {'active': False}

                    def trust_for_parent_browser() -> None:
                        if trust_busy['active']:
                            return
                        sha1_line = (
                            f'\n• Mã Thumbprint (SHA-1) trên hộp thoại Windows: {fps["sha1_grouped"]}'
                            if fps['sha1_grouped'] else ''
                        )
                        if not messagebox.askyesno(
                            'Tin cậy chứng chỉ trên trình duyệt máy này?',
                            f'Thêm chứng chỉ gia đình (OpenGuard Kids Family Server) vào kho chứng chỉ người dùng hiện tại (CurrentUser\\Root) để Edge/Chrome tin cậy HTTPS?\n\n'
                            f'• Vân tay SHA-256: {info["certificate_fingerprint"][:23]}…{sha1_line}\n\n'
                            'Lưu ý: Windows hiển thị mã SHA-1 còn OpenGuard Kids hiển thị SHA-256 của cùng một chứng chỉ. '
                            'Sau khi nhấn Yes ở đây, hãy nhấn "Yes" (Có) trên hộp thoại Security Warning của Windows.',
                        ):
                            return
                        trust_busy['active'] = True
                        set_button_enabled(trust_btn, False)

                        def _trust_worker() -> None:
                            try:
                                install_server_cert_current_user_windows(Path(info['cert_path']), explicit_consent=True)
                                def _ok() -> None:
                                    trust_busy['active'] = False
                                    messagebox.showinfo(
                                        'Đã tin cậy chứng chỉ HTTPS',
                                        'Đã thêm và xác minh chứng chỉ gia đình trong CurrentUser\\Root.\n\n'
                                        'Lưu ý: Nếu Microsoft Edge hoặc Chrome đang mở sẵn, hãy đóng toàn bộ cửa sổ trình duyệt rồi mở lại để thấy biểu tượng khóa bảo mật HTTPS.',
                                    )
                                    render_step()
                                safe_after(_ok)
                            except Exception as exc:
                                err_msg = sanitize_diagnostic_text(str(exc))
                                def _fail() -> None:
                                    trust_busy['active'] = False
                                    set_button_enabled(trust_btn, True)
                                    messagebox.showerror('Chưa tin cậy được chứng chỉ', err_msg)
                                safe_after(_fail)

                        threading.Thread(target=_trust_worker, daemon=True).start()

                    trust_btn = make_button(
                        tk, trust_box, 'Tin cậy chứng chỉ HTTPS cho trình duyệt máy này',
                        trust_for_parent_browser, variant='soft', padx=12, pady=6,
                    )
                    trust_btn.pack(anchor='w')

        back_btn.pack(side='right', padx=(0, 8))
        back_btn.configure(command=lambda: (state.__setitem__('step', 3), render_step()))
        set_button_enabled(back_btn, True)
        next_btn.configure(text='Khởi động máy chủ →', command=start_server_and_go_step_5)
        set_button_enabled(next_btn, True)

    # --- Step 5: Startup & Completion Verification ---
    def start_server_and_go_step_5() -> None:
        state['step'] = 5
        if preview_mode:
            state['startup_msg'] = 'Chế độ xem trước — sẵn sàng khởi động máy chủ HTTPS và chuyển sang Khay hệ thống.'
            render_step()
            return
        state['busy'] = True
        state['startup_msg'] = 'Đang khởi động máy chủ HTTPS/TLS 1.2+ và kiểm tra phản hồi thực tế…'
        render_step()

        mgr = ManagedServerProcess(state_dir=target_dir, port=current_port())
        state['server_manager'] = mgr
        info = state['provisioned_info']

        def worker():
            ok, msg = mgr.start(info=info, wait_ready_seconds=15.0)
            def done():
                state['busy'] = False
                state['server_started'] = ok
                state['startup_msg'] = msg
                render_step()
            safe_after(done)

        threading.Thread(target=worker, daemon=True).start()

    def render_step_5() -> None:
        info = state['provisioned_info'] or {}
        lan_ip = info.get('lan_ip') or lan_choice_var.get() or '127.0.0.1'
        p = current_port()

        card = make_card(tk, body, padx=18, pady=16)
        card.pack(fill='x')

        if state['busy']:
            tk.Label(card, text='Đang khởi động & xác minh kết nối HTTPS…', font=FONTS['section'],
                     fg=COLORS['primary'], bg=COLORS['surface']).pack(anchor='w')
            tk.Label(card, text=state['startup_msg'], font=FONTS['body'],
                     fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(anchor='w', pady=(6, 0))
            set_button_enabled(next_btn, False)
            set_button_enabled(back_btn, False)
            return

        ok = state['server_started'] or preview_mode
        top = tk.Frame(card, bg=COLORS['surface'])
        top.pack(fill='x', pady=(0, 8))
        tk.Label(
            top,
            text='Máy chủ gia đình đã sẵn sàng!' if ok else 'Khởi động máy chủ chưa thành công',
            font=FONTS['section'],
            fg=COLORS['success_ink'] if ok else COLORS['danger_ink'],
            bg=COLORS['surface'],
        ).pack(side='left')
        StatusPill(tk, top, 'Đang chạy HTTPS' if ok else 'Lỗi', tone='success' if ok else 'danger').pack(side='right')

        tk.Label(card, text=state['startup_msg'], font=FONTS['body'],
                 fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=660, justify='left').pack(anchor='w', pady=(0, 12))

        if ok:
            urls_box = tk.Frame(card, bg=COLORS['subtle'], padx=12, pady=10,
                                highlightthickness=1, highlightbackground=COLORS['border_subtle'])
            urls_box.pack(fill='x', pady=(0, 12))
            for label, val in (
                ('Bảng điều khiển Phụ huynh (máy này):', f'https://localhost:{p}/parent/'),
                ('Bảng điều khiển Phụ huynh (mạng LAN):', f'https://{lan_ip}:{p}/parent/'),
                ('Trang tải cài đặt trên máy con:', f'https://{lan_ip}:{p}/kids/'),
            ):
                r = tk.Frame(urls_box, bg=COLORS['subtle'])
                r.pack(fill='x', pady=2)
                tk.Label(r, text=label, width=32, anchor='w', font=FONTS['caption'],
                         fg=COLORS['text_secondary'], bg=COLORS['subtle']).pack(side='left')
                tk.Label(r, text=val, font=FONTS['mono'], fg=COLORS['primary'], bg=COLORS['subtle']).pack(side='left')

            act_row = tk.Frame(card, bg=COLORS['surface'])
            act_row.pack(anchor='w')
            make_button(
                tk, act_row, 'Mở Bảng điều khiển Phụ huynh trên trình duyệt',
                lambda: webbrowser.open(f'https://localhost:{p}/parent/'),
                variant='primary', padx=14, pady=8,
            ).pack(side='left', padx=(0, 8))

        back_btn.pack(side='right', padx=(0, 8))
        back_btn.configure(command=lambda: (state.__setitem__('step', 4), render_step()))
        set_button_enabled(back_btn, not ok)

        def finish_to_tray() -> None:
            state['handoff_to_tray'] = True
            root.destroy()

        next_btn.configure(
            text='Chuyển sang Khay hệ thống' if ok else 'Thử khởi động lại',
            command=finish_to_tray if ok else start_server_and_go_step_5,
        )
        set_button_enabled(next_btn, True)

    def render_step() -> None:
        update_stepper()
        for child in body.winfo_children():
            child.destroy()
        cur = state['step']
        if cur == 1:
            render_step_1()
        elif cur == 2:
            render_step_2()
        elif cur == 3:
            render_step_3()
        elif cur == 4:
            render_step_4()
        else:
            render_step_5()
        canvas.yview_moveto(0.0)

    root.protocol('WM_DELETE_WINDOW', on_cancel)
    render_step()
    root.mainloop()

    if state['handoff_to_tray'] and not preview_mode:
        return launch_server_tray(
            state_dir=target_dir,
            port=current_port(),
            manager=state['server_manager'],
            auto_start=True,
        )
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='OpenGuard Kids Graphical Server Setup Wizard.')
    parser.add_argument('--state-dir', type=Path, help='Protected household server state directory')
    parser.add_argument('--port', type=int, default=8008, help='HTTPS port (default: 8008)')
    parser.add_argument('--step', type=int, default=1, choices=(1, 2, 3, 4, 5), help='Initial step (1-5)')
    args = parser.parse_args(argv)
    return launch_server_wizard(state_dir=args.state_dir, port=args.port, initial_step=args.step)


if __name__ == '__main__':
    raise SystemExit(main())
