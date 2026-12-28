"""Composable loopback UDP/TCP DNS service; no import-time system changes.

The host supplies verified policy, trusted time, durable activity output, an
acknowledged visible tray, and an optional reversible settings adapter.
"""
import asyncio
import copy
import errno
import inspect
import ipaddress
import os
import socket
import struct
import time
from collections import OrderedDict

import dns.asyncquery
import dns.exception
import dns.flags
import dns.message
import dns.opcode
import dns.rcode
import dns.rdatatype
import dns.rrset

from agent.app_enforcer import AppDecision
from agent.domain_filter import hostname
from shared.contracts.events import ActivityEvent


FAULT_TEXT = {
    "safesearch_unavailable": "Tìm kiếm an toàn đang gặp lỗi. Hãy thử lại hoặc báo phụ huynh.",
    "dns_upstream_unavailable": "Máy chủ tên miền đang gặp lỗi. Hãy báo phụ huynh.",
    "dns_policy_expired_filtering_suspended": "Chính sách đã hết hạn. Tạm ngưng lọc trang web; hãy kết nối lại với phụ huynh.",
    "dns_proxy_stopped_filtering_suspended": "Bộ lọc trang web đã dừng. Đã yêu cầu khôi phục cài đặt mạng; hãy báo phụ huynh.",
    "dns_settings_restore_failed": "Không thể khôi phục cài đặt mạng. Cần phụ huynh hoặc quản trị viên hỗ trợ.",
}


async def settings_call(operation):
    """An OS mutation must finish before cancellation can start rollback.

    Cancelling to_thread alone leaves the native operation running after the
    coroutine's finally/restore, potentially redirecting DNS after restoration.
    """
    task = asyncio.create_task(asyncio.to_thread(operation))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await task
        raise


_IPV6_UNAVAILABLE_ERRNOS = frozenset({
    errno.EAFNOSUPPORT,
    errno.EADDRNOTAVAIL,
    10047,  # WSAEAFNOSUPPORT
    10049,  # WSAEADDRNOTAVAIL
    10051,  # WSAENETUNREACH
})
# Metadata-only DNS RR types (e.g. Chromium/Edge HTTPS/SVCB omnibox prefetch)
# are always REFUSED when blocked, without popping up a floating native dialog.
_SPECULATIVE_NON_ADDRESS_RDTYPES = frozenset(
    t for t in (
        getattr(dns.rdatatype, "HTTPS", None),
        getattr(dns.rdatatype, "SVCB", None),
        getattr(dns.rdatatype, "TXT", None),
        getattr(dns.rdatatype, "SRV", None),
        getattr(dns.rdatatype, "CAA", None),
    ) if t is not None
)
SIO_UDP_CONNRESET = 0x9800000C  # _WSAIOW(IOC_VENDOR, 12)
WSAECONNRESET = 10054


def _is_windows_udp_connreset(exc):
    return isinstance(exc, ConnectionResetError) and (
        getattr(exc, "winerror", None) == WSAECONNRESET or exc.errno == WSAECONNRESET
    )


