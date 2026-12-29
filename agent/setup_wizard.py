"""Guided 4-step parent-controlled Windows setup and enrollment wizard for OGK-Agent.

Follows conventional desktop installer patterns (Step 1: Connect to Family Server,
Step 2: Verify Server Trust, Step 3: Pair & Configure Device, Step 4: Verify
Runtime Health) while strictly preserving all security and transparency invariants:
- Explicit Windows Administrator elevation & consent check (no silent install).
- Address-only LAN discovery (P1): supplies candidate HTTPS server hints only,
  handles multiple servers/adapters/isolation gracefully, and NEVER installs
  certificates or establishes trust.
- Parent-verified server trust: computes the real SHA-256 certificate fingerprint
  and SPKI pin from cert.pem, displays grouped Safety Code alongside the full
  64-char SHA-256, verifies consistency with trust.json, and requires explicit
  parent confirmation BEFORE sending pairing credentials.
- Resumable enrollment: preserves protected pending-enrollment.json across
  network drops, wizard restarts, policy timeouts, and Windows reboots without
  creating duplicate or orphan devices.
- Preserves LocalSystem DPAPI key binding: never touches LocalCache or DPAPI as
  the interactive administrator; installs/starts OGKAgentService as LocalSystem
  and deletes plaintext bootstrap.json only after LocalSystem creates cache.key
  and agent.sqlite3.
- Genuine 5-point post-install runtime health verification.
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
import sqlite3
import stat
import subprocess
import sys
import threading
import time
import webbrowser
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization

from agent.enroll import (
    cancel_pending_enrollment,
    enroll as run_enrollment,
    inspect_enrollment_state,
    resume_pending_enrollment,
)
from agent.error_messages import translate_error
from agent.health_check import export_redacted_diagnostics, run_health_checks
from agent.service_platform import data_directory
from agent.trust import validate_trust
from shared.lan_discovery_v1 import DiscoveredServer, discover_v1_servers

INSTALLED_CERT_THUMBPRINT_FILE = 'installed-cert-thumbprint.txt'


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


def format_safety_code(hex_digest: str) -> str:
    """Format the leading 16 hex chars of SHA-256 as a grouped visual aid alongside the full fingerprint."""
    cleaned = ''.join(ch for ch in str(hex_digest or '').upper() if ch in '0123456789ABCDEF')
    if len(cleaned) < 16:
        return ''
    prefix = cleaned[:16]
    return ' · '.join(prefix[i:i + 4] for i in range(0, 16, 4))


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
        norm_entered = entered_prefix.strip().lower().replace(':', '').replace(' ', '').replace('·', '')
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


def find_candidate_trust_archives(search_dirs: list[Path] | None = None) -> list[Path]:
    """Scan common download/installer locations for untrusted candidate public-trust.zip files.

    Candidates remain strictly untrusted until validated via inspect_trust_material()
    and explicitly confirmed out of band by the parent in Step 2.
    """
    dirs = list(search_dirs) if search_dirs is not None else [
        Path.home() / 'Downloads',
        Path.cwd(),
        Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[1],
    ]
    found: list[Path] = []
    seen: set[Path] = set()
    for folder in dirs:
        try:
            if not folder.is_dir():
                continue
            for name in ('public-trust.zip',):
                candidate = (folder / name).resolve()
                if candidate.is_file() and candidate not in seen:
                    seen.add(candidate)
                    found.append(candidate)
        except OSError:
            continue
    return found


_ALLOWED_TRUST_ARCHIVE_FILES = {'cert.pem', 'trust.json', 'VERIFICATION.txt'}
_MAX_TRUST_ENTRY_BYTES = 256 * 1024


def extract_public_trust_zip(zip_path: Path, dest_dir: Path) -> tuple[Path, Path]:
    """Safely extract ONLY allowlisted public trust files from public-trust.zip.

    Rejects path traversal, symlinks, unexpected files, and oversized entries,
    and cross-checks cert.pem against trust.json before returning.
    """
    archive_path = Path(zip_path).resolve()
    if not archive_path.is_file():
        raise FileNotFoundError(f'Public trust archive not found: {archive_path}')

    extracted: dict[str, bytes] = {}
    with zipfile.ZipFile(archive_path, 'r') as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            raw_name = info.filename
            if '\\' in raw_name or raw_name.startswith('/'):
                raise ValueError(f'Unsafe archive path in public-trust.zip: {raw_name}')
            posix = PurePosixPath(raw_name)
            parts = posix.parts
            if '..' in parts or not parts:
                raise ValueError(f'Path traversal rejected in public-trust.zip: {raw_name}')
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ValueError(f'Symlink entry rejected in public-trust.zip: {raw_name}')
            if len(parts) == 1:
                filename = parts[0]
            elif len(parts) == 2 and parts[0] == 'public-trust':
                filename = parts[1]
            else:
                raise ValueError(f'Unexpected entry in public-trust.zip: {raw_name}')
            if filename not in _ALLOWED_TRUST_ARCHIVE_FILES:
                raise ValueError(f'Disallowed file in public-trust.zip: {filename}')
            if info.file_size > _MAX_TRUST_ENTRY_BYTES:
                raise ValueError(f'Oversized file in public-trust.zip: {filename}')
            with archive.open(info, 'r') as stream:
                data = stream.read(_MAX_TRUST_ENTRY_BYTES + 1)
            if len(data) > _MAX_TRUST_ENTRY_BYTES:
                raise ValueError(f'Oversized decompressed file in public-trust.zip: {filename}')
            extracted[filename] = data

    if 'cert.pem' not in extracted or 'trust.json' not in extracted:
        raise ValueError('public-trust.zip must contain both cert.pem and trust.json')

    out_dir = Path(dest_dir).resolve()
    if os.name == 'nt':
        from agent.platform_adapters import WindowsProtectedFiles
        WindowsProtectedFiles(out_dir)
    else:
        out_dir.mkdir(parents=True, exist_ok=True)
        out_dir.chmod(0o700)

    written: list[Path] = []
    try:
        for name, data in extracted.items():
            target = out_dir / name
            target.write_bytes(data)
            if os.name != 'nt':
                target.chmod(0o600)
            written.append(target)
        ca_path = out_dir / 'cert.pem'
        trust_path = out_dir / 'trust.json'
        # Fail closed if cert.pem and trust.json do not match.
        inspect_trust_material(ca_path, trust_path)
        return ca_path, trust_path
    except Exception:
        for path in written:
            path.unlink(missing_ok=True)
        raise


def _win_no_window_kwargs(run_cmd) -> dict:
    if os.name == 'nt' and run_cmd is subprocess.run:
        return {'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0)}
    return {}


def read_ca_windows_sha1(ca_file: Path) -> str:
    """Return Windows-formatted uppercase grouped SHA-1 thumbprint for a PEM certificate."""
    try:
        cert = x509.load_pem_x509_certificate(Path(ca_file).read_bytes())
        h = cert.fingerprint(hashes.SHA1()).hex().upper()
        return ' '.join(h[i:i + 8] for i in range(0, len(h), 8))
    except Exception:
        return ''


def is_cert_trusted_in_windows_stores(
    ca_file: Path,
    *,
    run_cmd=subprocess.run,
    is_windows_override: bool | None = None,
) -> bool:
    """Read-only check whether the exact CA certificate exists in LocalMachine\\Root or CurrentUser\\Root."""
    on_windows = (os.name == 'nt') if is_windows_override is None else bool(is_windows_override)
    if not on_windows:
        return False
    ca_path = Path(ca_file)
    if not ca_path.is_file():
        return False
    try:
        cert = x509.load_pem_x509_certificate(ca_path.read_bytes())
        thumbprint_sha1 = cert.fingerprint(hashes.SHA1()).hex().lower()
    except Exception:
        return False
    for args in (
        ['certutil.exe', '-verifystore', 'Root', thumbprint_sha1],
        ['certutil.exe', '-user', '-verifystore', 'Root', thumbprint_sha1],
    ):
        try:
            probe = run_cmd(args, check=False, capture_output=True, text=True, **_win_no_window_kwargs(run_cmd))
            if getattr(probe, 'returncode', 1) == 0:
                return True
        except Exception:
            continue
    return False


def install_local_cert_explicit(
    ca_file: Path,
    *,
    data_dir: Path,
    fingerprint_confirmed: bool,
    run_cmd=subprocess.run,
    is_windows_override: bool | None = None,
) -> dict:
    """Explicitly install the parent-verified local household cert into Windows Root store
    and record ownership metadata for safe lifecycle removal during uninstall.

    NEVER called silently: fails closed unless ``fingerprint_confirmed=True``.
    Checks whether the certificate was already present in Root before installing so
    uninstall never deletes a pre-existing certificate.
    """
    if not fingerprint_confirmed:
        raise PermissionError('Parent must confirm certificate SHA-256 fingerprint before trusting locally.')
    ca_path = Path(ca_file).resolve()
    if not ca_path.is_file():
        raise FileNotFoundError(f'Certificate file not found: {ca_path}')
    cert = x509.load_pem_x509_certificate(ca_path.read_bytes())
    thumbprint_sha1 = cert.fingerprint(hashes.SHA1()).hex().lower()

    on_windows = (os.name == 'nt') if is_windows_override is None else bool(is_windows_override)
    if not on_windows:
        raise OSError('Windows certificate store installation is only supported on Windows.')

    # Check if this exact certificate thumbprint is already present in LocalMachine\Root.
    probe = run_cmd(
        ['certutil.exe', '-verifystore', 'Root', thumbprint_sha1],
        check=False, capture_output=True, text=True,
    )
    preexisting = (getattr(probe, 'returncode', 1) == 0)
    if not preexisting:
        run_cmd(['certutil.exe', '-addstore', '-f', 'Root', str(ca_path)], check=True, capture_output=True, text=True)

    target_dir = Path(data_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    record = {
        'thumbprint': thumbprint_sha1,
        'installed_by': 'ogk-agent',
        'preexisting': preexisting,
    }
    (target_dir / INSTALLED_CERT_THUMBPRINT_FILE).write_text(
        json.dumps(record, indent=2) + '\n', encoding='utf-8'
    )
    return record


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
        no_window = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
        proc = subprocess.run(
            ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', ps_script],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
            creationflags=no_window,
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


_REQUIRED_PROVISIONED_KEYS = frozenset({'policy', 'tokens', 'counter', 'clock'})


def _is_cache_provisioned(cache_db: Path) -> bool:
    """Return True only after LocalSystem commits provisioned state into agent.sqlite3.

    Inspects plaintext key names in the SQLite ``state`` table in query-only mode without
    touching DPAPI or encrypted payloads. Prevents AMD64-M1-001 where Setup Wizard deleted
    bootstrap.json the instant LocalCache created an empty database before provision() ran.
    """
    if not cache_db.is_file():
        return False
    conn = None
    try:
        conn = sqlite3.connect(str(cache_db), timeout=1.0)
        conn.execute('PRAGMA query_only = ON')
        rows = conn.execute(
            "SELECT key FROM state WHERE key IN ('policy', 'tokens', 'counter', 'clock')"
        ).fetchall()
        return {row[0] for row in rows} >= _REQUIRED_PROVISIONED_KEYS
    except sqlite3.Error:
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def verify_and_cleanup_bootstrap(
    data_dir: Path,
    bootstrap_path: Path,
    *,
    timeout_seconds: float = 30.0,
    poll_interval: float = 0.5,
) -> bool:
    """Wait for LocalSystem to provision cache.key + committed policy/tokens/counter/clock
    in agent.sqlite3, then ensure plaintext bootstrap.json is removed."""
    target_dir = Path(data_dir)
    boot = Path(bootstrap_path)
    cache_key = target_dir / 'cache.key'
    cache_db = target_dir / 'agent.sqlite3'
    deadline = time.monotonic() + max(0.0, timeout_seconds)
    while True:
        if cache_key.is_file() and _is_cache_provisioned(cache_db):
            boot.unlink(missing_ok=True)
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(poll_interval)


def _is_windows() -> bool:
    return os.name == 'nt'


def default_protected_install_root() -> Path:
    program_files = os.environ.get('ProgramFiles') or r'C:\Program Files'
    return (Path(program_files) / 'OGK-Agent').resolve()


def resolve_active_agent_exe(protected_root: Path | None = None) -> Path:
    """Resolve the active OGK-Agent.exe inside protected_root, honoring active-release.txt."""
    root = (protected_root or default_protected_install_root()).resolve()
    marker = root / 'active-release.txt'
    if marker.is_file():
        try:
            raw = marker.read_text(encoding='ascii', errors='ignore').splitlines()[0].strip()
            if raw:
                candidate = Path(raw).resolve()
                if is_protected_install_location(candidate, protected_root=root):
                    return candidate
        except (IndexError, OSError, ValueError):
            pass
    return root / 'OGK-Agent.exe'


def is_protected_install_location(exe_path: Path, *, protected_root: Path | None = None) -> bool:
    """Ensure LocalSystem service executables reside strictly inside the protected Program Files root."""
    root = (protected_root or default_protected_install_root()).resolve()
    resolved_exe = Path(exe_path).resolve()
    try:
        resolved_exe.relative_to(root)
    except ValueError:
        return False
    return resolved_exe.is_file()


def install_and_start_windows_service(
    exe_path: Path,
    *,
    protected_root: Path | None = None,
    run_cmd=None,
) -> None:
    """Install or update OGKAgentService under LocalSystem from a protected Program Files path only,
    verify/apply restrictive NTFS ACLs, configure safe SCM recovery, and start it."""
    if not _is_windows():
        raise OSError('Windows SCM service installation requires Windows')
    runner = run_cmd or subprocess.run
    root = (protected_root or default_protected_install_root()).resolve()
    resolved_exe = Path(exe_path).resolve()
    if not is_protected_install_location(resolved_exe, protected_root=root):
        raise PermissionError(
            f'Refusing to install LocalSystem service from unprotected path ({resolved_exe}). '
            f'Install OGK-Agent into {root} (Program Files) via CaiDat_MayCon.bat or install-windows.ps1 first.'
        )
    no_window = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
    runner(
        [
            'icacls.exe', str(root), '/inheritance:r', '/grant:r',
            'SYSTEM:(OI)(CI)F', 'Administrators:(OI)(CI)F', 'Users:(OI)(CI)RX',
        ],
        check=True,
        creationflags=no_window,
    )
    exe = str(resolved_exe)
    query = runner(
        ['sc.exe', 'query', 'OGKAgentService'],
        check=False,
        capture_output=True,
        text=True,
        creationflags=no_window,
    )
    if getattr(query, 'returncode', None) == 0:
        # Handle existing service cleanly (avoids ERROR_SERVICE_EXISTS 1073 on re-pair/resume/upgrade).
        runner([exe, 'stop'], check=False, capture_output=True, text=True, creationflags=no_window)
        runner([exe, '--startup', 'auto', 'update'], check=True, creationflags=no_window)
    else:
        install_res = runner(
            [exe, '--startup', 'auto', 'install'],
            check=False,
            capture_output=True,
            text=True,
            creationflags=no_window,
        )
        install_rc = getattr(install_res, 'returncode', 0)
        if install_rc != 0:
            err_text = f'{getattr(install_res, "stdout", "") or ""} {getattr(install_res, "stderr", "") or ""}'
            if '1073' in err_text or 'already exists' in err_text.lower():
                runner([exe, 'stop'], check=False, capture_output=True, text=True, creationflags=no_window)
                runner([exe, '--startup', 'auto', 'update'], check=True, creationflags=no_window)
            else:
                raise subprocess.CalledProcessError(
                    install_rc,
                    [exe, '--startup', 'auto', 'install'],
                    output=getattr(install_res, 'stdout', None),
                    stderr=getattr(install_res, 'stderr', None),
                )
    runner(
        [
            'sc.exe', 'failure', 'OGKAgentService',
            'reset=', '86400',
            'actions=', 'restart/5000/restart/15000//0',
        ],
        check=True,
        creationflags=no_window,
    )
    runner(['sc.exe', 'failureflag', 'OGKAgentService', '0'], check=True, creationflags=no_window)
    runner([exe, 'start'], check=True, creationflags=no_window)


def _finalize_service_activation(
    *,
    data_dir: Path,
    bootstrap_file: Path,
    install_service: bool,
    service_exe: Path | None,
    emit,
) -> bool:
    if not install_service:
        return False
    if os.name != 'nt':
        raise OSError('Service installation is only supported on Windows')
    target_exe = service_exe or (Path(sys.executable) if getattr(sys, 'frozen', False) else None)
    if target_exe is None:
        raise ValueError('Frozen OGK-Agent.exe path is required for service installation')
    emit('Đang cài đặt và khởi động dịch vụ LocalSystem (OGKAgentService)...')
    install_and_start_windows_service(target_exe)
    emit('Đang chờ LocalSystem tạo khóa bảo vệ cục bộ (cache.key) và dọn tệp bootstrap...')
    cleaned = verify_and_cleanup_bootstrap(data_dir, bootstrap_file, timeout_seconds=30.0)
    if cleaned:
        emit('Hoàn tất! Dịch vụ đang chạy dưới quyền LocalSystem và biểu tượng khay sẽ hiển thị cho trẻ.')
    else:
        emit('Cảnh báo: Dịch vụ đã khởi động nhưng chưa thấy cache.key; hãy chuyển sang Bước 4 để kiểm tra sức khỏe.')
    return cleaned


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
    wait_policy_seconds: float = 300.0,
    poll_interval: float = 2.0,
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
        wait_policy_seconds=wait_policy_seconds,
        poll_interval=poll_interval,
        transport_factory=transport_factory,
        status_output=emit,
    ))
    result['certificate_fingerprint'] = summary.certificate_fingerprint
    result['bootstrap_cleaned'] = _finalize_service_activation(
        data_dir=data_dir,
        bootstrap_file=Path(result['bootstrap_file']),
        install_service=install_service,
        service_exe=service_exe,
        emit=emit,
    )
    return result


def run_guided_resume(
    *,
    data_dir: Path,
    consent_confirmed: bool,
    install_service: bool = False,
    service_exe: Path | None = None,
    wait_policy_seconds: float = 300.0,
    poll_interval: float = 2.0,
    transport_factory=None,
    status_output=None,
) -> dict:
    """Resume an interrupted pending-policy or pending-service setup without re-pairing."""
    if not consent_confirmed:
        raise PermissionError('Administrator consent is required before resuming setup.')
    emit = status_output or (lambda msg: None)
    state_info = inspect_enrollment_state(data_dir)
    if state_info['state'] == 'pending_service':
        boot = Path(state_info['bootstrap_file'])
        cfg = json.loads(Path(state_info['service_config']).read_text(encoding='utf-8'))
        cleaned = _finalize_service_activation(
            data_dir=data_dir,
            bootstrap_file=boot,
            install_service=install_service,
            service_exe=service_exe,
            emit=emit,
        )
        return {
            'device_id': cfg.get('identity', {}).get('device_id', ''),
            'child_id': cfg.get('identity', {}).get('child_id', ''),
            'service_config': state_info['service_config'],
            'bootstrap_file': str(boot),
            'bootstrap_cleaned': cleaned,
            'resumed_stage': 'pending_service',
        }
    if state_info['state'] != 'pending_policy':
        raise FileNotFoundError('Không tìm thấy phiên ghép đôi đang chờ hoàn tất.')

    emit('Đang tiếp tục nhận quy tắc ban đầu cho thiết bị đã ghép đôi (không cần mã mới)...')
    result = asyncio.run(resume_pending_enrollment(
        data_dir=data_dir,
        wait_policy_seconds=wait_policy_seconds,
        poll_interval=poll_interval,
        transport_factory=transport_factory,
        status_output=emit,
    ))
    result['resumed_stage'] = 'pending_policy'
    result['bootstrap_cleaned'] = _finalize_service_activation(
        data_dir=data_dir,
        bootstrap_file=Path(result['bootstrap_file']),
        install_service=install_service,
        service_exe=service_exe,
        emit=emit,
    )
    return result


def launch_tk_wizard(
    *,
    default_trust_dir: Path | None = None,
    data_dir: Path | None = None,
    initial_step: int = 1,
    preview_mode: bool = False,
) -> int:
    """Launch the conventional 4-step desktop setup wizard for parents/administrators."""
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
    from tkinter import filedialog, messagebox, ttk

    if os.name == 'nt' and not preview_mode and not is_windows_admin():
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            'OpenGuard Kids — Cần quyền Quản trị viên',
            'Trình cài đặt OGK-Agent cần chạy với quyền Administrator (Run as Administrator) '
            'để thiết lập ACL bảo vệ và dịch vụ LocalSystem.\n\n'
            'Vui lòng nhấp chuột phải và chọn "Run as administrator".',
        )
        root.destroy()
        return 1

    target_data_dir = Path(data_dir) if data_dir is not None else data_directory()
    adapters = detect_windows_network_defaults()
    candidates = find_candidate_trust_archives()

    root = tk.Tk()
    root.title('OpenGuard Kids — Trình thiết lập máy con')
    root.geometry('780x650')
    root.minsize(680, 560)
    root.configure(bg=COLORS['canvas'])
    apply_brand_icon(tk, root)
    configure_ttk_styles(root)

    # Shared wizard state
    state = {
        'step': max(1, min(4, int(initial_step))),
        'busy': False,
        'summary': None,
        'discovered': [],
        'last_result': None,
        'last_health': None,
        'advanced_open': False,
        'show_code': True,
        'cert_trusted_locally': False,
    }

    consent_var = tk.BooleanVar(value=bool(preview_mode))
    fp_confirm_var = tk.BooleanVar(value=False)
    ca_var = tk.StringVar(value='')
    trust_var = tk.StringVar(value='')
    url_var = tk.StringVar(value='https://192.168.1.10:8008/api/v1')
    code_var = tk.StringVar(value='')
    dns_var = tk.StringVar(value=(adapters[0]['dns'][0] if adapters and adapters[0]['dns'] else '192.168.1.1'))
    iface_var = tk.StringVar(
        value=', '.join(str(a['interface_index']) for a in adapters[:1]) if adapters else '1'
    )
    prefix_var = tk.StringVar(value='')
    install_svc_var = tk.BooleanVar(value=(os.name == 'nt' and getattr(sys, 'frozen', False)))
    discovery_status_var = tk.StringVar(value='Nhấn "Tìm máy chủ trong mạng LAN" hoặc nhập địa chỉ HTTPS thủ công.')
    trust_source_var = tk.StringVar(value='Chưa chọn gói tin cậy public-trust.zip.')
    step3_status_var = tk.StringVar(value='Sẵn sàng ghép đôi thiết bị.')
    step3_error_var = tk.StringVar(value='')
    step3_hint_var = tk.StringVar(value='')

    # --- Top Brand Header ---
    header = tk.Frame(root, bg=COLORS['surface'], padx=22, pady=12)
    header.pack(fill='x')
    draw_brand_shield(tk, header, size=32, bg=COLORS['surface']).pack(side='left', padx=(0, 12))
    head_text = tk.Frame(header, bg=COLORS['surface'])
    head_text.pack(side='left')
    tk.Label(head_text, text='OpenGuard Kids', font=FONTS['title'],
             fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w')
    tk.Label(head_text, text='Trình thiết lập máy tính Windows của con (4 bước)', font=FONTS['caption'],
             fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(anchor='w')

    # --- Horizontal 4-Step Progress Bar ---
    stepper_bar = tk.Frame(root, bg=COLORS['subtle'], padx=22, pady=10)
    stepper_bar.pack(fill='x')
    tk.Frame(root, bg=COLORS['border'], height=1).pack(fill='x')

    STEP_TITLES = [
        (1, '1. Kết nối máy chủ'),
        (2, '2. Xác thực chứng chỉ'),
        (3, '3. Ghép đôi thiết bị'),
        (4, '4. Kiểm tra sức khỏe'),
    ]
    step_badge_widgets: dict[int, tuple] = {}
    for idx, label_text in STEP_TITLES:
        pill_frame = tk.Frame(stepper_bar, bg=COLORS['subtle'])
        pill_frame.pack(side='left', expand=True, fill='x', padx=(0 if idx == 1 else 6, 0))
        lbl = tk.Label(
            pill_frame,
            text=label_text,
            font=FONTS['caption'],
            padx=10,
            pady=5,
            bd=1,
            relief='solid',
        )
        lbl.pack(fill='x')
        step_badge_widgets[idx] = (pill_frame, lbl)

    def update_stepper() -> None:
        cur = state['step']
        for idx, (_frame, lbl) in step_badge_widgets.items():
            title = STEP_TITLES[idx - 1][1]
            if idx < cur:
                lbl.configure(
                    text=f'✓ {title}',
                    bg=COLORS['success_soft'],
                    fg=COLORS['success_ink'],
                    font=FONTS['caption'],
                )
            elif idx == cur:
                lbl.configure(
                    text=title,
                    bg=COLORS['primary'],
                    fg=COLORS['on_primary'],
                    font=FONTS['body_bold'],
                )
            else:
                lbl.configure(
                    text=title,
                    bg=COLORS['surface'],
                    fg=COLORS['text_muted'],
                    font=FONTS['caption'],
                )

    # --- Scrollable Center Body ---
    outer = tk.Frame(root, bg=COLORS['canvas'])
    outer.pack(fill='both', expand=True)
    canvas = tk.Canvas(outer, bg=COLORS['canvas'], highlightthickness=0, bd=0)
    scrollbar = ttk.Scrollbar(outer, orient='vertical', command=canvas.yview, style='OGK.Vertical.TScrollbar')
    body = tk.Frame(canvas, bg=COLORS['canvas'], padx=22, pady=16)
    body_window = canvas.create_window((0, 0), window=body, anchor='nw')
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.pack(side='left', fill='both', expand=True)
    scrollbar.pack(side='right', fill='y')
    body.bind('<Configure>', lambda _e: canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>', lambda e: canvas.itemconfigure(body_window, width=e.width))

    # --- Fixed Bottom Desktop Installer Footer ---
    tk.Frame(root, bg=COLORS['border'], height=1).pack(fill='x')
    footer = tk.Frame(root, bg=COLORS['surface'], padx=22, pady=12)
    footer.pack(fill='x')

    def on_cancel() -> None:
        if state['busy']:
            if not messagebox.askyesno(
                'Đang xử lý',
                'Quá trình ghép đôi đang diễn ra. Nếu thoát ngay, thiết lập sẽ lưu trạng thái chờ để tiếp tục lần sau.\n\nBạn có chắc chắn muốn đóng?',
            ):
                return
        root.destroy()

    cancel_btn = make_button(tk, footer, 'Hủy', on_cancel, variant='outline', padx=16, pady=7)
    cancel_btn.pack(side='left')

    next_btn = make_button(tk, footer, 'Tiếp tục →', lambda: None, variant='primary', padx=18, pady=7)
    next_btn.pack(side='right')
    back_btn = make_button(tk, footer, '← Quay lại', lambda: None, variant='outline', padx=16, pady=7)
    back_btn.pack(side='right', padx=(0, 8))

    # --- Trust Loading Helpers ---
    def load_trust_paths(ca_p: Path, trust_p: Path, source_label: str) -> bool:
        try:
            summary = inspect_trust_material(ca_p, trust_p)
            ca_var.set(str(ca_p))
            trust_var.set(str(trust_p))
            state['summary'] = summary
            fp_confirm_var.set(False)
            state['cert_trusted_locally'] = False
            suggested = suggested_server_url(summary)
            if not url_var.get().strip() or url_var.get().strip() == 'https://192.168.1.10:8008/api/v1':
                url_var.set(suggested)
            trust_source_var.set(f'Đã nạp: {source_label} (cần đối chiếu SHA-256 ở Bước 2)')
            return True
        except Exception as exc:
            err = translate_error(exc)
            state['summary'] = None
            trust_source_var.set(f'Lỗi gói tin cậy: {err.title}')
            messagebox.showerror(err.title, f'{err.message}\n\nHướng dẫn: {err.action_hint}')
            return False

    def browse_trust_zip() -> None:
        chosen = filedialog.askopenfilename(
            title='Chọn tệp public-trust.zip tải từ trang /kids/',
            filetypes=[('Gói tin cậy ZIP', '*.zip')],
        )
        if not chosen:
            return
        try:
            ca_p, trust_p = extract_public_trust_zip(Path(chosen), target_data_dir / 'public-trust')
            load_trust_paths(ca_p, trust_p, Path(chosen).name)
            render_step()
        except Exception as exc:
            err = translate_error(exc)
            messagebox.showerror(err.title, f'{err.message}\n\n{err.action_hint}')

    def browse_trust_dir() -> None:
        chosen = filedialog.askdirectory(title='Chọn thư mục public-trust từ máy chủ gia đình')
        if not chosen:
            return
        try:
            ca_p, trust_p = resolve_trust_folder(Path(chosen))
            load_trust_paths(ca_p, trust_p, Path(chosen).name)
            render_step()
        except Exception as exc:
            err = translate_error(exc)
            messagebox.showerror(err.title, f'{err.message}\n\n{err.action_hint}')

    def use_candidate_zip(zip_path: Path) -> None:
        try:
            ca_p, trust_p = extract_public_trust_zip(zip_path, target_data_dir / 'public-trust')
            load_trust_paths(ca_p, trust_p, str(zip_path))
            render_step()
        except Exception as exc:
            err = translate_error(exc)
            messagebox.showerror(err.title, f'{err.message}\n\n{err.action_hint}')

    def open_kids_page() -> None:
        raw = url_var.get().strip()
        parsed = urlsplit(raw)
        if parsed.scheme == 'https' and parsed.netloc:
            webbrowser.open(f'https://{parsed.netloc}/kids/')
        else:
            messagebox.showinfo('Địa chỉ máy chủ', 'Hãy nhập địa chỉ HTTPS hợp lệ (ví dụ: https://192.168.1.10:8008/api/v1) hoặc nhấn Tìm máy chủ LAN.')

    def apply_discovery_results(servers: list[DiscoveredServer]) -> None:
        state['discovered'] = servers
        if not servers:
            discovery_status_var.set(
                'Không tìm thấy máy chủ tự động (có thể do Wi-Fi cách ly hoặc tường lửa). '
                'Hãy nhập địa chỉ HTTPS từ màn hình phụ huynh vào ô bên dưới.'
            )
        elif len(servers) == 1:
            srv = servers[0]
            url_var.set(srv.api_url)
            discovery_status_var.set(
                f'Đã tìm thấy 1 máy chủ: {srv.display_label}. '
                'Lưu ý: dò tìm chỉ cung cấp địa chỉ — vẫn bắt buộc xác thực SHA-256 ở Bước 2.'
            )
        else:
            discovery_status_var.set(
                f'Tìm thấy {len(servers)} máy chủ trong mạng LAN. Chọn đúng máy chủ gia đình bên dưới rồi đối chiếu SHA-256 ở Bước 2.'
            )
        render_step()

    def safe_after(fn) -> None:
        try:
            root.after(0, fn)
        except Exception:
            pass

    def trigger_lan_discovery() -> None:
        discovery_status_var.set('Đang dò tìm máy chủ OpenGuard Kids trong mạng LAN (chỉ tìm địa chỉ)...')
        render_step()

        def worker():
            servers = discover_v1_servers(timeout=2.0)
            safe_after(lambda s=servers: apply_discovery_results(s))

        threading.Thread(target=worker, daemon=True).start()

    # --- Step Renderers ---
    def render_step_1() -> None:
        enroll_state = inspect_enrollment_state(target_data_dir)
        if enroll_state['state'] in {'pending_policy', 'pending_service'}:
            rec_card = make_card(tk, body, padx=16, pady=12)
            rec_card.pack(fill='x', pady=(0, 12))
            tk.Label(
                rec_card,
                text='Phát hiện phiên thiết lập đang dang dở',
                font=FONTS['section'],
                fg=COLORS['amber_ink'],
                bg=COLORS['surface'],
            ).pack(anchor='w')
            msg = (
                f"Thiết bị ({str(enroll_state.get('device_id') or '')[:8]}…) đã ghép đôi trước đó và đang chờ nhận quy tắc ban đầu. "
                'Bạn có thể tiếp tục ngay mà không cần tạo mã ghép đôi mới.'
                if enroll_state['state'] == 'pending_policy'
                else 'Cấu hình đã sẵn sàng và đang chờ khởi động dịch vụ LocalSystem. Nhấn để tiếp tục hoàn tất.'
            )
            tk.Label(rec_card, text=msg, font=FONTS['body'], fg=COLORS['text_secondary'],
                     bg=COLORS['surface'], wraplength=660, justify='left').pack(anchor='w', pady=(4, 8))

            def jump_resume() -> None:
                consent_var.set(True)
                state['step'] = 3
                render_step()

            make_button(tk, rec_card, 'Tiếp tục thiết lập đang dang dở →', jump_resume, variant='primary', padx=14, pady=6).pack(anchor='w')

        # Admin consent card
        consent_card = make_card(tk, body, padx=16, pady=12)
        consent_card.pack(fill='x', pady=(0, 12))
        tk.Checkbutton(
            consent_card,
            text='Tôi là phụ huynh/quản trị viên hợp pháp của máy tính này và đồng ý cài đặt minh bạch cho trẻ.',
            variable=consent_var,
            font=FONTS['body_bold'],
            fg=COLORS['text_primary'],
            bg=COLORS['surface'],
            activebackground=COLORS['surface'],
            selectcolor=COLORS['surface'],
            wraplength=650,
            justify='left',
            anchor='w',
        ).pack(fill='x')

        # Server address & Address-only LAN discovery card
        srv_card = make_card(tk, body, padx=16, pady=14)
        srv_card.pack(fill='x', pady=(0, 12))
        tk.Label(srv_card, text='1. Tìm hoặc nhập địa chỉ máy chủ gia đình (HTTPS)', font=FONTS['section'],
                 fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 8))

        btn_row = tk.Frame(srv_card, bg=COLORS['surface'])
        btn_row.pack(anchor='w', pady=(0, 8))
        make_button(tk, btn_row, 'Tìm máy chủ trong mạng LAN', trigger_lan_discovery, variant='soft', padx=12, pady=6).pack(side='left', padx=(0, 8))
        make_button(tk, btn_row, 'Mở trang tải gói tin cậy (/kids/)', open_kids_page, variant='outline', padx=12, pady=6).pack(side='left')

        tk.Label(srv_card, textvariable=discovery_status_var, font=FONTS['caption'],
                 fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=660, justify='left').pack(anchor='w', pady=(0, 6))

        if state['discovered']:
            disc_frame = tk.Frame(srv_card, bg=COLORS['subtle'], padx=10, pady=8,
                                  highlightthickness=1, highlightbackground=COLORS['border_subtle'])
            disc_frame.pack(fill='x', pady=(0, 8))
            for srv in state['discovered']:
                row = tk.Frame(disc_frame, bg=COLORS['subtle'])
                row.pack(fill='x', pady=2)
                tk.Label(row, text=f'• {srv.display_label}', font=FONTS['body'],
                         fg=COLORS['text_primary'], bg=COLORS['subtle']).pack(side='left')
                make_button(
                    tk, row, 'Chọn máy chủ này',
                    lambda s=srv: (url_var.set(s.api_url), discovery_status_var.set(f'Đã chọn địa chỉ {s.api_url} (chưa tin cậy cho đến Bước 2).')),
                    variant='outline', padx=10, pady=3,
                ).pack(side='right')

        url_row = tk.Frame(srv_card, bg=COLORS['surface'])
        url_row.pack(fill='x', pady=(4, 0))
        tk.Label(url_row, text='Địa chỉ máy chủ:', width=18, anchor='w', font=FONTS['body_bold'],
                 fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(side='left')
        tk.Entry(
            url_row, textvariable=url_var, font=FONTS['body'],
            bg=COLORS['subtle'], fg=COLORS['text_primary'], relief='flat', bd=0,
            highlightthickness=1, highlightbackground=COLORS['border_strong'],
            highlightcolor=COLORS['primary'],
        ).pack(side='left', fill='x', expand=True, ipady=6)

        # Trust bundle selection card
        trust_card = make_card(tk, body, padx=16, pady=14)
        trust_card.pack(fill='x')
        tk.Label(trust_card, text='2. Chọn gói tin cậy gia đình (public-trust.zip)', font=FONTS['section'],
                 fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 6))
        tk.Label(
            trust_card,
            text='Tải tệp public-trust.zip từ trang /kids/ trên máy chủ gia đình (chỉ chứa chứng chỉ công khai, không chứa khóa bí mật).',
            font=FONTS['caption'], fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=660, justify='left',
        ).pack(anchor='w', pady=(0, 8))

        t_btns = tk.Frame(trust_card, bg=COLORS['surface'])
        t_btns.pack(anchor='w', pady=(0, 8))
        make_button(tk, t_btns, 'Chọn public-trust.zip…', browse_trust_zip, variant='soft', padx=12, pady=6).pack(side='left', padx=(0, 8))
        make_button(tk, t_btns, 'Chọn thư mục public-trust…', browse_trust_dir, variant='outline', padx=12, pady=6).pack(side='left')

        if candidates and state['summary'] is None:
            cand = candidates[0]
            cand_row = tk.Frame(trust_card, bg=COLORS['primary_soft'], padx=10, pady=8)
            cand_row.pack(fill='x', pady=(0, 8))
            tk.Label(cand_row, text=f'Tìm thấy tệp vừa tải: {cand}', font=FONTS['caption'],
                     fg=COLORS['primary'], bg=COLORS['primary_soft'], wraplength=480, justify='left').pack(side='left')
            make_button(tk, cand_row, 'Dùng tệp này', lambda p=cand: use_candidate_zip(p), variant='primary', padx=10, pady=4).pack(side='right')

        tk.Label(
            trust_card,
            textvariable=trust_source_var,
            font=FONTS['body_bold'],
            fg=COLORS['success_ink'] if state['summary'] else COLORS['text_muted'],
            bg=COLORS['surface'],
            wraplength=660,
            justify='left',
        ).pack(anchor='w')

        back_btn.pack_forget()
        next_btn.configure(text='Tiếp tục →', command=go_step_2)
        set_button_enabled(next_btn, True)

    def go_step_2() -> None:
        if not consent_var.get():
            messagebox.showwarning('Cần xác nhận phụ huynh', 'Vui lòng tích chọn xác nhận quyền phụ huynh/quản trị viên trước khi tiếp tục.')
            return
        if state['summary'] is None:
            messagebox.showwarning('Chưa chọn gói tin cậy', 'Vui lòng chọn tệp public-trust.zip (hoặc thư mục public-trust) trước khi sang Bước 2.')
            return
        state['step'] = 2
        render_step()

    def render_step_2() -> None:
        summary: TrustSummary | None = state['summary']
        card = make_card(tk, body, padx=18, pady=16)
        card.pack(fill='x', pady=(0, 12))
        tk.Label(card, text='Đối chiếu chứng chỉ máy chủ gia đình (ngoài băng)', font=FONTS['section'],
                 fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 6))
        tk.Label(
            card,
            text='So sánh mã bên dưới với màn hình Bảng điều khiển Phụ huynh. Hệ thống không tự động tin cậy chứng chỉ qua mạng.',
            font=FONTS['body'], fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=660, justify='left',
        ).pack(anchor='w', pady=(0, 12))

        if summary is not None:
            safety = format_safety_code(summary.certificate_sha256)
            win_sha1 = read_ca_windows_sha1(summary.ca_file)
            sc_box = tk.Frame(card, bg=COLORS['primary_soft'], padx=14, pady=10,
                              highlightthickness=1, highlightbackground=COLORS['primary_outline'])
            sc_box.pack(fill='x', pady=(0, 10))
            tk.Label(sc_box, text='MÃ ĐỐI CHIẾU NHANH (16 KÝ TỰ ĐẦU — DÙNG KÈM VÂN TAY ĐẦY ĐỦ BÊN DƯỚI)',
                     font=FONTS['caption'], fg=COLORS['text_secondary'], bg=COLORS['primary_soft']).pack(anchor='w')
            tk.Label(sc_box, text=safety, font=('Courier', 15, 'bold'),
                     fg=COLORS['primary'], bg=COLORS['primary_soft']).pack(anchor='w', pady=(2, 0))

            fp_box = tk.Frame(card, bg=COLORS['subtle'], padx=12, pady=10,
                              highlightthickness=1, highlightbackground=COLORS['border_subtle'])
            fp_box.pack(fill='x', pady=(0, 10))
            fp_head = tk.Frame(fp_box, bg=COLORS['subtle'])
            fp_head.pack(fill='x')
            tk.Label(fp_head, text='Vân tay chứng chỉ TLS đầy đủ (SHA-256):', font=FONTS['caption'],
                     fg=COLORS['text_secondary'], bg=COLORS['subtle']).pack(side='left')

            def copy_child_fp() -> None:
                root.clipboard_clear()
                root.clipboard_append(summary.certificate_fingerprint)
                messagebox.showinfo('Đã sao chép', 'Đã sao chép vân tay chứng chỉ SHA-256 đầy đủ.')

            make_button(tk, fp_head, 'Sao chép SHA-256', copy_child_fp, variant='outline', padx=8, pady=2).pack(side='right')
            tk.Label(fp_box, text=summary.certificate_fingerprint, font=FONTS['mono'],
                     fg=COLORS['text_primary'], bg=COLORS['subtle'], wraplength=640, justify='left').pack(anchor='w', pady=(4, 4))

            # Progressive disclosure for low-level SPKI & signing key metadata
            tech_box = tk.Frame(fp_box, bg=COLORS['subtle'])
            if win_sha1:
                tk.Label(tech_box, text=f'Windows Thumbprint (SHA-1): {win_sha1}', font=FONTS['caption'],
                         fg=COLORS['text_secondary'], bg=COLORS['subtle'], wraplength=630, justify='left').pack(anchor='w')
            tk.Label(
                tech_box,
                text=f'SPKI Pin: {", ".join(summary.tls_pins)}   ·   Khóa ký: {", ".join(summary.signing_key_ids)}',
                font=FONTS['caption'], fg=COLORS['text_muted'], bg=COLORS['subtle'], wraplength=630, justify='left',
            ).pack(anchor='w')
            tech_state = {'open': False}

            def toggle_step2_tech() -> None:
                tech_state['open'] = not tech_state['open']
                if tech_state['open']:
                    tech_btn.configure(text='▼ Ẩn chi tiết kỹ thuật (SHA-1 Windows, SPKI Pin & khóa ký)')
                    tech_box.pack(fill='x', pady=(4, 0))
                else:
                    tech_btn.configure(text='▶ Chi tiết kỹ thuật nâng cao (SHA-1 Windows, SPKI Pin & khóa ký)')
                    tech_box.pack_forget()

            tech_btn = tk.Button(
                fp_box, text='▶ Chi tiết kỹ thuật nâng cao (SHA-1 Windows, SPKI Pin & khóa ký)',
                command=toggle_step2_tech, font=FONTS['caption'], fg=COLORS['primary'],
                bg=COLORS['subtle'], bd=0, relief='flat', cursor='hand2', anchor='w',
            )
            tech_btn.pack(anchor='w', pady=(4, 0))

        tk.Checkbutton(
            card,
            text='Tôi đã đối chiếu Mã đối chiếu nhanh và dấu vân tay SHA-256 đầy đủ trùng khớp với màn hình phụ huynh.',
            variable=fp_confirm_var,
            font=FONTS['body_bold'],
            fg=COLORS['text_primary'],
            bg=COLORS['surface'],
            activebackground=COLORS['surface'],
            selectcolor=COLORS['surface'],
            wraplength=650,
            justify='left',
            anchor='w',
        ).pack(fill='x', pady=(0, 10))

        pref_row = tk.Frame(card, bg=COLORS['surface'])
        pref_row.pack(fill='x', pady=(0, 10))
        tk.Label(pref_row, text='Xác nhận thêm 8 ký tự đầu (tùy chọn):', font=FONTS['caption'],
                 fg=COLORS['text_secondary'], bg=COLORS['surface']).pack(side='left', padx=(0, 8))
        tk.Entry(
            pref_row, textvariable=prefix_var, width=22, font=FONTS['mono'],
            bg=COLORS['subtle'], fg=COLORS['text_primary'], relief='flat', bd=0,
            highlightthickness=1, highlightbackground=COLORS['border_strong'],
        ).pack(side='left', ipady=4)

        # Optional explicit Windows browser certificate trust (NEVER silent)
        if os.name == 'nt' and summary is not None:
            if not state['cert_trusted_locally'] and is_cert_trusted_in_windows_stores(summary.ca_file):
                state['cert_trusted_locally'] = True
            cert_card = make_card(tk, body, padx=16, pady=12)
            cert_card.pack(fill='x')
            tk.Label(cert_card, text='Khuyến nghị: Tin cậy chứng chỉ gia đình trên trình duyệt máy này', font=FONTS['body_bold'],
                     fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w')
            tk.Label(
                cert_card,
                text=(
                    'Giúp Chrome/Edge mở Góc của con không báo cảnh báo "Not secure" và là điều kiện cần để Tiện ích Trình duyệt kết nối HTTPS. '
                    'Chỉ cài khi bạn đã xác nhận SHA-256 ở trên; trình gỡ cài đặt sẽ tự xóa chứng chỉ này.'
                ),
                font=FONTS['caption'], fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=650, justify='left',
            ).pack(anchor='w', pady=(2, 8))

            def do_install_cert() -> None:
                if not fp_confirm_var.get():
                    messagebox.showwarning('Chưa xác nhận SHA-256', 'Hãy tích xác nhận đối chiếu SHA-256 trước khi tin cậy chứng chỉ.')
                    return
                sha1_val = read_ca_windows_sha1(summary.ca_file)
                sha1_hint = (
                    f'\n• Mã Thumbprint (SHA-1) tương ứng trên Windows: {sha1_val}\n'
                    if sha1_val else ''
                )
                if not messagebox.askyesno(
                    'Xác nhận cài đặt chứng chỉ gia đình',
                    f'Cài đặt chứng chỉ máy chủ gia đình vào kho chứng chỉ Windows?\n\n'
                    f'• Vân tay SHA-256: {summary.certificate_fingerprint[:23]}…{sha1_hint}\n'
                    'Lưu ý: Windows hiển thị mã SHA-1 còn OpenGuard Kids hiển thị SHA-256 của cùng một chứng chỉ.',
                ):
                    return
                try:
                    install_local_cert_explicit(summary.ca_file, data_dir=target_data_dir, fingerprint_confirmed=True)
                    state['cert_trusted_locally'] = True
                    messagebox.showinfo('Đã cài đặt chứng chỉ', 'Trình duyệt Chrome/Edge trên máy này sẽ tin cậy trang Góc của con của gia đình.')
                    render_step()
                except Exception as exc:
                    err = translate_error(exc)
                    messagebox.showerror(err.title, f'{err.message}\n\n{err.action_hint}')

            btn_text = '✓ Đã tin cậy chứng chỉ trên Windows' if state['cert_trusted_locally'] else 'Tin cậy chứng chỉ gia đình trên Windows'
            make_button(tk, cert_card, btn_text, do_install_cert, variant='outline', padx=12, pady=6).pack(anchor='w')

        back_btn.pack(side='right', padx=(0, 8))
        back_btn.configure(command=lambda: (state.__setitem__('step', 1), render_step()))
        next_btn.configure(text='Tiếp tục →', command=go_step_3)
        set_button_enabled(next_btn, True)

    def go_step_3() -> None:
        summary = state['summary']
        if summary is None:
            state['step'] = 1
            render_step()
            return
        try:
            verify_parent_trust_confirmation(
                summary,
                consent_confirmed=consent_var.get(),
                fingerprint_confirmed=fp_confirm_var.get(),
                entered_prefix=prefix_var.get(),
            )
        except Exception as exc:
            err = translate_error(exc)
            messagebox.showerror(err.title, f'{err.message}\n\n{err.action_hint}')
            return
        state['step'] = 3
        render_step()

    def render_step_3() -> None:
        enroll_state = inspect_enrollment_state(target_data_dir)
        is_pending = enroll_state['state'] in {'pending_policy', 'pending_service'}

        card = make_card(tk, body, padx=18, pady=16)
        card.pack(fill='x', pady=(0, 12))

        if is_pending:
            tk.Label(card, text='Tiếp tục hoàn tất ghép đôi đang dang dở', font=FONTS['section'],
                     fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 6))
            info_text = (
                f"Thiết bị ({str(enroll_state.get('device_id') or '')[:8]}…) đã được ghi nhận trên máy chủ gia đình.\n"
                'Trên Bảng điều khiển Phụ huynh, hãy nhấn "Xác nhận & áp dụng quy tắc bảo vệ", sau đó nhấn nút bên dưới — KHÔNG cần tạo mã ghép đôi mới.'
                if enroll_state['state'] == 'pending_policy'
                else 'Quy tắc ban đầu đã sẵn sàng. Nhấn nút bên dưới để khởi động dịch vụ LocalSystem và hoàn tất.'
            )
            tk.Label(card, text=info_text, font=FONTS['body'], fg=COLORS['text_secondary'],
                     bg=COLORS['surface'], wraplength=660, justify='left').pack(anchor='w', pady=(0, 12))

            def discard_pending() -> None:
                if messagebox.askyesno('Hủy phiên chờ?', 'Xóa trạng thái chờ cục bộ để nhập mã ghép đôi mới?'):
                    cancel_pending_enrollment(target_data_dir)
                    step3_error_var.set('')
                    step3_hint_var.set('')
                    render_step()

            make_button(tk, card, 'Hủy phiên chờ & nhập mã ghép đôi mới', discard_pending, variant='outline', padx=12, pady=5).pack(anchor='w')
        else:
            tk.Label(card, text='Nhập mã ghép đôi 8 ký tự từ Bảng điều khiển Phụ huynh', font=FONTS['section'],
                     fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 6))
            tk.Label(
                card,
                text='Mã gồm 8 ký tự (có thể gõ kèm dấu cách, ví dụ: AB3K 9M2Q), dùng một lần và có hiệu lực 10 phút.',
                font=FONTS['caption'], fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=660, justify='left',
            ).pack(anchor='w', pady=(0, 12))

            code_row = tk.Frame(card, bg=COLORS['surface'])
            code_row.pack(fill='x', pady=(0, 10))
            code_entry = tk.Entry(
                code_row,
                textvariable=code_var,
                show='' if state['show_code'] else '*',
                font=('Courier', 16, 'bold'),
                bg=COLORS['subtle'],
                fg=COLORS['text_primary'],
                relief='flat',
                bd=0,
                highlightthickness=1,
                highlightbackground=COLORS['border_strong'],
                highlightcolor=COLORS['primary'],
            )
            code_entry.pack(side='left', fill='x', expand=True, ipady=8, padx=(0, 8))

            def toggle_code_vis() -> None:
                state['show_code'] = not state['show_code']
                render_step()

            make_button(
                tk, code_row,
                'Ẩn mã' if state['show_code'] else 'Hiện mã',
                toggle_code_vis, variant='outline', padx=12, pady=6,
            ).pack(side='right')

            # Hidden-by-default Advanced Network Settings (DNS & Interface Index)
            adv_toggle_text = '▼ Ẩn cài đặt mạng nâng cao (Card mạng & DNS LAN)' if state['advanced_open'] else '▶ Cài đặt mạng nâng cao (tự động phát hiện — chỉ mở khi cần)'
            adv_toggle = tk.Button(
                card, text=adv_toggle_text,
                command=lambda: (state.__setitem__('advanced_open', not state['advanced_open']), render_step()),
                font=FONTS['caption'], fg=COLORS['primary'], bg=COLORS['surface'],
                bd=0, relief='flat', cursor='hand2', anchor='w',
            )
            adv_toggle.pack(anchor='w', pady=(4, 4))

            if state['advanced_open']:
                adv_box = tk.Frame(card, bg=COLORS['subtle'], padx=12, pady=10,
                                   highlightthickness=1, highlightbackground=COLORS['border_subtle'])
                adv_box.pack(fill='x', pady=(4, 8))
                for lbl_text, var in (('URL máy chủ (HTTPS):', url_var), ('DNS mạng LAN:', dns_var), ('Interface Index:', iface_var)):
                    r = tk.Frame(adv_box, bg=COLORS['subtle'])
                    r.pack(fill='x', pady=3)
                    tk.Label(r, text=lbl_text, width=20, anchor='w', font=FONTS['caption'],
                             fg=COLORS['text_secondary'], bg=COLORS['subtle']).pack(side='left')
                    tk.Entry(r, textvariable=var, font=FONTS['mono'], bg=COLORS['surface'],
                             fg=COLORS['text_primary'], relief='flat', highlightthickness=1,
                             highlightbackground=COLORS['border_strong']).pack(side='left', fill='x', expand=True, ipady=4)
                if adapters:
                    det = 'Tự động phát hiện: ' + '; '.join(
                        f"{a['interface_index']}={a['alias']} (DNS: {', '.join(a['dns']) or 'DHCP'})"
                        for a in adapters
                    )
                    tk.Label(adv_box, text=det, font=FONTS['caption'], fg=COLORS['primary'],
                             bg=COLORS['subtle'], wraplength=620, justify='left').pack(anchor='w', pady=(4, 0))

        if os.name == 'nt' and getattr(sys, 'frozen', False):
            svc_card = make_card(tk, body, padx=16, pady=10)
            svc_card.pack(fill='x', pady=(0, 12))
            tk.Checkbutton(
                svc_card,
                text='Tự động cài đặt & khởi động dịch vụ hệ thống OGKAgentService (LocalSystem) sau khi ghép đôi',
                variable=install_svc_var,
                font=FONTS['body'], fg=COLORS['text_primary'], bg=COLORS['surface'],
                activebackground=COLORS['surface'], selectcolor=COLORS['surface'],
                wraplength=650, justify='left', anchor='w',
            ).pack(fill='x')

        # Progress & actionable error panel
        prog_card = make_card(tk, body, padx=16, pady=12)
        prog_card.pack(fill='x')
        tk.Label(prog_card, textvariable=step3_status_var, font=FONTS['body_bold'],
                 fg=COLORS['primary'], bg=COLORS['surface'], wraplength=660, justify='left').pack(anchor='w')
        if step3_error_var.get():
            tk.Label(prog_card, textvariable=step3_error_var, font=FONTS['body'],
                     fg=COLORS['danger_ink'], bg=COLORS['surface'], wraplength=660, justify='left').pack(anchor='w', pady=(6, 2))
            tk.Label(prog_card, textvariable=step3_hint_var, font=FONTS['caption'],
                     fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=660, justify='left').pack(anchor='w')

        def on_step3_progress(msg: str) -> None:
            step3_status_var.set(msg)

        def on_step3_success(res: dict, *, clear_code: bool = False) -> None:
            if clear_code:
                code_var.set('')
            state['busy'] = False
            state['last_result'] = res
            state['step'] = 4
            render_step()
            trigger_health_check()

        def on_step3_error(exc: BaseException) -> None:
            err = translate_error(exc)
            state['busy'] = False
            step3_status_var.set(err.title)
            step3_error_var.set(err.message)
            step3_hint_var.set(f'Khắc phục: {err.action_hint}')
            render_step()

        def submit_step_3() -> None:
            if state['busy']:
                return
            state['busy'] = True
            step3_error_var.set('')
            step3_hint_var.set('')
            set_button_enabled(next_btn, False)
            set_button_enabled(back_btn, False)
            step3_status_var.set('Đang kết nối an toàn tới máy chủ gia đình…')

            current_enroll_state = inspect_enrollment_state(target_data_dir)['state']
            if current_enroll_state in {'pending_policy', 'pending_service'}:
                consent_snapshot = consent_var.get()
                install_svc_snapshot = install_svc_var.get()

                def resume_worker():
                    def report(msg: str) -> None:
                        safe_after(lambda m=msg: on_step3_progress(m))

                    try:
                        res = run_guided_resume(
                            data_dir=target_data_dir,
                            consent_confirmed=consent_snapshot,
                            install_service=install_svc_snapshot,
                            status_output=report,
                        )
                        safe_after(lambda r=res: on_step3_success(r, clear_code=False))
                    except Exception as exc:
                        safe_after(lambda e=exc: on_step3_error(e))

                threading.Thread(target=resume_worker, daemon=True).start()
                return

            try:
                indexes = [int(tok.strip()) for tok in iface_var.get().split(',') if tok.strip()]
                if not indexes:
                    indexes = [1]
                submitted = {
                    'server_url': url_var.get(),
                    'ca_file': Path(ca_var.get()),
                    'trust_bundle': Path(trust_var.get()),
                    'code': code_var.get(),
                    'dns_upstream': dns_var.get(),
                    'indexes': indexes,
                    'consent_confirmed': consent_var.get(),
                    'fingerprint_confirmed': fp_confirm_var.get(),
                    'entered_prefix': prefix_var.get(),
                    'install_service': install_svc_var.get(),
                }
            except Exception as exc:
                on_step3_error(exc)
                return

            def fresh_worker():
                def report(msg: str) -> None:
                    safe_after(lambda m=msg: on_step3_progress(m))

                try:
                    res = run_guided_enrollment(
                        server_url=submitted['server_url'],
                        ca_file=submitted['ca_file'],
                        trust_bundle=submitted['trust_bundle'],
                        code=submitted['code'],
                        dns_upstream=submitted['dns_upstream'],
                        interface_indexes=submitted['indexes'],
                        data_dir=target_data_dir,
                        consent_confirmed=submitted['consent_confirmed'],
                        fingerprint_confirmed=submitted['fingerprint_confirmed'],
                        entered_prefix=submitted['entered_prefix'],
                        python_executable=None if getattr(sys, 'frozen', False) else Path(sys.executable),
                        install_service=submitted['install_service'],
                        status_output=report,
                    )
                    safe_after(lambda r=res: on_step3_success(r, clear_code=True))
                except Exception as exc:
                    safe_after(lambda e=exc: on_step3_error(e))

            threading.Thread(target=fresh_worker, daemon=True).start()

        back_btn.pack(side='right', padx=(0, 8))
        back_btn.configure(command=lambda: (state.__setitem__('step', 2 if state['summary'] else 1), render_step()))
        set_button_enabled(back_btn, not state['busy'])
        next_btn.configure(
            text=('Thử nhận quy tắc & hoàn tất' if is_pending else 'Bắt đầu ghép đôi'),
            command=submit_step_3,
        )
        set_button_enabled(next_btn, not state['busy'])

    def trigger_health_check() -> None:
        def worker():
            report = run_health_checks(data_dir=target_data_dir)
            def done():
                state['last_health'] = report
                if state['step'] == 4:
                    render_step()
            safe_after(done)

        threading.Thread(target=worker, daemon=True).start()

    def render_step_4() -> None:
        report = state['last_health']
        banner = make_card(tk, body, padx=16, pady=14)
        banner.pack(fill='x', pady=(0, 12))

        if report is None:
            tk.Label(banner, text='Đang kiểm tra trạng thái hoạt động thực tế…', font=FONTS['section'],
                     fg=COLORS['primary'], bg=COLORS['surface']).pack(anchor='w')
            trigger_health_check()
        else:
            tone_map = {
                'healthy': ('success', 'Bảo vệ cốt lõi đã sẵn sàng'),
                'incomplete': ('warning', 'Chưa hoàn tất toàn bộ'),
                'degraded': ('danger', 'Cần khắc phục'),
                'unknown': ('neutral', 'Chưa xác minh đầy đủ'),
            }
            tone, badge_lbl = tone_map.get(report.overall_status, ('neutral', 'Chưa xác minh'))
            top_row = tk.Frame(banner, bg=COLORS['surface'])
            top_row.pack(fill='x')
            tk.Label(top_row, text='Kiểm tra bảo vệ cốt lõi trên máy tính (5 hạng mục)', font=FONTS['section'],
                     fg=COLORS['text_primary'], bg=COLORS['surface']).pack(side='left')
            StatusPill(tk, top_row, badge_lbl, tone=tone).pack(side='right')
            tk.Label(banner, text=report.overall_summary, font=FONTS['body'],
                     fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=660, justify='left').pack(anchor='w', pady=(6, 0))

            checks_card = make_card(tk, body, padx=16, pady=12)
            checks_card.pack(fill='x', pady=(0, 12))
            status_map = {
                'ok': ('success', 'Đạt'),
                'waiting': ('warning', 'Đang chờ'),
                'unknown': ('neutral', 'Chưa xác minh'),
                'failed': ('danger', 'Lỗi'),
            }
            for item in report.checks:
                row = tk.Frame(checks_card, bg=COLORS['surface'], pady=5)
                row.pack(fill='x')
                head = tk.Frame(row, bg=COLORS['surface'])
                head.pack(fill='x')
                tk.Label(head, text=item.label, font=FONTS['body_bold'],
                         fg=COLORS['text_primary'], bg=COLORS['surface']).pack(side='left')
                st_tone, st_text = status_map.get(item.status, ('neutral', item.status))
                StatusPill(tk, head, st_text, tone=st_tone).pack(side='right')
                tk.Label(row, text=item.detail, font=FONTS['caption'],
                         fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=650, justify='left').pack(anchor='w', pady=(2, 0))
                if item.action_hint:
                    tk.Label(row, text=f'→ {item.action_hint}', font=FONTS['caption'],
                             fg=COLORS['primary'], bg=COLORS['surface'], wraplength=650, justify='left').pack(anchor='w')

            # Distinct next-step card: Browser Extension & Child Portal (never conflated with core 5/5 health!)
            next_card = make_card(tk, body, padx=16, pady=12)
            next_card.pack(fill='x', pady=(0, 10))
            tk.Label(next_card, text='Bước tiếp theo (tùy chọn nâng cao): Tiện ích Trình duyệt & Góc của con', font=FONTS['section'],
                     fg=COLORS['text_primary'], bg=COLORS['surface']).pack(anchor='w', pady=(0, 4))
            tk.Label(
                next_card,
                text=(
                    '5 hạng mục trên xác nhận bảo vệ cốt lõi ở mức máy tính (lọc DNS & thời gian sử dụng). '
                    'Để chặn trang web trong bộ nhớ đệm trình duyệt và hiển thị trang thông báo chặn thân thiện, hãy cài Tiện ích Trình duyệt trên Chrome/Edge.'
                ),
                font=FONTS['caption'], fg=COLORS['text_secondary'], bg=COLORS['surface'], wraplength=650, justify='left',
            ).pack(anchor='w', pady=(0, 10))

            def open_ext_guide() -> None:
                threading.Thread(
                    target=lambda: subprocess.Popen(
                        [sys.executable, 'extension-guide', '--data-dir', str(target_data_dir)]
                        if getattr(sys, 'frozen', False)
                        else [sys.executable, '-m', 'agent.extension_guide', '--data-dir', str(target_data_dir)]
                    ),
                    daemon=True,
                ).start()

            next_btns = tk.Frame(next_card, bg=COLORS['surface'])
            next_btns.pack(anchor='w')
            make_button(tk, next_btns, 'Cài đặt Tiện ích Trình duyệt (Chrome / Edge)', open_ext_guide,
                        variant='primary', padx=14, pady=6).pack(side='left', padx=(0, 8))

            res = state.get('last_result') or {}
            dev_id = res.get('device_id')
            parsed = urlsplit(url_var.get().strip())
            if dev_id and parsed.scheme == 'https' and parsed.netloc:
                child_url = f'https://{parsed.netloc}/child/?device_id={dev_id}'
                make_button(
                    tk, next_btns, 'Mở Góc của con',
                    lambda u=child_url: webbrowser.open(u),
                    variant='soft', padx=14, pady=6,
                ).pack(side='left')

            tools_row = tk.Frame(body, bg=COLORS['canvas'])
            tools_row.pack(fill='x', pady=(0, 8))
            make_button(tk, tools_row, 'Kiểm tra lại', trigger_health_check, variant='outline', padx=12, pady=5).pack(side='left', padx=(0, 8))

            def save_diag() -> None:
                out = filedialog.asksaveasfilename(
                    title='Lưu nhật ký chẩn đoán (đã ẩn bí mật)',
                    defaultextension='.txt',
                    initialfile='ogk-diagnostics-redacted.txt',
                    filetypes=[('Text', '*.txt')],
                )
                if not out:
                    return
                Path(out).write_text(export_redacted_diagnostics(target_data_dir, report), encoding='utf-8')
                messagebox.showinfo('Đã xuất nhật ký', f'Đã lưu nhật ký chẩn đoán (đã ẩn toàn bộ khóa & mã bí mật) tại:\n{out}')

            make_button(tk, tools_row, 'Xuất nhật ký chẩn đoán', save_diag, variant='outline', padx=12, pady=5).pack(side='left')

        back_btn.pack(side='right', padx=(0, 8))
        back_btn.configure(command=lambda: (state.__setitem__('step', 3), render_step()))
        set_button_enabled(back_btn, True)
        next_btn.configure(text='Hoàn tất & Đóng', command=root.destroy)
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
        else:
            render_step_4()
        canvas.yview_moveto(0.0)

    if default_trust_dir:
        try:
            ca_p, trust_p = resolve_trust_folder(default_trust_dir)
            load_trust_paths(ca_p, trust_p, str(default_trust_dir))
        except Exception:
            pass

    render_step()
    root.mainloop()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='OGK-Agent setup' if getattr(sys, 'frozen', False) else 'python -m agent.setup_wizard',
        description='Guided 4-step parent-controlled OGK-Agent setup and enrollment wizard.',
    )
    parser.add_argument('--trust-dir', type=Path, help='Optional pre-selected public-trust directory containing cert.pem and trust.json')
    parser.add_argument('--data-dir', type=Path, help='Protected agent data directory (default: %%ProgramData%%\\OGK-Agent)')
    parser.add_argument('--step', type=int, default=1, choices=(1, 2, 3, 4), help='Initial wizard step (1-4)')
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
            'safety_code': format_safety_code(summary.certificate_sha256),
            'computed_spki_pin': summary.computed_spki_pin,
            'tls_pins': list(summary.tls_pins),
            'signing_key_ids': list(summary.signing_key_ids),
            'suggested_server_url': suggested_server_url(summary),
        }, indent=2))
        return 0
    return launch_tk_wizard(
        default_trust_dir=args.trust_dir,
        data_dir=args.data_dir,
        initial_step=args.step,
    )


if __name__ == '__main__':
    raise SystemExit(main())
