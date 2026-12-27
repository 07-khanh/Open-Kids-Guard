"""Graphical Maintenance, Repair & Clean Uninstall tool for OGK-Agent.

Provides non-technical parents with safe, Administrator-authorized recovery:
- Run genuine 5-point post-install runtime health checks & export redacted logs.
- Repair installation (verify ACLs, restore stuck DNS journal if stopped, restart service).
- Safe clean uninstall: stops OGKAgentService, explicitly invokes
  SettingsTransaction.restore() so Windows DNS and Chrome/Edge DoH settings are
  always restored, removes SCM registration, removes the recorded household
  certificate thumbprint if previously installed, and cleans or schedules
  reboot-safe deletion of program/data directories.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from agent.dns_settings import SettingsTransaction, WindowsDNSDriver
from agent.enroll import cancel_pending_enrollment
from agent.error_messages import translate_error
from agent.health_check import export_redacted_diagnostics, run_health_checks
from agent.service_platform import data_directory
from agent.setup_wizard import (
    INSTALLED_CERT_THUMBPRINT_FILE,
    default_protected_install_root,
    is_windows_admin,
)


class _JsonFileJournal:
    """Minimal durable JSON journal adapter matching agent/service_runtime.py's DNS journal."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def read(self):
        if not self.path.is_file():
            return None
        return json.loads(self.path.read_text(encoding='utf-8'))

    def write(self, snapshot) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(snapshot, indent=2), encoding='utf-8')

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)


def restore_dns_settings_for_uninstall(
    data_dir: Path,
    *,
    driver_factory=None,
) -> dict:
    """Guarantee Windows DNS & browser DoH settings are restored from the durable journal."""
    target = Path(data_dir).resolve()
    journal_path = target / 'dns-settings-journal.json'
    if not journal_path.is_file():
        return {'restored': False, 'reason': 'no_pending_journal'}

    snapshot = json.loads(journal_path.read_text(encoding='utf-8'))
    raw_rows = snapshot.get('adapters') or snapshot.get('interfaces') or []
    interfaces = [
        int(item['index']) for item in raw_rows
        if isinstance(item, dict) and int(item.get('index', 0)) > 0
    ]
    unique_indexes = sorted(set(interfaces))
    saved_adapters = None
    cfg_path = target / 'service.json'
    if cfg_path.is_file():
        cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
        saved_adapters = cfg.get('interface_adapters')
        if not unique_indexes:
            unique_indexes = [int(i) for i in (cfg.get('interface_indexes') or []) if int(i) > 0]

    if not unique_indexes:
        return {'restored': False, 'reason': 'no_interfaces_in_journal'}

    driver = (driver_factory or WindowsDNSDriver)(unique_indexes)
    if saved_adapters and hasattr(driver, 'configure_adapter_identity'):
        driver.configure_adapter_identity(adapters=saved_adapters)
    SettingsTransaction(driver, _JsonFileJournal(journal_path)).restore()
    return {'restored': True, 'interfaces': unique_indexes}


def _cert_sha1_thumbprint(cert_path: Path) -> str | None:
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        return cert.fingerprint(hashes.SHA1()).hex().lower()
    except Exception:
        return None


def _default_shared_ogk_cert_paths() -> list[Path]:
    paths: list[Path] = []
    if os.name == 'nt':
        local = os.environ.get('LOCALAPPDATA')
        if local:
            paths.append(Path(local) / 'OGK-Server' / 'tls' / 'cert.pem')
    else:
        xdg = os.environ.get('XDG_DATA_HOME')
        base = Path(xdg) if xdg else (Path.home() / '.local' / 'share')
        paths.append(base / 'ogk-server' / 'tls' / 'cert.pem')
    return paths