def _disable_windows_udp_connreset(sock):
    """Disable Winsock ICMP Port Unreachable -> WSAECONNRESET on a UDP socket."""
    if os.name != "nt" or sock is None:
        return False
    import ctypes
    from ctypes import wintypes

    ws2 = ctypes.WinDLL("ws2_32", use_last_error=True)
    ws2.WSAIoctl.argtypes = [
        ctypes.c_size_t,  # SOCKET (UINT_PTR on x64/ARM64)
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    ws2.WSAIoctl.restype = ctypes.c_int

    flag = wintypes.BOOL(False)
    returned = wintypes.DWORD(0)
    rc = ws2.WSAIoctl(
        sock.fileno(),
        SIO_UDP_CONNRESET,
        ctypes.byref(flag),
        ctypes.sizeof(flag),
        None,
        0,
        ctypes.byref(returned),
        None,
        None,
    )
    if rc != 0:
        err = ctypes.get_last_error()
        raise OSError(err, f"WSAIoctl(SIO_UDP_CONNRESET) failed with Winsock error {err}")
    return True


class Upstream:
    def __init__(self, address, *, port=53, timeout=2):
        addr = ipaddress.ip_address(address)  # no bootstrap DNS or hidden public resolver
        if addr.is_loopback and port == 53:
            raise ValueError("upstream must not point back to the proxy")
        self.address, self.port, self.timeout = address, port, timeout

    async def __call__(self, query):
        response, _ = await dns.asyncquery.udp_with_fallback(query, self.address,
            port=self.port, timeout=self.timeout)
        return response


class DNSProxy:
    def __init__(self, domain_filter, *, upstream, activity_sink, tray, trusted_now,
                 fault_sink, settings=None, port=53, timeout=5, cache_size=2048,
                 monotonic=time.monotonic, max_inflight=100, restrictions_active=lambda: True,
                 visibility_recovery_seconds=0, notice_cooldown_seconds=5.0,
                 query_event_cooldown_seconds=60.0,
                 blocked_event_cooldown_seconds=30.0,
                 extension_notice_active=lambda: False, diagnostic_log=None):
        self.filter, self.upstream = domain_filter, upstream
        self.activity_sink, self.tray = activity_sink, tray
        self.trusted_now, self.fault_sink = trusted_now, fault_sink
        self.settings, self.port, self.timeout = settings, port, timeout
        self.cache_size, self.monotonic = cache_size, monotonic
        self.cache = OrderedDict()
        self.tasks = set()
        self._udp_tasks = set()
        self._tcp_tasks = set()
        self.max_inflight = max_inflight
        self.max_tcp_inflight = max(1, max_inflight // 4)
        self.udp = self.tcp = None
        self.udp_v6 = self.tcp_v6 = None
        self._udp_protocols = {}
        self._udp_recovery_times = {"ipv4": [], "ipv6": []}
        self._udp_recovering = set()
        self.ipv6_listening = False
        self.udp_connreset_disabled = False
        self.failed = asyncio.Event()
        self.failure_cause = None
        self.failure_info = None
        self._closing = False
        self._expiry_notified = False
        self.restrictions_active = restrictions_active
        self.visibility_recovery_seconds = visibility_recovery_seconds
        self.notice_cooldown_seconds = notice_cooldown_seconds
        self.query_event_cooldown_seconds = max(0.0, float(query_event_cooldown_seconds))
        self.blocked_event_cooldown_seconds = max(0.0, float(blocked_event_cooldown_seconds))
        self.extension_notice_active = extension_notice_active
        self.diagnostic_log = diagnostic_log
        self._recent_notices = {}
        self._recent_query_events = OrderedDict()
        self._recent_blocked_events = OrderedDict()
        self._notice_inflight = {}
        self._recent_fault_notices = {}
        self._fault_notice_inflight = {}

    def _log_event(self, event, **fields):
        if self.diagnostic_log is None:
            return
        try:
            self.diagnostic_log(event, **fields)
        except Exception:
            pass

    def replace_filter(self, domain_filter):
        """Atomically swap the verified DomainFilter on the same event loop without rebinding."""
        self.filter = domain_filter
        self.cache.clear()
        self._recent_notices.clear()
        self._recent_query_events.clear()
        self._recent_blocked_events.clear()
        self._recent_fault_notices.clear()
        new_policy = getattr(domain_filter, "policy", None)
        if new_policy is None or self.trusted_now() < new_policy.expires_at:
            self._expiry_notified = False
        version = getattr(new_policy, "policy_version", None)
        self._log_event("dns_filter_reloaded", policy_version=version)

    def expire_cache(self):
        now = self.monotonic()
        for key, (created, ttl, _) in tuple(self.cache.items()):
            if now - created >= ttl:
                del self.cache[key]

    async def fault(self, code):
        # Codes only: never copy upstream exception strings/full queried names.
        await self.fault_sink(code)
        now = self.monotonic()
        if self.notice_cooldown_seconds > 0 and code in {
            "dns_policy_expired_filtering_suspended",
            "dns_upstream_unavailable",
            "safesearch_unavailable",
        }:
            last = self._recent_fault_notices.get(code)
            if last is not None and now - last < self.notice_cooldown_seconds:
                return
        if inflight := self._fault_notice_inflight.get(code):
            await asyncio.shield(inflight)
            return
        task = asyncio.create_task(asyncio.to_thread(
            self.tray.notice, AppDecision("mmt-agent.exe", FAULT_TEXT[code], "Cài đặt DNS")
        ))
        self._fault_notice_inflight[code] = task
        try:
            await task
            if self.notice_cooldown_seconds > 0:
                self._recent_fault_notices[code] = self.monotonic()
        finally:
            self._fault_notice_inflight.pop(code, None)

    async def emit(self, kind, name):
        if subject := self.filter.table.registrable(name):
            policy = self.filter.policy
            if kind == "domain_query" and self.query_event_cooldown_seconds > 0:
                now = self.monotonic()
                key = (subject, str(policy.policy_id))
                last = self._recent_query_events.get(key)
                if last is not None and now - last < self.query_event_cooldown_seconds:
                    return
                self._recent_query_events[key] = now
                self._recent_query_events.move_to_end(key)
                while len(self._recent_query_events) > 2048:
                    self._recent_query_events.popitem(last=False)
            elif kind == "blocked_domain" and self.blocked_event_cooldown_seconds > 0:
                now = self.monotonic()
                key = (subject, str(policy.policy_id))
                last = self._recent_blocked_events.get(key)
                if last is not None and now - last < self.blocked_event_cooldown_seconds:
                    return
                self._recent_blocked_events[key] = now
                self._recent_blocked_events.move_to_end(key)
                while len(self._recent_blocked_events) > 2048:
                    self._recent_blocked_events.popitem(last=False)
            await self.activity_sink(ActivityEvent(ts=self.trusted_now(),
                device_id=policy.device_id, child_id=policy.child_id,
                type=kind, subject=subject, duration_sec=0, policy_id=policy.policy_id))

    async def _notify_block(self, subject, decision):
        """Coalesce repeated/concurrent companion explanations for the same block."""
        active = self.extension_notice_active()
        if inspect.isawaitable(active):
            active = await active
        if active:
            # Active extension handles in-tab block UI for the foreground browser at
            # this policy_version; preserve visibility verification without duplicating
            # a floating companion popup.
            if not await asyncio.to_thread(self.tray.visible):
                raise RuntimeError("visible companion required while extension handles browser notice")
            return
        policy_id = str(getattr(self.filter.policy, "policy_id", ""))
        key = (subject, decision.reason, decision.author, policy_id)
        now = self.monotonic()
        if self.notice_cooldown_seconds > 0:
            for existing_key, shown_at in tuple(self._recent_notices.items()):
                if now - shown_at >= self.notice_cooldown_seconds:
                    del self._recent_notices[existing_key]
            if key in self._recent_notices:
                return
        if inflight := self._notice_inflight.get(key):
            await asyncio.shield(inflight)
            return
        # Existing TrayNotices queues and waits for the GUI acknowledgement.
        # Never block the networking event loop on that acknowledgement.
        task = asyncio.create_task(asyncio.to_thread(
            self.tray.notice, AppDecision(subject, decision.reason, decision.author)
        ))
        self._notice_inflight[key] = task
        try:
            await task
            if self.notice_cooldown_seconds > 0:
                self._recent_notices[key] = self.monotonic()
        finally:
            self._notice_inflight.pop(key, None)

    async def refuse(self, query, name, decision):
        await self.emit("blocked_domain", name)
        rdtype = query.question[0].rdtype if query.question else None
        if rdtype in _SPECULATIVE_NON_ADDRESS_RDTYPES:
            # Always enforce REFUSED and verify companion visibility, but never
            # trigger a floating native popup solely for HTTPS/SVCB prefetch probes.
            if not await asyncio.to_thread(self.tray.visible):
                raise RuntimeError("visible companion required while refusing DNS query")
        else:
            await self._notify_block(self.filter.table.registrable(name) or "mmt-agent.exe", decision)
        response = dns.message.make_response(query)
        response.set_rcode(dns.rcode.REFUSED)
        return response

    async def forward(self, query):
        # Include EDNS/DO/CD/options in cache identity. IDs are client-specific.
        key_query = copy.deepcopy(query)
        key_query.id = 0
        key = key_query.to_wire()
        now = self.monotonic()
        self.expire_cache()
        if cached := self.cache.get(key):
            created, ttl, response = cached
            if now - created < ttl:
                self.cache.move_to_end(key)
                result = copy.deepcopy(response)
                result.id = query.id
                for section in (result.answer, result.authority, result.additional):
                    for rrset in section:
                        rrset.ttl = max(0, rrset.ttl - int(now - created))
                return result
            del self.cache[key]
        response = await asyncio.wait_for(self.upstream(query), self.timeout)
        if not query.is_response(response):
            raise ValueError("mismatched upstream response")
        # Cache only positive replies; no negative-cache TTL guessing.
        records = response.answer + response.authority + response.additional
        ttl = min(3600, min((r.ttl for r in records), default=0))
        if response.rcode() == dns.rcode.NOERROR and response.answer and ttl > 0 and self.cache_size > 0:
            self.cache[key] = (now, ttl, copy.deepcopy(response))
            while len(self.cache) > self.cache_size:
                self.cache.popitem(last=False)
        return response

    async def resolve(self, query):
        response = dns.message.make_response(query)
        response.flags |= dns.flags.RA
        if query.flags & dns.flags.QR or query.opcode() != dns.opcode.QUERY or len(query.question) != 1:
            response.set_rcode(dns.rcode.FORMERR)
            return response
        question = query.question[0]
        if question.rdclass != 1:
            response.set_rcode(dns.rcode.REFUSED)
            return response
        try:
            name = hostname(question.name.to_text())
        except (ValueError, UnicodeError):
            response.set_rcode(dns.rcode.REFUSED)
            return response
        if not await asyncio.to_thread(self.tray.visible):
            if self.visibility_recovery_seconds:
                # Suspend filtering AND collection while the host restores
                # resolver settings and attempts bounded Explorer recovery.
                return await self.forward(query)
            err = RuntimeError("visible companion required")
            self._record_failure("resolve_visibility_lost", err, detail="tray.visible()=False")
            raise err
        # The trusted clock comes from the time-enforcement host, not wall time.
        active = self.restrictions_active() and self.trusted_now() < self.filter.policy.expires_at
        if active:
            self._expiry_notified = False
            await self.emit("domain_query", name)
            decision = self.filter.decision(name)
            if decision.blocked:
                return await self.refuse(query, name, decision)
        else:
            decision = None
            if not self._expiry_notified:
                self._expiry_notified = True
                try:
                    await self.fault("dns_policy_expired_filtering_suspended")
                except Exception:
                    self._expiry_notified = False
                    raise
        target = self.filter.search.get(name) if active and not decision.exempt else None
        try:
            if target:
                # Refuse alternate RR types (e.g. HTTPS/SVCB) rather than leak
                # an unfiltered address hint. CNAME/A/AAAA are supported.
                if question.rdtype not in {dns.rdatatype.A, dns.rdatatype.AAAA, dns.rdatatype.CNAME}:
                    return response
                response.flags &= ~dns.flags.AD
                response.answer.append(dns.rrset.from_text(question.name, 60, "IN", "CNAME", target + "."))
                if question.rdtype != dns.rdatatype.CNAME:
                    safe_query = dns.message.make_query(target, question.rdtype)
                    safe = await self.forward(safe_query)
                    if safe.rcode() != dns.rcode.NOERROR:
                        raise ValueError("SafeSearch mapping unavailable")
                    if any(rr.rdtype == question.rdtype for rr in safe.answer):
                        response.answer.extend(copy.deepcopy(safe.answer))
                    elif question.rdtype == dns.rdatatype.AAAA:
                        # Valid IPv4-only SafeSearch target (NOERROR with 0 AAAA
                        # RRs / NODATA, e.g. strict.bing.com): preserve CNAME and
                        # authority SOA without raising a false SERVFAIL or fault.
                        if safe.authority:
                            response.authority.extend(copy.deepcopy(safe.authority))
                    else:
                        raise ValueError("SafeSearch mapping unavailable")
                return response
            result = await self.forward(query)
            if active and not decision.exempt:
                # Check aliases even for cached replies. Never emit alias/full
                # hostname in telemetry. DNAME can synthesize CNAMEs too.
                for rrset in result.answer:
                    if rrset.rdtype in {dns.rdatatype.CNAME, dns.rdatatype.DNAME}:
                        for record in rrset:
                            alias = hostname(record.target.to_text(), allow_underscore=True)
                            alias_decision = self.filter.decision(alias, allow_underscore=True)
                            if alias_decision.blocked:
                                return await self.refuse(query, name, alias_decision)
                            if alias in self.filter.search:
                                # An alias into a supported search host must
                                # not smuggle its ordinary unfiltered addresses.
                                raise ValueError("search alias requires direct SafeSearch query")
            return result
        except (OSError, dns.exception.DNSException, TimeoutError, ValueError):
            await self.fault("safesearch_unavailable" if target else "dns_upstream_unavailable")
            response.answer.clear()
            response.set_rcode(dns.rcode.SERVFAIL)
            return response

    def _record_failure(self, source, exc=None, *, detail=None):
        """Record the first underlying DNS failure cause and safe diagnostic metadata."""
        if self.failure_info is None:
            info = {"source": source}
            if detail:
                info["detail"] = detail
            if exc is not None:
                info["error_type"] = type(exc).__name__
                if getattr(exc, "errno", None) is not None:
                    info["errno"] = exc.errno
                if getattr(exc, "winerror", None) is not None:
                    info["winerror"] = exc.winerror
                self.failure_cause = exc
            self.failure_info = info
        self.failed.set()

    def _failure_summary(self):
        if not self.failure_info:
            return "unknown"
        parts = [f"{k}={v}" for k, v in self.failure_info.items()]
        return ", ".join(parts)

    def spawn(self, coroutine, *, operation="dns_task", pool=None):
        if self._closing:
            coroutine.close()
            return False
        if pool == "tcp":
            if len(self._tcp_tasks) >= self.max_tcp_inflight:
                coroutine.close()
                return False
        elif pool == "udp":
            if len(self._udp_tasks) >= self.max_inflight:
                coroutine.close()
                return False
        elif len(self.tasks) >= self.max_inflight:
            coroutine.close()
            return False
        started = self.monotonic()
        task = asyncio.create_task(coroutine)
        self.tasks.add(task)
        if pool == "tcp":
            self._tcp_tasks.add(task)
        elif pool == "udp":
            self._udp_tasks.add(task)
        def done(completed):
            self.tasks.discard(completed)
            self._tcp_tasks.discard(completed)
            self._udp_tasks.discard(completed)
            if not completed.cancelled() and (exc := completed.exception()):
                elapsed_ms = round(max(0.0, self.monotonic() - started) * 1000)
                self._record_failure(
                    f"task:{operation}",
                    exc,
                    detail=f"elapsed_ms={elapsed_ms}, inflight={len(self.tasks)}",
                )
        task.add_done_callback(done)
        return True

    async def _datagram(self, transport, data, addr):
        try:
            query = dns.message.from_wire(data)
        except dns.exception.DNSException:
            return
        result = await self.resolve(query)
        if transport is not None and not transport.is_closing():
            try:
                wire = result.to_wire(max_size=min(query.payload or 512, 1232), prefer_truncation=True)
                transport.sendto(wire, addr)
            except (OSError, dns.exception.DNSException):
                return

    async def _connection(self, reader, writer):
        try:
            while True:
                size = struct.unpack("!H", await asyncio.wait_for(reader.readexactly(2), self.timeout))[0]
                data = await asyncio.wait_for(reader.readexactly(size), self.timeout)
                result = await self.resolve(dns.message.from_wire(data))
                wire = result.to_wire()
                writer.write(struct.pack("!H", len(wire)) + wire)
                await asyncio.wait_for(writer.drain(), self.timeout)
        except (asyncio.IncompleteReadError, TimeoutError, ConnectionError, OSError, dns.exception.DNSException):
            pass
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except OSError:
                pass

    def _make_udp_protocol(self, family):
        proxy = self
        class UDP(asyncio.DatagramProtocol):
            def __init__(self):
                self.transport = None
                self.closed = asyncio.Event()
                self.superseded = False
            def connection_made(self, transport):
                self.transport = transport
            def datagram_received(self, data, addr):
                proxy.spawn(proxy._datagram(self.transport, data, addr), operation=f"udp_{family}_query", pool="udp")
            def error_received(self, exc):
                if self.superseded or proxy._closing:
                    return
                if _is_windows_udp_connreset(exc):
                    proxy._schedule_udp_recovery(family, self, exc)
                    return
                proxy._record_failure(f"udp_{family}_error_received", exc)
            def connection_lost(self, exc):
                self.closed.set()
                if exc and not self.superseded and not proxy._closing:
                    proxy._record_failure(f"udp_{family}_connection_lost", exc)
        return UDP

    async def _create_udp_endpoint(self, sock_family, host, port, protocol_factory):
        sock = socket.socket(sock_family, socket.SOCK_DGRAM)
        try:
            disabled = _disable_windows_udp_connreset(sock)
            sock.bind((host, port))
            transport, protocol = await asyncio.get_running_loop().create_datagram_endpoint(
                protocol_factory, sock=sock)
            if disabled:
                self.udp_connreset_disabled = True
            return transport, protocol
        except BaseException:
            sock.close()
            raise

    def _schedule_udp_recovery(self, family, protocol, exc):
        if self._closing or family in self._udp_recovering:
            return
        now = self.monotonic()
        recent = [ts for ts in self._udp_recovery_times[family] if now - ts < 60.0]
        self._udp_recovery_times[family] = recent
        if len(recent) >= 5:
            self._record_failure(
                f"udp_{family}_recovery_exhausted",
                exc,
                detail=f"recoveries_in_60s={len(recent)}",
            )
            return
        recent.append(now)
        self._udp_recovering.add(family)
        self._log_event("dns_udp_recovery_scheduled", family=family, recoveries_in_60s=len(recent))
        self.spawn(self._recover_udp_listener(family, protocol), operation=f"udp_{family}_recovery")

    async def _recover_udp_listener(self, family, old_protocol):
        """Rebind a stalled Proactor UDP transport after Windows WSAECONNRESET (10054)."""
        try:
            if self._closing or self._udp_protocols.get(family) is not old_protocol:
                return
            old_protocol.superseded = True
            old_transport = self.udp if family == "ipv4" else self.udp_v6
            if old_transport is not None:
                old_transport.close()
                try:
                    await asyncio.wait_for(old_protocol.closed.wait(), timeout=2.0)
                except TimeoutError:
                    pass
                # Let Proactor's _call_connection_lost finally-block finish sock.close().
                await asyncio.sleep(0)
            if self._closing:
                return
            sock_family = socket.AF_INET if family == "ipv4" else socket.AF_INET6
            host = "127.0.0.1" if family == "ipv4" else "::1"
            transport, protocol = await self._create_udp_endpoint(
                sock_family, host, self.port, self._make_udp_protocol(family))
            if self._closing:
                transport.close()
                return
            if family == "ipv4":
                self.udp = transport
            else:
                self.udp_v6 = transport
            self._udp_protocols[family] = protocol
            self._log_event(
                "dns_udp_recovery_completed",
                family=family,
                udp_connreset_disabled=self.udp_connreset_disabled,
            )
        except Exception as exc:
            self._record_failure(f"udp_{family}_recovery_failed", exc)
            raise
        finally:
            self._udp_recovering.discard(family)

    async def _bind_ipv6(self, client, protocol_factory):
        try:
            self.tcp_v6 = await asyncio.start_server(client, "::1", self.port, family=socket.AF_INET6)
            self.udp_v6, proto_v6 = await self._create_udp_endpoint(
                socket.AF_INET6, "::1", self.port, protocol_factory)
            self._udp_protocols["ipv6"] = proto_v6
            self.ipv6_listening = True
        except OSError as exc:
            if self.udp_v6:
                self.udp_v6.close()
                self.udp_v6 = None
            self._udp_protocols.pop("ipv6", None)
            if self.tcp_v6:
                self.tcp_v6.close()
                await self.tcp_v6.wait_closed()
                self.tcp_v6 = None
            self.ipv6_listening = False
            code = getattr(exc, "winerror", None) or exc.errno
            if code in _IPV6_UNAVAILABLE_ERRNOS:
                return
            raise

    async def start(self):
        if self.tcp is not None:
            raise RuntimeError("already started")
        if not await asyncio.to_thread(self.tray.visible):
            raise RuntimeError("visible companion required before DNS activation")
        self._closing = False
        self.failed.clear()
        self.failure_cause = None
        self.failure_info = None
        self.udp_connreset_disabled = False
        self._udp_protocols.clear()
        self._udp_recovery_times = {"ipv4": [], "ipv6": []}
        self._udp_recovering.clear()

        def make_client(family):
            def client(reader, writer):
                if not self.spawn(self._connection(reader, writer), operation=f"tcp_{family}_client", pool="tcp"):
                    writer.close()
            return client

        requested_port = self.port
        try:
            attempts = 3 if requested_port == 0 else 1
            for attempt in range(attempts):
                self.tcp = await asyncio.start_server(make_client("ipv4"), "127.0.0.1", requested_port, family=socket.AF_INET)
                self.port = self.tcp.sockets[0].getsockname()[1]
                self.udp, proto_v4 = await self._create_udp_endpoint(
                    socket.AF_INET, "127.0.0.1", self.port, self._make_udp_protocol("ipv4"))
                self._udp_protocols["ipv4"] = proto_v4
                try:
                    await self._bind_ipv6(make_client("ipv6"), self._make_udp_protocol("ipv6"))
                    break
                except OSError as exc:
                    if requested_port == 0 and attempt + 1 < attempts and exc.errno == errno.EADDRINUSE:
                        self.udp.close()
                        self.udp = None
                        self._udp_protocols.pop("ipv4", None)
                        self.tcp.close()
                        await self.tcp.wait_closed()
                        self.tcp = None
                        continue
                    raise
            if self.settings:
                if self.port != 53:
                    raise ValueError("system DNS configuration requires port 53")
                ipv6_ready = self.ipv6_listening
                await settings_call(lambda: self.settings.apply(ipv6_enabled=ipv6_ready))
            self._log_event(
                "dns_proxy_started",
                port=self.port,
                ipv6_listening=self.ipv6_listening,
                udp_connreset_disabled=self.udp_connreset_disabled,
            )
        except BaseException:
            await self.close()
            raise
        return self

    async def close(self):
        self._closing = True
        self.ipv6_listening = False
        self._udp_recovering.clear()
        self._udp_protocols.clear()
        if self.udp:
            self.udp.close()
            self.udp = None
        if self.udp_v6:
            self.udp_v6.close()
            self.udp_v6 = None
        if self.tcp:
            self.tcp.close()
            await self.tcp.wait_closed()
            self.tcp = None
        if self.tcp_v6:
            self.tcp_v6.close()
            await self.tcp_v6.wait_closed()
            self.tcp_v6 = None
        for task in tuple(self.tasks):
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks.clear()
        self._udp_tasks.clear()
        self._tcp_tasks.clear()
        self.cache.clear()
        self._recent_notices.clear()
        self._notice_inflight.clear()
        if self.settings:
            await settings_call(self.settings.restore)

    async def run(self):
        """Host owns cancellation. Listener/UI/output failure restores settings."""
        try:
            await self.start()
            while not self.failed.is_set():
                try:
                    await asyncio.wait_for(self.failed.wait(), timeout=1)
                except TimeoutError:
                    if not await asyncio.to_thread(self.tray.visible):
                        if self.visibility_recovery_seconds:
                            suspended_at = self.monotonic()
                            self._log_event("dns_visibility_suspended", recovery_seconds=self.visibility_recovery_seconds)
                            await self.close()
                            deadline = suspended_at + self.visibility_recovery_seconds
                            while not await asyncio.to_thread(self.tray.visible):
                                if self.monotonic() >= deadline:
                                    raise RuntimeError('companion recovery deadline exceeded')
                                await asyncio.sleep(0.25)
                            await self.start()
                            self._log_event(
                                "dns_visibility_resumed",
                                elapsed_ms=int((self.monotonic() - suspended_at) * 1000),
                            )
                        else:
                            self._record_failure("run_visibility_lost", detail="tray.visible()=False")
                    self.expire_cache()
            raise RuntimeError(
                f"DNS listener or visible output failed ({self._failure_summary()})"
            ) from self.failure_cause
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._record_failure("run_exception", exc)
            raise
        finally:
            self._log_event(
                "dns_proxy_stopped",
                failed=self.failed.is_set(),
                failure_info=self.failure_info,
            )
            try:
                await self.close()
            except Exception:
                try:
                    await self.fault("dns_settings_restore_failed")
                except Exception:
                    pass
                raise
            else:
                if self.failed.is_set():
                    try:
                        await self.fault("dns_proxy_stopped_filtering_suspended")
                    except Exception:
                        # Preserve the original DNS failure cause if the companion
                        # is no longer available to acknowledge the shutdown notice.
                        pass
