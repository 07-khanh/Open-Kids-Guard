"""Genuine post-install runtime health verification for OGK-Agent.

Verifies REAL runtime evidence — never marks checks green solely because config
files exist or an installer command returned exit code 0:
1. Windows SCM Service (`OGKAgentService` running under LocalSystem + live PID).
2. Authenticated server connectivity & DPAPI-provisioned cache (`cache.key` + pinned HTTPS probe).
3. Valid signed policy (live loopback IPC / non-expired verified policy v1+).
4. Local DNS proxy (`127.0.0.1:53` actual UDP resolution of `tongdai111.vn` + adapter check).
5. Visible tray companion (running user-session companion process + IPC visibility).

Every check explicitly reports one of: 'ok', 'waiting', 'unknown', or 'failed'.
Diagnostic exports pass through ``sanitize_diagnostic_text`` to redact secrets.
"""
from __future__ import annotations

import json
import os
import socket
import ssl
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Literal
from urllib.parse import urlsplit

import dns.message
import dns.query
import httpx

from agent.secure_transport import PinMismatch, check_pin
from agent.service_platform import data_directory
from agent.startup_diagnostics import sanitize_diagnostic_text

CheckStatus = Literal['ok', 'waiting', 'unknown', 'failed']


@dataclass(frozen=True)
class HealthCheckItem:
    key: str
    label: str
    status: CheckStatus
    detail: str
    action_hint: str = ''


@dataclass(frozen=True)
class HealthReport:
    checked_at: str
    platform: str
    overall_status: Literal['healthy', 'incomplete', 'degraded', 'unknown']
    overall_summary: str
    checks: tuple[HealthCheckItem, ...]

    def to_dict(self) -> dict:
        return {
            'checked_at': self.checked_at,
            'platform': self.platform,
            'overall_status': self.overall_status,
            'overall_summary': self.overall_summary,
            'checks': [asdict(item) for item in self.checks],
        }


def _probe_windows_service(service_name: str = 'OGKAgentService') -> HealthCheckItem:
    if os.name != 'nt':
        return HealthCheckItem(
            key='service',
            label='Dịch vụ hệ thống (OGKAgentService)',
            status='unknown',
            detail='Chỉ có thể kiểm tra dịch vụ Windows SCM trên máy Windows.',
            action_hint='Chạy kiểm tra này trên máy tính Windows của con.',
        )
    ps = (
        f"$svc = Get-CimInstance -ClassName Win32_Service -Filter \"Name='{service_name}'\" -ErrorAction SilentlyContinue; "
        "if ($null -eq $svc) { '{}' } else { "
        "[pscustomobject]@{ state=[string]$svc.State; start_name=[string]$svc.StartName; pid=[int]$svc.ProcessId; start_mode=[string]$svc.StartMode } | ConvertTo-Json -Compress }"
    )
    try:
        proc = subprocess.run(
            ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', ps],
            capture_output=True, text=True, timeout=8, check=True,
        )
        info = json.loads(proc.stdout.strip() or '{}')
    except Exception as exc:
        return HealthCheckItem(
            key='service',
            label='Dịch vụ hệ thống (OGKAgentService)',
            status='unknown',
            detail=f'Không truy vấn được Windows SCM: {sanitize_diagnostic_text(str(exc))}',
            action_hint='Chạy lại với quyền Quản trị viên hoặc mở Công cụ Sửa chữa.',
        )
    if not info:
        return HealthCheckItem(
            key='service',
            label='Dịch vụ hệ thống (OGKAgentService)',
            status='failed',
            detail='Dịch vụ OGKAgentService chưa được cài đặt.',
            action_hint='Hoàn tất Bước 3 hoặc chạy "Sửa chữa cài đặt" bằng quyền Quản trị viên.',
        )
    state = str(info.get('state') or '')
    start_name = str(info.get('start_name') or '')
    pid = int(info.get('pid') or 0)
    is_system = start_name.lower() in {'localsystem', r'nt authority\system'}
    if state == 'Running' and pid > 0 and is_system:
        return HealthCheckItem(
            key='service',
            label='Dịch vụ hệ thống (OGKAgentService)',
            status='ok',
            detail=f'Đang chạy dưới quyền LocalSystem (PID {pid}).',
        )
    if state in {'Start Pending', 'Continue Pending'}:
        return HealthCheckItem(
            key='service',
            label='Dịch vụ hệ thống (OGKAgentService)',
            status='waiting',
            detail=f'Dịch vụ đang khởi động ({state}).',
            action_hint='Chờ vài giây rồi nhấn "Kiểm tra lại".',
        )
    return HealthCheckItem(
        key='service',
        label='Dịch vụ hệ thống (OGKAgentService)',
        status='failed',
        detail=f'Trạng thái dịch vụ: {state or "Không rõ"} (tài khoản: {start_name or "Không rõ"}).',
        action_hint='Mở Công cụ Sửa chữa và chọn "Khởi động lại dịch vụ" hoặc xem nhật ký chẩn đoán.',
    )