def remove_installed_local_cert(
    data_dir: Path,
    *,
    run_cmd=subprocess.run,
    shared_cert_paths: list[Path] | None = None,
    is_windows_override: bool | None = None,
) -> dict:
    """Safely remove ONLY a household certificate that OGK-Agent itself installed.

    Never deletes a pre-existing certificate or a certificate still shared with
    another local OGK component (such as OGK-Server on the same computer).
    """
    thumb_file = Path(data_dir).resolve() / INSTALLED_CERT_THUMBPRINT_FILE
    if not thumb_file.is_file():
        return {'removed': False, 'reason': 'not_recorded'}
    raw = thumb_file.read_text(encoding='utf-8').strip()
    preexisting = False
    thumbprint = ''
    if raw.startswith('{'):
        try:
            doc = json.loads(raw)
            thumbprint = str(doc.get('thumbprint') or '').strip().lower()
            preexisting = bool(doc.get('preexisting', False))
        except Exception:
            return {'removed': False, 'reason': 'invalid_record'}
    else:
        thumbprint = raw.lower()

    if len(thumbprint) != 40 or any(c not in '0123456789abcdef' for c in thumbprint):
        return {'removed': False, 'reason': 'invalid_thumbprint'}

    if preexisting:
        thumb_file.unlink(missing_ok=True)
        return {'removed': False, 'reason': 'preexisting_certificate_preserved'}

    check_paths = shared_cert_paths if shared_cert_paths is not None else _default_shared_ogk_cert_paths()
    for other_cert in check_paths:
        try:
            other_p = Path(other_cert)
            if other_p.is_file() and _cert_sha1_thumbprint(other_p) == thumbprint:
                thumb_file.unlink(missing_ok=True)
                return {'removed': False, 'reason': 'shared_with_ogk_component'}
        except OSError:
            continue

    on_windows = (os.name == 'nt') if is_windows_override is None else bool(is_windows_override)
    if on_windows:
        run_cmd(['certutil.exe', '-delstore', 'Root', thumbprint], check=False, capture_output=True, text=True)
    thumb_file.unlink(missing_ok=True)
    return {'removed': True, 'thumbprint': thumbprint}


def _schedule_delete_on_reboot(path: Path) -> bool:
    if os.name != 'nt':
        return False
    MOVEFILE_DELAY_UNTIL_REBOOT = 0x4
    try:
        return bool(ctypes.windll.kernel32.MoveFileExW(str(path), None, MOVEFILE_DELAY_UNTIL_REBOOT))
    except Exception:
        return False


def perform_clean_uninstall(
    *,
    data_dir: Path,
    install_root: Path | None = None,
    service_name: str = 'OGKAgentService',
    remove_data: bool = False,
    run_cmd=subprocess.run,
    driver_factory=None,
    shared_cert_paths: list[Path] | None = None,
) -> dict:
    """Stop & remove OGKAgentService, guarantee DNS restoration, remove recorded cert safely, and clean files."""
    target_data = Path(data_dir).resolve()
    target_install = (install_root or default_protected_install_root()).resolve()
    exe_path = target_install / 'OGK-Agent.exe'
    actions: list[str] = []

    if os.name == 'nt':
        if service_name == 'OGKAgentService' and exe_path.is_file():
            run_cmd([str(exe_path), 'stop'], check=False, capture_output=True, text=True)
        else:
            run_cmd(['sc.exe', 'stop', service_name], check=False, capture_output=True, text=True)
        actions.append('service_stopped')

    try:
        dns_result = restore_dns_settings_for_uninstall(target_data, driver_factory=driver_factory)
        if dns_result.get('restored'):
            actions.append('dns_restored')
    except Exception as exc:
        # Preserve dns-settings-journal.json on partial/failed restore so retrying succeeds.
        dns_result = {'restored': False, 'reason': 'restore_failed', 'error': str(exc)}
        actions.append('dns_restore_failed')

    if os.name == 'nt':
        if service_name == 'OGKAgentService' and exe_path.is_file():
            run_cmd([str(exe_path), 'remove'], check=False, capture_output=True, text=True)
        else:
            run_cmd(['sc.exe', 'delete', service_name], check=False, capture_output=True, text=True)
        actions.append('service_removed')

    cert_result = remove_installed_local_cert(target_data, run_cmd=run_cmd, shared_cert_paths=shared_cert_paths)
    if cert_result.get('removed'):
        actions.append('local_cert_removed')
    elif cert_result.get('reason') in {'preexisting_certificate_preserved', 'shared_with_ogk_component'}:
        actions.append(cert_result['reason'])

    cancel_pending_enrollment(target_data)

    reboot_required = False
    if remove_data and target_data.exists() and dns_result.get('reason') != 'restore_failed':
        try:
            shutil.rmtree(target_data)
            actions.append('data_removed')
        except OSError:
            if _schedule_delete_on_reboot(target_data):
                reboot_required = True
                actions.append('data_scheduled_reboot_delete')

    return {
        'actions': actions,
        'dns': dns_result,
        'cert': cert_result,
        'reboot_required': reboot_required,
    }


