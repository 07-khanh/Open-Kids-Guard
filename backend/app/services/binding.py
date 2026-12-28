"""Public server trust metadata and LAN child-device download helpers.

Exposes ONLY public verification material (X.509 certificate, SPKI pins,
Ed25519 public keys, LAN URLs, and staged Windows installer SHA-256).
Never reads or returns TLS private keys, signing seeds, data encryption keys,
or server filesystem paths.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import sys
import threading
import zipfile
from pathlib import Path
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_INSTALLER_ZIP = REPO_ROOT / 'dist' / 'OGK-Agent-Windows.zip'
INSTALLER_DOWNLOAD_NAME = 'OGK-Agent-Windows.zip'
INSTALLER_EXE_DOWNLOAD_NAME = 'OGK-Agent-Setup.exe'
EXTENSION_ZIP_DOWNLOAD_NAME = 'OGK-Browser-Extension.zip'
PUBLIC_TRUST_ZIP_NAME = 'public-trust.zip'

_HASH_CACHE: dict[tuple[str, int, int], str] = {}
_HASH_CACHE_LOCK = threading.Lock()


def format_fingerprint(hex_digest: str) -> str:
    """Format a 64-char SHA-256 hex digest into colon-separated uppercase pairs."""
    cleaned = hex_digest.strip().lower().replace(':', '').replace(' ', '')
    if len(cleaned) != 64 or any(c not in '0123456789abcdef' for c in cleaned):
        raise ValueError('Invalid SHA-256 hex digest')
    upper = cleaned.upper()
    return ':'.join(upper[i:i + 2] for i in range(0, 64, 2))


def _cert_public_summary(cert_bytes: bytes) -> dict[str, Any]:
    cert = x509.load_pem_x509_certificate(cert_bytes)
    spki = cert.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    cert_sha256 = cert.fingerprint(hashes.SHA256()).hex()
    spki_pin = 'sha256/' + base64.b64encode(hashlib.sha256(spki).digest()).decode()
    san_hosts: list[str] = []
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        for entry in san:
            val = str(entry.value)
            if val not in san_hosts:
                san_hosts.append(val)
    except x509.ExtensionNotFound:
        pass
    return {
        'certificate_sha256': cert_sha256,
        'certificate_fingerprint': format_fingerprint(cert_sha256),
        'spki_pin': spki_pin,
        'san_hosts': san_hosts,
    }


def _active_public_signing_keys() -> dict[str, str]:
    """Derive raw base64 Ed25519 public keys from configured server env vars."""
    from ..crypto import signing_key

    key_ids: list[str] = []
    if 'MMT_SIGNING_KEYS' in os.environ:
        raw_map = json.loads(os.environ['MMT_SIGNING_KEYS'])
        if isinstance(raw_map, dict):
            key_ids = list(raw_map.keys())
    else:
        key_ids = [os.environ.get('MMT_SIGNING_KEY_ID', 'sign-v1')]

    public_keys: dict[str, str] = {}
    for kid in key_ids:
        try:
            priv = signing_key(kid)
        except (KeyError, RuntimeError):
            continue
        pub_raw = priv.public_key().public_bytes(
            serialization.Encoding.Raw,
            serialization.PublicFormat.Raw,
        )
        public_keys[kid] = base64.b64encode(pub_raw).decode()
    return public_keys


def _validate_public_signing_keys(mapping: Any) -> dict[str, str]:
    if not isinstance(mapping, dict) or not mapping:
        raise ValueError('trust.json must contain non-empty signing_keys')
    result: dict[str, str] = {}
    for kid, value in mapping.items():
        if not isinstance(kid, str) or not kid or not isinstance(value, str):
            raise ValueError('Invalid signing_keys entry in trust.json')
        raw = base64.b64decode(value, validate=True)
        if len(raw) != 32:
            raise ValueError(f'Invalid Ed25519 public key length for {kid}')
        result[kid] = value
    return result


def load_public_trust() -> dict[str, Any] | None:
    """Load and cross-check public TLS certificate and trust metadata.

    Returns None when neither MMT_PUBLIC_TRUST_DIR nor MMT_TLS_CERT is configured.
    Raises ValueError if configured files are malformed or internally inconsistent.
    """
    trust_dir_env = (os.environ.get('MMT_PUBLIC_TRUST_DIR') or '').strip()
    cert_env = (os.environ.get('MMT_TLS_CERT') or '').strip()

    if trust_dir_env:
        trust_dir = Path(trust_dir_env).resolve()
        cert_path = trust_dir / 'cert.pem'
        trust_path = trust_dir / 'trust.json'
        if not cert_path.is_file() or not trust_path.is_file():
            raise ValueError('MMT_PUBLIC_TRUST_DIR must contain cert.pem and trust.json')
        cert_bytes = cert_path.read_bytes()
        summary = _cert_public_summary(cert_bytes)
        trust_doc = json.loads(trust_path.read_text(encoding='utf-8'))
        pins = trust_doc.get('tls_pins')
        if not isinstance(pins, list) or summary['spki_pin'] not in pins:
            raise ValueError('cert.pem SPKI pin does not match trust.json tls_pins')
        declared_sha = trust_doc.get('certificate_sha256')
        if declared_sha and str(declared_sha).strip().lower() != summary['certificate_sha256'].lower():
            raise ValueError('cert.pem SHA-256 does not match trust.json certificate_sha256')
        signing_keys = _validate_public_signing_keys(trust_doc.get('signing_keys'))
        if os.environ.get('MMT_SIGNING_KEY') or os.environ.get('MMT_SIGNING_KEYS'):
            active_kid = os.environ.get('MMT_SIGNING_KEY_ID', 'sign-v1')
            if active_kid not in signing_keys:
                raise ValueError(f'trust.json is missing active signing key ID {active_kid}')
        sanitized_trust = {
            'certificate_sha256': summary['certificate_sha256'],
            'tls_pins': [str(pin) for pin in pins],
            'signing_keys': signing_keys,
        }
        verif_path = trust_dir / 'VERIFICATION.txt'
        verification_text = verif_path.read_text(encoding='utf-8') if verif_path.is_file() else None
        return {
            'cert_bytes': cert_bytes,
            'trust_doc': sanitized_trust,
            'verification_text': verification_text,
            'certificate_sha256': summary['certificate_sha256'],
            'certificate_fingerprint': summary['certificate_fingerprint'],
            'tls_pins': sanitized_trust['tls_pins'],
            'signing_key_ids': sorted(signing_keys.keys()),
            'san_hosts': summary['san_hosts'],
        }

    if cert_env:
        cert_path = Path(cert_env).resolve()
        if not cert_path.is_file():
            raise ValueError('MMT_TLS_CERT does not point to an existing certificate file')
        cert_bytes = cert_path.read_bytes()
        summary = _cert_public_summary(cert_bytes)
        signing_keys = _active_public_signing_keys()
        if not signing_keys:
            raise ValueError('No Ed25519 signing keys configured for public trust bundle')
        sanitized_trust = {
            'certificate_sha256': summary['certificate_sha256'],
            'tls_pins': [summary['spki_pin']],
            'signing_keys': signing_keys,
        }
        return {
            'cert_bytes': cert_bytes,
            'trust_doc': sanitized_trust,
            'verification_text': None,
            'certificate_sha256': summary['certificate_sha256'],
            'certificate_fingerprint': summary['certificate_fingerprint'],
            'tls_pins': sanitized_trust['tls_pins'],
            'signing_key_ids': sorted(signing_keys.keys()),
            'san_hosts': summary['san_hosts'],
        }

    return None


def _sha256_file(path: Path) -> str:
    resolved = path.resolve()
    stat = resolved.stat()
    cache_key = (str(resolved), stat.st_size, stat.st_mtime_ns)
    with _HASH_CACHE_LOCK:
        cached = _HASH_CACHE.get(cache_key)
    if cached is not None:
        return cached
    digest = hashlib.sha256()
    with resolved.open('rb') as stream:
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    result = digest.hexdigest()
    # Keep cache bounded if files rotate repeatedly in tests.
    with _HASH_CACHE_LOCK:
        if len(_HASH_CACHE) > 32:
            _HASH_CACHE.clear()
        _HASH_CACHE[cache_key] = result
    return result


def _candidate_installer_paths() -> list[Path]:
    configured = (os.environ.get('MMT_AGENT_PACKAGE_PATH') or '').strip()
    if configured:
        return [Path(configured)]
    candidates: list[Path] = []
    if getattr(sys, 'frozen', False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / 'packages' / INSTALLER_DOWNLOAD_NAME)
        meipass = getattr(sys, '_MEIPASS', None)
        if meipass:
            candidates.append(Path(meipass) / 'packages' / INSTALLER_DOWNLOAD_NAME)
    candidates.append(DEFAULT_INSTALLER_ZIP)
    return candidates


def load_installer_package(*, compute_hash: bool = True) -> dict[str, Any]:
    """Locate the optional staged Windows installer ZIP and optionally compute its SHA-256."""
    for candidate in _candidate_installer_paths():
        try:
            resolved = candidate.resolve()
            if not resolved.is_file() or resolved.suffix.lower() != '.zip':
                continue
            stat_result = resolved.stat()
            size = stat_result.st_size
            if size <= 0:
                continue
            sha256 = _sha256_file(resolved) if compute_hash else None
        except OSError:
            continue
        return {
            'available': True,
            'path': resolved,
            'filename': INSTALLER_DOWNLOAD_NAME,
            'size_bytes': size,
            'stat_result': stat_result,
            'sha256': sha256,
        }
    return {'available': False}


def _origin_for(scheme: str, host: str, port: int | None) -> str:
    host_fmt = f'[{host}]' if ':' in host and not host.startswith('[') else host
    default_port = 443 if scheme == 'https' else 80
    if port is None or port == default_port:
        return f'{scheme}://{host_fmt}'
    return f'{scheme}://{host_fmt}:{port}'


def resolve_lan_urls(request_url, san_hosts: list[str] | None = None) -> dict[str, Any]:
    """Build LAN-reachable base/kids/API URLs from request origin and certificate SANs."""
    scheme = request_url.scheme or 'https'
    req_host = request_url.hostname or '127.0.0.1'
    port = request_url.port

    hosts: list[str] = []
    san_list = list(san_hosts or [])
    if san_list:
        # When certificate SANs are known, never inject an untrusted Host header outside SANs.
        if req_host in san_list and req_host not in {'localhost', '127.0.0.1', '::1', 'testserver'}:
            hosts.append(req_host)
        for host in san_list:
            if host not in {'localhost', '127.0.0.1', '::1'} and host not in hosts:
                hosts.append(host)
        if not hosts:
            hosts.append(req_host if req_host in san_list else san_list[0])
    else:
        if req_host not in {'localhost', '127.0.0.1', '::1', 'testserver'}:
            hosts.append(req_host)
        if req_host not in hosts:
            hosts.append(req_host)

    primary_host = hosts[0]
    primary_origin = _origin_for(scheme, primary_host, port)
    lan_origins = [_origin_for(scheme, host, port) for host in hosts]
    return {
        'primary_origin': primary_origin,
        'kids_url': f'{primary_origin}/kids/',
        'server_api_url': f'{primary_origin}/api/v1',
        'lan_hosts': hosts,
        'lan_origins': lan_origins,
    }


def _default_verification_text(trust: dict[str, Any], urls: dict[str, Any]) -> str:
    signing_ids = ', '.join(trust['signing_key_ids']) or '(none)'
    lines = [
        'OGK-Server Public Trust Verification Bundle',
        '===========================================',
        'Contains ONLY public material: cert.pem, trust.json, and this file.',
        'Contains NO private keys, NO data encryption keys, and NO passwords.',
        '',
        f"Server API URL (LAN):       {urls['server_api_url']}",
        f"Child Setup Page (LAN):     {urls['kids_url']}",
        f"Parent Dashboard (LAN):     {urls['primary_origin']}/parent/",
        '',
        f"Certificate SHA-256:        {trust['certificate_fingerprint']}",
        f"TLS SPKI Pin:               {', '.join(trust['tls_pins'])}",
        f'Signing Key IDs:            {signing_ids}',
        '',
        'Verify the Certificate SHA-256 and TLS SPKI Pin shown in OGK-Agent Setup',
        'match the Parent Dashboard screen BEFORE entering any pairing code.',
        '',
    ]
    return '\n'.join(lines)


def build_public_trust_zip(trust: dict[str, Any], urls: dict[str, Any]) -> bytes:
    """Create a deterministic in-memory ZIP containing ONLY allowlisted public trust files."""
    trust_json_bytes = (json.dumps(trust['trust_doc'], indent=2) + '\n').encode('utf-8')
    verif_text = trust.get('verification_text') or _default_verification_text(trust, urls)
    verif_bytes = verif_text.encode('utf-8')

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode='w', compression=zipfile.ZIP_DEFLATED) as archive:
        for arcname, data in (
            ('public-trust/cert.pem', trust['cert_bytes']),
            ('public-trust/trust.json', trust_json_bytes),
            ('public-trust/VERIFICATION.txt', verif_bytes),
        ):
            info = zipfile.ZipInfo(filename=arcname, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
    return buf.getvalue()


def detect_installer_arch(filename: str) -> str:
    """Detect explicit Windows installer CPU architecture from filename."""
    lower = str(filename or '').lower()
    if 'arm64' in lower or 'aarch64' in lower:
        return 'arm64'
    if 'x64' in lower or 'amd64' in lower or 'x86_64' in lower:
        return 'x64'
    return 'unknown'


def _candidate_installer_exe_paths() -> list[Path]:
    configured = (os.environ.get('MMT_AGENT_INSTALLER_EXE_PATH') or '').strip()
    if configured:
        return [Path(configured)]
    names = ('OGK-Agent-Setup-x64.exe', 'OGK-Agent-Setup.exe', 'OGK-Agent-Setup-arm64.exe')
    candidates: list[Path] = []
    if getattr(sys, 'frozen', False):
        exe_dir = Path(sys.executable).resolve().parent
        for name in names:
            candidates.append(exe_dir / 'packages' / name)
        meipass = getattr(sys, '_MEIPASS', None)
        if meipass:
            for name in names:
                candidates.append(Path(meipass) / 'packages' / name)
    for name in names:
        candidates.append(REPO_ROOT / 'dist' / name)
    return candidates


def load_installer_exe_variants(*, compute_hash: bool = True) -> list[dict[str, Any]]:
    """Locate all unique staged Inno Setup Agent installers (e.g. x64 and/or arm64)."""
    variants: list[dict[str, Any]] = []
    seen_paths: set[Path] = set()
    seen_arches: set[str] = set()
    for candidate in _candidate_installer_exe_paths():
        try:
            resolved = candidate.resolve()
            if resolved in seen_paths or not resolved.is_file() or resolved.suffix.lower() != '.exe':
                continue
            stat_result = resolved.stat()
            size = stat_result.st_size
            if size <= 0:
                continue
            arch = detect_installer_arch(resolved.name)
            if arch in seen_arches:
                continue
            sha256 = _sha256_file(resolved) if compute_hash else None
        except OSError:
            continue
        seen_paths.add(resolved)
        seen_arches.add(arch)
        dl_path = (
            f'/kids/agent-setup-{arch}.exe'
            if arch in {'x64', 'arm64'}
            else '/kids/agent-setup.exe'
        )
        variants.append({
            'available': True,
            'path': resolved,
            'filename': resolved.name,
            'arch': arch,
            'size_bytes': size,
            'stat_result': stat_result,
            'sha256': sha256,
            'download_path': dl_path,
        })
    return variants


def load_installer_exe_package(arch: str | None = None, *, compute_hash: bool = True) -> dict[str, Any]:
    """Locate optional staged Inno Setup OGK-Agent-Setup.exe (optionally filtered by arch)."""
    variants = load_installer_exe_variants(compute_hash=compute_hash)
    if arch is not None:
        target = str(arch).strip().lower()
        for item in variants:
            if item.get('arch') == target:
                return item
        return {'available': False}
    for item in variants:
        if item.get('arch') == 'x64':
            return item
    return variants[0] if variants else {'available': False}


def _find_extension_source_dir() -> Path | None:
    candidates: list[Path] = []
    if getattr(sys, 'frozen', False):
        meipass = getattr(sys, '_MEIPASS', None)
        if meipass:
            candidates.append(Path(meipass) / 'browser-extension')
        candidates.append(Path(sys.executable).resolve().parent / 'browser-extension')
    candidates.append(REPO_ROOT / 'browser-extension')
    for folder in candidates:
        try:
            resolved = folder.resolve()
            if (resolved / 'manifest.json').is_file() and (resolved / 'worker.js').is_file():
                return resolved
        except OSError:
            continue
    return None


def build_extension_zip() -> bytes | None:
    """Build a deterministic in-memory ZIP of browser-extension/ (excluding tests/)."""
    ext_dir = _find_extension_source_dir()
    if ext_dir is None:
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode='w', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(ext_dir.rglob('*')):
            if not path.is_file():
                continue
            rel = path.relative_to(ext_dir)
            if 'tests' in rel.parts or '__pycache__' in rel.parts or path.name.startswith('.'):
                continue
            arcname = f'OGK-Browser-Extension/{rel.as_posix()}'
            info = zipfile.ZipInfo(filename=arcname, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())
    return buf.getvalue()


def build_checksums_text(trust: dict[str, Any] | None, installer: dict[str, Any], urls: dict[str, Any],
                         installer_exe: dict[str, Any] | None = None,
                         installer_exe_variants: list[dict[str, Any]] | None = None) -> str:
    """Build a plain-text SHA-256 manifest for out-of-band comparison with the Parent Dashboard."""
    lines = [
        '# OpenGuard Kids — Public SHA-256 Verification Manifest',
        '# IMPORTANT: Cross-check these SHA-256 values against the Parent Dashboard screen',
        '# (out of band) BEFORE running the installer or entering a pairing code.',
        '',
    ]
    exe_entries = list(installer_exe_variants or [])
    if not exe_entries and installer_exe and installer_exe.get('available'):
        exe_entries = [installer_exe]
    for entry in exe_entries:
        if entry.get('available') and entry.get('sha256'):
            lines.append(f"{entry['sha256']}  {entry['filename']}")
    if installer.get('available'):
        lines.append(f"{installer['sha256']}  {installer['filename']}")
    ext_bytes = build_extension_zip()
    if ext_bytes is not None:
        lines.append(f"{hashlib.sha256(ext_bytes).hexdigest()}  {EXTENSION_ZIP_DOWNLOAD_NAME}")
    if trust is not None:
        cert_file_sha = hashlib.sha256(trust['cert_bytes']).hexdigest()
        trust_json_bytes = (json.dumps(trust['trust_doc'], indent=2) + '\n').encode('utf-8')
        trust_json_sha = hashlib.sha256(trust_json_bytes).hexdigest()
        zip_sha = hashlib.sha256(build_public_trust_zip(trust, urls)).hexdigest()
        lines.append(f"{zip_sha}  {PUBLIC_TRUST_ZIP_NAME}")
        lines.append(f'{cert_file_sha}  public-trust/cert.pem')
        lines.append(f'{trust_json_sha}  public-trust/trust.json')
        lines.append('')
        lines.append(f"# X.509 Certificate DER SHA-256: {trust['certificate_fingerprint']}")
        lines.append(f"# TLS SPKI Pin: {', '.join(trust['tls_pins'])}")
        lines.append(f"# Ed25519 Signing Key IDs: {', '.join(trust['signing_key_ids'])}")
    if not installer.get('available') and trust is None:
        lines.append('# No TLS trust bundle or staged Windows installer package configured on this server.')
    lines.append('')
    return '\n'.join(lines)


def build_binding_info(request_url) -> dict[str, Any]:
    """Assemble parent-facing public binding info (never leaks paths or secrets)."""
    trust_error: str | None = None
    try:
        trust = load_public_trust()
    except ValueError as exc:
        trust = None
        trust_error = str(exc)

    installer = load_installer_package()
    installer_exe_variants = load_installer_exe_variants()
    installer_exe = next((v for v in installer_exe_variants if v.get('arch') == 'x64'), None) or (
        installer_exe_variants[0] if installer_exe_variants else {'available': False}
    )
    ext_available = _find_extension_source_dir() is not None
    urls = resolve_lan_urls(request_url, trust['san_hosts'] if trust else None)

    return {
        'primary_origin': urls['primary_origin'],
        'kids_url': urls['kids_url'],
        'child_url': f"{urls['primary_origin']}/child/",
        'server_api_url': urls['server_api_url'],
        'lan_hosts': urls['lan_hosts'],
        'trust_configured': trust is not None,
        'trust_error': trust_error,
        'certificate_sha256': trust['certificate_sha256'] if trust else None,
        'certificate_fingerprint': trust['certificate_fingerprint'] if trust else None,
        'tls_pins': list(trust['tls_pins']) if trust else [],
        'signing_key_ids': list(trust['signing_key_ids']) if trust else [],
        'public_trust_download_path': '/kids/public-trust.zip' if trust else None,
        'installer_available': bool(installer.get('available')),
        'installer_filename': installer.get('filename') if installer.get('available') else None,
        'installer_size_bytes': installer.get('size_bytes') if installer.get('available') else None,
        'installer_sha256': installer.get('sha256') if installer.get('available') else None,
        'installer_download_path': '/kids/agent-windows.zip' if installer.get('available') else None,
        'installer_exe_available': bool(installer_exe.get('available')),
        'installer_exe_filename': installer_exe.get('filename') if installer_exe.get('available') else None,
        'installer_exe_arch': installer_exe.get('arch') if installer_exe.get('available') else None,
        'installer_exe_size_bytes': installer_exe.get('size_bytes') if installer_exe.get('available') else None,
        'installer_exe_sha256': installer_exe.get('sha256') if installer_exe.get('available') else None,
        'installer_exe_download_path': '/kids/agent-setup.exe' if installer_exe.get('available') else None,
        'installer_exe_variants': [
            {
                'filename': v['filename'],
                'arch': v['arch'],
                'size_bytes': v['size_bytes'],
                'sha256': v['sha256'],
                'download_path': v['download_path'],
            }
            for v in installer_exe_variants
        ],
        'extension_available': ext_available,
        'extension_download_path': '/kids/extension.zip' if ext_available else None,
        'checksums_path': '/kids/SHA256SUMS.txt',
    }
