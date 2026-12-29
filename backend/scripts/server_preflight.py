"""Safe network, port, firewall, certificate, and autostart pre-flight helpers for OGK-Server.

Design & security invariants:
- Cross-platform safe: zero top-level Windows-only imports; preserves macOS/Linux workflow.
- NEVER kills unrelated processes to free a port.
- NEVER silently opens Windows Firewall ports; requires explicit parent consent and
  scopes any rule strictly to Inbound TCP on the Private (household) profile only.
- Read-only SQLite summary never exposes secrets, password hashes, or private keys.
"""
from __future__ import annotations

import ipaddress
import os
import socket
import sqlite3
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes

from agent.startup_diagnostics import sanitize_diagnostic_text
from shared.lan_discovery_v1 import V1_DISCOVERY_PORT

FIREWALL_RULE_PREFIX = 'OpenGuard Kids Server (TCP '
AUTOSTART_VALUE_NAME = 'OpenGuardKidsServer'
AUTOSTART_REG_PATH = r'Software\Microsoft\Windows\CurrentVersion\Run'


@dataclass(frozen=True)
class NetworkAdapterInfo:
    name: str
    ip: str
    is_loopback: bool


@dataclass(frozen=True)
class PortCheckResult:
    port: int
    available: bool
    detail: str
    suggested_port: int | None = None


@dataclass(frozen=True)
class PreflightReport:
    port_check: PortCheckResult
    discovery_port_available: bool
    adapters: tuple[NetworkAdapterInfo, ...]
    loopback_only: bool
    state_dir_writable: bool
    san_mismatch: tuple[str, ...]
    certified_hosts: tuple[str, ...]
    firewall_status: str  # 'allowed' | 'missing' | 'unknown' | 'not_applicable'
    warnings: tuple[str, ...]

    def to_dict(self) -> dict:
        return {
            'port_check': asdict(self.port_check),
            'discovery_port_available': self.discovery_port_available,
            'adapters': [asdict(a) for a in self.adapters],
            'loopback_only': self.loopback_only,
            'state_dir_writable': self.state_dir_writable,
            'san_mismatch': list(self.san_mismatch),
            'certified_hosts': list(self.certified_hosts),
            'firewall_status': self.firewall_status,
            'warnings': list(self.warnings),
        }


def check_port_available(port: int, *, host: str = '127.0.0.1') -> PortCheckResult:
    """Safely probe whether TCP port can be bound without terminating any existing process.

    Binds 127.0.0.1 by default during pre-flight so Windows Defender Firewall does not
    emit a premature inbound prompt before the parent's explicit Step 3 firewall choice.
    """
    if not (1 <= int(port) <= 65535):
        return PortCheckResult(int(port), False, f'Cổng {port} không hợp lệ (chỉ từ 1 đến 65535).', 8008)
    if os.name == 'nt':
        # On Windows, binding 127.0.0.1 can succeed even when another process listens on
        # 0.0.0.0:port with SO_REUSEADDR (e.g. Uvicorn). Probe loopback TCP reachability first.
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            probe.settimeout(0.2)
            if probe.connect_ex(('127.0.0.1', int(port))) == 0:
                alt = find_available_port(preferred=int(port) + 1)
                return PortCheckResult(
                    int(port),
                    False,
                    f'Cổng TCP {port} đang được tiến trình khác sử dụng. Hệ thống không tự tắt ứng dụng khác.',
                    suggested_port=alt,
                )
        except OSError:
            pass
        finally:
            try:
                probe.close()
            except OSError:
                pass
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == 'nt' and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((host, int(port)))
        return PortCheckResult(int(port), True, f'Cổng TCP {port} đang sẵn sàng.')
    except OSError as exc:
        alt = find_available_port(preferred=int(port) + 1)
        return PortCheckResult(
            int(port),
            False,
            f'Cổng TCP {port} đang được tiến trình khác sử dụng ({exc}). Hệ thống không tự tắt ứng dụng khác.',
            suggested_port=alt,
        )
    finally:
        try:
            sock.close()
        except OSError:
            pass


