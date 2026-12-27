"""Read-only runtime self-check for source and frozen OGK-Agent bundles.

Verifies frozen imports, bundled DNS/PSL/tzdata assets, asyncio DNS/HTTP
backends (without optional sniffio/wmi), TLS/Ed25519/AES-GCM crypto, loopback
IPC Uvicorn configuration, and Tk initialization.

Never installs/starts SCM services, enrolls devices, writes ProgramData, calls
DPAPI, binds port 53, or changes Windows DNS/browser settings.
"""
import argparse
import asyncio
import base64
import collections.abc
import hashlib
import importlib
import ipaddress
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


CORE_MODULES = (
    'collections.abc',
    'agent.windows_service',
    'agent.service_cli',
    'agent.service_runtime',
    'agent.child_tray',
    'agent.notice_manager',
    'agent.setup_wizard',
    'agent.health_check',
    'agent.error_messages',
    'agent.maintenance_gui',
    'agent.extension_guide',
    'shared.lan_discovery_v1',
    'agent.design_tokens',
    'agent.ui_theme',
    'agent.enroll',
    'agent.trust',
    'agent.local_recovery',
    'agent.startup_diagnostics',
    'agent.app_enforcer',
    'agent.dns_proxy',
    'agent.dns_settings',
    'agent.domain_filter',
    'agent.enforcement_worker',
    'agent.local_cache',
    'agent.loopback',
    'agent.monitor',
    'agent.platform_adapters',
    'agent.secure_transport',
    'agent.service_platform',
    'agent.sync_engine',
    'agent.time_enforcer',
    'agent.trusted_clock',
    'anyio._backends._asyncio',
    'httpcore._backends.anyio',
    'dns._asyncio_backend',
    'uvicorn.logging',
    'uvicorn.loops.auto',
    'uvicorn.loops.asyncio',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.http.h11_impl',
    'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan.on',
)

WINDOWS_MODULES = (
    'servicemanager',
    'win32service',
    'win32serviceutil',
    'win32ts',
    'win32profile',
    'win32process',
    'win32event',
    'win32security',
    'win32crypt',
    'win32gui',
    'win32api',
    'win32con',
    'ntsecuritycon',
    'win32timezone',
)


def _check_imports() -> dict:
    loaded = []
    for name in CORE_MODULES:
        importlib.import_module(name)
        loaded.append(name)
    windows_loaded = []
    if os.name == 'nt':
        for name in WINDOWS_MODULES:
            importlib.import_module(name)
            windows_loaded.append(name)
    assert isinstance({}, collections.abc.Mapping)
    tz = ZoneInfo('Asia/Ho_Chi_Minh')
    return {
        'core_modules': len(loaded),
        'windows_modules': len(windows_loaded),
        'timezone': tz.key,
    }


def _check_bundled_data() -> dict:
    from agent.domain_filter import DATA, DomainTable
    table = DomainTable()
    if len(table.categories) < 200:
        raise RuntimeError(f'Unexpectedly small category table: {len(table.categories)}')
    registrable = table.registrable('www.bbc.co.uk')
    if registrable != 'bbc.co.uk':
        raise RuntimeError(f'PSL lookup mismatch: {registrable!r}')
    return {
        'dns_data_dir': str(DATA),
        'category_entries': len(table.categories),
        'psl_sample': registrable,
    }


