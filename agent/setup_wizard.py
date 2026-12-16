"""Guided parent-controlled Windows setup and enrollment wizard for OGK-Agent.

Removes manual PowerShell/JSON/icacls steps for routine household setup while
strictly preserving all security and transparency invariants:
- Explicit Windows Administrator elevation & consent check (no silent install).
- Parent-verified server trust: computes the real SHA-256 certificate
  fingerprint and SPKI pin from cert.pem, verifies consistency with trust.json,
  and requires explicit parent confirmation BEFORE sending pairing credentials.
  No silent TOFU or discovery-installed trust.
- Preserves LocalSystem DPAPI key binding: never touches LocalCache or DPAPI as
  the interactive administrator; installs/starts OGKAgentService as LocalSystem
  and deletes plaintext bootstrap.json only after LocalSystem creates cache.key
  and agent.sqlite3.
- Mandatory visible operation (tray icon, startup notice, stop-on-no-visible-icon).
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import ctypes
import hashlib
import ipaddress
import json
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization

from agent.enroll import enroll as run_enrollment
from agent.service_platform import data_directory
from agent.trust import validate_trust


@dataclass(frozen=True)
class TrustSummary:
    ca_file: Path
    trust_bundle: Path
    certificate_sha256: str
    certificate_fingerprint: str
    computed_spki_pin: str
    tls_pins: tuple[str, ...]
    signing_key_ids: tuple[str, ...]
    san_hosts: tuple[str, ...]


def format_fingerprint(hex_digest: str) -> str:
    cleaned = hex_digest.strip().lower().replace(':', '').replace(' ', '')
    if len(cleaned) != 64 or any(c not in '0123456789abcdef' for c in cleaned):
        raise ValueError('Invalid SHA-256 hex fingerprint')
    upper = cleaned.upper()
    return ':'.join(upper[i:i + 2] for i in range(0, 64, 2))


def inspect_trust_material(ca_file: Path, trust_bundle: Path) -> TrustSummary:
    """Validate cert.pem + trust.json and cross-check the computed SPKI pin."""
    ca_path = Path(ca_file).resolve()
    trust_path = Path(trust_bundle).resolve()
    if not ca_path.is_file():
        raise FileNotFoundError(f'Certificate file not found: {ca_path}')
    if not trust_path.is_file():
        raise FileNotFoundError(f'Trust bundle file not found: {trust_path}')

    cert = x509.load_pem_x509_certificate(ca_path.read_bytes())
    bundle = json.loads(trust_path.read_text(encoding='utf-8'))
    keys = validate_trust(bundle)

    spki = cert.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    computed_pin = 'sha256/' + base64.b64encode(hashlib.sha256(spki).digest()).decode()
    bundle_pins = tuple(bundle['tls_pins'])
    if computed_pin not in bundle_pins:
        raise ValueError(
            'Certificate public key does not match any tls_pins entry in trust.json. '
            'Re-export public-trust from the household server and re-verify out of band.'
        )

    cert_sha256 = cert.fingerprint(hashes.SHA256()).hex()
    declared_sha = bundle.get('certificate_sha256')
    if declared_sha and str(declared_sha).strip().lower() != cert_sha256.lower():
        raise ValueError(
            'Certificate SHA-256 fingerprint does not match trust.json. '
            'Refusing to trust mismatched certificate material.'
        )

    san_hosts: list[str] = []
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        for entry in san:
            san_hosts.append(str(entry.value))
    except x509.ExtensionNotFound:
        pass

    return TrustSummary(
        ca_file=ca_path,
        trust_bundle=trust_path,
        certificate_sha256=cert_sha256,
        certificate_fingerprint=format_fingerprint(cert_sha256),
        computed_spki_pin=computed_pin,
        tls_pins=bundle_pins,
        signing_key_ids=tuple(sorted(keys.keys())),
        san_hosts=tuple(san_hosts),
    )


def verify_parent_trust_confirmation(
    summary: TrustSummary,
    *,
    consent_confirmed: bool,
    fingerprint_confirmed: bool,
    entered_prefix: str = '',
) -> None:
    """Fail closed unless explicit administrator consent and trust verification were given."""
    if not consent_confirmed:
        raise PermissionError('Administrator consent is required before installing or enrolling OGK-Agent.')
    if not fingerprint_confirmed:
        raise PermissionError(
            'Parent must verify the server certificate SHA-256 fingerprint out of band '
            'before sending pairing credentials.'
        )
    if entered_prefix:
        norm_entered = entered_prefix.strip().lower().replace(':', '').replace(' ', '')
        if len(norm_entered) < 8 or not summary.certificate_sha256.lower().startswith(norm_entered):
            raise ValueError('Entered fingerprint prefix does not match the selected server certificate.')


def suggested_server_url(summary: TrustSummary, port: int = 8008) -> str:
    """Derive a default HTTPS /api/v1 URL from non-loopback certificate SANs (editable by parent)."""
    for host in summary.san_hosts:
        if host in {'localhost', '127.0.0.1', '::1'}:
            continue
        return f'https://{host}:{port}/api/v1'
    return f'https://127.0.0.1:{port}/api/v1'


def resolve_trust_folder(folder: Path) -> tuple[Path, Path]:
    """Locate cert.pem and trust.json inside a copied public-trust folder."""
    base = Path(folder)
    ca_path = base / 'cert.pem'
    trust_path = base / 'trust.json'
    if not ca_path.is_file() or not trust_path.is_file():
        raise FileNotFoundError(
            f'Selected folder must contain both cert.pem and trust.json: {base}'
        )
    return ca_path, trust_path


def is_windows_admin() -> bool:
    if os.name != 'nt':
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def detect_windows_network_defaults() -> list[dict]:
    """Read-only probe of active Windows network adapters and their current DNS upstreams."""
    if os.name != 'nt':
        return []
    ps_script = (
        "Get-NetIPConfiguration | Where-Object { $_.NetAdapter.Status -eq 'Up' } | ForEach-Object { "
        "$dns = @($_.DNSServer | Where-Object { $_.AddressFamily -eq 2 } | ForEach-Object { $_.ServerAddresses } | "
        "Where-Object { $_ -and $_ -ne '127.0.0.1' -and $_ -ne '::1' }); "
        "[pscustomobject]@{ interface_index = [int]$_.InterfaceIndex; alias = [string]$_.InterfaceAlias; dns = $dns } "
        "} | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', ps_script],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        raw = proc.stdout.strip()
        if not raw:
            return []
        parsed = json.loads(raw)
        items = parsed if isinstance(parsed, list) else [parsed]
        result = []
        for item in items:
            idx = int(item.get('interface_index', 0))
            if idx <= 0:
                continue
            dns_list = [
                str(ip) for ip in (item.get('dns') or [])
                if _is_valid_non_loopback_ip(str(ip))
            ]
            result.append({
                'interface_index': idx,
                'alias': str(item.get('alias') or f'Interface {idx}'),
                'dns': dns_list,
            })
        return result
    except Exception:
        return []


def _is_valid_non_loopback_ip(value: str) -> bool:
    try:
        addr = ipaddress.ip_address(value.strip())
        return not addr.is_loopback
    except ValueError:
        return False


def verify_and_cleanup_bootstrap(
    data_dir: Path,
    bootstrap_path: Path,
    *,
    timeout_seconds: float = 30.0,
    poll_interval: float = 0.5,
) -> bool:
    """Wait for LocalSystem to provision cache.key + agent.sqlite3, then remove bootstrap.json."""
    target_dir = Path(data_dir)
    boot = Path(bootstrap_path)
    cache_key = target_dir / 'cache.key'
    cache_db = target_dir / 'agent.sqlite3'
    deadline = time.monotonic() + max(0.0, timeout_seconds)
    while True:
        if cache_key.is_file() and cache_db.is_file():
            boot.unlink(missing_ok=True)
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(poll_interval)


def install_and_start_windows_service(exe_path: Path) -> None:
    """Install OGKAgentService under LocalSystem, configure safe SCM recovery, and start it."""
    if os.name != 'nt':
        raise OSError('Windows SCM service installation requires Windows')
    exe = str(Path(exe_path).resolve())
    subprocess.run([exe, '--startup', 'auto', 'install'], check=True)
    # Configure SCM recovery ONLY for unhandled crashes (no failureflag=1), so
    # clean exit on visibility-failure stop cannot be defeated by SCM restarts.
    subprocess.run(
        [
            'sc.exe', 'failure', 'OGKAgentService',
            'reset=', '86400',
            'actions=', 'restart/5000/restart/15000/""/0',
        ],
        check=False,
    )
    subprocess.run([exe, 'start'], check=True)


def run_guided_enrollment(
    *,
    server_url: str,
    ca_file: Path,
    trust_bundle: Path,
    code: str,
    dns_upstream: str,
    interface_indexes: list[int],
    data_dir: Path,
    consent_confirmed: bool,
    fingerprint_confirmed: bool,
    entered_prefix: str = '',
    python_executable: Path | None = None,
    install_service: bool = False,
    service_exe: Path | None = None,
    transport_factory=None,
    status_output=None,
) -> dict:
    """End-to-end validated enrollment workflow shared by GUI and automated tests."""
    emit = status_output or (lambda msg: None)
    summary = inspect_trust_material(ca_file, trust_bundle)
    verify_parent_trust_confirmation(
        summary,
        consent_confirmed=consent_confirmed,
        fingerprint_confirmed=fingerprint_confirmed,
        entered_prefix=entered_prefix,
    )
    parsed = urlsplit(server_url)
    if parsed.scheme != 'https' or not parsed.netloc:
        raise ValueError('Server URL must be an explicit HTTPS URL (e.g. https://192.168.1.10:8008/api/v1)')

    emit('Đang ghép đôi qua kênh HTTPS đã ghim chứng chỉ...')
    result = asyncio.run(run_enrollment(
        server_url=server_url.strip(),
        ca_file=summary.ca_file,
        trust_bundle=summary.trust_bundle,
        code=code.strip(),
        dns_upstream=dns_upstream.strip(),
        interface_indexes=interface_indexes,
        data_dir=data_dir,
        python_executable=python_executable,
        transport_factory=transport_factory,
        status_output=emit,
    ))
    result['certificate_fingerprint'] = summary.certificate_fingerprint
    result['bootstrap_cleaned'] = False

    if install_service:
        if os.name != 'nt':
            raise OSError('Service installation is only supported on Windows')
        target_exe = service_exe or (Path(sys.executable) if getattr(sys, 'frozen', False) else None)
        if target_exe is None:
            raise ValueError('Frozen OGK-Agent.exe path is required for service installation')
        emit('Đang cài đặt và khởi động dịch vụ LocalSystem (OGKAgentService)...')
        install_and_start_windows_service(target_exe)
        emit('Đang chờ LocalSystem tạo khóa DPAPI (cache.key) và dọn tệp bootstrap...')
        cleaned = verify_and_cleanup_bootstrap(
            data_dir, Path(result['bootstrap_file']), timeout_seconds=30.0
        )
        result['bootstrap_cleaned'] = cleaned
        if cleaned:
            emit('Hoàn tất! Dịch vụ đang chạy dưới quyền LocalSystem và biểu tượng khay sẽ hiển thị cho trẻ.')
        else:
            emit('Cảnh báo: Dịch vụ đã khởi động nhưng chưa thấy cache.key; vui lòng giữ nguyên và kiểm tra startup-diagnostics.log.')
    return result


def launch_tk_wizard(*, default_trust_dir: Path | None = None, data_dir: Path | None = None) -> int:
    """Launch the interactive Tkinter setup wizard for parents/administrators."""
    import tkinter as tk
    from tkinter import filedialog, messagebox

    if os.name == 'nt' and not is_windows_admin():
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            'OGK-Agent Setup — Cần quyền Quản trị viên',
            'Trình cài đặt OGK-Agent cần chạy với quyền Administrator (Run as Administrator) '
            'để thiết lập ACL bảo vệ và dịch vụ LocalSystem.\n\n'
            'Vui lòng nhấp chuột phải và chọn "Run as administrator".',
        )
        root.destroy()
        return 1

    target_data_dir = data_dir or data_directory()
    adapters = detect_windows_network_defaults()

    root = tk.Tk()
    root.title('OGK-Agent — Trình hướng dẫn thiết lập cho Phụ huynh')
    root.geometry('720x680')

    consent_var = tk.BooleanVar(value=False)
    fp_confirm_var = tk.BooleanVar(value=False)
    ca_var = tk.StringVar(value='')
    trust_var = tk.StringVar(value='')
    url_var = tk.StringVar(value='https://192.168.1.10:8008/api/v1')
    code_var = tk.StringVar(value='')
    dns_var = tk.StringVar(value=(adapters[0]['dns'][0] if adapters and adapters[0]['dns'] else '192.168.1.1'))
    iface_var = tk.StringVar(
        value=', '.join(str(a['interface_index']) for a in adapters[:1]) if adapters else ''
    )
    prefix_var = tk.StringVar(value='')
    install_svc_var = tk.BooleanVar(value=(os.name == 'nt' and getattr(sys, 'frozen', False)))
    fp_display_var = tk.StringVar(value='(Chưa chọn thư mục public-trust từ máy chủ gia đình)')
    status_var = tk.StringVar(value='Sẵn sàng. Không cài đặt ẩn, không theo dõi nội dung.')

    def load_trust_from_paths() -> None:
        if not ca_var.get() or not trust_var.get():
            return
        try:
            summary = inspect_trust_material(Path(ca_var.get()), Path(trust_var.get()))
            fp_display_var.set(
                f'SHA-256: {summary.certificate_fingerprint}\n'
                f'SPKI Pin: {", ".join(summary.tls_pins)}\n'
                f'Signing Key IDs: {", ".join(summary.signing_key_ids)}'
            )
            url_var.set(suggested_server_url(summary))
            status_var.set('Đã kiểm tra chứng chỉ hợp lệ. Hãy đối chiếu mã SHA-256 với máy chủ gia đình.')
        except Exception as exc:
            fp_display_var.set(f'LỖI chứng chỉ/trust.json: {exc}')
            fp_confirm_var.set(False)
            status_var.set(f'Lỗi xác thực gói tin cậy: {exc}')

    def browse_trust_dir() -> None:
        chosen = filedialog.askdirectory(title='Chọn thư mục public-trust đã chép từ máy chủ gia đình')
        if not chosen:
            return
        try:
            ca_p, trust_p = resolve_trust_folder(Path(chosen))
            ca_var.set(str(ca_p))
            trust_var.set(str(trust_p))
            load_trust_from_paths()
        except Exception as exc:
            messagebox.showerror('Thư mục không hợp lệ', str(exc))

    pad = {'padx': 12, 'pady': 4}

    tk.Label(
        root,
        text='OGK-Agent — Công cụ đồng hành minh bạch cho trẻ',
        font=('Segoe UI', 14, 'bold'),
    ).pack(anchor='w', padx=12, pady=(12, 4))
    tk.Label(
        root,
        text=(
            '• Biểu tượng khay hệ thống LUÔN hiển thị; dịch vụ tự dừng nếu mất biểu tượng.\n'
            '• Không đọc tin nhắn/email/nội dung trang web, không chụp màn hình, không gửi dữ liệu bên thứ ba.\n'
            '• Cổng trường học, Tổng đài 111 (tongdai111.vn) và tính năng khẩn cấp hệ điều hành luôn được miễn chặn.'
        ),
        justify='left',
        wraplength=680,
    ).pack(anchor='w', **pad)

    tk.Checkbutton(
        root,
        text='Tôi là phụ huynh/quản trị viên hợp pháp của máy tính này và đồng ý cài đặt minh bạch cho trẻ.',
        variable=consent_var,
        wraplength=660,
        justify='left',
    ).pack(anchor='w', **pad)

    trust_frame = tk.LabelFrame(root, text='Bước 1: Xác thực chứng chỉ máy chủ gia đình (ngoài băng)')
    trust_frame.pack(fill='x', padx=12, pady=6)
    tk.Button(trust_frame, text='Chọn thư mục public-trust...', command=browse_trust_dir).pack(anchor='w', padx=8, pady=4)
    tk.Label(trust_frame, textvariable=fp_display_var, justify='left', font=('Consolas', 9), wraplength=660).pack(
        anchor='w', padx=8, pady=4
    )
    tk.Checkbutton(
        trust_frame,
        text='Tôi đã đối chiếu dấu vân tay SHA-256 ở trên trùng khớp hoàn toàn với màn hình máy chủ gia đình.',
        variable=fp_confirm_var,
        wraplength=650,
        justify='left',
    ).pack(anchor='w', padx=8, pady=4)

    net_frame = tk.LabelFrame(root, text='Bước 2: Kết nối máy chủ, mạng LAN và mã ghép đôi 8 ký tự')
    net_frame.pack(fill='x', padx=12, pady=6)

    def add_row(parent, label, var, show=None):
        row = tk.Frame(parent)
        row.pack(fill='x', padx=8, pady=3)
        tk.Label(row, text=label, width=28, anchor='w').pack(side='left')
        tk.Entry(row, textvariable=var, show=show or '').pack(side='left', fill='x', expand=True)

    add_row(net_frame, 'URL máy chủ (HTTPS /api/v1):', url_var)
    add_row(net_frame, 'Mã ghép đôi 8 ký tự:', code_var, show='*')
    add_row(net_frame, 'DNS thượng nguồn LAN:', dns_var)
    add_row(net_frame, 'Interface Index (cách nhau dấu phẩy):', iface_var)
    if adapters:
        detected_text = 'Card mạng phát hiện: ' + '; '.join(
            f"{a['interface_index']}={a['alias']} (DNS: {', '.join(a['dns']) or 'DHCP'})"
            for a in adapters
        )
        tk.Label(net_frame, text=detected_text, justify='left', wraplength=660, fg='#2c5282').pack(
            anchor='w', padx=8, pady=2
        )

    if os.name == 'nt' and getattr(sys, 'frozen', False):
        tk.Checkbutton(
            root,
            text='Tự động cài đặt & khởi động dịch vụ LocalSystem (OGKAgentService) và dọn tệp bootstrap sau khi hoàn tất',
            variable=install_svc_var,
        ).pack(anchor='w', **pad)

    tk.Label(root, textvariable=status_var, justify='left', wraplength=680, fg='#125a87').pack(anchor='w', padx=12, pady=8)

    run_btn = tk.Button(root, text='Bắt đầu ghép đôi và thiết lập', font=('Segoe UI', 10, 'bold'))
    run_btn.pack(pady=8)

    def on_submit() -> None:
        try:
            indexes = [int(tok.strip()) for tok in iface_var.get().split(',') if tok.strip()]
            if not indexes:
                raise ValueError('Vui lòng nhập ít nhất một Interface Index hợp lệ.')
            if not ca_var.get() or not trust_var.get():
                raise ValueError('Vui lòng chọn thư mục public-trust từ máy chủ gia đình trước.')
        except Exception as exc:
            messagebox.showerror('Thiếu thông tin', str(exc))
            return

        run_btn.config(state='disabled')

        def worker():
            def report(msg: str) -> None:
                root.after(0, lambda m=msg: status_var.set(m))

            try:
                res = run_guided_enrollment(
                    server_url=url_var.get(),
                    ca_file=Path(ca_var.get()),
                    trust_bundle=Path(trust_var.get()),
                    code=code_var.get(),
                    dns_upstream=dns_var.get(),
                    interface_indexes=indexes,
                    data_dir=target_data_dir,
                    consent_confirmed=consent_var.get(),
                    fingerprint_confirmed=fp_confirm_var.get(),
                    entered_prefix=prefix_var.get(),
                    python_executable=None if getattr(sys, 'frozen', False) else Path(sys.executable),
                    install_service=install_svc_var.get(),
                    status_output=report,
                )
                code_var.set('')
                root.after(
                    0,
                    lambda: messagebox.showinfo(
                        'Thiết lập thành công',
                        f"Device ID: {res['device_id']}\n"
                        f"Child ID: {res['child_id']}\n"
                        f"Policy v{res['policy_version']} đã được xác thực.\n"
                        f"Bootstrap đã dọn: {'Có' if res['bootstrap_cleaned'] else 'Chưa (khởi động dịch vụ LocalSystem để hoàn tất)'}",
                    ),
                )
            except Exception as exc:
                root.after(0, lambda e=exc: (status_var.set(f'Lỗi: {e}'), messagebox.showerror('Thiết lập thất bại', str(e))))
            finally:
                root.after(0, lambda: run_btn.config(state='normal'))

        threading.Thread(target=worker, daemon=True).start()

    run_btn.config(command=on_submit)
    if default_trust_dir:
        try:
            ca_p, trust_p = resolve_trust_folder(default_trust_dir)
            ca_var.set(str(ca_p))
            trust_var.set(str(trust_p))
            load_trust_from_paths()
        except Exception:
            pass

    root.mainloop()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='OGK-Agent setup' if getattr(sys, 'frozen', False) else 'python -m agent.setup_wizard',
        description='Guided parent-controlled OGK-Agent setup and enrollment wizard.',
    )
    parser.add_argument('--trust-dir', type=Path, help='Optional pre-selected public-trust directory containing cert.pem and trust.json')
    parser.add_argument('--data-dir', type=Path, help='Protected agent data directory (default: %%ProgramData%%\\OGK-Agent)')
    parser.add_argument('--inspect-only', action='store_true', help='Verify and print public trust fingerprint JSON without opening GUI')
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.inspect_only:
        if not args.trust_dir:
            raise SystemExit('--inspect-only requires --trust-dir')
        ca_p, trust_p = resolve_trust_folder(args.trust_dir)
        summary = inspect_trust_material(ca_p, trust_p)
        print(json.dumps({
            'certificate_sha256': summary.certificate_sha256,
            'certificate_fingerprint': summary.certificate_fingerprint,
            'computed_spki_pin': summary.computed_spki_pin,
            'tls_pins': list(summary.tls_pins),
            'signing_key_ids': list(summary.signing_key_ids),
            'suggested_server_url': suggested_server_url(summary),
        }, indent=2))
        return 0
    return launch_tk_wizard(default_trust_dir=args.trust_dir, data_dir=args.data_dir)


if __name__ == '__main__':
    raise SystemExit(main())