def find_available_port(*, preferred: int = 8008, span: int = 50) -> int | None:
    """Find a free TCP port near ``preferred`` for safe conflict avoidance."""
    start = max(1024, min(65000, int(preferred)))
    for candidate in range(start, min(65535, start + span)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(('127.0.0.1', candidate))
            return candidate
        except OSError:
            continue
        finally:
            try:
                sock.close()
            except OSError:
                pass
    return None


def check_udp_port_available(port: int = V1_DISCOVERY_PORT) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind(('127.0.0.1', int(port)))
        return True
    except OSError:
        return False
    finally:
        try:
            sock.close()
        except OSError:
            pass


def enumerate_lan_adapters() -> list[NetworkAdapterInfo]:
    """Enumerate active IPv4 interfaces cleanly across Windows, macOS, and Linux."""
    found: list[NetworkAdapterInfo] = []
    seen_ips: set[str] = set()
    try:
        import psutil
        stats = psutil.net_if_stats()
        for iface_name, addrs in psutil.net_if_addrs().items():
            if iface_name in stats and not stats[iface_name].isup:
                continue
            for addr in addrs:
                if addr.family != socket.AF_INET or not addr.address:
                    continue
                try:
                    ip_obj = ipaddress.IPv4Address(addr.address)
                except ValueError:
                    continue
                if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
                    continue
                ip_str = str(ip_obj)
                if ip_str in seen_ips:
                    continue
                seen_ips.add(ip_str)
                found.append(NetworkAdapterInfo(
                    name=iface_name,
                    ip=ip_str,
                    is_loopback=ip_obj.is_loopback,
                ))
    except Exception:
        pass

    # Fallback via RFC 5737 TEST-NET-1 default-route socket (no packets sent on wire)
    if not any(not a.is_loopback for a in found):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(('192.0.2.1', 80))
                ip_str = s.getsockname()[0]
                ip_obj = ipaddress.IPv4Address(ip_str)
                if not ip_obj.is_loopback and not ip_obj.is_link_local and ip_str not in seen_ips:
                    seen_ips.add(ip_str)
                    found.insert(0, NetworkAdapterInfo(name='Mạng LAN mặc định', ip=ip_str, is_loopback=False))
        except OSError:
            pass

    if '127.0.0.1' not in seen_ips:
        found.append(NetworkAdapterInfo(name='Localhost', ip='127.0.0.1', is_loopback=True))

    return sorted(found, key=lambda a: (a.is_loopback, a.name.lower(), a.ip))


def check_san_mismatch(cert_path: Path, current_lan_ips: list[str]) -> tuple[list[str], list[str]]:
    """Compare current non-loopback LAN IPs against existing TLS certificate SANs."""
    path = Path(cert_path)
    if not path.is_file():
        return [], []
    try:
        cert = x509.load_pem_x509_certificate(path.read_bytes())
        san = cert.extensions.get_extension_for_oid(x509.ExtensionOID.SUBJECT_ALTERNATIVE_NAME).value
        san_hosts = [str(entry.value) for entry in san]
    except Exception:
        return [], []
    mismatch = [
        ip for ip in current_lan_ips
        if ip not in {'localhost', '127.0.0.1', '::1'} and ip not in san_hosts
    ]
    return san_hosts, mismatch


def check_state_dir_writable(state_dir: Path) -> bool:
    try:
        target = Path(state_dir)
        target.mkdir(parents=True, exist_ok=True)
        probe = target / '.ogk-write-probe'
        probe.write_text('ok', encoding='utf-8')
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def firewall_rule_name(port: int) -> str:
    return f'{FIREWALL_RULE_PREFIX}{int(port)})'


def _win_subprocess_kwargs(run_cmd) -> dict:
    """Suppress empty console window flash on Windows when invoking built-in subprocess.run."""
    if os.name == 'nt' and run_cmd is subprocess.run:
        return {'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0)}
    return {}


def read_cert_fingerprints(cert_path: Path) -> dict[str, str]:
    """Read SHA-256 and Windows-style SHA-1 thumbprints from a PEM certificate (public data only)."""
    path = Path(cert_path)
    if not path.is_file():
        return {'sha256_colon': '', 'sha1_colon': '', 'sha1_grouped': ''}
    try:
        cert = x509.load_pem_x509_certificate(path.read_bytes())
        sha256_hex = cert.fingerprint(hashes.SHA256()).hex()
        sha1_hex = cert.fingerprint(hashes.SHA1()).hex().upper()
        sha256_colon = ':'.join(sha256_hex[i:i + 2] for i in range(0, len(sha256_hex), 2))
        sha1_colon = ':'.join(sha1_hex[i:i + 2] for i in range(0, len(sha1_hex), 2))
        sha1_grouped = ' '.join(sha1_hex[i:i + 8] for i in range(0, len(sha1_hex), 8))
        return {
            'sha256_colon': sha256_colon,
            'sha1_colon': sha1_colon,
            'sha1_grouped': sha1_grouped,
        }
    except Exception:
        return {'sha256_colon': '', 'sha1_colon': '', 'sha1_grouped': ''}


def check_windows_firewall_rule(port: int, *, run_cmd=subprocess.run, is_windows_override: bool | None = None) -> str:
    """Return 'allowed', 'missing', 'unknown', or 'not_applicable'."""
    on_windows = (os.name == 'nt') if is_windows_override is None else bool(is_windows_override)
    if not on_windows:
        return 'not_applicable'
    rule_name = firewall_rule_name(port)
    try:
        proc = run_cmd(
            ['netsh.exe', 'advfirewall', 'firewall', 'show', 'rule', f'name={rule_name}'],
            capture_output=True, text=True, timeout=8, check=False,
            **_win_subprocess_kwargs(run_cmd),
        )
        return 'allowed' if getattr(proc, 'returncode', 1) == 0 else 'missing'
    except Exception:
        return 'unknown'


def configure_windows_firewall_rule(
    port: int,
    *,
    explicit_consent: bool,
    run_cmd=subprocess.run,
    is_windows_override: bool | None = None,
) -> dict:
    """Explicitly add a least-privileged Private-profile inbound TCP firewall rule on Windows.

    NEVER called silently; NEVER opens Public or Domain profiles or unrelated ports.
    """
    if not explicit_consent:
        raise PermissionError('Cần xác nhận rõ ràng của phụ huynh trước khi mở cổng tường lửa Windows.')
    if not (1 <= int(port) <= 65535):
        raise ValueError(f'Cổng TCP không hợp lệ: {port}')
    on_windows = (os.name == 'nt') if is_windows_override is None else bool(is_windows_override)
    if not on_windows:
        return {'applied': False, 'reason': 'not_windows'}

    rule_name = firewall_rule_name(port)
    # Remove any older rule with the same exact OGK name first so rules never duplicate.
    run_cmd(
        ['netsh.exe', 'advfirewall', 'firewall', 'delete', 'rule', f'name={rule_name}'],
        capture_output=True, text=True, timeout=8, check=False,
    )
    cmd = [
        'netsh.exe', 'advfirewall', 'firewall', 'add', 'rule',
        f'name={rule_name}',
        'dir=in',
        'action=allow',
        'protocol=TCP',
        f'localport={int(port)}',
        'profile=private',
    ]
    proc = run_cmd(cmd, capture_output=True, text=True, timeout=10, check=False)
    if getattr(proc, 'returncode', 1) != 0:
        detail = (getattr(proc, 'stderr', '') or getattr(proc, 'stdout', '') or '').strip()
        raise PermissionError(
            f'Không thể thêm quy tắc tường lửa Windows (cần quyền Quản trị viên): {detail or "exit " + str(proc.returncode)}'
        )
    # Also allow least-privileged Private-only UDP 8890 for address-only LAN discovery.
    udp_rule_name = f'OpenGuard Kids Server (UDP {V1_DISCOVERY_PORT} Discovery)'
    run_cmd(
        ['netsh.exe', 'advfirewall', 'firewall', 'delete', 'rule', f'name={udp_rule_name}'],
        capture_output=True, text=True, timeout=8, check=False,
    )
    run_cmd(
        [
            'netsh.exe', 'advfirewall', 'firewall', 'add', 'rule',
            f'name={udp_rule_name}',
            'dir=in',
            'action=allow',
            'protocol=UDP',
            f'localport={int(V1_DISCOVERY_PORT)}',
            'profile=private',
        ],
        capture_output=True, text=True, timeout=10, check=False,
    )
    return {'applied': True, 'rule_name': rule_name, 'discovery_rule_name': udp_rule_name, 'profile': 'private', 'port': int(port)}


def get_windows_autostart(*, is_windows_override: bool | None = None) -> bool:
    on_windows = (os.name == 'nt') if is_windows_override is None else bool(is_windows_override)
    if not on_windows:
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _kind = winreg.QueryValueEx(key, AUTOSTART_VALUE_NAME)
            return bool(str(val).strip())
    except Exception:
        return False


def set_windows_autostart(enabled: bool, *, command: str | None = None,
                          is_windows_override: bool | None = None) -> bool:
    """Configure per-user HKCU Run entry (least-privileged; no Administrator required)."""
    on_windows = (os.name == 'nt') if is_windows_override is None else bool(is_windows_override)
    if not on_windows:
        return False
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            if not command:
                if getattr(sys, 'frozen', False):
                    command = f'"{Path(sys.executable).resolve()}" --tray'
                else:
                    command = f'"{Path(sys.executable).resolve()}" -m backend.scripts.server_tray'
            winreg.SetValueEx(key, AUTOSTART_VALUE_NAME, 0, winreg.REG_SZ, command)
            return True
        try:
            winreg.DeleteValue(key, AUTOSTART_VALUE_NAME)
        except FileNotFoundError:
            pass
        return False


def check_server_cert_trusted_windows(
    cert_path: Path,
    *,
    run_cmd=subprocess.run,
    is_windows_override: bool | None = None,
) -> str:
    """Read-only check whether cert_path's exact SHA-1 thumbprint is trusted in CurrentUser\\Root.

    Returns 'trusted', 'not_trusted', 'unknown', or 'not_applicable'.
    """
    on_windows = (os.name == 'nt') if is_windows_override is None else bool(is_windows_override)
    if not on_windows:
        return 'not_applicable'
    path = Path(cert_path).resolve()
    if not path.is_file():
        return 'not_trusted'
    try:
        cert = x509.load_pem_x509_certificate(path.read_bytes())
        thumbprint = cert.fingerprint(hashes.SHA1()).hex().lower()
    except Exception:
        return 'unknown'
    try:
        proc = run_cmd(
            ['certutil.exe', '-user', '-verifystore', 'Root', thumbprint],
            capture_output=True, text=True, timeout=15, check=False,
            **_win_subprocess_kwargs(run_cmd),
        )
        if getattr(proc, 'returncode', 1) != 0:
            return 'not_trusted'
        output = ((getattr(proc, 'stdout', '') or '') + '\n' + (getattr(proc, 'stderr', '') or '')).lower()
        compact = ''.join(ch for ch in output if ch in '0123456789abcdef')
        return 'trusted' if thumbprint in compact else 'not_trusted'
    except Exception:
        return 'unknown'


def install_server_cert_current_user_windows(
    cert_path: Path,
    *,
    explicit_consent: bool,
    run_cmd=subprocess.run,
    is_windows_override: bool | None = None,
    timeout_seconds: float = 90.0,
) -> dict:
    """Explicitly trust the household server certificate in Windows CurrentUser\\Root.

    NEVER called silently: requires explicit parent consent, affects only the
    current user's browser store (least-privileged, no Administrator needed),
    waits generously for the Windows Security confirmation dialog, and verifies
    the installed thumbprint before reporting success.
    """
    if not explicit_consent:
        raise PermissionError('Cần xác nhận của phụ huynh trước khi thêm chứng chỉ vào trình duyệt.')
    on_windows = (os.name == 'nt') if is_windows_override is None else bool(is_windows_override)
    if not on_windows:
        return {'installed': False, 'verified': False, 'reason': 'not_windows'}
    path = Path(cert_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f'Không tìm thấy tệp chứng chỉ: {path}')
    try:
        proc = run_cmd(
            ['certutil.exe', '-user', '-addstore', '-f', 'Root', str(path)],
            capture_output=True, text=True, timeout=timeout_seconds, check=False,
            **_win_subprocess_kwargs(run_cmd),
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            'Hết thời gian chờ xác nhận hộp thoại bảo mật Windows (90 giây). '
            'Vui lòng thử lại và nhấn "Yes" (Có) trên cửa sổ Security Warning của Windows.'
        )
    if getattr(proc, 'returncode', 1) != 0:
        detail = sanitize_diagnostic_text((getattr(proc, 'stderr', '') or getattr(proc, 'stdout', '') or '').strip())
        raise RuntimeError(f'Không thể cài đặt chứng chỉ cho người dùng hiện tại: {detail}')

    # Verify the certificate actually landed in CurrentUser\Root when using real certutil.
    verified = True
    if run_cmd is subprocess.run:
        status = check_server_cert_trusted_windows(
            path, run_cmd=run_cmd, is_windows_override=on_windows,
        )
        if status != 'trusted':
            raise RuntimeError(
                'Chứng chỉ chưa xuất hiện trong kho tin cậy CurrentUser\\Root (có thể bạn đã nhấn No/Cancel). '
                'Hãy thử lại và chọn Yes trên hộp thoại xác nhận của Windows.'
            )
    return {'installed': True, 'verified': verified, 'store': 'CurrentUser\\Root'}


def check_windows_public_network_profile(
    *,
    run_cmd=subprocess.run,
    is_windows_override: bool | None = None,
) -> bool:
    """Return True if Windows reports any active adapter on the Public network profile."""
    on_windows = (os.name == 'nt') if is_windows_override is None else bool(is_windows_override)
    if not on_windows:
        return False
    try:
        proc = run_cmd(
            ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
             '(Get-NetConnectionProfile -ErrorAction SilentlyContinue | Select-Object -ExpandProperty NetworkCategory) -join ","'],
            capture_output=True, text=True, timeout=8, check=False,
        )
        if getattr(proc, 'returncode', 1) != 0:
            return False
        cats = {c.strip().lower() for c in (getattr(proc, 'stdout', '') or '').split(',') if c.strip()}
        return 'public' in cats
    except Exception:
        return False


def read_server_runtime_summary(state_dir: Path, *, online_window_seconds: int = 180) -> dict:
    """Read-only non-secret counts of children and enrolled/online devices from SQLite."""
    db_path = Path(state_dir).resolve() / 'ogk.db'
    if not db_path.is_file():
        return {'provisioned': False, 'children': 0, 'devices': 0, 'online_devices': 0}
    try:
        conn = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True, timeout=2.0)
        try:
            accounts = conn.execute('SELECT COUNT(*) FROM v1_accounts').fetchone()[0]
            if accounts < 1:
                return {'provisioned': False, 'children': 0, 'devices': 0, 'online_devices': 0}
            children = conn.execute('SELECT COUNT(*) FROM v1_children').fetchone()[0]
            devices = conn.execute(
                'SELECT COUNT(*) FROM v1_devices d WHERE d.revoked = 0 AND ('
                'd.last_seen IS NOT NULL OR EXISTS ('
                'SELECT 1 FROM v1_device_tokens t WHERE t.device_id = d.id AND t.revoked = 0))'
            ).fetchone()[0]
            cutoff = time.time() - online_window_seconds
            online = conn.execute(
                'SELECT COUNT(*) FROM v1_devices WHERE revoked = 0 AND last_seen IS NOT NULL AND last_seen >= ?',
                (cutoff,),
            ).fetchone()[0]
            return {
                'provisioned': True,
                'children': int(children),
                'devices': int(devices),
                'online_devices': int(online),
            }
        finally:
            conn.close()
    except sqlite3.Error:
        return {'provisioned': False, 'children': 0, 'devices': 0, 'online_devices': 0}


