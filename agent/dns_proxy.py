"""Composable loopback UDP/TCP DNS service; no import-time system changes.

The host supplies verified policy, trusted time, durable activity output, an
acknowledged visible tray, and an optional reversible settings adapter.
"""
import asyncio
import copy
import ipaddress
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


class Upstream:
    def __init__(self, address, *, port=53, timeout=2):
        ipaddress.ip_address(address)  # no bootstrap DNS or hidden public resolver
        if address == "127.0.0.1" and port == 53:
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
                 visibility_recovery_seconds=0):
        self.filter, self.upstream = domain_filter, upstream
        self.activity_sink, self.tray = activity_sink, tray
        self.trusted_now, self.fault_sink = trusted_now, fault_sink
        self.settings, self.port, self.timeout = settings, port, timeout
        self.cache_size, self.monotonic = cache_size, monotonic
        self.cache = OrderedDict()
        self.tasks = set()
        self.max_inflight = max_inflight
        self.udp = self.tcp = None
        self.failed = asyncio.Event()
        self._closing = False
        self._expiry_notified = False
        self.restrictions_active = restrictions_active
        self.visibility_recovery_seconds = visibility_recovery_seconds

    def expire_cache(self):
        now = self.monotonic()
        for key, (created, ttl, _) in tuple(self.cache.items()):
            if now - created >= ttl:
                del self.cache[key]

    async def fault(self, code):
        # Codes only: never copy upstream exception strings/full queried names.
        await self.fault_sink(code)
        await asyncio.to_thread(self.tray.notice, AppDecision("mmt-agent.exe", FAULT_TEXT[code], "Cài đặt DNS"))

    async def emit(self, kind, name):
        if subject := self.filter.table.registrable(name):
            policy = self.filter.policy
            await self.activity_sink(ActivityEvent(ts=self.trusted_now(),
                device_id=policy.device_id, child_id=policy.child_id,
                type=kind, subject=subject, duration_sec=0, policy_id=policy.policy_id))

    async def refuse(self, query, name, decision):
        await self.emit("blocked_domain", name)
        # Existing TrayNotices queues and waits for the GUI acknowledgement.
        # Never block the networking event loop on that acknowledgement.
        await asyncio.to_thread(self.tray.notice, AppDecision(
            self.filter.table.registrable(name) or "mmt-agent.exe", decision.reason, decision.author))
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
            self.failed.set()
            raise RuntimeError("visible companion required")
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
                await self.fault("dns_policy_expired_filtering_suspended")
                self._expiry_notified = True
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
                    if safe.rcode() != dns.rcode.NOERROR or not any(rr.rdtype == question.rdtype for rr in safe.answer):
                        raise ValueError("SafeSearch mapping unavailable")
                    response.answer.extend(copy.deepcopy(safe.answer))
                return response
            result = await self.forward(query)
            if active and not decision.exempt:
                # Check aliases even for cached replies. Never emit alias/full
                # hostname in telemetry. DNAME can synthesize CNAMEs too.
                for rrset in result.answer:
                    if rrset.rdtype in {dns.rdatatype.CNAME, dns.rdatatype.DNAME}:
                        for record in rrset:
                            alias = hostname(record.target.to_text())
                            alias_decision = self.filter.decision(alias)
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

    def spawn(self, coroutine):
        if self._closing or len(self.tasks) >= self.max_inflight:
            coroutine.close()
            return False
        task = asyncio.create_task(coroutine)
        self.tasks.add(task)
        def done(completed):
            self.tasks.discard(completed)
            if not completed.cancelled() and completed.exception():
                self.failed.set()
        task.add_done_callback(done)
        return True

    async def _datagram(self, data, addr):
        try:
            query = dns.message.from_wire(data)
        except dns.exception.DNSException:
            return
        result = await self.resolve(query)
        self.udp.sendto(result.to_wire(max_size=min(query.payload or 512, 1232), prefer_truncation=True), addr)

    async def _connection(self, reader, writer):
        try:
            while True:
                size = struct.unpack("!H", await asyncio.wait_for(reader.readexactly(2), self.timeout))[0]
                data = await asyncio.wait_for(reader.readexactly(size), self.timeout)
                result = await self.resolve(dns.message.from_wire(data))
                wire = result.to_wire()
                writer.write(struct.pack("!H", len(wire)) + wire)
                await asyncio.wait_for(writer.drain(), self.timeout)
        except (asyncio.IncompleteReadError, TimeoutError, ConnectionError, dns.exception.DNSException):
            pass
        finally:
            writer.close()
            await writer.wait_closed()

    async def start(self):
        if self.tcp is not None:
            raise RuntimeError("already started")
        if not await asyncio.to_thread(self.tray.visible):
            raise RuntimeError("visible companion required before DNS activation")
        self._closing = False
        self.failed.clear()
        proxy = self
        class UDP(asyncio.DatagramProtocol):
            def datagram_received(self, data, addr):
                proxy.spawn(proxy._datagram(data, addr))
            def error_received(self, exc):
                proxy.failed.set()
            def connection_lost(self, exc):
                if exc:
                    proxy.failed.set()
        def client(reader, writer):
            if not self.spawn(self._connection(reader, writer)):
                writer.close()
        try:
            self.tcp = await asyncio.start_server(client, "127.0.0.1", self.port)
            self.port = self.tcp.sockets[0].getsockname()[1]
            self.udp, _ = await asyncio.get_running_loop().create_datagram_endpoint(
                UDP, local_addr=("127.0.0.1", self.port))
            if self.settings:
                if self.port != 53:
                    raise ValueError("system DNS configuration requires port 53")
                await settings_call(self.settings.apply)
        except BaseException:
            await self.close()
            raise
        return self

    async def close(self):
        self._closing = True
        if self.udp:
            self.udp.close()
            self.udp = None
        if self.tcp:
            self.tcp.close()
            await self.tcp.wait_closed()
            self.tcp = None
        for task in tuple(self.tasks):
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks.clear()
        self.cache.clear()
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
                            await self.close()
                            deadline = self.monotonic() + self.visibility_recovery_seconds
                            while not await asyncio.to_thread(self.tray.visible):
                                if self.monotonic() >= deadline:
                                    raise RuntimeError('companion recovery deadline exceeded')
                                await asyncio.sleep(0.25)
                            await self.start()
                        else:
                            self.failed.set()
                    self.expire_cache()
            raise RuntimeError("DNS listener or visible output failed")
        except asyncio.CancelledError:
            raise
        except Exception:
            self.failed.set()
            raise
        finally:
            try:
                await self.close()
            except Exception:
                await self.fault("dns_settings_restore_failed")
                raise
            else:
                if self.failed.is_set():
                    await self.fault("dns_proxy_stopped_filtering_suspended")
