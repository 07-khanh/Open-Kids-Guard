"""Address-only HTTPS LAN server discovery for OpenGuard Kids v1.

SECURITY INVARIANT (docs/auth-and-trust.md):
Discovery supplies connection address hints ONLY. It NEVER installs trust,
transfers certificates, bypasses TLS/SPKI verification, or transmits pairing
credentials. Any discovered server remains untrusted until the parent verifies
the server certificate SHA-256 fingerprint out of band.
"""
from __future__ import annotations

import ipaddress
import json
import os
import socket
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

V1_DISCOVERY_PORT = 8890
V1_PROTOCOL_ID = 'ogk-v1-https'
V1_MAGIC_REQUEST = b'OGK_V1_DISCOVER_HTTPS'
MAX_DATAGRAM_BYTES = 1024


@dataclass(frozen=True)
class DiscoveredServer:
    host: str
    port: int
    server_name: str
    cert_sha256_prefix: str = ''
    trusted: bool = False  # Always False; discovery never establishes trust.

    @property
    def origin(self) -> str:
        host_fmt = f'[{self.host}]' if ':' in self.host and not self.host.startswith('[') else self.host
        return f'https://{host_fmt}:{self.port}'

    @property
    def kids_url(self) -> str:
        return f'{self.origin}/kids/'

    @property
    def api_url(self) -> str:
        return f'{self.origin}/api/v1'

    @property
    def display_label(self) -> str:
        hint = f' · mã {self.cert_sha256_prefix[:8].upper()}' if self.cert_sha256_prefix else ''
        return f'{self.server_name} ({self.host}:{self.port}{hint})'


def _read_cert_prefix_from_env() -> str:
    """Return optional first 8 hex chars of server certificate SHA-256 (public hint only)."""
    trust_dir = (os.environ.get('MMT_PUBLIC_TRUST_DIR') or '').strip()
    if trust_dir:
        trust_path = Path(trust_dir) / 'trust.json'
        try:
            if trust_path.is_file():
                doc = json.loads(trust_path.read_text(encoding='utf-8'))
                sha = str(doc.get('certificate_sha256') or '').strip().lower()
                if len(sha) == 64 and all(c in '0123456789abcdef' for c in sha):
                    return sha[:8]
        except Exception:
            pass
    return ''


def build_v1_announcement(*, https_port: int = 8008, server_name: str | None = None,
                          cert_sha256_prefix: str = '') -> bytes:
    if not (1 <= int(https_port) <= 65535):
        raise ValueError('Invalid HTTPS port')
    clean_name = str(server_name or socket.gethostname() or 'OGK-Server').strip()[:64]
    clean_prefix = ''.join(ch for ch in str(cert_sha256_prefix or '').lower() if ch in '0123456789abcdef')[:8]
    payload = {
        'protocol': V1_PROTOCOL_ID,
        'scheme': 'https',
        'port': int(https_port),
        'server_name': clean_name or 'OGK-Server',
        'cert_sha256_prefix': clean_prefix,
    }
    return json.dumps(payload, separators=(',', ':')).encode('utf-8')


def parse_v1_announcement(raw: bytes, sender_ip: str) -> DiscoveredServer | None:
    """Strictly validate an untrusted UDP discovery reply into an address-only hint."""
    if not raw or len(raw) > MAX_DATAGRAM_BYTES:
        return None
    try:
        ip_obj = ipaddress.ip_address(str(sender_ip).strip())
        if ip_obj.is_unspecified or ip_obj.is_multicast:
            return None
        host = '127.0.0.1' if ip_obj.is_loopback and ip_obj.version == 4 else str(ip_obj)
    except ValueError:
        return None
    try:
        doc = json.loads(raw.decode('utf-8'))
    except Exception:
        return None
    if not isinstance(doc, dict):
        return None
    if doc.get('protocol') != V1_PROTOCOL_ID or doc.get('scheme') != 'https':
        return None
    port = doc.get('port')
    if type(port) is not int or not (1 <= port <= 65535):
        return None
    name = str(doc.get('server_name') or host).strip()[:64] or host
    prefix = ''.join(
        ch for ch in str(doc.get('cert_sha256_prefix') or '').lower()
        if ch in '0123456789abcdef'
    )[:8]
    return DiscoveredServer(
        host=host,
        port=port,
        server_name=name,
        cert_sha256_prefix=prefix,
        trusted=False,
    )