def run_server_preflight(
    *,
    state_dir: Path,
    port: int = 8008,
    port_checker=None,
    udp_checker=None,
    adapter_provider=None,
    firewall_checker=None,
    public_network_checker=None,
) -> PreflightReport:
    """Run all safe network, port, storage, TLS SAN, and firewall pre-flight checks."""
    target = Path(state_dir).resolve()
    port_res = (port_checker or check_port_available)(port)
    udp_ok = (udp_checker or check_udp_port_available)(V1_DISCOVERY_PORT)
    adapters = tuple((adapter_provider or enumerate_lan_adapters)())
    lan_ips = [a.ip for a in adapters if not a.is_loopback]
    loopback_only = len(lan_ips) == 0
    writable = check_state_dir_writable(target)
    san_hosts, san_mismatch = check_san_mismatch(target / 'tls' / 'cert.pem', lan_ips)
    fw_status = (firewall_checker or check_windows_firewall_rule)(port)
    is_public_net = (public_network_checker or check_windows_public_network_profile)()

    warnings: list[str] = []
    if not port_res.available:
        warnings.append(port_res.detail)
    if loopback_only:
        warnings.append(
            'Không phát hiện địa chỉ mạng LAN (Wi-Fi/Ethernet). Máy con sẽ chưa thể kết nối cho tới khi máy tính này nối vào mạng gia đình.'
        )
    if len(lan_ips) > 1:
        warnings.append(
            f'Phát hiện {len(lan_ips)} card mạng LAN đang hoạt động ({", ".join(lan_ips)}). Hãy chọn đúng địa chỉ mạng Wi-Fi/LAN gia đình ở Bước 3.'
        )
    if not udp_ok:
        warnings.append(
            f'Cổng dò tìm LAN tự động UDP {V1_DISCOVERY_PORT} đang bận; máy con vẫn có thể nhập trực tiếp địa chỉ HTTPS.'
        )
    if san_mismatch:
        warnings.append(
            f'Địa chỉ IP LAN hiện tại ({", ".join(san_mismatch)}) không nằm trong chứng chỉ TLS hiện có ({", ".join(san_hosts)}). '
            'Hãy cố định IP trên router DHCP hoặc xoay vòng chứng chỉ theo docs/auth-and-trust.md.'
        )
    if fw_status == 'missing':
        warnings.append(
            f'Tường lửa Windows chưa có quy tắc cho phép cổng TCP {port} trên mạng Private (Gia đình); máy con trong LAN có thể bị chặn kết nối.'
        )
    if is_public_net:
        warnings.append(
            'Windows đang phân loại mạng hiện tại là Public (Công cộng). Quy tắc tường lửa an toàn chỉ mở cho mạng Private (Gia đình) — '
            'hãy chuyển mạng gia đình sang Private trong Windows Settings > Network & internet nếu máy con không kết nối được.'
        )
    if not writable:
        warnings.append(f'Không có quyền ghi vào thư mục dữ liệu: {target}')

    return PreflightReport(
        port_check=port_res,
        discovery_port_available=udp_ok,
        adapters=adapters,
        loopback_only=loopback_only,
        state_dir_writable=writable,
        san_mismatch=tuple(san_mismatch),
        certified_hosts=tuple(san_hosts),
        firewall_status=fw_status,
        warnings=tuple(warnings),
    )