def _check_crypto_and_tls() -> dict:
    from agent.secure_transport import SecureTransport
    from shared.contracts.policy import DomainCategory, Policy, sign_policy, verify_policy

    # Ed25519 canonical policy sign + verify round-trip.
    signing_key = Ed25519PrivateKey.generate()
    now = datetime.now(timezone.utc)
    policy = Policy(
        policy_id=uuid4(),
        parent_id=uuid4(),
        child_id=uuid4(),
        device_id=uuid4(),
        policy_version=1,
        key_id='selfcheck-v1',
        issued_at=now,
        expires_at=now + timedelta(days=7),
        daily_quotas={'weekday_seconds': 5400, 'weekend_seconds': 7200},
        weekly_schedule='1' * 336,
        category_rules=[{'category': c.value, 'action': 'allow'} for c in DomainCategory],
        nt6_allowlist={'school_portals': ['school.example']},
        safesearch=[
            {'provider': 'google', 'query_domains': ['google.com'], 'cname': 'forcesafesearch.google.com'},
            {'provider': 'bing', 'query_domains': ['bing.com'], 'cname': 'strict.bing.com'},
        ],
    )
    envelope = sign_policy(policy, signing_key)
    verified = verify_policy(
        envelope,
        {'selfcheck-v1': signing_key.public_key()},
        now=now,
        expected_parent_id=policy.parent_id,
        expected_child_id=policy.child_id,
        expected_device_id=policy.device_id,
        minimum_version=0,
    )
    assert verified.policy_id == policy.policy_id

    # AES-GCM round-trip.
    key = AESGCM.generate_key(bit_length=256)
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, b'ogk-self-check', b'ogk-aad')
    assert AESGCM(key).decrypt(nonce, ciphertext, b'ogk-aad') == b'ogk-self-check'

    # Ephemeral TLS context + SPKI pin construction (no network traffic).
    ec_key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, 'localhost')])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(ec_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]), False)
        .sign(ec_key, hashes.SHA256())
    )
    spki = ec_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    pin = 'sha256/' + base64.b64encode(hashlib.sha256(spki).digest()).decode()

    async def init_transport():
        with tempfile.TemporaryDirectory(prefix='ogk-selfcheck-') as temp_dir:
            ca_file = Path(temp_dir) / 'ca.pem'
            ca_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
            transport = SecureTransport('https://127.0.0.1:8443/api/v1', cafile=str(ca_file), pins=[pin])
            try:
                assert transport.context.minimum_version.name.startswith('TLSv1_2')
            finally:
                await transport.close()

    asyncio.run(init_transport())
    return {'ed25519': 'ok', 'aes_gcm': 'ok', 'pinned_tls_context': 'ok'}


