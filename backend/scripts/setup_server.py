"""Guided household server provisioning and HTTPS launch helper.

Removes routine manual CLI/environment-variable setup for parents while keeping
all cryptographic keys, TLS private keys, and the SQLite database strictly
outside source control with restrictive permissions.

Invariants:
- Never resets, drops, or overwrites an existing database or existing keys.
- Generates distinct 32-byte MMT_DATA_KEY and MMT_SIGNING_KEY values.
- Exports ONLY public material (cert.pem, trust.json, VERIFICATION.txt) to the
  public-trust/ transfer directory for out-of-band parent verification on child
  devices. Private keys and passwords are never copied there or logged.
- Launches backend.serve over mandatory HTTPS/TLS 1.2+.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import ipaddress
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import serialization


def default_state_dir() -> Path:
    """Choose a protected household server data directory outside the git checkout."""
    if os.name == 'nt':
        local = os.environ.get('LOCALAPPDATA')
        if local:
            return Path(local) / 'OGK-Server'
        return Path.home() / 'AppData' / 'Local' / 'OGK-Server'
    xdg = os.environ.get('XDG_DATA_HOME')
    base = Path(xdg) if xdg else (Path.home() / '.local' / 'share')
    return base / 'ogk-server'


def format_fingerprint(hex_digest: str) -> str:
    """Format a 64-char SHA-256 hex digest into colon-separated uppercase pairs."""
    cleaned = hex_digest.strip().lower().replace(':', '').replace(' ', '')
    if len(cleaned) != 64 or any(c not in '0123456789abcdef' for c in cleaned):
        raise ValueError('Invalid SHA-256 hex fingerprint')
    upper = cleaned.upper()
    return ':'.join(upper[i:i + 2] for i in range(0, 64, 2))


def detect_lan_hosts() -> list[str]:
    """Return localhost plus best-effort local LAN IPv4 addresses without third-party calls."""
    hosts: list[str] = ['localhost', '127.0.0.1']
    candidates: list[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith('127.'):
                candidates.append(ip)
    except OSError:
        pass
    try:
        # UDP connect to RFC 5737 TEST-NET-1 selects the default route interface
        # without transmitting any packets on the wire.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(('192.0.2.1', 80))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith('127.'):
                candidates.insert(0, ip)
    except OSError:
        pass
    for ip in candidates:
        try:
            addr = ipaddress.ip_address(ip)
            if not addr.is_loopback and not addr.is_link_local and ip not in hosts:
                hosts.append(ip)
        except ValueError:
            continue
    return hosts


def _ensure_private_dir(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    if os.name != 'nt':
        directory.chmod(0o700)


def _write_private_json(path: Path, payload: dict) -> None:
    _ensure_private_dir(path.parent)
    fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix='.ogk-srv-')
    try:
        if os.name != 'nt':
            os.chmod(temp_name, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(payload, stream, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        Path(temp_name).unlink(missing_ok=True)


def _generate_distinct_keys() -> tuple[str, str]:
    data_key = base64.b64encode(secrets.token_bytes(32)).decode()
    signing_key = base64.b64encode(secrets.token_bytes(32)).decode()
    while signing_key == data_key:
        signing_key = base64.b64encode(secrets.token_bytes(32)).decode()
    return data_key, signing_key


def _prompt_parent_password() -> str:
    env_pw = os.environ.get('MMT_SEED_PASSWORD')
    if env_pw:
        if len(env_pw) < 10:
            raise ValueError('Parent password must be at least 10 characters')
        return env_pw
    print('\n[Thiết lập lần đầu] Tạo mật khẩu cho tài khoản phụ huynh (username: parent)')
    print('Mật khẩu bắt buộc tối thiểu 10 ký tự.')
    while True:
        first = getpass.getpass('Nhập mật khẩu phụ huynh (>= 10 ký tự): ')
        if len(first) < 10:
            print('[!] Mật khẩu phải có ít nhất 10 ký tự. Vui lòng nhập lại.')
            continue
        confirm = getpass.getpass('Nhập lại mật khẩu để xác nhận: ')
        if first != confirm:
            print('[!] Mật khẩu xác nhận không khớp. Vui lòng thử lại.')
            continue
        return first


def _extract_cert_san_hosts(cert: x509.Certificate) -> list[str]:
    """Return all DNS and IP Subject Alternative Name entries in a certificate."""
    try:
        san = cert.extensions.get_extension_for_oid(
            x509.ExtensionOID.SUBJECT_ALTERNATIVE_NAME
        ).value
    except x509.ExtensionNotFound:
        return []
    hosts: list[str] = []
    for entry in san:
        value = str(entry.value)
        if value not in hosts:
            hosts.append(value)
    return hosts


def _export_public_trust(
    *,
    tls_dir: Path,
    public_dir: Path,
    hosts: list[str],
    port: int,
    trust: dict,
    san_hosts: list[str] | None = None,
    san_mismatch: list[str] | None = None,
) -> Path:
    """Write public-only trust files (cert.pem, trust.json, VERIFICATION.txt)."""
    public_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(tls_dir / 'cert.pem', public_dir / 'cert.pem')
    (public_dir / 'trust.json').write_text(json.dumps(trust, indent=2) + '\n', encoding='utf-8')
    url_hosts = san_hosts if san_hosts else hosts
    lan_ip = next((h for h in url_hosts if h not in {'localhost', '127.0.0.1', '::1'}), '127.0.0.1')
    formatted_fp = format_fingerprint(trust['certificate_sha256'])
    signing_ids = ', '.join(sorted(trust.get('signing_keys', {}).keys())) or '(none)'
    note_lines = [
        'OGK-Server Public Trust Verification Bundle',
        '===========================================',
        'Copy ONLY this folder (public-trust/) to the child device for enrollment.',
        'It contains NO private keys, NO data encryption keys, and NO passwords.',
        '',
        f'Server API URL (LAN):       https://{lan_ip}:{port}/api/v1',
        f'Parent Dashboard (LAN):     https://{lan_ip}:{port}/parent/',
        f'Child Portal (LAN):         https://{lan_ip}:{port}/child/',
        '',
        f'Certificate SHA-256:        {formatted_fp}',
        f'TLS SPKI Pin:               {", ".join(trust["tls_pins"])}',
        f'Signing Key IDs:            {signing_ids}',
        '',
    ]
    if san_mismatch:
        note_lines.extend([
            'WARNING — LAN IP CHANGED (TLS SAN MISMATCH):',
            f'  Current detected LAN IP(s) NOT in certificate SANs: {", ".join(san_mismatch)}',
            f'  Certified SAN host(s): {", ".join(san_hosts or [])}',
            '  Reserve the certified IP in your router DHCP settings, or rotate the',
            '  TLS certificate using docs/auth-and-trust.md (old/new pin overlap).',
            '',
        ])
    note_lines.extend([
        'Verify the Certificate SHA-256 and TLS SPKI Pin shown in the child setup',
        'wizard match the values above BEFORE entering any pairing code.',
        '',
    ])
    (public_dir / 'VERIFICATION.txt').write_text('\n'.join(note_lines), encoding='utf-8')
    return public_dir


def _read_cert_trust(cert_path: Path, trust_path: Path) -> dict:
    from backend.scripts.lab_tls import public_trust
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    computed = public_trust(cert)
    if trust_path.is_file():
        stored = json.loads(trust_path.read_text(encoding='utf-8'))
        computed['signing_keys'] = dict(stored.get('signing_keys') or {})
    return computed


def inspect_server_state(state_dir: Path) -> dict:
    """Safely classify an existing or interrupted household server installation."""
    root = Path(state_dir).resolve()
    secrets_path = root / 'secrets.json'
    db_path = root / 'ogk.db'
    tls_dir = root / 'tls'
    cert_path = tls_dir / 'cert.pem'
    key_path = tls_dir / 'key.pem'

    has_secrets = secrets_path.is_file()
    has_db = db_path.is_file()
    has_tls = cert_path.is_file() and key_path.is_file()

    if has_db and not has_secrets:
        return {
            'state': 'corrupt_missing_secrets',
            'state_dir': str(root),
            'message': 'Phát hiện cơ sở dữ liệu ogk.db nhưng thiếu tệp khóa secrets.json; từ chối tạo khóa thay thế để tránh mất dữ liệu.',
        }
    if not has_secrets and not has_db and not has_tls:
        return {'state': 'fresh', 'state_dir': str(root)}
    if has_secrets and not has_db:
        return {'state': 'incomplete_db', 'state_dir': str(root)}
    if has_secrets and has_db and not has_tls:
        return {'state': 'incomplete_tls', 'state_dir': str(root)}
    return {'state': 'ready', 'state_dir': str(root)}


def _db_command(subcommand: str) -> list[str]:
    """Build database administration command for both source Python and frozen OGK-Server.exe."""
    if getattr(sys, 'frozen', False):
        flag_map = {
            'init-household': '--init-db',
            'seed': '--seed-db',
            'create-schema': '--create-schema',
        }
        return [sys.executable, flag_map.get(subcommand, '--create-schema')]
    return [sys.executable, '-m', 'backend.scripts.database', subcommand]


def _serve_command(*, cert_path: str, key_path: str, port: int) -> list[str]:
    """Build HTTPS server launch command for both source Python and frozen OGK-Server.exe."""
    if getattr(sys, 'frozen', False):
        return [
            sys.executable, '--serve',
            '--cert', cert_path,
            '--key', key_path,
            '--host', '0.0.0.0',
            '--port', str(port),
        ]
    return [
        sys.executable, '-m', 'backend.serve',
        '--cert', cert_path,
        '--key', key_path,
        '--host', '0.0.0.0',
        '--port', str(port),
    ]


def ensure_household_server(
    *,
    state_dir: Path,
    hosts: list[str] | None = None,
    port: int = 8008,
    password_provider=None,
) -> dict:
    """Idempotently provision or load a household server without ever resetting existing state."""
    root = Path(state_dir).resolve()
    _ensure_private_dir(root)
    secrets_path = root / 'secrets.json'
    db_path = root / 'ogk.db'
    tls_dir = root / 'tls'
    public_dir = root / 'public-trust'

    created_new = False
    if secrets_path.is_file():
        secret_cfg = json.loads(secrets_path.read_text(encoding='utf-8'))
        for key in ('MMT_DATA_KEY', 'MMT_SIGNING_KEY', 'MMT_DATA_KEY_ID', 'MMT_SIGNING_KEY_ID'):
            if not secret_cfg.get(key):
                raise ValueError(f'Existing secrets file is incomplete: missing {key}')
        if secret_cfg['MMT_DATA_KEY'] == secret_cfg['MMT_SIGNING_KEY']:
            raise ValueError('MMT_DATA_KEY and MMT_SIGNING_KEY must be distinct')
    else:
        if db_path.exists():
            raise FileExistsError(
                f'Database exists at {db_path} without {secrets_path}; '
                'refusing to generate replacement keys that would make encrypted fields unreadable.'
            )
        data_key, signing_key_b64 = _generate_distinct_keys()
        secret_cfg = {
            'MMT_DATA_KEY': data_key,
            'MMT_DATA_KEY_ID': 'data-v1',
            'MMT_SIGNING_KEY': signing_key_b64,
            'MMT_SIGNING_KEY_ID': 'sign-v1',
        }
        _write_private_json(secrets_path, secret_cfg)
        created_new = True

    effective_hosts = list(dict.fromkeys(hosts or detect_lan_hosts()))
    for required in ('localhost', '127.0.0.1'):
        if required not in effective_hosts:
            effective_hosts.insert(0, required)

    env = {
        **os.environ,
        'MMT_DB_PATH': str(db_path),
        'MMT_DATA_KEY': secret_cfg['MMT_DATA_KEY'],
        'MMT_DATA_KEY_ID': secret_cfg['MMT_DATA_KEY_ID'],
        'MMT_SIGNING_KEY': secret_cfg['MMT_SIGNING_KEY'],
        'MMT_SIGNING_KEY_ID': secret_cfg['MMT_SIGNING_KEY_ID'],
        'MMT_TLS_CERT': str(tls_dir / 'cert.pem'),
        'MMT_TLS_KEY': str(tls_dir / 'key.pem'),
        'MMT_PUBLIC_TRUST_DIR': str(public_dir),
    }

    # Provision clean production household (0 children, 0 devices) or verify schema
    # without ever resetting or overwriting existing user data.
    if not db_path.exists():
        pw = (password_provider or _prompt_parent_password)()
        if len(pw) < 10:
            raise ValueError('Parent password must be at least 10 characters')
        seed_env = {**env, 'MMT_SEED_PASSWORD': pw}
        subprocess.run(
            _db_command('init-household'),
            env=seed_env,
            check=True,
        )
        created_new = True
    else:
        subprocess.run(
            _db_command('create-schema'),
            env=env,
            check=True,
        )

    # Generate or load local TLS 1.2+ certificate + public trust bundle.
    cert_path = tls_dir / 'cert.pem'
    key_path = tls_dir / 'key.pem'
    trust_path = tls_dir / 'trust.json'
    if not (cert_path.is_file() and key_path.is_file()):
        if tls_dir.exists():
            # Clean an empty leftover tls/ dir from an interrupted setup, but refuse if partial files exist.
            if any(tls_dir.iterdir()):
                raise FileExistsError(
                    f'Incomplete TLS directory at {tls_dir}; move or inspect it before regenerating.'
                )
            tls_dir.rmdir()
        from backend.scripts.lab_tls import generate
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        trust = generate(tls_dir, effective_hosts)
        raw_seed = base64.b64decode(secret_cfg['MMT_SIGNING_KEY'], validate=True)
        pub_raw = Ed25519PrivateKey.from_private_bytes(raw_seed).public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        trust['signing_keys'] = {
            secret_cfg['MMT_SIGNING_KEY_ID']: base64.b64encode(pub_raw).decode(),
        }
        trust_path.write_text(json.dumps(trust, indent=2) + '\n', encoding='utf-8')
    else:
        trust = _read_cert_trust(cert_path, trust_path)

    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    san_hosts = _extract_cert_san_hosts(cert)
    san_mismatch = [
        h for h in effective_hosts
        if h not in {'localhost', '127.0.0.1', '::1'} and h not in san_hosts
    ]

    _export_public_trust(
        tls_dir=tls_dir,
        public_dir=public_dir,
        hosts=effective_hosts,
        port=port,
        trust=trust,
        san_hosts=san_hosts,
        san_mismatch=san_mismatch,
    )

    certified_candidates = san_hosts if san_hosts else effective_hosts
    lan_ip = next((h for h in certified_candidates if h not in {'localhost', '127.0.0.1', '::1'}), '127.0.0.1')
    return {
        'state_dir': str(root),
        'db_path': str(db_path),
        'cert_path': str(cert_path),
        'key_path': str(key_path),
        'public_trust_dir': str(public_dir),
        'hosts': effective_hosts,
        'san_hosts': san_hosts,
        'san_mismatch': san_mismatch,
        'lan_ip': lan_ip,
        'port': port,
        'created_new': created_new,
        'certificate_sha256': trust['certificate_sha256'],
        'certificate_fingerprint': format_fingerprint(trust['certificate_sha256']),
        'tls_pins': list(trust['tls_pins']),
        'signing_key_ids': sorted((trust.get('signing_keys') or {}).keys()),
        'env': env,
    }


def _print_summary(info: dict) -> None:
    port = info['port']
    lan_ip = info['lan_ip']
    print('')
    print('========================================================================')
    print('  OGK-SERVER — TRẠM PHỤ HUYNH (HTTPS/TLS 1.2+)')
    print('========================================================================')
    print(f'  Thư mục dữ liệu bảo vệ : {info["state_dir"]}')
    print(f'  Gói tin cậy công khai  : {info["public_trust_dir"]}')
    print(f'  Trang phụ huynh (máy)  : https://localhost:{port}/parent/')
    print(f'  Trang phụ huynh (LAN)  : https://{lan_ip}:{port}/parent/')
    print(f'  Tải cài đặt máy con    : https://{lan_ip}:{port}/kids/')
    print(f'  Trang của trẻ (LAN)    : https://{lan_ip}:{port}/child/')
    if info.get('san_mismatch'):
        print('')
        print('  [CẢNH BÁO — ĐỊA CHỈ IP LAN ĐÃ THAY ĐỔI SO VỚI CHỨNG CHỈ TLS]')
        print(f'  IP LAN mới phát hiện   : {", ".join(info["san_mismatch"])}')
        print(f'  IP/SAN trong chứng chỉ : {", ".join(info.get("san_hosts") or [])}')
        print('  Hãy cố định IP trên router DHCP hoặc xoay vòng chứng chỉ theo docs/auth-and-trust.md.')
    print('')
    print('  [XÁC THỰC CHỨNG CHỈ NGOÀI BĂNG — ĐỐI CHIẾU TRÊN MÁY CON]')
    print(f'  SHA-256 : {info["certificate_fingerprint"]}')
    print(f'  SPKI Pin: {", ".join(info["tls_pins"])}')
    print(f'  Key ID  : {", ".join(info["signing_key_ids"])}')
    print('  (Chép CHỈ thư mục public-trust sang máy con — không chứa khóa bí mật)')
    print('========================================================================')
    print('')


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='python -m backend.scripts.setup_server',
        description='Guided household server setup and HTTPS launcher (never resets existing data).',
    )
    parser.add_argument('--state-dir', type=Path, help='Protected household server data directory outside the repo')
    parser.add_argument('--host', action='append', dest='hosts', help='Additional LAN IP/hostname SAN for local TLS cert')
    parser.add_argument('--port', type=int, default=8008, help='HTTPS port (default: 8008)')
    parser.add_argument('--launch', action='store_true', help='Start backend.serve over HTTPS immediately after setup')
    parser.add_argument('--print-json', action='store_true', help='Print non-secret summary JSON only (for scripting)')
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    target = args.state_dir or default_state_dir()
    info = ensure_household_server(state_dir=target, hosts=args.hosts, port=args.port)
    public_summary = {k: v for k, v in info.items() if k != 'env'}
    if args.print_json:
        print(json.dumps(public_summary, indent=2))
    else:
        _print_summary(info)
    if args.launch:
        cmd = _serve_command(cert_path=info['cert_path'], key_path=info['key_path'], port=args.port)
        launch_env = {**info['env'], 'MMT_HTTPS_PORT': str(args.port)}
        result = subprocess.run(cmd, env=launch_env)
        return int(result.returncode)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