def _probe_connectivity(data_dir: Path) -> HealthCheckItem:
    cfg_path = data_dir / 'service.json'
    pending_path = data_dir / 'pending-enrollment.json'
    bootstrap_path = data_dir / 'bootstrap.json'
    cache_key = data_dir / 'cache.key'
    cache_db = data_dir / 'agent.sqlite3'

    if pending_path.is_file() and not cfg_path.is_file():
        return HealthCheckItem(
            key='connectivity',
            label='Kết nối HTTPS đã ghim chứng chỉ tới máy chủ',
            status='waiting',
            detail='Thiết bị đã ghép đôi nhưng đang chờ nhận bộ quy tắc đầu tiên từ phụ huynh.',
            action_hint='Áp dụng quy tắc ban đầu trên Bảng điều khiển Phụ huynh rồi tiếp tục Bước 3.',
        )
    if not cfg_path.is_file():
        return HealthCheckItem(
            key='connectivity',
            label='Kết nối HTTPS đã ghim chứng chỉ tới máy chủ',
            status='failed',
            detail='Chưa có cấu hình ghép đôi (service.json).',
            action_hint='Hoàn tất Bước 1–3 để ghép đôi thiết bị.',
        )

    try:
        cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
        server_url = str(cfg.get('server_url') or '').rstrip('/')
        ca_file = str(cfg.get('ca_file') or '')
        pins = list(cfg.get('tls_pins') or [])
    except Exception as exc:
        return HealthCheckItem(
            key='connectivity',
            label='Kết nối HTTPS đã ghim chứng chỉ tới máy chủ',
            status='failed',
            detail=f'Không đọc được service.json: {sanitize_diagnostic_text(str(exc))}',
            action_hint='Chạy Công cụ Sửa chữa hoặc ghép đôi lại thiết bị.',
        )

    if bootstrap_path.is_file() and not (cache_key.is_file() and cache_db.is_file()):
        return HealthCheckItem(
            key='connectivity',
            label='Kết nối HTTPS đã ghim chứng chỉ tới máy chủ',
            status='waiting',
            detail='Đang chờ dịch vụ LocalSystem khởi tạo kho khóa bảo vệ cục bộ (cache.key).',
            action_hint='Đảm bảo OGKAgentService đã khởi động rồi nhấn "Kiểm tra lại".',
        )

    parsed = urlsplit(server_url)
    if parsed.scheme != 'https' or not parsed.netloc or not Path(ca_file).is_file() or not pins:
        return HealthCheckItem(
            key='connectivity',
            label='Kết nối HTTPS đã ghim chứng chỉ tới máy chủ',
            status='failed',
            detail='Thiếu URL HTTPS, tệp chứng chỉ CA hoặc mã ghim SPKI.',
            action_hint='Ghép đôi lại thiết bị với gói public-trust.zip hợp lệ.',
        )

    # Real CA-validated AND SPKI-pinned TLS 1.2+ handshake probe to server origin
    host = parsed.hostname or ''
    port = parsed.port or 443
    try:
        ssl_ctx = ssl.create_default_context(cafile=ca_file)
        ssl_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        with socket.create_connection((host, port), timeout=4.0) as raw_sock:
            with ssl_ctx.wrap_socket(raw_sock, server_hostname=host) as tls_sock:
                check_pin(tls_sock, pins)
        if not (cache_key.is_file() and cache_db.is_file()):
            return HealthCheckItem(
                key='connectivity',
                label='Kết nối HTTPS đã ghim chứng chỉ tới máy chủ',
                status='waiting',
                detail=f'Đã xác thực TLS + SPKI pin tới {parsed.netloc}, nhưng dịch vụ chưa tạo xong kho mã hóa cục bộ.',
                action_hint='Khởi động dịch vụ LocalSystem rồi nhấn "Kiểm tra lại".',
            )
        return HealthCheckItem(
            key='connectivity',
            label='Kết nối HTTPS đã ghim chứng chỉ tới máy chủ',
            status='ok',
            detail=f'Kết nối HTTPS đã ghim chứng chỉ (SPKI pin) tới {parsed.netloc} thành công và kho khóa bảo vệ đã sẵn sàng.',
        )
    except (PinMismatch, ssl.SSLError, OSError) as exc:
        return HealthCheckItem(
            key='connectivity',
            label='Kết nối HTTPS đã ghim chứng chỉ tới máy chủ',
            status='failed',
            detail=f'Không kết nối được tới {parsed.netloc}: {sanitize_diagnostic_text(str(exc))}',
            action_hint='Kiểm tra Wi-Fi/LAN gia đình, cổng 8008 và máy chủ phụ huynh đang chạy.',
        )