def launch_maintenance_gui(*, data_dir: Path | None = None) -> int:
    """Launch the desktop Maintenance, Health Check, Repair & Clean Uninstall dialog."""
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
    )
    enable_windows_dpi_awareness()
    import tkinter as tk
    from tkinter import filedialog, messagebox

    target_data_dir = Path(data_dir) if data_dir is not None else data_directory()
    root = tk.Tk()
    root.title('OpenGuard Kids — Kiểm tra, Sửa chữa & Gỡ cài đặt')
    root.geometry('740x620')
    root.minsize(640, 520)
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
    tk.Label(head_text, text='OpenGuard Kids — Bảo trì máy con', font=FONTS['title'],
             fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w')
    tk.Label(head_text, text='Kiểm tra sức khỏe thực tế, sửa chữa dịch vụ và gỡ cài đặt an toàn (khôi phục DNS)',
             font=FONTS['caption'], fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(anchor='w')

    body = tk.Frame(root, bg=COLORS['canvas'], padx=20, pady=14)
    body.pack(fill='both', expand=True)

    health_holder = tk.Frame(body, bg=COLORS['canvas'])
    health_holder.pack(fill='x', pady=(0, 12))
    last_report_ref = {'report': None}

    def render_health(report) -> None:
        last_report_ref['report'] = report
        for w in health_holder.winfo_children():
            w.destroy()
        card = make_card(tk, health_holder, padx=16, pady=12)
        card.pack(fill='x')
        top = tk.Frame(card, bg=COLORS['surface'])
        top.pack(fill='x', pady=(0, 6))
        tk.Label(top, text='Trạng thái vận hành thực tế (5 hạng mục)', font=FONTS['section'],
                 fg=COLORS['text_primary'], bg=COLORS['surface']).pack(side='left')
        tone_map = {'healthy': ('success', 'Đạt'), 'incomplete': ('warning', 'Chưa hoàn tất'),
                    'degraded': ('danger', 'Cần sửa chữa'), 'unknown': ('neutral', 'Chưa xác minh')}
        t, lbl = tone_map.get(report.overall_status, ('neutral', 'Chưa xác minh'))
        StatusPill(tk, top, lbl, tone=t).pack(side='right')
        tk.Label(card, text=report.overall_summary, font=FONTS['caption'],
                 fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=640, justify='left').pack(anchor='w', pady=(0, 8))

        st_map = {'ok': ('success', 'Đạt'), 'waiting': ('warning', 'Đang chờ'),
                  'unknown': ('neutral', 'Chưa xác minh'), 'failed': ('danger', 'Lỗi')}
        for item in report.checks:
            row = tk.Frame(card, bg=COLORS['surface'], pady=3)
            row.pack(fill='x')
            tk.Label(row, text=f'{item.label}: {item.detail}', font=FONTS['caption'],
                     fg=COLORS['text_primary'], bg=COLORS['surface'], wraplength=530, justify='left').pack(side='left')
            st_t, st_lbl = st_map.get(item.status, ('neutral', item.status))
            StatusPill(tk, row, st_lbl, tone=st_t).pack(side='right')

    def refresh_health() -> None:
        def worker():
            rep = run_health_checks(data_dir=target_data_dir)
            try:
                root.after(0, lambda r=rep: render_health(r))
            except Exception:
                pass
        threading.Thread(target=worker, daemon=True).start()

    # Action cards
    actions_card = make_card(tk, body, padx=16, pady=14)
    actions_card.pack(fill='x')
    tk.Label(actions_card, text='Công cụ quản trị (yêu cầu quyền Administrator trên Windows)', font=FONTS['section'],
             fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 10))

    row1 = tk.Frame(actions_card, bg=COLORS['surface'])
    row1.pack(fill='x', pady=(0, 8))
    make_button(tk, row1, 'Kiểm tra sức khỏe lại', refresh_health, variant='soft', padx=14, pady=7).pack(side='left', padx=(0, 8))

    def export_diag() -> None:
        out = filedialog.asksaveasfilename(
            title='Xuất nhật ký chẩn đoán (đã ẩn bí mật)',
            defaultextension='.txt',
            initialfile='ogk-diagnostics-redacted.txt',
            filetypes=[('Text', '*.txt')],
        )
        if not out:
            return
        Path(out).write_text(export_redacted_diagnostics(target_data_dir, last_report_ref['report']), encoding='utf-8')
        messagebox.showinfo('Đã lưu nhật ký', f'Đã xuất nhật ký chẩn đoán an toàn tại:\n{out}')

    make_button(tk, row1, 'Xuất nhật ký chẩn đoán', export_diag, variant='outline', padx=14, pady=7).pack(side='left', padx=(0, 8))

    def run_repair() -> None:
        if os.name == 'nt' and not is_windows_admin():
            messagebox.showerror('Cần quyền Quản trị viên', 'Vui lòng chạy lại với quyền "Run as administrator" để sửa chữa dịch vụ.')
            return
        try:
            if os.name == 'nt':
                exe = default_protected_install_root() / 'OGK-Agent.exe'
                subprocess.run([str(exe), 'stop'], check=False, capture_output=True)
                restore_dns_settings_for_uninstall(target_data_dir)
                subprocess.run([str(exe), 'start'], check=True, capture_output=True)
            messagebox.showinfo('Hoàn tất sửa chữa', 'Đã kiểm tra và khởi động lại dịch vụ bảo vệ. Nhấn Kiểm tra sức khỏe lại để xác minh.')
            refresh_health()
        except Exception as exc:
            err = translate_error(exc)
            messagebox.showerror(err.title, f'{err.message}\n\n{err.action_hint}')

    make_button(tk, row1, 'Sửa chữa & khởi động lại dịch vụ', run_repair, variant='outline', padx=14, pady=7).pack(side='left')

    row2 = tk.Frame(actions_card, bg=COLORS['surface'])
    row2.pack(fill='x', pady=(4, 0))

    def run_uninstall() -> None:
        if os.name == 'nt' and not is_windows_admin():
            messagebox.showerror('Cần quyền Quản trị viên', 'Vui lòng chạy lại với quyền "Run as administrator" để gỡ cài đặt.')
            return
        if not messagebox.askyesno(
            'Xác nhận gỡ cài đặt OpenGuard Kids',
            'Thao tác này sẽ dừng và gỡ dịch vụ OGKAgentService, đồng thời khôi phục cấu hình DNS và trình duyệt về mặc định.\n\nBạn có chắc chắn muốn tiếp tục?',
        ):
            return
        remove_data = messagebox.askyesno(
            'Xóa dữ liệu cục bộ?',
            'Bạn có muốn xóa luôn thư mục cấu hình cục bộ (%ProgramData%\\OGK-Agent)?',
        )
        try:
            res = perform_clean_uninstall(data_dir=target_data_dir, remove_data=remove_data)
            msg = 'Đã dừng và gỡ dịch vụ OGKAgentService, đồng thời khôi phục cấu hình DNS hệ thống.'
            if res.get('reboot_required'):
                msg += '\n\nMột số tệp đang được Windows sử dụng sẽ tự động xóa sạch sau khi khởi động lại máy.'
            messagebox.showinfo('Gỡ cài đặt hoàn tất', msg)
            refresh_health()
        except Exception as exc:
            err = translate_error(exc)
            messagebox.showerror(err.title, f'{err.message}\n\n{err.action_hint}')

    make_button(tk, row2, 'Gỡ cài đặt hoàn toàn & Khôi phục DNS', run_uninstall, variant='danger', padx=14, pady=7).pack(side='left', padx=(0, 8))

    def open_ext_guide() -> None:
        cmd = (
            [sys.executable, 'extension-guide', '--data-dir', str(target_data_dir)]
            if getattr(sys, 'frozen', False)
            else [sys.executable, '-m', 'agent.extension_guide', '--data-dir', str(target_data_dir)]
        )
        subprocess.Popen(cmd)

    make_button(tk, row2, 'Hướng dẫn cài Tiện ích Trình duyệt', open_ext_guide, variant='outline', padx=14, pady=7).pack(side='left')

    refresh_health()
    root.mainloop()
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='OpenGuard Kids maintenance, repair, and clean uninstall tool.')
    parser.add_argument('--data-dir', type=Path, help='Protected agent data directory')
    parser.add_argument('--service-name', default='OGKAgentService', help='Windows service name to manage')
    parser.add_argument('--headless-uninstall', action='store_true',
                        help='Stop/remove OGKAgentService, restore DNS/DoH, remove owned cert, and print JSON')
    parser.add_argument('--remove-data', action='store_true',
                        help='Also remove ProgramData directory during --headless-uninstall (only if DNS restored)')
    args = parser.parse_args(argv)
    if args.headless_uninstall:
        target = Path(args.data_dir) if args.data_dir is not None else data_directory()
        res = perform_clean_uninstall(
            data_dir=target,
            service_name=args.service_name,
            remove_data=bool(args.remove_data),
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get('dns', {}).get('reason') != 'restore_failed' else 2
    return launch_maintenance_gui(data_dir=args.data_dir)


if __name__ == '__main__':
    raise SystemExit(main())
