"""Parent-controlled administrator enrollment and bootstrap staging.

Exchanges a one-time pairing code over pinned HTTPS using parent-verified trust
material, fetches and verifies the signed initial policy and authenticated
server time, and writes protected service.json and bootstrap.json files.

Runs as administrator without touching LocalCache or DPAPI so the Windows SCM
service still creates and wraps its cache key under LocalSystem (SYSTEM).
Never prints pairing codes, device tokens, or private keys, and refuses
implicit replacement of existing enrollment or cache state.
"""
import argparse
import asyncio
import getpass
import ipaddress
import json
import os
import ssl
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from agent.hwid import get_device_hwid
from agent.platform_adapters import WindowsProtectedFiles
from agent.secure_transport import SecureTransport
from agent.service_platform import data_directory
from agent.trust import validate_trust
from shared.contracts.policy import SignedPolicyEnvelope, verify_policy

PENDING_ENROLLMENT_FILE = 'pending-enrollment.json'


class PendingPolicyError(RuntimeError):
    """Raised when device enrollment succeeded but initial policy v1 is not yet published.

    The protected pending-enrollment checkpoint is preserved on disk so the parent
    can publish policy v1 and resume without re-pairing or creating a duplicate device.
    """

    def __init__(self, message: str, *, device_id: str, child_id: str, pending_file: Path):
        super().__init__(message)
        self.device_id = device_id
        self.child_id = child_id
        self.pending_file = pending_file


class EnrollmentRevokedError(RuntimeError):
    """Raised when a pending enrollment's token was revoked or re-paired by the parent."""


def inspect_enrollment_state(data_dir: Path) -> dict:
    """Inspect real on-disk enrollment progress to enable resumable setup."""
    root = Path(data_dir).resolve()
    pending_path = root / PENDING_ENROLLMENT_FILE
    service_path = root / 'service.json'
    bootstrap_path = root / 'bootstrap.json'
    cache_key = root / 'cache.key'
    cache_db = root / 'agent.sqlite3'

    if service_path.is_file() and cache_key.is_file() and cache_db.is_file():
        return {'state': 'enrolled', 'service_config': str(service_path)}
    if service_path.is_file() and bootstrap_path.is_file():
        return {
            'state': 'pending_service',
            'service_config': str(service_path),
            'bootstrap_file': str(bootstrap_path),
        }
    if pending_path.is_file():
        try:
            doc = json.loads(pending_path.read_text(encoding='utf-8'))
            return {
                'state': 'pending_policy',
                'pending_file': str(pending_path),
                'device_id': doc.get('tokens', {}).get('device_id'),
                'child_id': doc.get('tokens', {}).get('child_id'),
                'server_url': doc.get('server_url'),
                'created_at': doc.get('created_at'),
            }
        except Exception:
            return {'state': 'pending_policy', 'pending_file': str(pending_path), 'corrupted': True}
    return {'state': 'fresh'}


def cancel_pending_enrollment(data_dir: Path) -> bool:
    """Remove an abandoned pending-enrollment checkpoint cleanly."""
    pending_path = Path(data_dir).resolve() / PENDING_ENROLLMENT_FILE
    if pending_path.exists():
        pending_path.unlink(missing_ok=True)
        return True
    return False


def _ensure_fresh_target(data_dir: Path, config_path: Path, bootstrap_path: Path) -> None:
    existing = [
        path for path in (
            config_path,
            bootstrap_path,
            data_dir / PENDING_ENROLLMENT_FILE,
            data_dir / 'agent.sqlite3',
            data_dir / 'agent.sqlite3-wal',
            data_dir / 'agent.sqlite3-shm',
            data_dir / 'cache.key',
        )
        if path.exists()
    ]
    if existing:
        names = ', '.join(str(path) for path in existing)
        raise FileExistsError(
            f'Refusing implicit replacement of existing enrollment/cache state: {names}'
        )


def _protect_directory(directory: Path) -> None:
    if os.name == 'nt':
        # Apply SYSTEM + Administrators protected DACL only; never invoke DPAPI here.
        WindowsProtectedFiles(directory)
    else:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory.chmod(0o700)


def _persist_ca_certificate(ca_source: Path, data_dir: Path) -> Path:
    """Copy verified CA certificate into the protected agent data directory so service.json
    never depends on transient USB/Downloads paths after enrollment."""
    trust_dir = data_dir / 'trust'
    _protect_directory(trust_dir)
    dest = trust_dir / 'ca.pem'
    if ca_source.resolve() == dest.resolve():
        return dest.resolve()
    raw = ca_source.read_bytes()
    descriptor, temp_name = tempfile.mkstemp(dir=trust_dir, prefix='.ogk-ca-')
    try:
        if os.name != 'nt':
            os.chmod(temp_name, 0o600)
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, dest)
        if os.name != 'nt':
            dest.chmod(0o600)
        return dest.resolve()
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise


def _write_protected_json(path: Path, payload: dict, *, overwrite: bool = False) -> None:
    _protect_directory(path.parent)
    if path.exists() and not overwrite:
        raise FileExistsError(f'Refusing to overwrite existing file: {path}')
    descriptor, temp_name = tempfile.mkstemp(dir=path.parent, prefix='.ogk-enroll-')
    try:
        if os.name != 'nt':
            os.chmod(temp_name, 0o600)
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            json.dump(payload, stream, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        Path(temp_name).unlink(missing_ok=True)


def normalize_pairing_code(code: str) -> str:
    """Normalize grouped/spaced pairing codes (e.g. 'ab3k 9m2q' -> 'AB3K9M2Q')."""
    cleaned = ''.join(ch for ch in str(code or '').strip().upper() if ch not in {' ', '-', '\t', '\r', '\n'})
    if not cleaned:
        raise ValueError('Nonempty pairing code is required')
    return cleaned


def _validate_inputs(*, server_url: str, ca_file: Path, trust_bundle: Path, dns_upstream: str,
                     interface_indexes: list[int], python_executable: Path | None,
                     code: str) -> tuple[dict, dict, str]:
    parsed = urlsplit(server_url)
    if parsed.scheme != 'https' or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('explicit HTTPS server URL required')
    normalized_code = normalize_pairing_code(code)
    ipaddress.ip_address(dns_upstream)
    if not interface_indexes or any(not isinstance(idx, int) or idx <= 0 for idx in interface_indexes):
        raise ValueError('At least one positive interface index is required')
    if not ca_file.is_file():
        raise FileNotFoundError(f'CA certificate file not found: {ca_file}')
    ssl.create_default_context(cafile=str(ca_file))
    bundle = json.loads(trust_bundle.read_text(encoding='utf-8'))
    keys = validate_trust(bundle)
    if python_executable is not None and not python_executable.is_file():
        raise FileNotFoundError(f'Python interpreter not found: {python_executable}')
    return bundle, keys, normalized_code


async def _complete_from_tokens(
    *,
    server_url: str,
    ca_resolved: Path,
    bundle: dict,
    keys: dict,
    tokens: dict,
    dns_upstream: str,
    interface_indexes: list[int],
    data_resolved: Path,
    config_path: Path,
    bootstrap_path: Path,
    pending_path: Path,
    expected_parent: UUID | None,
    python_executable: Path | None,
    wait_policy_seconds: float,
    poll_interval: float,
    transport_factory=None,
    status_output=None,
    existing_transport=None,
) -> dict:
    emit = status_output or (lambda message: print(message, file=sys.stderr))
    device_id = str(UUID(tokens['device_id']))
    child_id = str(UUID(tokens['child_id']))
    access_token = tokens['access_token']

    transport = existing_transport or (
        transport_factory(server_url, cafile=str(ca_resolved), pins=bundle['tls_pins'])
        if transport_factory is not None
        else SecureTransport(server_url, cafile=str(ca_resolved), pins=bundle['tls_pins'])
    )
    owns_transport = existing_transport is None
    async def _try_refresh_access_token() -> bool:
        """Distinguish ordinary access-token expiry from true revocation via POST /auth/refresh."""
        nonlocal tokens, access_token
        refresh_tok = tokens.get('refresh_token')
        if not refresh_tok:
            return False
        try:
            refreshed = await transport.request('POST', 'auth/refresh', json={'refresh_token': refresh_tok})
        except httpx.HTTPStatusError as refresh_exc:
            if refresh_exc.response.status_code in {401, 403}:
                return False
            raise
        if not all(isinstance(refreshed.get(k), str) and len(refreshed[k]) >= 32 for k in ('access_token', 'refresh_token')):
            return False
        tokens = {**tokens, 'access_token': refreshed['access_token'], 'refresh_token': refreshed['refresh_token']}
        access_token = tokens['access_token']
        if pending_path.is_file():
            try:
                existing_doc = json.loads(pending_path.read_text(encoding='utf-8'))
                existing_doc['tokens'] = tokens
                _write_protected_json(pending_path, existing_doc, overwrite=True)
            except Exception:
                pass
        return True

    try:
        deadline = time.monotonic() + max(0.0, wait_policy_seconds)
        announced_wait = False
        refreshed_once = False
        while True:
            try:
                raw_policy = await transport.request('GET', 'policy', token=access_token)
                break
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 401:
                    if not refreshed_once and await _try_refresh_access_token():
                        refreshed_once = True
                        emit('Đã làm mới phiên kết nối thiết bị; tiếp tục kiểm tra quy tắc ban đầu...')
                        continue
                    pending_path.unlink(missing_ok=True)
                    raise EnrollmentRevokedError(
                        f'Enrolled device {device_id} credentials were revoked, expired, or re-paired by parent.'
                    ) from exc
                if exc.response.status_code != 404:
                    raise
                if time.monotonic() >= deadline:
                    raise PendingPolicyError(
                        f'Policy not yet published for enrolled device {device_id}. '
                        'Publish policy v1 in the parent dashboard, then resume setup without re-pairing.',
                        device_id=device_id,
                        child_id=child_id,
                        pending_file=pending_path,
                    ) from exc
                if not announced_wait:
                    emit(
                        f'Thiết bị {device_id[:8]} đã ghép đôi — đang chờ phụ huynh xác nhận quy tắc ban đầu trên Bảng điều khiển...'
                    )
                    announced_wait = True
                await asyncio.sleep(poll_interval)

        try:
            status = await transport.request('GET', 'agent/status', token=access_token)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 401 and not refreshed_once and await _try_refresh_access_token():
                status = await transport.request('GET', 'agent/status', token=access_token)
            elif exc.response.status_code == 401:
                pending_path.unlink(missing_ok=True)
                raise EnrollmentRevokedError(
                    f'Enrolled device {device_id} credentials were revoked or expired before status verification.'
                ) from exc
            else:
                raise
        if str(UUID(status['device_id'])) != device_id or str(UUID(status['child_id'])) != child_id:
            raise ValueError('Authenticated status binding mismatch')
        trusted_time_str = status['server_time']
        trusted_time = datetime.fromisoformat(trusted_time_str.replace('Z', '+00:00'))

        envelope = SignedPolicyEnvelope.model_validate(raw_policy)
        try:
            verified = verify_policy(
                envelope,
                keys,
                now=trusted_time,
                expected_parent_id=expected_parent or envelope.policy.parent_id,
                expected_child_id=UUID(child_id),
                expected_device_id=UUID(device_id),
                minimum_version=0,
            )
        except Exception:
            # Never keep pending state if policy cryptographic or binding verification fails.
            pending_path.unlink(missing_ok=True)
            raise
    finally:
        if owns_transport:
            await transport.close()

    bootstrap_payload = {
        'trusted_time': trusted_time_str,
        'tokens': tokens,
        'policy': envelope.model_dump(mode='json'),
    }
    service_payload = {
        'server_url': server_url.rstrip('/'),
        'ca_file': str(ca_resolved),
        'tls_pins': list(bundle['tls_pins']),
        'signing_keys': dict(bundle['signing_keys']),
        'identity': {
            'parent_id': str(verified.parent_id),
            'child_id': child_id,
            'device_id': device_id,
        },
        'dns_upstream': dns_upstream,
        'interface_indexes': list(interface_indexes),
        'provision_file': str(bootstrap_path),
    }
    if os.name == 'nt':
        try:
            from agent.dns_settings import inspect_windows_adapters
            adapters_meta = [
                {'index': item['index'], 'guid': item['guid'], 'name': item['name']}
                for item in inspect_windows_adapters(interface_indexes)
            ]
            if adapters_meta:
                service_payload['interface_adapters'] = adapters_meta
        except Exception:
            pass
    if python_executable is not None:
        service_payload['python_executable'] = str(python_executable.resolve())

    # Ensure target config/bootstrap/cache files are still clean (pending_path is expected here).
    conflict = [
        p for p in (
            config_path,
            bootstrap_path,
            data_resolved / 'agent.sqlite3',
            data_resolved / 'cache.key',
        )
        if p.exists()
    ]
    if conflict:
        raise FileExistsError(f'Refusing implicit replacement of existing enrollment/cache state: {conflict}')

    _write_protected_json(bootstrap_path, bootstrap_payload)
    try:
        _write_protected_json(config_path, service_payload)
    except BaseException:
        bootstrap_path.unlink(missing_ok=True)
        raise
    # Finalized cleanly — remove pending recovery checkpoint.
    pending_path.unlink(missing_ok=True)

    return {
        'service_config': str(config_path),
        'bootstrap_file': str(bootstrap_path),
        'parent_id': str(verified.parent_id),
        'child_id': child_id,
        'device_id': device_id,
        'policy_version': verified.policy_version,
        'key_id': verified.key_id,
        'tls_pins': list(bundle['tls_pins']),
        'dpapi_note': (
            'Start OGKAgentService as LocalSystem so DPAPI wraps cache.key under SYSTEM, '
            'then securely delete the bootstrap file.'
        ),
    }


async def resume_pending_enrollment(
    *,
    data_dir: Path,
    wait_policy_seconds: float = 300.0,
    poll_interval: float = 2.0,
    transport_factory=None,
    status_output=None,
) -> dict:
    """Resume an interrupted enrollment from protected pending-enrollment.json without re-pairing."""
    data_resolved = Path(data_dir).resolve()
    pending_path = data_resolved / PENDING_ENROLLMENT_FILE
    if not pending_path.is_file():
        raise FileNotFoundError(f'No pending enrollment checkpoint found at {pending_path}')

    doc = json.loads(pending_path.read_text(encoding='utf-8'))
    ca_resolved = Path(doc['ca_file']).resolve()
    if not ca_resolved.is_file():
        raise FileNotFoundError(f'Persisted CA certificate not found: {ca_resolved}')
    ssl.create_default_context(cafile=str(ca_resolved))
    bundle = {
        'tls_pins': list(doc['tls_pins']),
        'signing_keys': dict(doc['signing_keys']),
    }
    keys = validate_trust(bundle)
    expected_parent = UUID(doc['parent_id']) if doc.get('parent_id') else None
    py_exe = Path(doc['python_executable']) if doc.get('python_executable') else None
    config_path = data_resolved / 'service.json'
    bootstrap_path = Path(doc.get('bootstrap_file') or (data_resolved / 'bootstrap.json')).resolve()

    return await _complete_from_tokens(
        server_url=doc['server_url'],
        ca_resolved=ca_resolved,
        bundle=bundle,
        keys=keys,
        tokens=doc['tokens'],
        dns_upstream=doc['dns_upstream'],
        interface_indexes=list(doc['interface_indexes']),
        data_resolved=data_resolved,
        config_path=config_path,
        bootstrap_path=bootstrap_path,
        pending_path=pending_path,
        expected_parent=expected_parent,
        python_executable=py_exe,
        wait_policy_seconds=wait_policy_seconds,
        poll_interval=poll_interval,
        transport_factory=transport_factory,
        status_output=status_output,
    )


async def enroll(*, server_url: str, ca_file: Path, trust_bundle: Path, code: str,
                 dns_upstream: str, interface_indexes: list[int], data_dir: Path,
                 bootstrap_file: Path | None = None, parent_id: str | None = None,
                 fingerprint: str | None = None, python_executable: Path | None = None,
                 wait_policy_seconds: float = 300.0, poll_interval: float = 2.0,
                 transport_factory=None, status_output=None) -> dict:
    """Enroll one device over pinned TLS and stage service.json + bootstrap.json.

    Persists a protected pending-enrollment.json checkpoint right after POST /enroll
    succeeds so network drops, timeouts, wizard restarts, or Windows reboots before
    policy v1 publication can resume cleanly without creating duplicate devices.
    """
    ca_resolved = ca_file.resolve()
    data_resolved = data_dir.resolve()
    config_path = data_resolved / 'service.json'
    bootstrap_path = (bootstrap_file or (data_resolved / 'bootstrap.json')).resolve()
    pending_path = data_resolved / PENDING_ENROLLMENT_FILE

    _ensure_fresh_target(data_resolved, config_path, bootstrap_path)
    bundle, keys, normalized_code = _validate_inputs(
        server_url=server_url,
        ca_file=ca_resolved,
        trust_bundle=trust_bundle,
        dns_upstream=dns_upstream,
        interface_indexes=interface_indexes,
        python_executable=python_executable.resolve() if python_executable else None,
        code=code,
    )
    expected_parent = UUID(parent_id) if parent_id else None
    emit = status_output or (lambda message: print(message, file=sys.stderr))

    transport = (
        transport_factory(server_url, cafile=str(ca_resolved), pins=bundle['tls_pins'])
        if transport_factory is not None
        else SecureTransport(server_url, cafile=str(ca_resolved), pins=bundle['tls_pins'])
    )
    try:
        tokens = await transport.request(
            'POST',
            'enroll',
            json={'code': normalized_code, 'fingerprint': fingerprint or get_device_hwid()},
        )
        device_id = str(UUID(tokens['device_id']))
        child_id = str(UUID(tokens['child_id']))
        if not all(isinstance(tokens.get(k), str) and len(tokens[k]) >= 32 for k in ('access_token', 'refresh_token')):
            raise ValueError('Server enrollment response missing valid device credentials')
        emit(f'Enrolled device {device_id} for child {child_id}.')

        # Persist CA and protected recovery checkpoint immediately so interruptions
        # before policy v1 retrieval never orphan the device or require re-pairing.
        persisted_ca = _persist_ca_certificate(ca_resolved, data_resolved)
        pending_payload = {
            'server_url': server_url.rstrip('/'),
            'ca_file': str(persisted_ca),
            'tls_pins': list(bundle['tls_pins']),
            'signing_keys': dict(bundle['signing_keys']),
            'dns_upstream': dns_upstream,
            'interface_indexes': list(interface_indexes),
            'bootstrap_file': str(bootstrap_path),
            'parent_id': str(expected_parent) if expected_parent else None,
            'python_executable': str(python_executable.resolve()) if python_executable else None,
            'tokens': tokens,
            'created_at': datetime.now(timezone.utc).isoformat(),
        }
        _write_protected_json(pending_path, pending_payload)

        return await _complete_from_tokens(
            server_url=server_url,
            ca_resolved=persisted_ca,
            bundle=bundle,
            keys=keys,
            tokens=tokens,
            dns_upstream=dns_upstream,
            interface_indexes=interface_indexes,
            data_resolved=data_resolved,
            config_path=config_path,
            bootstrap_path=bootstrap_path,
            pending_path=pending_path,
            expected_parent=expected_parent,
            python_executable=python_executable,
            wait_policy_seconds=wait_policy_seconds,
            poll_interval=poll_interval,
            transport_factory=transport_factory,
            status_output=emit,
            existing_transport=transport,
        )
    finally:
        await transport.close()


def _read_pairing_code(args) -> str:
    if args.code and args.code_file:
        raise ValueError('Specify only one of --code or --code-file')
    if args.code:
        return args.code.strip()
    if args.code_file:
        return args.code_file.read_text(encoding='utf-8').strip()
    return getpass.getpass('Pairing code: ').strip()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='OGK-Agent enroll' if getattr(sys, 'frozen', False) else 'python -m agent.enroll',
        description='Parent-controlled device enrollment and protected bootstrap staging.',
    )
    parser.add_argument('--server', required=True, help='Explicit HTTPS /api/v1 base URL (e.g. https://192.168.1.10:8008/api/v1)')
    parser.add_argument('--ca-file', type=Path, required=True, help='Parent-verified CA/server PEM certificate')
    parser.add_argument('--trust-bundle', type=Path, required=True, help='Parent-verified public trust.json with tls_pins and signing_keys')
    parser.add_argument('--code', help='One-time 8-character pairing code (omit to prompt securely)')
    parser.add_argument('--code-file', type=Path, help='File containing the one-time pairing code')
    parser.add_argument('--dns-upstream', required=True, help='Configured LAN/lab upstream DNS resolver IP')
    parser.add_argument('--interface-index', type=int, action='append', required=True, dest='interface_indexes',
                        help='Windows network adapter interface index (repeatable)')
    parser.add_argument('--data-dir', type=Path, help='Protected agent data directory (default: %%ProgramData%%\\OGK-Agent on Windows)')
    parser.add_argument('--bootstrap-file', type=Path, help='Protected bootstrap.json destination (default: <data-dir>/bootstrap.json)')
    parser.add_argument('--parent-id', help='Optional expected parent UUID to verify against the signed policy')
    parser.add_argument('--fingerprint', help='Optional enrollment hardware fingerprint metadata')
    parser.add_argument('--python-executable', type=Path, help='Python interpreter path (source launcher only; omit for frozen OGK-Agent.exe)')
    parser.add_argument('--wait-policy-seconds', type=float, default=300.0,
                        help='Seconds to wait for initial policy v1 publication on a new device (default: 300; 0 to fail immediately)')
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if os.name != 'nt':
        os.umask(0o077)
    target_dir = args.data_dir if args.data_dir is not None else data_directory()
    code = _read_pairing_code(args)
    summary = asyncio.run(enroll(
        server_url=args.server,
        ca_file=args.ca_file,
        trust_bundle=args.trust_bundle,
        code=code,
        dns_upstream=args.dns_upstream,
        interface_indexes=args.interface_indexes,
        data_dir=target_dir,
        bootstrap_file=args.bootstrap_file,
        parent_id=args.parent_id,
        fingerprint=args.fingerprint,
        python_executable=args.python_executable,
        wait_policy_seconds=args.wait_policy_seconds,
    ))
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