class V1DiscoveryResponder:
    """Background UDP responder advertising HTTPS address hints only (never trust)."""

    def __init__(self, *, https_port: int = 8008, listen_port: int = V1_DISCOVERY_PORT,
                 bind_host: str = '', server_name: str | None = None,
                 cert_sha256_prefix: str | None = None):
        self.https_port = int(https_port)
        self.listen_port = int(listen_port)
        self.bind_host = bind_host
        self.server_name = server_name
        self.cert_sha256_prefix = cert_sha256_prefix
        self._stop = threading.Event()
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self.bound_port: int | None = None

    def start(self) -> bool:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if os.name == 'nt' and hasattr(socket, 'SIO_UDP_CONNRESET'):
                try:
                    sock.ioctl(socket.SIO_UDP_CONNRESET, False)
                except OSError:
                    pass
            sock.bind((self.bind_host, self.listen_port))
            sock.settimeout(0.5)
            self._sock = sock
            self.bound_port = sock.getsockname()[1]
        except OSError:
            return False

        def _loop() -> None:
            while not self._stop.is_set():
                try:
                    data, addr = sock.recvfrom(MAX_DATAGRAM_BYTES)
                except socket.timeout:
                    continue
                except ConnectionResetError:
                    continue
                except OSError as exc:
                    if getattr(exc, 'winerror', None) == 10054:
                        continue
                    break
                if data.strip() == V1_MAGIC_REQUEST:
                    prefix = (
                        self.cert_sha256_prefix
                        if self.cert_sha256_prefix is not None
                        else _read_cert_prefix_from_env()
                    )
                    reply = build_v1_announcement(
                        https_port=self.https_port,
                        server_name=self.server_name,
                        cert_sha256_prefix=prefix,
                    )
                    try:
                        sock.sendto(reply, addr)
                    except OSError:
                        pass

        self._thread = threading.Thread(target=_loop, daemon=True, name='OGK-V1-LAN-Discovery')
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None


def start_v1_discovery_responder(*, https_port: int = 8008, listen_port: int = V1_DISCOVERY_PORT,
                                 server_name: str | None = None,
                                 cert_sha256_prefix: str | None = None) -> V1DiscoveryResponder | None:
    responder = V1DiscoveryResponder(
        https_port=https_port,
        listen_port=listen_port,
        server_name=server_name,
        cert_sha256_prefix=cert_sha256_prefix,
    )
    return responder if responder.start() else None


def _default_broadcast_targets(port: int) -> list[tuple[str, int]]:
    targets: list[tuple[str, int]] = [('255.255.255.255', port), ('127.0.0.1', port)]
    try:
        import psutil
        for addrs in psutil.net_if_addrs().values():
            for addr in addrs:
                if addr.family != socket.AF_INET or not addr.address:
                    continue
                bcast_str = getattr(addr, 'broadcast', None)
                if not bcast_str and getattr(addr, 'netmask', None):
                    # Windows psutil.net_if_addrs() leaves addr.broadcast=None; derive subnet broadcast.
                    try:
                        iface = ipaddress.IPv4Interface(f'{addr.address}/{addr.netmask}')
                        if not iface.ip.is_loopback and not iface.ip.is_link_local:
                            bcast_str = str(iface.network.broadcast_address)
                    except ValueError:
                        bcast_str = None
                if bcast_str:
                    try:
                        ip = ipaddress.IPv4Address(bcast_str)
                        if not ip.is_loopback and (str(ip), port) not in targets:
                            targets.append((str(ip), port))
                    except ValueError:
                        continue
    except Exception:
        pass
    return targets


def discover_v1_servers(*, timeout: float = 2.0, discovery_port: int = V1_DISCOVERY_PORT,
                        targets: Iterable[tuple[str, int]] | None = None) -> list[DiscoveredServer]:
    """Broadcast an address-only v1 HTTPS discovery probe and collect all unique responders.

    Returns an empty list on network isolation, firewall blocks, or socket errors.
    """
    import time

    found: dict[tuple[str, int], DiscoveredServer] = {}
    probe_targets = list(targets) if targets is not None else _default_broadcast_targets(discovery_port)
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        if os.name == 'nt' and hasattr(socket, 'SIO_UDP_CONNRESET'):
            try:
                sock.ioctl(socket.SIO_UDP_CONNRESET, False)
            except OSError:
                pass
        sock.settimeout(min(0.25, max(0.05, timeout)))
    except OSError:
        return []

    try:
        for target in probe_targets:
            try:
                sock.sendto(V1_MAGIC_REQUEST, target)
            except OSError:
                continue

        deadline = time.monotonic() + max(0.05, float(timeout))
        while time.monotonic() < deadline:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            sock.settimeout(min(0.25, remaining))
            try:
                data, (sender_ip, _sender_port) = sock.recvfrom(MAX_DATAGRAM_BYTES)
            except socket.timeout:
                continue
            except ConnectionResetError:
                # Windows Winsock raises WSAECONNRESET (10054) on UDP recvfrom after
                # probing an unoccupied loopback port; keep listening for LAN replies.
                continue
            except OSError as exc:
                if getattr(exc, 'winerror', None) == 10054:
                    continue
                break
            parsed = parse_v1_announcement(data, sender_ip)
            if parsed is not None:
                found[(parsed.host, parsed.port)] = parsed
    finally:
        try:
            sock.close()
        except OSError:
            pass

    return sorted(found.values(), key=lambda s: (s.host == '127.0.0.1', s.server_name.lower(), s.host, s.port))