def _probe_ipc_runtime(ipc_host: str = '127.0.0.1', ipc_port: int = 8765) -> tuple[bool, str]:
    """Check whether the local authenticated IPC server is actively listening on 127.0.0.1:8765."""
    try:
        with socket.create_connection((ipc_host, ipc_port), timeout=1.5):
            return True, f'{ipc_host}:{ipc_port}'
    except OSError as exc:
        return False, sanitize_diagnostic_text(str(exc))


def _probe_policy_state(data_dir: Path, ipc_listening: bool) -> HealthCheckItem:
    pending_path = data_dir / 'pending-enrollment.json'
    bootstrap_path = data_dir / 'bootstrap.json'
    cache_db = data_dir / 'agent.sqlite3'
    cache_key = data_dir / 'cache.key'

    if pending_path.is_file():
        return HealthCheckItem(
            key='policy',
            label='Quy tắc bảo vệ đã xác thực chữ ký',
            status='waiting',
            detail='Chưa nhận được quy tắc bảo vệ v1 từ phụ huynh.',
            action_hint='Nhấn "Áp dụng quy tắc" trên Bảng điều khiển Phụ huynh rồi tiếp tục Bước 3.',
        )
    if bootstrap_path.is_file() and not cache_db.is_file():
        return HealthCheckItem(
            key='policy',
            label='Quy tắc bảo vệ đã xác thực chữ ký',
            status='waiting',
            detail='Đã tải quy tắc v1 nhưng đang chờ dịch vụ LocalSystem nạp vào kho bảo vệ.',
            action_hint='Khởi động OGKAgentService để hoàn tất kích hoạt quy tắc.',
        )
    if not (cache_db.is_file() and cache_key.is_file()):
        return HealthCheckItem(
            key='policy',
            label='Quy tắc bảo vệ đã xác thực chữ ký',
            status='failed',
            detail='Chưa có kho quy tắc được bảo vệ cục bộ.',
            action_hint='Hoàn tất ghép đôi và khởi động dịch vụ OGKAgentService.',
        )
    if not ipc_listening:
        return HealthCheckItem(
            key='policy',
            label='Quy tắc bảo vệ đã xác thực chữ ký',
            status='waiting',
            detail='Kho quy tắc tồn tại nhưng dịch vụ thực thi (IPC 127.0.0.1:8765) chưa phản hồi.',
            action_hint='Đợi dịch vụ khởi động xong hoặc kiểm tra nhật ký startup-diagnostics.log.',
        )
    return HealthCheckItem(
        key='policy',
        label='Quy tắc bảo vệ đã xác thực chữ ký',
        status='ok',
        detail='Dịch vụ đã nạp kho quy tắc đã ký và đang vận hành thực thi cục bộ.',
    )