def _check_async_dns_and_ipc(*, bind_ephemeral: bool = True) -> dict:
    import anyio._core._eventloop as anyio_loop
    import dns.asyncbackend
    import httpcore._synchronization as httpcore_sync
    from agent.dns_proxy import DNSProxy, Upstream
    from agent.domain_filter import DomainFilter, DomainTable, defaults_6_11
    from agent.loopback import CompanionBridge, create_ipc
    from agent.service_platform import issue_session
    from agent.service_runtime import create_ipc_server_config
    from shared.contracts.policy import Policy

    async def exercise():
        httpcore_lib = httpcore_sync.current_async_library()
        anyio_backend = anyio_loop.get_async_backend('asyncio').__name__
        dns_backend = dns.asyncbackend.get_default_backend().name()
        if httpcore_lib != 'asyncio' or dns_backend != 'asyncio':
            raise RuntimeError(f'Unexpected async backends: httpcore={httpcore_lib}, dns={dns_backend}')

        # Verify Uvicorn IPC configuration loads loop/protocol/lifespan classes without console stdio.
        bridge = CompanionBridge(issue_session(1, 'S-1-5-21-0'))
        config = create_ipc_server_config(create_ipc(bridge), host='127.0.0.1', port=0, log_dir=None)
        config.load()

        # Optionally bind/close DNSProxy on ephemeral loopback port 0 (never port 53, settings=None).
        ephemeral_port = None
        if bind_ephemeral:
            now = datetime.now(timezone.utc)
            policy = Policy(
                policy_id=uuid4(),
                parent_id=uuid4(),
                child_id=uuid4(),
                device_id=uuid4(),
                policy_version=1,
                key_id='selfcheck-v1',
                issued_at=now,
                expires_at=now + timedelta(days=7),
                daily_quotas={'weekday_seconds': 5400, 'weekend_seconds': 7200},
                weekly_schedule='1' * 336,
                category_rules=list(defaults_6_11()),
                nt6_allowlist={'school_portals': ['school.example']},
                safesearch=[
                    {'provider': 'google', 'query_domains': ['google.com'], 'cname': 'forcesafesearch.google.com'},
                    {'provider': 'bing', 'query_domains': ['bing.com'], 'cname': 'strict.bing.com'},
                ],
            )
            domain_filter = DomainFilter(
                policy,
                school_portals=['school.example'],
                used_seconds=lambda *_: 0,
                table=DomainTable(),
            )
            tray = SimpleNamespace(visible=lambda: True, notice=lambda *_: None)
            async def noop(*_):
                return None
            proxy = DNSProxy(
                domain_filter,
                upstream=Upstream('127.0.0.1', port=5353),
                activity_sink=noop,
                tray=tray,
                trusted_now=lambda: now,
                fault_sink=noop,
                settings=None,
                port=0,
            )
            await proxy.start()
            ephemeral_port = proxy.port
            ipv6_listening = proxy.ipv6_listening
            udp_connreset_disabled = proxy.udp_connreset_disabled
            await proxy.close()
        else:
            ipv6_listening = None
            udp_connreset_disabled = None
        from agent.sync_engine import COMMAND_TIME_SKEW_TOLERANCE, SyncEngine
        from agent.secure_transport import SecureTransport
        import inspect
        dns_params = inspect.signature(DNSProxy.__init__).parameters
        extension_notice_dedup = (
            'extension_notice_active' in dns_params
            and hasattr(SyncEngine, 'extension_handles_notice')
            and hasattr(SyncEngine, 'check_extension_handles_notice')
            and hasattr(SyncEngine, 'request_with_headers')
            and hasattr(SecureTransport, 'request_with_headers')
        )
        dns_in_place_reload = (
            'diagnostic_log' in dns_params
            and hasattr(DNSProxy, 'replace_filter')
        )
        command_skew_guard = COMMAND_TIME_SKEW_TOLERANCE.total_seconds() == 5.0
        return {
            'httpcore_async_library': httpcore_lib,
            'anyio_backend': anyio_backend,
            'dns_backend': dns_backend,
            'uvicorn_http': config.http_protocol_class.__name__,
            'dns_ephemeral_port': ephemeral_port,
            'dns_ipv6_listening': ipv6_listening,
            'dns_udp_connreset_disabled': udp_connreset_disabled,
            'extension_notice_dedup': extension_notice_dedup,
            'dns_in_place_reload': dns_in_place_reload,
            'command_skew_guard': command_skew_guard,
        }

    return asyncio.run(exercise())


def _check_tk() -> dict:
    import tkinter as tk
    root = tk.Tk()
    try:
        root.withdraw()
        version = str(root.tk.call('info', 'patchlevel'))
    finally:
        root.destroy()
    return {'tcl_tk_patchlevel': version}


def run_checks(*, check_tk: bool = True, bind_ephemeral: bool = True) -> dict:
    report = {
        'frozen': bool(getattr(sys, 'frozen', False)),
        'python': sys.version.split()[0],
        'imports': _check_imports(),
        'bundled_data': _check_bundled_data(),
        'crypto_tls': _check_crypto_and_tls(),
        'async_dns_ipc': _check_async_dns_and_ipc(bind_ephemeral=bind_ephemeral),
    }
    if check_tk:
        report['tk'] = _check_tk()
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog='OGK-Agent self-check' if getattr(sys, 'frozen', False) else 'python -m agent.bundle_check',
        description='Read-only bundle smoke test (no service install, enrollment, or DNS changes).',
    )
    parser.add_argument('--no-tk', action='store_true', help='Skip Tk GUI initialization check (headless sessions)')
    parser.add_argument('--no-bind', action='store_true', help='Skip ephemeral loopback DNSProxy start/close check')
    args = parser.parse_args(argv)
    report = run_checks(check_tk=not args.no_tk, bind_ephemeral=not args.no_bind)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
