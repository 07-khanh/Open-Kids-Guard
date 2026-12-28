"""CA validation AND provisioned SHA256 SubjectPublicKeyInfo pinning.

Pin checks run immediately after TLS and BEFORE HTTP/WebSocket authentication
bytes. HTTPX response hooks alone would disclose credentials to a wrong key.
No proxies, redirects, public telemetry, discovery trust, or TOFU enrollment.
"""
import base64
import hashlib
import ssl
from urllib.parse import urlsplit

import httpcore
import httpx
from httpcore._backends.auto import AutoBackend
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from websockets.asyncio.client import ClientConnection, connect


class PinMismatch(ValueError):
    pass


def check_pin(ssl_object, pins):
    if ssl_object is None:
        raise PinMismatch('TLS required')
    certificate = x509.load_der_x509_certificate(ssl_object.getpeercert(binary_form=True))
    spki = certificate.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)
    actual = 'sha256/' + base64.b64encode(hashlib.sha256(spki).digest()).decode()
    if actual not in pins:
        raise PinMismatch('untrusted server public key')


class PinnedStream(httpcore.AsyncNetworkStream):
    def __init__(self, stream, pins):
        self.stream, self.pins = stream, pins

    async def read(self, max_bytes, timeout=None):
        return await self.stream.read(max_bytes, timeout)

    async def write(self, buffer, timeout=None):
        return await self.stream.write(buffer, timeout)

    async def aclose(self):
        await self.stream.aclose()

    def get_extra_info(self, info):
        return self.stream.get_extra_info(info)

    async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        stream = await self.stream.start_tls(ssl_context, server_hostname, timeout)
        try:
            check_pin(stream.get_extra_info('ssl_object'), self.pins)
        except BaseException:
            await stream.aclose()
            raise
        return PinnedStream(stream, self.pins)


class PinnedBackend(AutoBackend):
    def __init__(self, pins):
        self.pins = pins

    async def connect_tcp(self, *args, **kwargs):
        return PinnedStream(await super().connect_tcp(*args, **kwargs), self.pins)


class SecureTransport:
    def __init__(self, url, *, cafile, pins):
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError('explicit HTTPS server URL required')
        if not pins or any(not p.startswith('sha256/') or len(p) != 51 for p in pins):
            raise ValueError('preprovisioned SPKI SHA256 pins required')
        self.base = url.rstrip('/') + '/'
        self.pins = frozenset(pins)
        self.context = ssl.create_default_context(cafile=cafile)
        self.context.minimum_version = ssl.TLSVersion.TLSv1_2
        transport = httpx.AsyncHTTPTransport(verify=self.context, trust_env=False, retries=0)
        # HTTPX 0.28/httpcore 1.0 adapter. Covered by a real TLS integration test.
        # Keep pooled keep-alive expiry well below Uvicorn's timeout_keep_alive=15s
        # so heartbeat/outbox loops never reuse server-closed sockets (RemoteProtocolError).
        transport._pool = httpcore.AsyncConnectionPool(
            ssl_context=self.context,
            network_backend=PinnedBackend(self.pins),
            max_connections=10,
            keepalive_expiry=5.0,
        )
        self.client = httpx.AsyncClient(base_url=self.base, transport=transport,
            timeout=10, follow_redirects=False, trust_env=False)

    async def request_with_headers(self, method, path, *, token=None, json=None):
        headers = {'Authorization': 'Bearer ' + token} if token else {}
        response = await self.client.request(method, path, headers=headers, json=json)
        resp_headers = {k.lower(): v for k, v in response.headers.items()}
        response.raise_for_status()
        body = None if response.status_code == 204 else response.json()
        return body, resp_headers

    async def request(self, method, path, *, token=None, json=None):
        body, _ = await self.request_with_headers(method, path, token=token, json=json)
        return body

    def commands(self, token):
        pins = self.pins
        class PinnedConnection(ClientConnection):
            async def handshake(self, additional_headers=None, user_agent_header=None):
                check_pin(self.transport.get_extra_info('ssl_object'), pins)
                return await super().handshake(additional_headers, user_agent_header)
        return connect(self.base.replace('https://', 'wss://', 1) + 'commands',
            ssl=self.context, additional_headers={'Authorization': 'Bearer ' + token},
            create_connection=PinnedConnection, proxy=None, open_timeout=5,
            max_size=128 * 1024, ping_interval=20, ping_timeout=20)

    async def close(self):
        await self.client.aclose()