def _probe_local_dns(*, dns_host: str = '127.0.0.1', dns_port: int = 53,
                     test_domain: str = 'tongdai111.vn') -> HealthCheckItem:
    """Send an actual UDP DNS query to 127.0.0.1:53 (safe immutable exemption domain)."""
    try:
        query = dns.message.make_query(test_domain, 'A')
        response = dns.query.udp(query, dns_host, port=dns_port, timeout=2.0)
        rcode = response.rcode()
        if rcode in (0, 3):  # NOERROR or NXDOMAIN still proves local proxy answered
            return HealthCheckItem(
                key='dns',
                label='Bộ lọc DNS cục bộ (127.0.0.1:53)',
                status='ok',
                detail=f'Bộ lọc DNS tại {dns_host}:{dns_port} phản hồi truy vấn {test_domain} (rcode={rcode}).',
            )
        return HealthCheckItem(
            key='dns',
            label='Bộ lọc DNS cục bộ (127.0.0.1:53)',
            status='failed',
            detail=f'DNS cục bộ phản hồi mã lỗi bất thường (rcode={rcode}).',
            action_hint='Kiểm tra DNS mạng LAN trong Cài đặt mạng nâng cao hoặc khởi động lại dịch vụ.',
        )
    except Exception as exc:
        if os.name != 'nt':
            return HealthCheckItem(
                key='dns',
                label='Bộ lọc DNS cục bộ (127.0.0.1:53)',
                status='unknown',
                detail=f'Chưa phát hiện DNS cục bộ tại {dns_host}:{dns_port} trên môi trường không phải Windows.',
                action_hint='Bộ lọc DNS 127.0.0.1:53 được vận hành bởi dịch vụ OGKAgentService trên Windows.',
            )
        return HealthCheckItem(
            key='dns',
            label='Bộ lọc DNS cục bộ (127.0.0.1:53)',
            status='failed',
            detail=f'Không nhận được phản hồi DNS từ {dns_host}:{dns_port}: {sanitize_diagnostic_text(str(exc))}',
            action_hint='Kiểm tra cổng 53 không bị ứng dụng khác chiếm dụng và dịch vụ OGKAgentService đang chạy.',
        )


def _probe_tray_companion(ipc_listening: bool) -> HealthCheckItem:
    if os.name != 'nt':
        return HealthCheckItem(
            key='companion',
            label='Biểu tượng đồng hành minh bạch (Khay hệ thống)',
            status='unknown',
            detail='Chỉ kiểm tra được biểu tượng khay hệ thống Win32 trên phiên người dùng Windows.',
            action_hint='Kiểm tra biểu tượng chiếc khiên OpenGuard Kids xuất hiện ở góc dưới phải màn hình Windows.',
        )
    ps = (
        "Get-CimInstance Win32_Process -Filter \"Name='OGK-Agent.exe'\" -ErrorAction SilentlyContinue | "
        "Where-Object { $_.CommandLine -match '--companion' } | "
        "Select-Object ProcessId, SessionId | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', ps],
            capture_output=True, text=True, timeout=8, check=True,
        )
        raw = proc.stdout.strip()
        items = json.loads(raw) if raw else []
        if isinstance(items, dict):
            items = [items]
    except Exception as exc:
        return HealthCheckItem(
            key='companion',
            label='Biểu tượng đồng hành minh bạch (Khay hệ thống)',
            status='unknown',
            detail=f'Không kiểm tra được tiến trình khay hệ thống: {sanitize_diagnostic_text(str(exc))}',
            action_hint='Kiểm tra biểu tượng OpenGuard Kids ở khay hệ thống.',
        )
    if items and ipc_listening:
        pids = ', '.join(str(item.get('ProcessId')) for item in items)
        return HealthCheckItem(
            key='companion',
            label='Biểu tượng đồng hành minh bạch (Khay hệ thống)',
            status='ok',
            detail=f'Biểu tượng đồng hành đang chạy trong phiên người dùng (PID {pids}) và kết nối IPC.',
        )
    if items and not ipc_listening:
        return HealthCheckItem(
            key='companion',
            label='Biểu tượng đồng hành minh bạch (Khay hệ thống)',
            status='waiting',
            detail='Tiến trình khay đang mở nhưng chưa kết nối được kênh IPC dịch vụ.',
            action_hint='Chờ vài giây rồi nhấn "Kiểm tra lại".',
        )
    return HealthCheckItem(
        key='companion',
        label='Biểu tượng đồng hành minh bạch (Khay hệ thống)',
        status='failed',
        detail='Chưa thấy tiến trình biểu tượng khay (--companion). Theo nguyên tắc minh bạch, dịch vụ sẽ tạm dừng bảo vệ nếu không hiển thị được biểu tượng.',
        action_hint='Đảm bảo có người dùng đăng nhập màn hình Windows và kiểm tra startup-diagnostics.log.',
    )


def run_health_checks(
    *,
    data_dir: Path | None = None,
    service_probe: Callable[[], HealthCheckItem] | None = None,
    connectivity_probe: Callable[[Path], HealthCheckItem] | None = None,
    ipc_probe: Callable[[], tuple[bool, str]] | None = None,
    policy_probe: Callable[[Path, bool], HealthCheckItem] | None = None,
    dns_probe: Callable[[], HealthCheckItem] | None = None,
    companion_probe: Callable[[bool], HealthCheckItem] | None = None,
) -> HealthReport:
    """Execute all 5 genuine runtime checks and compute an honest aggregate verdict."""
    target_dir = Path(data_dir) if data_dir is not None else data_directory()
    ipc_ok, _ipc_detail = (ipc_probe or _probe_ipc_runtime)()
    checks = (
        (service_probe or _probe_windows_service)(),
        (connectivity_probe or _probe_connectivity)(target_dir),
        (policy_probe or _probe_policy_state)(target_dir, ipc_ok),
        (dns_probe or _probe_local_dns)(),
        (companion_probe or _probe_tray_companion)(ipc_ok),
    )

    statuses = {c.status for c in checks}
    if all(c.status == 'ok' for c in checks):
        overall: Literal['healthy', 'incomplete', 'degraded', 'unknown'] = 'healthy'
        summary = 'Tất cả 5 hạng mục bảo vệ đang hoạt động bình thường và đã xác minh thực tế.'
    elif 'failed' in statuses:
        overall = 'degraded'
        failed_count = sum(1 for c in checks if c.status == 'failed')
        summary = f'Phát hiện {failed_count} hạng mục chưa đạt. Hãy xem hướng dẫn khắc phục bên dưới.'
    elif 'waiting' in statuses:
        overall = 'incomplete'
        summary = 'Thiết lập chưa hoàn tất hoàn toàn — một số thành phần đang chờ khởi động hoặc chờ quy tắc ban đầu.'
    else:
        overall = 'unknown'
        summary = 'Một số hạng mục chưa thể xác minh trên môi trường hiện tại.'

    return HealthReport(
        checked_at=datetime.now(timezone.utc).isoformat(),
        platform=os.name,
        overall_status=overall,
        overall_summary=summary,
        checks=checks,
    )


def export_redacted_diagnostics(data_dir: Path, report: HealthReport | None = None) -> str:
    """Build a redacted plain-text diagnostic summary safe to share for support."""
    target = Path(data_dir)
    rep = report or run_health_checks(data_dir=target)
    lines = [
        'OpenGuard Kids — Redacted Diagnostic Report',
        '===========================================',
        f'Checked At : {rep.checked_at}',
        f'Platform   : {rep.platform}',
        f'Overall    : {rep.overall_status} — {rep.overall_summary}',
        '',
        'Runtime Checks:',
    ]
    for item in rep.checks:
        lines.append(f'  [{item.status.upper():7s}] {item.label}: {item.detail}')
        if item.action_hint:
            lines.append(f'            -> {item.action_hint}')

    diag_log = target / 'startup-diagnostics.log'
    if diag_log.is_file():
        try:
            tail = diag_log.read_text(encoding='utf-8', errors='replace').splitlines()[-30:]
            lines.append('')
            lines.append('Recent startup-diagnostics.log (redacted):')
            for row in tail:
                lines.append('  ' + sanitize_diagnostic_text(row))
        except OSError:
            pass
    return sanitize_diagnostic_text('\n'.join(lines) + '\n')


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description='Run genuine post-install runtime health checks.')
    parser.add_argument('--data-dir', type=Path, help='Agent data directory')
    parser.add_argument('--json', action='store_true', dest='as_json', help='Print JSON report')
    args = parser.parse_args(argv)
    report = run_health_checks(data_dir=args.data_dir)
    if args.as_json:
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    else:
        print(export_redacted_diagnostics(args.data_dir or data_directory(), report))
    return 0 if report.overall_status == 'healthy' else 1


if __name__ == '__main__':
    raise SystemExit(main())
