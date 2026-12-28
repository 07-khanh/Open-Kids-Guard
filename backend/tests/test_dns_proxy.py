"""Local-only DNS acceptance. No test queries public DNS or changes OS settings."""
import asyncio
import copy
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import dns.asyncquery
import dns.flags
import dns.message
import dns.rcode
import dns.rrset
import pytest

from agent.dns_proxy import DNSProxy, Upstream, settings_call
from agent.dns_settings import SettingsTransaction
from agent.domain_filter import DATA, DomainFilter, DomainTable, defaults_6_11, hostname
from shared.contracts.policy import Policy


NOW = datetime(2026, 11, 29, tzinfo=timezone.utc)
CORPUS = json.loads((DATA / "corpus.json").read_text(encoding="utf-8"))


def policy(**changes):
    values = dict(policy_id=uuid4(), parent_id=uuid4(), child_id=uuid4(), device_id=uuid4(),
        policy_version=1, key_id="lab", issued_at=NOW, expires_at=NOW + timedelta(days=7),
        daily_quotas={"weekday_seconds": 5400, "weekend_seconds": 7200}, weekly_schedule="1" * 336,
        category_rules=defaults_6_11(), nt6_allowlist={"school_portals": ["school.example"]},
        safesearch=[{"provider": "google", "query_domains": ["google.com", "www.google.com", "google.com.vn", "www.google.com.vn"],
                     "cname": "forcesafesearch.google.com"},
                   {"provider": "bing", "query_domains": ["bing.com", "www.bing.com"], "cname": "strict.bing.com"}])
    return Policy(**(values | changes))


class Tray:
    def __init__(self):
        self.notices = []
        self.alive = True

    def visible(self):
        return self.alive

    def notice(self, notice):
        if not self.alive:
            raise RuntimeError("tray unavailable")
        self.notices.append(notice)


class Resolver:
    def __init__(self):
        self.queries = []
        self.ttl = 60
        self.failure = False
        self.alias = None

    async def __call__(self, query):
        self.queries.append(query)
        if self.failure:
            raise TimeoutError
        reply = dns.message.make_response(query)
        question = query.question[0]
        if self.alias:
            reply.answer.append(dns.rrset.from_text(question.name, self.ttl, "IN", "CNAME", self.alias))
        elif question.rdtype in (1, 28):
            reply.answer.append(dns.rrset.from_text(question.name, self.ttl, "IN", question.rdtype,
                "192.0.2.42" if question.rdtype == 1 else "2001:db8::42"))
        return reply


def make_proxy(**kwargs):
    events, faults = [], []
    async def event_sink(event):
        events.append(event)
    async def fault_sink(code):
        faults.append(code)
    filtering = kwargs.pop("domain_filter", None) or DomainFilter(policy(),
        school_portals=["school.example"], emergency_domains=["rescue.example"], used_seconds=lambda *_: 0)
    proxy = DNSProxy(filtering, upstream=kwargs.pop("upstream", Resolver()), activity_sink=event_sink,
        fault_sink=fault_sink, tray=kwargs.pop("tray", Tray()),
        trusted_now=kwargs.pop("trusted_now", lambda: NOW), port=0, **kwargs)
    proxy.events, proxy.faults = events, faults
    return proxy


def query(name, kind="A"):
    return dns.message.make_query(name, kind)


def test_table_and_appendix_counts():
    table = DomainTable()
    assert len(table.categories) >= 200
    assert len(set(table.categories.values())) == 6
    assert all(name.endswith('.example') for name, category in table.categories.items()
               if category.value == 'age_inappropriate')
    assert sum(not name.endswith('.example') for name in table.categories) >= 150
    assert {key: len(values) for key, values in CORPUS.items()} == {
        "education": 20, "child_entertainment": 10, "social_media": 8, "games": 7,
        "doh": 5, "simulated_blocked_10": 10, "blocked_50": 50}
    assert len(set(CORPUS["blocked_50"])) == 50
    # Real safe public registrable domains back education/entertainment/social/games,
    # while age_inappropriate/simulated_blocked_10 stay strictly .example placeholders.
    for group, expected in (
        ("education", "education"),
        ("child_entertainment", "entertainment"),
        ("social_media", "social"),
        ("games", "games"),
    ):
        for name in CORPUS[group]:
            assert not name.endswith(".example"), (group, name)
            assert table.registrable(name) == name, (group, name)
            assert table.categories.get(name).value == expected, (group, name)
    assert all(name.endswith(".example") for name in CORPUS["simulated_blocked_10"])
    assert sum(not name.endswith(".example") for name in CORPUS["blocked_50"]) == 40
    assert sum(name.endswith(".example") for name in CORPUS["blocked_50"]) == 10


def test_registrable_psl_wildcard_exception_private_and_idna():
    table = DomainTable()
    for full, expected in [("home.school.edu.vn", "school.edu.vn"),
        ("a.b.co.uk", "b.co.uk"), ("a.www.ck", "www.ck"),
        ("x.a.b.ck", "a.b.ck"), ("x.student.blogspot.com", "student.blogspot.com"),
        ("private.chat.example", "chat.example"), ("www.bücher.de", "xn--bcher-kva.de")]:
        assert table.registrable(full) == expected
    assert table.registrable("co.uk") is None
    assert table.registrable("localhost") is None


@pytest.mark.parametrize("bad", ["https://school.example/x", "a..example", "127.0.0.1", "host:53", "a_.example"])
def test_hostname_rejects_non_dns_input(bad):
    with pytest.raises(ValueError):
        hostname(bad)


def test_corpus_block_rate_and_education_false_positives():
    async def check():
        proxy = make_proxy()
        blocked = 0
        for name in CORPUS["blocked_50"]:
            blocked += (await proxy.resolve(query("sub." + name))).rcode() == dns.rcode.REFUSED
        assert blocked / 50 >= 0.95
        for name in CORPUS["education"]:
            assert (await proxy.resolve(query("sub." + name))).rcode() == dns.rcode.NOERROR
        assert len(proxy.tray.notices) == 50
    asyncio.run(check())


@pytest.mark.parametrize("group", ["social_media", "games", "doh", "simulated_blocked_10"])
def test_default_permission_blocks_and_doh(group):
    async def check():
        proxy = make_proxy()
        for name in CORPUS[group]:
            assert (await proxy.resolve(query(name))).rcode() == dns.rcode.REFUSED
        assert not proxy.upstream.queries
    asyncio.run(check())


def test_nt6_precedes_explicit_category_and_doh_blocks():
    async def check():
        rules = [{"domain": name, "category": "age_inappropriate", "action": "block"}
                 for name in ["tongdai111.vn", "111.vn", "vietsi.net", "school.example", "rescue.example", "dns.google"]]
        filtering = DomainFilter(policy(domain_rules=rules), school_portals=["school.example"],
                                 emergency_domains=["rescue.example", "dns.google"], used_seconds=lambda *_: 0)
        proxy = make_proxy(domain_filter=filtering)
        for name in ["tongdai111.vn", "www.tongdai111.vn", "x.school.example", "rescue.example", "dns.google"]:
            assert (await proxy.resolve(query(name))).rcode() == dns.rcode.NOERROR
        assert not proxy.tray.notices
        # Mistaken 111.vn and its observed redirect destination vietsi.net are NOT immutable exemptions.
        for non_exempt in ("111.vn", "vietsi.net"):
            decision = filtering.decision(non_exempt)
            assert not decision.exempt and decision.blocked
    asyncio.run(check())


def test_label_boundaries_unknown_and_entertainment_budget():
    filtering = DomainFilter(policy(), school_portals=["school.example"], used_seconds=lambda *_: 0)
    blocked = CORPUS["blocked_50"][0]
    assert filtering.decision("a." + blocked).blocked
    assert not filtering.decision("not-" + blocked).blocked
    assert not filtering.decision(blocked + ".unknown.example").blocked
    assert filtering.decision("x.school.example").exempt
    assert not filtering.decision("notschool.example").exempt
    assert not filtering.decision("school.example.other.example").exempt
    entertainment = CORPUS["child_entertainment"][0]
    assert not filtering.decision(entertainment).blocked
    filtering.used_seconds = lambda category, domain: 1800
    assert filtering.decision(entertainment).blocked
    assert not filtering.decision(CORPUS["education"][0]).blocked


def test_specific_rule_and_no_appeal_bypass():
    name = CORPUS["games"][0]
    filtering = DomainFilter(policy(domain_rules=[
        {"domain": name, "category": "games", "action": "block"},
        {"domain": "approved." + name, "category": "games", "action": "allow"}]), school_portals=["school.example"], used_seconds=lambda *_: 0)
    assert filtering.decision(name).blocked
    assert not filtering.decision("approved." + name).blocked
    assert not filtering.decision("x.approved." + name).blocked
    # No local appeal method changes policy. An effective signed allow is needed.
    assert filtering.decision("other." + name).blocked


@pytest.mark.parametrize("name,target", [("www.google.com", "forcesafesearch.google.com"),
    ("google.com.vn", "forcesafesearch.google.com"), ("www.bing.com", "strict.bing.com")])
@pytest.mark.parametrize("kind", ["A", "AAAA"])
def test_safesearch_rewrite(name, target, kind):
    async def check():
        proxy = make_proxy()
        result = await proxy.resolve(query(name, kind))
        assert result.rcode() == dns.rcode.NOERROR
        assert result.answer[0][0].target.to_text() == target + "."
        assert result.answer[1].name.to_text() == target + "."
        assert proxy.upstream.queries[0].question[0].name.to_text() == target + "."
        assert not result.flags & dns.flags.AD
        assert proxy.events[0].subject in {"google.com", "google.com.vn", "bing.com"}
    asyncio.run(check())


def test_safesearch_failure_and_no_https_hints():
    async def check():
        proxy = make_proxy()
        proxy.upstream.failure = True
        result = await proxy.resolve(query("google.com"))
        assert result.rcode() == dns.rcode.SERVFAIL
        assert not result.answer
        assert proxy.faults == ["safesearch_unavailable"]
        assert len(proxy.tray.notices) == 1
        assert (await proxy.resolve(query("google.com", "HTTPS"))).answer == []
        assert len(proxy.upstream.queries) == 1
    asyncio.run(check())


def test_events_minimize_subject_with_exact_f3_fields():
    async def check():
        proxy = make_proxy()
        name = CORPUS["blocked_50"][0]
        await proxy.resolve(query("private." + name))
        assert [event.type for event in proxy.events] == ["domain_query", "blocked_domain"]
        for event in proxy.events:
            assert set(event.model_dump()) == {"ts", "device_id", "child_id", "type", "subject", "duration_sec", "policy_id"}
            assert event.subject == name
            assert event.duration_sec == 0
        await proxy.resolve(query("localhost"))
        assert len(proxy.events) == 2
    asyncio.run(check())


def test_dns_query_event_coalescing_reduces_duplicates_without_suppressing_blocked_domain():
    async def check():
        clock = [100.0]
        proxy = make_proxy(
            monotonic=lambda: clock[0],
            query_event_cooldown_seconds=60.0,
            blocked_event_cooldown_seconds=30.0,
        )
        # Repeated A/AAAA queries for the same allowed domain within 60s emit one domain_query.
        for kind in ("A", "AAAA", "A", "AAAA"):
            await proxy.resolve(query("www.school-education.example", kind))
        assert [e.type for e in proxy.events] == ["domain_query"]
        # Distinct domain emits immediately.
        await proxy.resolve(query("library-education.example", "A"))
        assert len([e for e in proxy.events if e.type == "domain_query"]) == 2
        # After 60s cooldown, the original domain emits again.
        clock[0] = 161.0
        await proxy.resolve(query("www.school-education.example", "A"))
        assert len([e for e in proxy.events if e.type == "domain_query"]) == 3
        # MT-04: Repeated A/AAAA/retry DNS queries for the same blocked domain within 30s
        # MUST all return REFUSED, while coalescing redundant blocked_domain telemetry bursts.
        proxy.events.clear()
        blocked_name = CORPUS["blocked_50"][0]
        for kind in ("A", "AAAA", "A"):
            res = await proxy.resolve(query(blocked_name, kind))
            assert res.rcode() == dns.rcode.REFUSED
        assert len([e for e in proxy.events if e.type == "domain_query"]) == 1
        assert len([e for e in proxy.events if e.type == "blocked_domain"]) == 1
        # After 30s cooldown, a new blocked DNS episode emits again.
        clock[0] = 192.0
        res2 = await proxy.resolve(query(blocked_name, "A"))
        assert res2.rcode() == dns.rcode.REFUSED
        assert len([e for e in proxy.events if e.type == "blocked_domain"]) == 2
        # In-place filter reload clears query & blocked cooldowns cleanly.
        proxy.replace_filter(proxy.filter)
        await proxy.resolve(query("www.school-education.example", "A"))
        assert len([e for e in proxy.events if e.type == "domain_query"]) == 2
        assert (await proxy.resolve(query(blocked_name, "A"))).rcode() == dns.rcode.REFUSED
        assert len([e for e in proxy.events if e.type == "blocked_domain"]) == 3
    asyncio.run(check())


def test_mt05_speculative_https_svcb_queries_refused_without_native_popup():
    async def check():
        proxy = make_proxy(notice_cooldown_seconds=30.0)
        target = CORPUS["games"][0]
        # HTTPS/SVCB omnibox prefetch queries MUST still be REFUSED, without spawning a floating popup.
        for rrtype in ("HTTPS", "SVCB"):
            res = await proxy.resolve(query(target, rrtype))
            assert res.rcode() == dns.rcode.REFUSED
        assert len(proxy.tray.notices) == 0
        # Companion visibility safeguard still applies to HTTPS/SVCB refusals.
        proxy.tray.alive = False
        with pytest.raises(RuntimeError, match="visible companion required"):
            await proxy.resolve(query(target, "HTTPS"))
        # Standard A query without active extension still shows the DNS-only fallback notice.
        proxy.tray.alive = True
        res_a = await proxy.resolve(query(target, "A"))
        assert res_a.rcode() == dns.rcode.REFUSED
        assert len(proxy.tray.notices) == 1
    asyncio.run(check())


def test_cache_ttl_ids_and_policy_checks_before_cache():
    async def check():
        elapsed = [0]
        proxy = make_proxy(monotonic=lambda: elapsed[0], cache_size=1)
        q = query("a.unknown.example")
        first = await proxy.resolve(q)
        q.id = (q.id + 1) % 65536
        elapsed[0] = 10
        second = await proxy.resolve(q)
        assert second.id == q.id and second.answer[0].ttl == 50
        assert first.answer[0].ttl == 60
        assert len(proxy.upstream.queries) == 1
        elapsed[0] = 60
        await proxy.resolve(q)
        assert len(proxy.upstream.queries) == 2
        await proxy.resolve(query("other.example"))
        assert len(proxy.cache) == 1
        rules = [{"domain": "unknown.example", "category": "unclassified", "action": "block"}]
        proxy.filter = DomainFilter(policy(domain_rules=rules), school_portals=["school.example"], used_seconds=lambda *_: 0)
        assert (await proxy.resolve(q)).rcode() == dns.rcode.REFUSED
    asyncio.run(check())


def test_cname_filter_and_nt6_priority():
    async def check():
        proxy = make_proxy()
        proxy.upstream.alias = CORPUS["games"][0]
        assert (await proxy.resolve(query("alias.example"))).rcode() == dns.rcode.REFUSED
        assert proxy.events[-1].subject == "alias.example"
        assert (await proxy.resolve(query("school.example"))).rcode() == dns.rcode.NOERROR
        proxy.upstream.alias = "google.com"
        assert (await proxy.resolve(query("search-alias.example"))).rcode() == dns.rcode.SERVFAIL
    asyncio.run(check())


def test_timeout_malformed_and_mismatched_reply():
    async def check():
        proxy = make_proxy()
        proxy.upstream.failure = True
        assert (await proxy.resolve(query("unknown.example"))).rcode() == dns.rcode.SERVFAIL
        multi = query("a.example")
        multi.question.extend(query("b.example").question)
        assert (await proxy.resolve(multi)).rcode() == dns.rcode.FORMERR
        async def wrong(q):
            return dns.message.make_response(query("different.example"))
        proxy.upstream = wrong
        assert (await proxy.resolve(query("mismatch.example"))).rcode() == dns.rcode.SERVFAIL
    asyncio.run(check())


def test_expiry_fail_open_without_collection():
    async def check():
        proxy = make_proxy(trusted_now=lambda: NOW + timedelta(days=7))
        assert (await proxy.resolve(query(CORPUS["games"][0]))).rcode() == dns.rcode.NOERROR
        assert (await proxy.resolve(query("google.com"))).answer[0].rdtype == 1
        assert not proxy.events
    asyncio.run(check())


def test_real_loopback_udp_tcp_and_shutdown():
    async def check():
        proxy = make_proxy()
        await proxy.start()
        try:
            for transport in [dns.asyncquery.udp, dns.asyncquery.tcp]:
                result = await transport(query("school.example", "AAAA"), "127.0.0.1", port=proxy.port, timeout=2)
                assert result.answer[0][0].address == "2001:db8::42"
                result = await transport(query(CORPUS["games"][0]), "127.0.0.1", port=proxy.port, timeout=2)
                assert result.rcode() == dns.rcode.REFUSED
        finally:
            await proxy.close()
        assert proxy.tcp is None and proxy.udp is None and not proxy.tasks
    asyncio.run(check())


def test_upstream_udp_truncation_falls_back_to_tcp():
    async def check():
        loop = asyncio.get_running_loop()
        class Truncated(asyncio.DatagramProtocol):
            def connection_made(self, transport):
                self.transport = transport
            def datagram_received(self, data, addr):
                response = dns.message.make_response(dns.message.from_wire(data))
                response.flags |= dns.flags.TC
                self.transport.sendto(response.to_wire(), addr)
        async def tcp(reader, writer):
            import struct
            length = struct.unpack("!H", await reader.readexactly(2))[0]
            q = dns.message.from_wire(await reader.readexactly(length))
            response = await Resolver()(q)
            wire = response.to_wire()
            writer.write(struct.pack("!H", len(wire)) + wire)
            await writer.drain()
            writer.close()
            await writer.wait_closed()
        server = await asyncio.start_server(tcp, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        udp, _ = await loop.create_datagram_endpoint(Truncated, local_addr=("127.0.0.1", port))
        try:
            result = await Upstream("127.0.0.1", port=port)(query("school.example"))
            assert result.answer[0][0].address == "192.0.2.42"
        finally:
            udp.close()
            server.close()
            await server.wait_closed()
    asyncio.run(check())


class Journal:
    def __init__(self):
        self.value = None
    def read(self):
        return copy.deepcopy(self.value)
    def write(self, value):
        self.value = copy.deepcopy(value)
    def clear(self):
        self.value = None


class SettingsDriver:
    def __init__(self):
        self.value = {"dns": ["192.0.2.53"], "chrome": "automatic", "edge": None}
        self.fail_apply = self.fail_restore = False
    def snapshot(self):
        return copy.deepcopy(self.value)
    def enable(self, snapshot):
        self.value = {"dns": ["127.0.0.1"], "chrome": "off", "edge": "off"}
        if self.fail_apply:
            raise OSError("partial configuration")
    def restore(self, snapshot):
        if self.fail_restore:
            raise OSError("adapter missing")
        self.value = copy.deepcopy(snapshot)


def test_settings_restore_exact_values_partial_apply_and_crash_recovery():
    driver, journal = SettingsDriver(), Journal()
    original = driver.snapshot()
    settings = SettingsTransaction(driver, journal)
    settings.apply()
    assert driver.value["chrome"] == "off"
    with pytest.raises(RuntimeError):
        settings.apply()
    SettingsTransaction(driver, journal).restore()  # simulate restart/uninstall
    assert driver.value == original and journal.read() is None
    driver.fail_apply = True
    with pytest.raises(OSError):
        settings.apply()
    assert driver.value == original and journal.read() is None
    driver.fail_apply = False
    settings.apply()
    driver.fail_restore = True
    with pytest.raises(OSError):
        settings.restore()
    assert journal.read() == original
    driver.fail_restore = False
    settings.restore()
    settings.restore()


def test_proxy_failure_restores_settings_and_visibility_stops():
    async def check():
        driver, journal = SettingsDriver(), Journal()
        original = driver.snapshot()
        settings = SettingsTransaction(driver, journal)
        settings.apply()
        proxy = make_proxy(settings=settings)
        # Already-active host settings can be restored on any shutdown.
        await proxy.close()
        assert driver.value == original
        proxy = make_proxy()
        proxy.tray.alive = False
        with pytest.raises(RuntimeError):
            await proxy.resolve(query("school.example"))
        assert proxy.failed.is_set()
        assert not proxy.upstream.queries
    asyncio.run(check())


def test_run_restores_on_listener_failure_and_emits_fault():
    async def check():
        driver, journal = SettingsDriver(), Journal()
        settings = SettingsTransaction(driver, journal)
        original = driver.snapshot()
        proxy = make_proxy(settings=settings)
        async def start():
            settings.apply()
            proxy.failed.set()  # listener failure after adapter configuration
        proxy.start = start
        with pytest.raises(RuntimeError):
            await proxy.run()
        assert driver.value == original and journal.read() is None
        assert proxy.faults == ["dns_proxy_stopped_filtering_suspended"]
    asyncio.run(check())


def test_tray_output_and_activity_output_failure_stop_dns():
    async def check():
        proxy = make_proxy()
        async def failed_output(event):
            raise OSError("durable sink unavailable")
        proxy.activity_sink = failed_output
        await proxy.start()
        try:
            proxy.spawn(proxy.resolve(query("school.example")))
            await asyncio.wait_for(proxy.failed.wait(), 1)
            assert not proxy.upstream.queries
        finally:
            await proxy.close()
    asyncio.run(check())


def test_run_stops_without_queries_if_visibility_is_lost():
    async def check():
        proxy = make_proxy()
        running = asyncio.create_task(proxy.run())
        while proxy.tcp is None:
            await asyncio.sleep(0)
        proxy.tray.alive = False
        with pytest.raises(RuntimeError):
            await asyncio.wait_for(running, 2)
        assert proxy.tcp is None and proxy.udp is None
        assert proxy.faults == ["dns_proxy_stopped_filtering_suspended"]
    asyncio.run(check())


def test_cache_rechecks_cname_and_purges_expired_hostnames():
    async def check():
        elapsed = [0]
        proxy = make_proxy(monotonic=lambda: elapsed[0])
        proxy.upstream.alias = "target.example"
        assert (await proxy.resolve(query("alias.example"))).rcode() == dns.rcode.NOERROR
        proxy.filter = DomainFilter(policy(domain_rules=[
            {"domain": "target.example", "category": "games", "action": "block"}]),
            school_portals=["school.example"], used_seconds=lambda *_: 0)
        assert (await proxy.resolve(query("alias.example"))).rcode() == dns.rcode.REFUSED
        assert len(proxy.upstream.queries) == 1
        elapsed[0] = 60
        proxy.expire_cache()
        assert not proxy.cache
    asyncio.run(check())


def test_windows_driver_preserves_policy_types_and_uses_scoped_commands(monkeypatch):
    import sys
    from types import SimpleNamespace
    from agent import dns_settings

    values = {dns_settings.BROWSERS[0]: ("automatic", 1)}
    class Key:
        def __init__(self, path):
            self.path = path
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
    def read(key, name):
        if key.path not in values:
            raise FileNotFoundError
        return values[key.path]
    def delete(key, name):
        if key.path not in values:
            raise FileNotFoundError
        del values[key.path]
    registry = SimpleNamespace(HKEY_LOCAL_MACHINE=1, KEY_READ=2, KEY_SET_VALUE=4,
        KEY_WOW64_64KEY=8, REG_SZ=1, OpenKey=lambda hive, path, **kw: Key(path),
        CreateKeyEx=lambda hive, path, **kw: Key(path), QueryValueEx=read,
        SetValueEx=lambda key, name, reserved, kind, value: values.update({key.path: (value, kind)}),
        DeleteValue=delete)
    monkeypatch.setitem(sys.modules, "winreg", registry)
    monkeypatch.setattr(dns_settings, "os", SimpleNamespace(name="nt"))
    commands = []
    def run(args, **kwargs):
        commands.append(args)
        return SimpleNamespace(stdout=json.dumps([
            {"index": 7, "family": "ipv4", "servers": ["192.0.2.53", "192.0.2.54"]},
            {"index": 7, "family": "ipv6", "servers": []}]))
    driver = dns_settings.WindowsDNSDriver([7], run=run)
    original = driver.snapshot()
    driver.enable(original)
    assert all(value == ("off", 1) for value in values.values())
    assert "-InterfaceIndex 7" in commands[1][-1]
    driver.restore(original)
    assert values == {dns_settings.BROWSERS[0]: ("automatic", 1)}
    netsh = [cmd for cmd in commands if cmd[0] == "netsh.exe"]
    assert len(netsh) == 3
    assert "address=192.0.2.53" in netsh[0]
    assert "address=192.0.2.54" in netsh[1]
    assert "source=dhcp" in netsh[2] and "ipv6" in netsh[2]
    assert all("name=7" in cmd for cmd in netsh)


def test_settings_cancellation_waits_for_native_mutation_before_rollback():
    from threading import Event
    async def check():
        entered, release = Event(), Event()
        order = []
        def mutate():
            entered.set()
            assert release.wait(2)
            order.append("applied")
        async def host():
            try:
                await settings_call(mutate)
            finally:
                order.append("restored")
        task = asyncio.create_task(host())
        while not entered.is_set():
            await asyncio.sleep(0)
        task.cancel()
        await asyncio.sleep(0)
        assert not order
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert order == ["applied", "restored"]
    asyncio.run(check())


def test_no_settings_changes_without_visible_companion():
    async def check():
        driver, journal = SettingsDriver(), Journal()
        proxy = make_proxy(settings=SettingsTransaction(driver, journal))
        original = driver.snapshot()
        proxy.tray.alive = False
        with pytest.raises(RuntimeError):
            await proxy.start()
        assert proxy.udp is None and proxy.tcp is None
        assert driver.value == original and journal.read() is None
    asyncio.run(check())


def test_real_curated_domains_defaults_label_boundaries_and_nt6_priority():
    table = DomainTable()
    filtering = DomainFilter(policy(), school_portals=['hcmus.edu.vn'], used_seconds=lambda *_: 0)
    for name in ('khanacademy.org', 'vi.wikipedia.org', 'code.org', 'scratch.mit.edu', 'hcmus.edu.vn'):
        assert table.category(name).value == 'education'
        assert not filtering.decision(name).blocked
    for name in ('facebook.com', 'discord.com', 'roblox.com', 'poki.com', 'chess.com'):
        assert filtering.decision(name).blocked
        assert 'cho phép' in filtering.decision(name).reason
    assert table.category('pbskids.org').value == 'entertainment'
    assert not filtering.decision('pbskids.org').blocked
    exhausted = DomainFilter(policy(), school_portals=['hcmus.edu.vn'], used_seconds=lambda *_: 1800)
    assert exhausted.decision('pbskids.org').blocked
    assert not filtering.decision('facebook.com.unclassified.example').blocked
    assert table.category('notfacebook.com').value == 'unclassified'
    conflicting = policy(domain_rules=[dict(domain=name, category='age_inappropriate', action='block')
        for name in ('tongdai111.vn', '111.vn', 'vietsi.net', 'moet.gov.vn', 'bocongan.gov.vn', 'hcmus.edu.vn')])
    safety = DomainFilter(conflicting, school_portals=['hcmus.edu.vn'], used_seconds=lambda *_: 99999)
    assert all(safety.decision(name).exempt for name in ('tongdai111.vn', 'moet.gov.vn', 'bocongan.gov.vn', 'hcmus.edu.vn'))
    assert all(not safety.decision(name).exempt and safety.decision(name).blocked for name in ('111.vn', 'vietsi.net'))


def test_fixture_regeneration_preserves_real_directory_and_placeholder_only_age_group(tmp_path, monkeypatch):
    import csv
    from agent.dns_data import generate_corpus
    data = (DATA/'categories.csv').read_bytes()
    (tmp_path/'categories.csv').write_bytes(data)
    monkeypatch.setattr(generate_corpus, 'ROOT', tmp_path)
    generate_corpus.generate()
    with (tmp_path/'categories.csv').open(newline='') as source:
        rows = list(csv.DictReader(source))
    assert len(rows) == len(DomainTable().categories)
    assert any(row['domain'] == 'pbskids.org' and row['category'] == 'entertainment' for row in rows)
    assert all(row['domain'].endswith('.example') for row in rows if row['category'] == 'age_inappropriate')


def test_real_loopback_ipv6_udp_tcp_and_upstream_loopback_guard():
    with pytest.raises(ValueError, match="upstream must not point back to the proxy"):
        Upstream("::1", port=53)
    with pytest.raises(ValueError, match="upstream must not point back to the proxy"):
        Upstream("127.0.0.1", port=53)

    async def check():
        proxy = make_proxy()
        await proxy.start()
        try:
            assert proxy.ipv6_listening is True
            assert proxy.tcp_v6 is not None and proxy.udp_v6 is not None
            for transport in [dns.asyncquery.udp, dns.asyncquery.tcp]:
                result = await transport(query("school.example", "AAAA"), "::1", port=proxy.port, timeout=2)
                assert result.rcode() == dns.rcode.NOERROR
                assert result.answer[0][0].address == "2001:db8::42"
                blocked = await transport(query(CORPUS["games"][0], "AAAA"), "::1", port=proxy.port, timeout=2)
                assert blocked.rcode() == dns.rcode.REFUSED
        finally:
            await proxy.close()
        assert proxy.tcp is None and proxy.udp is None
        assert proxy.tcp_v6 is None and proxy.udp_v6 is None
        assert proxy.ipv6_listening is False and not proxy.tasks
    asyncio.run(check())


def test_windows_driver_dual_stack_ipv6_guard_and_exact_restore(monkeypatch):
    import sys
    from types import SimpleNamespace
    from agent import dns_settings

    values = {dns_settings.BROWSERS[0]: ("automatic", 1)}
    class Key:
        def __init__(self, path):
            self.path = path
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
    def read(key, name):
        if key.path not in values:
            raise FileNotFoundError
        return values[key.path]
    def delete(key, name):
        if key.path not in values:
            raise FileNotFoundError
        del values[key.path]
    registry = SimpleNamespace(HKEY_LOCAL_MACHINE=1, KEY_READ=2, KEY_SET_VALUE=4,
        KEY_WOW64_64KEY=8, REG_SZ=1, OpenKey=lambda hive, path, **kw: Key(path),
        CreateKeyEx=lambda hive, path, **kw: Key(path), QueryValueEx=read,
        SetValueEx=lambda key, name, reserved, kind, value: values.update({key.path: (value, kind)}),
        DeleteValue=delete)
    monkeypatch.setitem(sys.modules, "winreg", registry)
    monkeypatch.setattr(dns_settings, "os", SimpleNamespace(name="nt"))

    commands = []
    snapshot_rows = [
        {"index": 8, "family": "ipv4", "servers": ["192.0.2.53"], "effective_servers": ["192.0.2.53"], "enabled": True},
        {"index": 8, "family": "ipv6", "servers": [], "effective_servers": ["fe80::147f:ceff:feed:a164", "fe80::147f:ceff:feed:a164"], "enabled": True},
        {"index": 9, "family": "ipv4", "servers": [], "effective_servers": ["192.0.2.54"], "enabled": True},
        {"index": 9, "family": "ipv6", "servers": ["2001:db8::53"], "effective_servers": ["2001:db8::53"], "enabled": True},
        {"index": 10, "family": "ipv4", "servers": [], "effective_servers": ["192.0.2.55"], "enabled": True},
        {"index": 10, "family": "ipv6", "servers": [], "effective_servers": [], "enabled": False},
    ]
    def run(args, **kwargs):
        commands.append(args)
        return SimpleNamespace(stdout=json.dumps(snapshot_rows))

    driver = dns_settings.WindowsDNSDriver([8, 9, 10], run=run)
    journal = Journal()
    tx = SettingsTransaction(driver, journal)
    original = driver.snapshot()

    # Never point IPv6 to ::1 (and refuse silent bypass) when no ::1:53 listener exists.
    commands.clear()
    with pytest.raises(RuntimeError, match="without a working ::1:53 listener"):
        driver.enable(original, ipv6_enabled=False)
    assert not any("::1" in part for cmd in commands for part in cmd)

    # With a working ::1:53 listener, dual-stack adapters configure both 127.0.0.1 and ::1;
    # IPv4-only adapter (index 10, enabled=False) configures only 127.0.0.1.
    commands.clear()
    tx.apply(ipv6_enabled=True)
    ps_set = [cmd[-1] for cmd in commands if cmd[0] == "powershell.exe" and "Set-DnsClientServerAddress" in cmd[-1]]
    assert any("-InterfaceIndex 8 -ServerAddresses @('127.0.0.1','::1')" in cmd for cmd in ps_set)
    assert any("-InterfaceIndex 9 -ServerAddresses @('127.0.0.1','::1')" in cmd for cmd in ps_set)
    assert any("-InterfaceIndex 10 -ServerAddresses @('127.0.0.1')" in cmd for cmd in ps_set)
    assert all(value == ("off", 1) for value in values.values())

    # Restore reverts adapter 8 IPv6 to DHCP/RDNSS, adapter 9 IPv6 to static 2001:db8::53,
    # skips unbound IPv6 on adapter 10, and restores browser policies.
    commands.clear()
    tx.restore()
    assert journal.read() is None
    assert values == {dns_settings.BROWSERS[0]: ("automatic", 1)}
    netsh = [cmd for cmd in commands if cmd[0] == "netsh.exe"]
    assert any("ipv4" in cmd and "name=8" in cmd and "address=192.0.2.53" in cmd for cmd in netsh)
    assert any("ipv6" in cmd and "name=8" in cmd and "source=dhcp" in cmd for cmd in netsh)
    assert any("ipv4" in cmd and "name=9" in cmd and "source=dhcp" in cmd for cmd in netsh)
    assert any("ipv6" in cmd and "name=9" in cmd and "address=2001:db8::53" in cmd for cmd in netsh)
    assert any("ipv4" in cmd and "name=10" in cmd and "source=dhcp" in cmd for cmd in netsh)
    assert not any("ipv6" in cmd and "name=10" in cmd for cmd in netsh)


def test_blocked_explanations_coalesce_related_and_concurrent_queries_without_hiding_distinct_blocks():
    import threading
    elapsed = [100.0]

    class SlowTray(Tray):
        def __init__(self):
            super().__init__()
            self.gate = threading.Event()
            self.entered = threading.Event()
            self.block_once = True

        def notice(self, notice):
            if self.block_once:
                self.block_once = False
                self.entered.set()
                assert self.gate.wait(2)
            super().notice(notice)

    async def check():
        tray = SlowTray()
        proxy = make_proxy(tray=tray, monotonic=lambda: elapsed[0], notice_cooldown_seconds=5.0)
        first_domain = CORPUS["games"][0]
        second_domain = CORPUS["social_media"][0]

        # Concurrent A, AAAA, HTTPS, and subdomain queries for the same blocked registrable domain
        # coalesce into one companion explanation while every query still returns REFUSED.
        tasks = [
            asyncio.create_task(proxy.resolve(query(first_domain, "A"))),
            asyncio.create_task(proxy.resolve(query(first_domain, "AAAA"))),
            asyncio.create_task(proxy.resolve(query(first_domain, "HTTPS"))),
            asyncio.create_task(proxy.resolve(query("www." + first_domain, "A"))),
        ]
        while not tray.entered.is_set():
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.05)  # allow sibling tasks to hit the in-flight coalescing gate
        tray.gate.set()
        replies = await asyncio.gather(*tasks)
        assert all(reply.rcode() == dns.rcode.REFUSED for reply in replies)
        assert len(tray.notices) == 1
        assert tray.notices[0].name == first_domain

        # Immediate repeat within cooldown is coalesced.
        assert (await proxy.resolve(query(first_domain, "A"))).rcode() == dns.rcode.REFUSED
        assert len(tray.notices) == 1

        # Distinct blocked domain is never hidden by another domain's cooldown.
        assert (await proxy.resolve(query(second_domain, "A"))).rcode() == dns.rcode.REFUSED
        assert len(tray.notices) == 2
        assert tray.notices[1].name == second_domain

        # Distinct reason on the same domain (e.g. policy changed from ask -> explicit block) is shown immediately.
        proxy.filter = DomainFilter(
            policy(domain_rules=[{"domain": first_domain, "category": "games", "action": "block"}]),
            school_portals=["school.example"], used_seconds=lambda *_: 0,
        )
        assert (await proxy.resolve(query(first_domain, "A"))).rcode() == dns.rcode.REFUSED
        assert len(tray.notices) == 3

        # After cooldown elapses, a later retry for the same domain shows the explanation again.
        elapsed[0] += 5.0
        assert (await proxy.resolve(query(first_domain, "A"))).rcode() == dns.rcode.REFUSED
        assert len(tray.notices) == 4

        # Visibility/notice failure must still propagate and must not suppress retries.
        elapsed[0] += 5.0
        tray.alive = False
        with pytest.raises(RuntimeError):
            await proxy.resolve(query(first_domain, "A"))
        tray.alive = True
        assert (await proxy.resolve(query(first_domain, "A"))).rcode() == dns.rcode.REFUSED
        assert len(tray.notices) == 5

    asyncio.run(check())


def _extract_powershell_cmdlet_params(script: str) -> list[tuple[str, list[str]]]:
    """Extract (cmdlet_name, [param_names]) pairs from PowerShell pipeline segments."""
    import re
    cmdlet_re = re.compile(r'\b([A-Z][a-z]+-[A-Z][A-Za-z0-9]+)\b')
    param_re = re.compile(r'(?<!\w)-([A-Za-z][A-Za-z0-9]+)\b')
    # Split script into individual command segments (stopping before pipes, semicolons, braces, parens).
    segments = re.split(r'[|;{}()]', script)
    invocations: list[tuple[str, list[str]]] = []
    for segment in segments:
        match = cmdlet_re.search(segment)
        if not match:
            continue
        cmdlet = match.group(1)
        tail = segment[match.end():]
        # Ignore PowerShell comparison/logical operators like -in, -eq, -ne, -and, -split.
        operators = {'in', 'eq', 'ne', 'and', 'or', 'not', 'split', 'like', 'match'}
        params = [p for p in param_re.findall(tail) if p.lower() not in operators]
        invocations.append((cmdlet, params))
    return invocations


def test_windows_driver_powershell_cmdlets_use_valid_parameters_and_safe_property_guards(monkeypatch):
    import os
    import subprocess
    import sys
    from types import SimpleNamespace
    from agent import dns_settings

    # Official Windows PowerShell parameter sets for every cmdlet used by WindowsDNSDriver.
    common = {'ErrorAction', 'ErrorVariable', 'WarningAction', 'InformationAction', 'OutVariable'}
    allowed_params = {
        'Get-NetAdapter': {'Name', 'InterfaceDescription', 'IncludeHidden', 'Physical', 'CimSession', 'ThrottleLimit', 'AsJob'} | common,
        'Get-NetAdapterBinding': {'Name', 'InterfaceDescription', 'ComponentID', 'DisplayName', 'IncludeHidden', 'AllBindings', 'CimSession', 'ThrottleLimit', 'AsJob'} | common,
        'Get-DnsClientServerAddress': {'InterfaceIndex', 'InterfaceAlias', 'AddressFamily', 'CimSession', 'ThrottleLimit', 'AsJob'} | common,
        'Set-DnsClientServerAddress': {'InterfaceIndex', 'InterfaceAlias', 'ServerAddresses', 'ResetServerAddresses', 'PassThru', 'CimSession', 'ThrottleLimit', 'AsJob'} | common,
        'Clear-DnsClientCache': {'CimSession', 'ThrottleLimit', 'AsJob'} | common,
        'Where-Object': {'Property', 'FilterScript', 'EQ', 'NE', 'In'} | common,
        'ForEach-Object': {'Process', 'Begin', 'End', 'MemberName'} | common,
        'Select-Object': {'First', 'Last', 'Property', 'ExpandProperty', 'Unique'} | common,
        'Test-Path': {'Path', 'LiteralPath', 'PathType', 'IsValid'} | common,
        'Get-ItemProperty': {'Path', 'LiteralPath', 'Name'} | common,
        'ConvertTo-Json': {'InputObject', 'Depth', 'Compress'} | common,
    }
    assert 'InterfaceIndex' not in allowed_params['Get-NetAdapterBinding']
    assert 'InterfaceIndex' not in allowed_params['Get-NetAdapter']

    values = {}
    class Key:
        def __init__(self, path):
            self.path = path
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
    registry = SimpleNamespace(HKEY_LOCAL_MACHINE=1, KEY_READ=2, KEY_SET_VALUE=4,
        KEY_WOW64_64KEY=8, REG_SZ=1, OpenKey=lambda hive, path, **kw: Key(path),
        CreateKeyEx=lambda hive, path, **kw: Key(path),
        QueryValueEx=lambda key, name: (_ for _ in ()).throw(FileNotFoundError()),
        SetValueEx=lambda key, name, reserved, kind, value: values.update({key.path: (value, kind)}),
        DeleteValue=lambda key, name: None)
    monkeypatch.setitem(sys.modules, "winreg", registry)
    monkeypatch.setattr(dns_settings, "os", SimpleNamespace(name="nt"))

    scripts = []
    def run(args, **kwargs):
        if args[0] == "powershell.exe":
            scripts.append(args[-1])
        return SimpleNamespace(stdout=json.dumps([
            {"index": 8, "family": "ipv4", "servers": [], "effective_servers": ["192.168.64.1"], "enabled": True},
            {"index": 8, "family": "ipv6", "servers": [], "effective_servers": ["fe80::147f:ceff:feed:a164"], "enabled": True},
        ]))

    driver = dns_settings.WindowsDNSDriver([8], run=run)
    snap = driver.snapshot()
    driver.enable(snap, ipv6_enabled=True)
    driver.restore(snap)

    assert len(scripts) >= 4
    snapshot_script = scripts[0]
    # Binding query uses wildcard-escaped adapter Name and does not swallow binding errors.
    assert "WildcardPattern]::Escape($adapter.Name)" in snapshot_script
    assert "Get-NetAdapterBinding -Name $escapedName -IncludeHidden" in snapshot_script
    assert "Get-NetAdapterBinding -InterfaceIndex" not in snapshot_script
    # Optional NameServer registry property is guarded cleanly without swallowing read errors.
    assert "Test-Path -LiteralPath $key" in snapshot_script
    assert "PSObject.Properties['NameServer']" in snapshot_script

    seen_cmdlets: dict[str, set[str]] = {}
    for script in scripts:
        for cmdlet, params in _extract_powershell_cmdlet_params(script):
            assert cmdlet in allowed_params, f"Unexpected cmdlet {cmdlet} in {script}"
            for param in params:
                assert param in allowed_params[cmdlet], f"Unsupported parameter -{param} on {cmdlet}"
            seen_cmdlets.setdefault(cmdlet, set()).update(params)

    assert {'Get-NetAdapter', 'Get-NetAdapterBinding', 'Get-DnsClientServerAddress',
            'Set-DnsClientServerAddress', 'Clear-DnsClientCache'}.issubset(seen_cmdlets)

    # On real Windows, also verify every invoked parameter against live Get-Command metadata (read-only).
    if os.name == 'nt':
        cmdlet_list = ','.join(f"'{name}'" for name in sorted(seen_cmdlets))
        probe = (
            f"$ErrorActionPreference='Stop'; @({cmdlet_list}) | ForEach-Object {{ "
            "$c=Get-Command $_; [pscustomobject]@{name=$_; params=@($c.Parameters.Keys)} "
            "} | ConvertTo-Json -Depth 4 -Compress"
        )
        raw = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", probe],
            check=True, capture_output=True, text=True, timeout=15,
        ).stdout
        meta = json.loads(raw)
        if isinstance(meta, dict):
            meta = [meta]
        live_params = {row['name']: set(row['params']) for row in meta}
        for cmdlet, used in seen_cmdlets.items():
            assert used.issubset(live_params[cmdlet]), f"Live Windows cmdlet {cmdlet} rejected {used - live_params[cmdlet]}"


def test_windows_driver_subprocess_stderr_captured_safely_in_startup_diagnostics(tmp_path, monkeypatch):
    import subprocess
    from types import SimpleNamespace
    from agent import dns_settings
    from agent.dns_settings import SubprocessCommandError
    from agent.startup_diagnostics import LOG_FILENAME, StartupTracker

    monkeypatch.setattr(dns_settings, "os", SimpleNamespace(name="nt"))
    secret_token = "tok_A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8S9t0"

    def failing_run(args, **kwargs):
        raise subprocess.CalledProcessError(
            1,
            args,
            output="",
            stderr=f"Get-NetAdapterBinding : A parameter cannot be found that matches parameter name 'InterfaceIndex'. Bearer {secret_token}\n",
        )

    driver = dns_settings.WindowsDNSDriver([8], run=failing_run)
    with pytest.raises(SubprocessCommandError) as exc_info:
        driver.command(["powershell.exe", "-NoProfile", "-Command", "Get-NetAdapterBinding"])

    err = exc_info.value
    assert isinstance(err, subprocess.CalledProcessError)
    assert err.returncode == 1
    assert "A parameter cannot be found that matches parameter name 'InterfaceIndex'" in str(err)
    assert secret_token not in str(err)

    # Verify StartupTracker captures subprocess exit_code and redacted stderr even inside ExceptionGroup.
    tracker = StartupTracker("running")
    group = ExceptionGroup("unhandled errors in a TaskGroup", [err])
    summary, log_path = tracker.record_failure(group, data_dir=tmp_path)
    assert log_path == tmp_path / LOG_FILENAME
    assert "sub=SubprocessCommandError(exit=1)" in summary
    assert secret_token not in summary
    content = log_path.read_text(encoding="utf-8")
    assert "subprocess_errors:" in content
    assert "command: powershell.exe exit_code=1" in content
    assert "A parameter cannot be found that matches parameter name 'InterfaceIndex'" in content
    assert secret_token not in content


def test_dns_proxy_preserves_underlying_udp_listener_and_task_failure_causes():
    import errno
    from agent.startup_diagnostics import StartupTracker

    async def check_udp_error():
        driver, journal = SettingsDriver(), Journal()
        settings = SettingsTransaction(driver, journal)
        original = driver.snapshot()
        proxy = make_proxy(settings=settings)
        captured_protocols = {}

        async def fake_start():
            settings.apply()
            proxy.failure_cause = None
            proxy.failure_info = None
            proxy.failed.clear()
            captured_protocols["trigger"] = lambda: proxy._record_failure(
                "udp_ipv6_error_received",
                ConnectionResetError(errno.ECONNRESET, "peer closed UDP socket"),
            )
            captured_protocols["trigger"]()

        proxy.start = fake_start
        with pytest.raises(RuntimeError, match="DNS listener or visible output failed") as exc_info:
            await proxy.run()
        err = exc_info.value
        assert "source=udp_ipv6_error_received" in str(err)
        assert "error_type=ConnectionResetError" in str(err)
        assert isinstance(err.__cause__, ConnectionResetError)
        assert driver.value == original and journal.read() is None
        assert proxy.faults == ["dns_proxy_stopped_filtering_suspended"]

    async def check_task_output_failure_not_masked_by_teardown_notice():
        class FailingNoticeTray(Tray):
            def notice(self, notice):
                raise RuntimeError(
                    "companion did not display/execute operation: displayed=False "
                    "(kind=explanation, elapsed_ms=120, queue_depth=1, visible=True, stopped=False, last_seen_age_ms=50)"
                )

        proxy = make_proxy(tray=FailingNoticeTray())
        running = asyncio.create_task(proxy.run())
        while proxy.tcp is None:
            await asyncio.sleep(0.01)
        proxy.spawn(proxy.resolve(query(CORPUS["games"][0], "AAAA")), operation="udp_ipv6_query")
        with pytest.raises(RuntimeError, match="DNS listener or visible output failed") as exc_info:
            await asyncio.wait_for(running, 2)
        err = exc_info.value
        assert "source=task:udp_ipv6_query" in str(err)
        assert "elapsed_ms=" in str(err)
        assert isinstance(err.__cause__, RuntimeError)
        assert "displayed=False" in str(err.__cause__)
        assert proxy.faults == ["dns_proxy_stopped_filtering_suspended"]

        # Verify StartupTracker includes both RuntimeError and chained cause inside ExceptionGroup.
        tracker = StartupTracker("running")
        group = ExceptionGroup("unhandled errors in a TaskGroup", [err])
        summary = tracker.format_event_summary(group)
        assert "sub=RuntimeError,RuntimeError" in summary

    asyncio.run(check_udp_error())
    asyncio.run(check_task_output_failure_not_masked_by_teardown_notice())


def test_companion_bridge_send_distinguishes_receipt_failures_and_coalesced_dns_ack():
    import threading
    from agent.app_enforcer import AppDecision
    from agent.loopback import CompanionBridge, DisplayReceipt, Observation
    from agent.service_platform import issue_session

    now = [10.0]
    session = issue_session(1, "S-1-5-21-1")
    bridge = CompanionBridge(session, monotonic=lambda: now[0])

    # 1. Not visible: reports visibility state and last_seen_age_ms.
    with pytest.raises(RuntimeError, match=r"visible companion required \(kind=explanation, stopped=False, icon_visible=False, last_seen_age_ms=None\)"):
        bridge.send("explanation", name="example.com", reason="blocked", timeout=0.05)

    # Mark visible via heartbeat.
    bridge.heartbeat(Observation(session_id=session.session_id, ts=NOW, icon_visible=True, unlocked=True, idle_seconds=0))
    now[0] = 10.2

    # 2. Receipt timeout: reports receipt_timeout, elapsed_ms, queue_depth, and last_seen_age_ms.
    with pytest.raises(RuntimeError, match=r"receipt_timeout \(timeout_s=0\.05\).*kind=explanation.*queue_depth=1.*last_seen_age_ms=200"):
        bridge.send("explanation", name="example.com", reason="blocked", timeout=0.05)

    # 3. Companion returns displayed=False: explicitly reports displayed=False.
    def reject_once():
        while not bridge.messages:
            threading.Event().wait(0.005)
        msg = bridge.messages[0]
        bridge.acknowledge(DisplayReceipt(message_id=msg["message_id"], displayed=False))

    worker = threading.Thread(target=reject_once, daemon=True)
    worker.start()
    with pytest.raises(RuntimeError, match=r"displayed=False \(kind=explanation.*queue_depth=1.*visible=True"):
        bridge.send("explanation", name="example.com", reason="blocked", timeout=1)
    worker.join(timeout=2)

    # 4. Concurrent A + AAAA blocked queries through DNSProxy + real CompanionBridge coalesce to
    # a single display acknowledgement and succeed cleanly without duplicate popups or display failure.
    seen_ids = []
    stop_ack = threading.Event()

    def ack_loop():
        while not stop_ack.is_set():
            if bridge.messages:
                msg = bridge.messages[0]
                if msg["message_id"] not in seen_ids:
                    seen_ids.append(msg["message_id"])
                    bridge.acknowledge(DisplayReceipt(message_id=msg["message_id"], displayed=True))
            stop_ack.wait(0.01)

    acker = threading.Thread(target=ack_loop, daemon=True)
    acker.start()
    try:
        async def check_coalesced():
            proxy = make_proxy(tray=bridge, monotonic=lambda: now[0], notice_cooldown_seconds=5.0)
            target = CORPUS["games"][0]
            replies = await asyncio.gather(
                proxy.resolve(query(target, "A")),
                proxy.resolve(query(target, "AAAA")),
            )
            assert [r.rcode() for r in replies] == [dns.rcode.REFUSED, dns.rcode.REFUSED]
            assert not proxy.failed.is_set()
            assert len(seen_ids) == 1
        asyncio.run(check_coalesced())
    finally:
        stop_ack.set()
        acker.join(timeout=2)


def test_windows_udp_connreset_constants_and_predicate():
    import errno
    from agent.dns_proxy import SIO_UDP_CONNRESET, WSAECONNRESET, _is_windows_udp_connreset

    assert SIO_UDP_CONNRESET == (0x80000000 | 0x18000000 | 12) == 0x9800000C
    assert WSAECONNRESET == 10054

    connreset_errno = ConnectionResetError(10054, "WSAECONNRESET")
    assert type(connreset_errno) is ConnectionResetError
    assert _is_windows_udp_connreset(connreset_errno)

    connreset_winerror = ConnectionResetError(104, "win")
    connreset_winerror.winerror = 10054
    assert type(connreset_winerror) is ConnectionResetError
    assert _is_windows_udp_connreset(connreset_winerror)

    for non_10054 in (104, 54):
        other_reset = ConnectionResetError(non_10054, "non-10054")
        assert type(other_reset) is ConnectionResetError
        assert not _is_windows_udp_connreset(other_reset)

    plain_oserror = OSError()
    plain_oserror.errno = 10054
    assert type(plain_oserror) is OSError
    assert not _is_windows_udp_connreset(plain_oserror)

    bad_fd = OSError(errno.EBADF, "bad fd")
    assert not isinstance(bad_fd, ConnectionResetError)
    assert not _is_windows_udp_connreset(bad_fd)


def test_real_loopback_udp_closed_client_and_connreset_recovery_both_families():
    import socket
    import time

    class BriefDelayTray(Tray):
        def notice(self, notice):
            time.sleep(0.08)
            super().notice(notice)

    async def check():
        tray = BriefDelayTray()
        proxy = make_proxy(tray=tray, notice_cooldown_seconds=5.0)
        await proxy.start()
        try:
            assert proxy.ipv6_listening is True
            first_blocked = CORPUS["games"][0]
            second_blocked = CORPUS["social_media"][0]

            # 1. Send blocked A and AAAA queries from UDP clients that close immediately before reply.
            for family, host, rdtype in (
                (socket.AF_INET, "127.0.0.1", "A"),
                (socket.AF_INET6, "::1", "AAAA"),
            ):
                client = socket.socket(family, socket.SOCK_DGRAM)
                try:
                    client.sendto(query(first_blocked, rdtype).to_wire(), (host, proxy.port))
                finally:
                    client.close()

            await asyncio.sleep(0.2)
            assert not proxy.failed.is_set()
            # Concurrent A + AAAA for the same blocked domain coalesce to a single explanation.
            assert len(tray.notices) == 1
            assert tray.notices[0].name == first_blocked

            # 2. Simulate Proactor WSAECONNRESET (10054) on BOTH IPv4 and IPv6 UDP listeners;
            # verify bounded recovery replaces the stalled transport and receiving stays active.
            old_v4, old_v6 = proxy.udp, proxy.udp_v6
            proxy._udp_protocols["ipv4"].error_received(ConnectionResetError(10054, "WSAECONNRESET"))
            proxy._udp_protocols["ipv6"].error_received(ConnectionResetError(10054, "WSAECONNRESET"))
            for _ in range(50):
                if (proxy.udp is not old_v4 and proxy.udp_v6 is not old_v6
                        and not proxy._udp_recovering):
                    break
                await asyncio.sleep(0.02)
            assert proxy.udp is not old_v4 and proxy.udp_v6 is not old_v6
            assert not proxy._udp_recovering
            assert not proxy.failed.is_set()

            # 3. Subsequent allowed and blocked queries still work on BOTH 127.0.0.1 and ::1,
            # with no duplicate explanation for the second distinct blocked domain.
            for host in ("127.0.0.1", "::1"):
                allowed = await dns.asyncquery.udp(query("school.example", "AAAA"), host, port=proxy.port, timeout=2)
                assert allowed.rcode() == dns.rcode.NOERROR
                assert allowed.answer[0][0].address == "2001:db8::42"
                refused = await dns.asyncquery.udp(query(second_blocked, "A"), host, port=proxy.port, timeout=2)
                assert refused.rcode() == dns.rcode.REFUSED

            assert len(tray.notices) == 2
            assert tray.notices[1].name == second_blocked
            assert not proxy.failed.is_set()
        finally:
            await proxy.close()

    asyncio.run(check())


def test_udp_genuine_listener_error_and_exhausted_recovery_remain_fatal_with_restore():
    import errno

    async def check_non_connreset_is_fatal():
        driver, journal = SettingsDriver(), Journal()
        settings = SettingsTransaction(driver, journal)
        original = driver.snapshot()
        proxy = make_proxy(settings=settings)

        async def start():
            settings.apply()
            proto = proxy._make_udp_protocol("ipv4")()
            proto.error_received(OSError(errno.EBADF, "broken socket"))

        proxy.start = start
        with pytest.raises(RuntimeError, match="source=udp_ipv4_error_received") as exc_info:
            await proxy.run()
        assert isinstance(exc_info.value.__cause__, OSError)
        assert driver.value == original and journal.read() is None
        assert proxy.faults == ["dns_proxy_stopped_filtering_suspended"]

    async def check_recovery_exhaustion_is_fatal():
        driver, journal = SettingsDriver(), Journal()
        settings = SettingsTransaction(driver, journal)
        original = driver.snapshot()
        now = [100.0]
        proxy = make_proxy(settings=settings, monotonic=lambda: now[0])

        async def start():
            settings.apply()
            proxy._udp_recovery_times["ipv4"] = [90.0, 92.0, 94.0, 96.0, 98.0]
            proto = proxy._make_udp_protocol("ipv4")()
            proto.error_received(ConnectionResetError(10054, "WSAECONNRESET storm"))

        proxy.start = start
        with pytest.raises(RuntimeError, match="source=udp_ipv4_recovery_exhausted") as exc_info:
            await proxy.run()
        assert isinstance(exc_info.value.__cause__, ConnectionResetError)
        assert driver.value == original and journal.read() is None
        assert proxy.faults == ["dns_proxy_stopped_filtering_suspended"]

    async def check_recovery_rebind_failure_is_fatal():
        driver, journal = SettingsDriver(), Journal()
        settings = SettingsTransaction(driver, journal)
        original = driver.snapshot()
        proxy = make_proxy(settings=settings)

        async def failing_endpoint(*args, **kwargs):
            raise OSError(errno.EACCES, "bind denied during recovery")

        proxy._create_udp_endpoint = failing_endpoint

        async def start():
            settings.apply()
            proto = proxy._make_udp_protocol("ipv6")()
            proxy._udp_protocols["ipv6"] = proto
            proto.error_received(ConnectionResetError(10054, "WSAECONNRESET"))

        proxy.start = start
        with pytest.raises(RuntimeError, match="source=udp_ipv6_recovery_failed") as exc_info:
            await proxy.run()
        assert isinstance(exc_info.value.__cause__, OSError)
        assert driver.value == original and journal.read() is None
        assert proxy.faults == ["dns_proxy_stopped_filtering_suspended"]

    asyncio.run(check_non_connreset_is_fatal())
    asyncio.run(check_recovery_exhaustion_is_fatal())
    asyncio.run(check_recovery_rebind_failure_is_fatal())


def test_block_notice_manager_single_window_dedup_cooldown_history_and_wording():
    from agent.notice_manager import BlockNoticeManager, format_notice_copy

    created_windows = []

    class FakeVar:
        def __init__(self, value=""):
            self.value = value
        def set(self, value):
            self.value = value
        def get(self):
            return self.value

    class FakeWidget:
        def __init__(self, *args, **kwargs):
            self.kwargs = kwargs
        def pack(self, **kwargs):
            return self

    class FakeToplevel:
        def __init__(self, root):
            self.root = root
            self.exists = True
            self.viewable = True
            self.updated_count = 0
            self.full_update_calls = 0
            self.deiconify_calls = 0
            self.focus_calls = 0
            self.lift_calls = 0
            self.protocols = {}
            self.attrs = {}
            created_windows.append(self)
        def title(self, value):
            self._title = value
        def attributes(self, key, value):
            self.attrs[key] = value
        def protocol(self, name, callback):
            self.protocols[name] = callback
        def update_idletasks(self):
            self.updated_count += 1
        def update(self):
            self.full_update_calls += 1
        def deiconify(self):
            self.deiconify_calls += 1
        def winfo_exists(self):
            return self.exists
        def winfo_viewable(self):
            return self.exists and self.viewable
        def focus_force(self):
            self.focus_calls += 1
        def lift(self):
            self.lift_calls += 1
        def destroy(self):
            self.exists = False

    class FakeTk:
        Toplevel = FakeToplevel
        StringVar = FakeVar
        Label = FakeWidget
        Button = FakeWidget

    clock = [100.0]
    mgr = BlockNoticeManager(FakeTk, object(), monotonic=lambda: clock[0], dismiss_cooldown_seconds=60.0, history_limit=50)

    def make_msg(subject, reason="Bị chặn theo nhóm tuổi/quy tắc", author="Phụ huynh", policy_id="pol-1", target_type="domain"):
        return {
            "message_id": str(uuid4()),
            "kind": "explanation",
            "name": subject,
            "reason": reason,
            "author": author,
            "explanation": {"subject": subject, "target_type": target_type, "policy_id": policy_id},
        }

    # Verify DNS-accurate, child-friendly wording (never claims user navigation).
    headline, detail = format_notice_copy(make_msg("example.com"))
    assert "example.com" in headline
    assert "Thông báo từ OGK-Agent" not in headline
    assert "You visited" not in headline and "You visited" not in detail
    assert "đã truy cập" not in headline.lower() and "đã truy cập" not in detail.lower()
    assert "trình duyệt tự tìm trước" in detail

    # 1. First blocked domain creates one non-modal window and acknowledges displayed=True.
    r1 = mgr.handle(make_msg("example.com"), icon_visible=True)
    assert (r1.displayed, r1.disposition, r1.window_created) == (True, "displayed", True)
    assert len(created_windows) == 1
    win = created_windows[0]
    assert win.updated_count == 1

    # 2. Repeated identical event while window is open reuses window, does not steal focus,
    #    reports disposition='deduplicated', preserves internal count, and NEVER shows visible ×N (UX-01).
    r2 = mgr.handle(make_msg("example.com"), icon_visible=True)
    assert (r2.displayed, r2.disposition, r2.window_created, r2.window_updated) == (False, "deduplicated", False, True)
    assert len(created_windows) == 1
    assert win.focus_calls == 0 and win.lift_calls == 0
    assert mgr.active_count == 2
    assert "×2" not in mgr._headline_var.get()
    assert "×2" not in mgr._history_var.get()

    # 3. Distinct blocked domain while window is open updates the SAME single window in place.
    r3 = mgr.handle(make_msg("social.example"), icon_visible=True)
    assert (r3.displayed, r3.disposition, r3.window_created, r3.window_updated) == (True, "updated", False, True)
    assert len(created_windows) == 1
    assert "social.example" in mgr._headline_var.get()
    assert "example.com" in mgr._history_var.get()
    assert win.focus_calls == 0 and win.lift_calls == 0

    # 4. Dismissing closes the single window and suppresses identical notices for 60s.
    mgr.dismiss()
    assert not win.exists
    clock[0] = 130.0  # 30s after dismissal (< 60s)
    r4 = mgr.handle(make_msg("social.example"), icon_visible=True)
    assert (r4.displayed, r4.disposition, r4.window_created) == (False, "suppressed", False)
    assert len(created_windows) == 1
    assert mgr.recent_history[-1]["subject"] == "social.example"
    assert mgr.recent_history[-1]["count"] == 2

    # 5. Different domain or changed policy_id during cooldown still opens cleanly.
    r5 = mgr.handle(make_msg("social.example", policy_id="pol-2"), icon_visible=True)
    assert (r5.displayed, r5.disposition, r5.window_created) == (True, "displayed", True)
    assert len(created_windows) == 2
    mgr.dismiss()

    # 6. After 60s elapses, the original dismissed notice opens cleanly again.
    clock[0] = 160.1
    r6 = mgr.handle(make_msg("social.example", policy_id="pol-1"), icon_visible=True)
    assert (r6.displayed, r6.disposition, r6.window_created) == (True, "displayed", True)
    assert len(created_windows) == 3

    # 7. Visibility failure or non-viewable window honestly returns displayed=False, disposition='failed'.
    created_windows[-1].viewable = False
    r_fail = mgr.handle(make_msg("other.example"), icon_visible=True)
    assert (r_fail.displayed, r_fail.disposition) == (False, "failed")
    r_hidden = mgr.handle(make_msg("other2.example"), icon_visible=False)
    assert (r_hidden.displayed, r_hidden.disposition) == (False, "failed")
    mgr.dismiss()

    # 8. System notices (mmt-agent.exe) are never suppressed by dismissal cooldown,
    #    raise and paint immediately (lift + update, and deiconify when reusing an open window),
    #    and recent_history stays bounded under a burst of 120 distinct domains.
    sys_msg = {"message_id": str(uuid4()), "kind": "explanation", "name": "mmt-agent.exe",
               "reason": "Còn 1 phút", "author": "OGK-Agent"}
    assert mgr.handle(sys_msg, icon_visible=True).disposition == "displayed"
    sys_win = created_windows[-1]
    assert sys_win.lift_calls == 1 and sys_win.full_update_calls == 1
    sys_lock_msg = {"message_id": str(uuid4()), "kind": "explanation", "name": "mmt-agent.exe",
                    "reason": "Đã đến giờ nghỉ theo lịch. Máy sẽ khóa sau vài giây.", "author": "OGK-Agent"}
    assert mgr.handle(sys_lock_msg, icon_visible=True).disposition == "updated"
    assert sys_win.deiconify_calls == 1 and sys_win.lift_calls == 2 and sys_win.full_update_calls == 2
    mgr.dismiss()
    assert mgr.handle(sys_msg, icon_visible=True).disposition == "displayed"
    for i in range(120):
        mgr.handle(make_msg(f"burst-{i}.example"), icon_visible=True)
    assert len(mgr.recent_history) == 50
    assert len(created_windows) == 5  # single window reused across the entire 120-domain burst


def test_ux04_notice_history_converts_utc_to_local_timezone_across_date_boundary():
    from datetime import datetime, timezone
    from agent.notice_manager import BlockNoticeManager

    class FakeVar:
        def __init__(self, value=""):
            self.value = value
        def set(self, value):
            self.value = value
        def get(self):
            return self.value

    class FakeWidget:
        def __init__(self, *args, **kwargs):
            pass
        def pack(self, **kwargs):
            return self

    class FakeToplevel:
        def __init__(self, root):
            self.exists = True
        def title(self, value): pass
        def attributes(self, key, value): pass
        def protocol(self, name, callback): pass
        def update_idletasks(self): pass
        def update(self): pass
        def deiconify(self): pass
        def winfo_exists(self): return self.exists
        def winfo_viewable(self): return self.exists
        def lift(self): pass
        def destroy(self): self.exists = False

    class FakeTk:
        Toplevel = FakeToplevel
        StringVar = FakeVar
        Label = FakeWidget
        Button = FakeWidget

    # 17:30:45 UTC on 2026-12-28 == 00:30:45 next day in Asia/Ho_Chi_Minh (UTC+7)
    # and 12:30:45 in America/New_York (EST, UTC-5).
    fixed_utc = [datetime(2026, 12, 28, 17, 30, 45, tzinfo=timezone.utc)]
    mgr = BlockNoticeManager(
        FakeTk, object(),
        now_utc=lambda: fixed_utc[0],
        timezone_name="Asia/Ho_Chi_Minh",
    )
    msg = {
        "message_id": str(uuid4()),
        "kind": "explanation",
        "name": "example.com",
        "reason": "Bị chặn",
        "author": "Phụ huynh",
        "explanation": {"subject": "example.com", "target_type": "domain", "policy_id": "pol-1"},
    }
    res = mgr.handle(msg, icon_visible=True)
    assert res.displayed is True
    assert mgr.recent_history[-1]["ts_utc"] == "2026-12-28T17:30:45+00:00"
    assert mgr.recent_history[-1]["ts"] == "00:30:45"
    assert "[00:30:45]" in mgr._history_var.get()
    assert "[17:30:45]" not in mgr._history_var.get()

    # Dynamic timezone update re-renders existing history from canonical ts_utc.
    mgr.set_timezone("America/New_York")
    assert mgr.recent_history[-1]["ts"] == "12:30:45"
    assert "[12:30:45]" in mgr._history_var.get()

    # Summer DST date in America/New_York (EDT, UTC-4): 17:30:45 UTC -> 13:30:45.
    fixed_utc[0] = datetime(2026, 7, 15, 17, 30, 45, tzinfo=timezone.utc)
    msg2 = dict(msg, message_id=str(uuid4()), name="other.example",
                explanation={"subject": "other.example", "target_type": "domain", "policy_id": "pol-1"})
    mgr.handle(msg2, icon_visible=True)
    assert mgr.recent_history[-1]["ts"] == "13:30:45"
    assert mgr.recent_history[-1]["ts_utc"] == "2026-07-15T17:30:45+00:00"


def test_ux01_ux02_ux03_ux12_child_notifications_clean_titles_no_xN_and_isolated_history():
    from agent.notice_manager import BlockNoticeManager, classify_notice

    class FakeVar:
        def __init__(self, value=""):
            self.value = value
        def set(self, value):
            self.value = value
        def get(self):
            return self.value

    class FakeWidget:
        def __init__(self, *args, **kwargs):
            pass
        def pack(self, **kwargs):
            return self

    class FakeToplevel:
        def __init__(self, root):
            self.exists = True
        def title(self, value): pass
        def attributes(self, key, value): pass
        def protocol(self, name, callback): pass
        def update_idletasks(self): pass
        def update(self): pass
        def deiconify(self): pass
        def winfo_exists(self): return self.exists
        def winfo_viewable(self): return self.exists
        def lift(self): pass
        def destroy(self): self.exists = False

    class FakeTk:
        Toplevel = FakeToplevel
        StringVar = FakeVar
        Label = FakeWidget
        Button = FakeWidget

    triggered = []
    mgr = BlockNoticeManager(FakeTk, object(), timezone_name="Asia/Ho_Chi_Minh",
                             on_action=lambda kind, subj: triggered.append((kind, subj)))

    # 1. Domain block records history and exposes direct appeal action.
    mgr.handle({
        "message_id": str(uuid4()), "kind": "explanation", "name": "wikipedia.org",
        "reason": "Bị chặn theo quy tắc gia đình", "author": "Phụ huynh",
        "explanation": {"subject": "wikipedia.org", "target_type": "domain", "policy_id": "pol-1"},
    }, icon_visible=True)
    mgr.handle({
        "message_id": str(uuid4()), "kind": "explanation", "name": "wikipedia.org",
        "reason": "Bị chặn theo quy tắc gia đình", "author": "Phụ huynh",
        "explanation": {"subject": "wikipedia.org", "target_type": "domain", "policy_id": "pol-1"},
    }, icon_visible=True)
    assert "×2" not in mgr._headline_var.get()
    assert "×2" not in mgr._history_var.get()
    assert "wikipedia.org" in mgr._history_var.get()
    assert mgr._active_action == ("appeal_domain", "wikipedia.org")

    # 2. Time-limit warning MUST NOT show historical blocked domains or generic "Thông báo từ OGK-Agent".
    mgr.handle({
        "message_id": str(uuid4()), "kind": "explanation", "name": "mmt-agent.exe",
        "reason": "Còn 5 phút. Hãy lưu bài trước khi hết giờ.", "author": "Phụ huynh",
    }, icon_visible=True)
    assert mgr._headline_var.get() == "Sắp hết thời gian hôm nay"
    assert "Thông báo từ OGK-Agent" not in mgr._headline_var.get()
    assert mgr._history_var.get() == ""
    assert "wikipedia.org" not in mgr._history_var.get()
    assert mgr._active_action == ("request_more_time", None)

    # 3. Schedule lock uses clear event-specific title and hides unrelated domain history.
    mgr.handle({
        "message_id": str(uuid4()), "kind": "explanation", "name": "mmt-agent.exe",
        "reason": "Đã đến giờ nghỉ theo lịch. Máy sẽ khóa sau vài giây.", "author": "Phụ huynh",
    }, icon_visible=True)
    assert mgr._headline_var.get() == "Đã đến giờ nghỉ"
    assert mgr._history_var.get() == ""

    # 4. Blocked app uses friendly app name ("PuTTY", not raw "putty.exe") and hides domain history.
    app_info = classify_notice({
        "name": "putty.exe",
        "reason": "Ứng dụng bị chặn theo quy tắc của phụ huynh",
        "explanation": {"subject": "putty.exe", "target_type": "app"},
    })
    assert "PuTTY" in app_info["headline"] and "putty.exe" not in app_info["headline"]
    assert app_info["show_domain_history"] is False
    app_limit_info = classify_notice({
        "name": "putty.exe",
        "reason": "Ứng dụng đã hết thời gian sử dụng hôm nay",
        "explanation": {"subject": "putty.exe", "target_type": "app"},
    })
    assert "Hết thời gian dùng PuTTY" in app_limit_info["headline"]
    assert app_limit_info["action_kind"] == "request_more_time"


def test_companion_bridge_explicit_receipt_dispositions_latency_and_native_lock_strictness():
    import threading
    from agent.loopback import CompanionBridge, DisplayReceipt, Observation
    from agent.service_platform import issue_session

    now = [50.0]
    session = issue_session(1, "S-1-5-21-1")
    bridge = CompanionBridge(session, monotonic=lambda: now[0])
    bridge.heartbeat(Observation(session_id=session.session_id, ts=NOW, icon_visible=True, unlocked=True, idle_seconds=0))

    def send_with_receipt(kind, displayed, disposition):
        def responder():
            while not bridge.messages:
                threading.Event().wait(0.005)
            msg = bridge.messages[0]
            now[0] += 0.04
            bridge.acknowledge(DisplayReceipt(message_id=msg["message_id"], displayed=displayed, disposition=disposition))
        t = threading.Thread(target=responder, daemon=True)
        t.start()
        try:
            bridge.send(kind, name="example.com", reason="blocked", timeout=1)
        finally:
            t.join(timeout=2)

    # Deduplicated and suppressed dispositions succeed for explanations while companion is visible,
    # and record measured notice latency + disposition.
    send_with_receipt("explanation", False, "deduplicated")
    assert bridge.last_notice_disposition == "deduplicated"
    assert bridge.last_notice_latency_ms == 40
    send_with_receipt("explanation", False, "suppressed")
    assert bridge.last_notice_disposition == "suppressed"
    assert len(bridge.notice_latencies_ms) == 2

    # Explicit 'failed' disposition still fails loudly.
    with pytest.raises(RuntimeError, match="displayed=False, disposition=failed"):
        send_with_receipt("explanation", False, "failed")

    # native_lock MUST never accept suppressed/deduplicated (displayed=False always fails).
    with pytest.raises(RuntimeError, match="displayed=False, disposition=suppressed"):
        send_with_receipt("native_lock", False, "suppressed")


def test_dns_proxy_coalescing_respects_policy_id_changes():
    elapsed = [100.0]

    async def check():
        proxy = make_proxy(monotonic=lambda: elapsed[0], notice_cooldown_seconds=5.0)
        target = CORPUS["games"][0]
        assert (await proxy.resolve(query(target, "A"))).rcode() == dns.rcode.REFUSED
        assert (await proxy.resolve(query(target, "AAAA"))).rcode() == dns.rcode.REFUSED
        assert len(proxy.tray.notices) == 1

        # Policy changes (new policy_id) for the same domain within cooldown -> new notice sent.
        proxy.filter = DomainFilter(policy(), school_portals=["school.example"], used_seconds=lambda *_: 0)
        assert (await proxy.resolve(query(target, "A"))).rcode() == dns.rcode.REFUSED
        assert len(proxy.tray.notices) == 2

    asyncio.run(check())


def test_dns_proxy_suppresses_duplicate_companion_notice_when_extension_handles_browser():
    active = [True]

    async def check():
        proxy = make_proxy(extension_notice_active=lambda: active[0])
        target = CORPUS["games"][0]

        # 1. Extension active for foreground browser at matching policy_version:
        #    DNS still refuses and records F3 blocked_domain, without duplicating a companion popup.
        reply = await proxy.resolve(query(target, "A"))
        assert reply.rcode() == dns.rcode.REFUSED
        assert sum(1 for e in proxy.events if e.type == "blocked_domain") == 1
        assert len(proxy.tray.notices) == 0

        # 2. Companion visibility safeguard is still enforced when extension suppresses duplicates.
        proxy.tray.alive = False
        with pytest.raises(RuntimeError, match="visible companion required"):
            await proxy._notify_block(target, proxy.filter.decision(target))

        # 3. Extension unavailable/disabled -> companion popup resumes immediately
        #    (and DNS blocked_domain burst within 30s remains coalesced to 1 episode).
        proxy.tray.alive = True
        active[0] = False
        reply2 = await proxy.resolve(query(target, "A"))
        assert reply2.rcode() == dns.rcode.REFUSED
        assert sum(1 for e in proxy.events if e.type == "blocked_domain") == 1
        assert len(proxy.tray.notices) == 1

    asyncio.run(check())


def test_dns_proxy_replace_filter_updates_rules_clears_cache_and_logs_redacted_diagnostics(tmp_path):
    from agent.startup_diagnostics import LOG_FILENAME, record_runtime_event

    async def check():
        events_logged = []

        def log_cb(event, **fields):
            events_logged.append((event, fields))
            record_runtime_event(tmp_path, event, **fields)

        target = "allowed-then-blocked.example"
        p1 = policy(policy_version=1, domain_rules=[])
        p2 = policy(
            policy_version=2,
            domain_rules=[{"domain": target, "category": "unclassified", "action": "block", "include_subdomains": True}],
        )
        proxy = make_proxy(
            domain_filter=DomainFilter(p1, school_portals=["school.example"], used_seconds=lambda *_: 0),
            diagnostic_log=log_cb,
        )
        # First query succeeds and populates the positive TTL cache.
        r1 = await proxy.resolve(query(target, "A"))
        assert r1.rcode() == dns.rcode.NOERROR
        assert len(proxy.cache) == 1

        # Replacing filter in-place clears cache and enforces v2 immediately without rebinding sockets.
        proxy.replace_filter(DomainFilter(p2, school_portals=["school.example"], used_seconds=lambda *_: 0))
        assert len(proxy.cache) == 0
        r2 = await proxy.resolve(query(target, "A"))
        assert r2.rcode() == dns.rcode.REFUSED

        assert any(ev == "dns_filter_reloaded" and fields.get("policy_version") == 2 for ev, fields in events_logged)
        log_text = (tmp_path / LOG_FILENAME).read_text(encoding="utf-8")
        assert "event=dns_filter_reloaded" in log_text
        assert "policy_version=2" in log_text
        # Never leak queried domain names into startup-diagnostics.log.
        assert target not in log_text

    asyncio.run(check())


def test_safesearch_aaaa_nodata_returns_noerror_cname_without_fault_while_a_missing_fails_closed():
    """P2-4: IPv4-only SafeSearch targets returning NOERROR NODATA for AAAA must not SERVFAIL/fault."""
    async def check():
        mode = ["nodata"]

        async def upstream(q):
            reply = dns.message.make_response(q)
            question = q.question[0]
            if mode[0] == "nodata":
                # Valid IPv4-only upstream: A returns IPv4, AAAA returns NOERROR + SOA (0 AAAA RRs).
                if question.rdtype == dns.rdatatype.A:
                    reply.answer.append(dns.rrset.from_text(question.name, 60, "IN", "A", "204.79.197.220"))
                elif question.rdtype == dns.rdatatype.AAAA:
                    reply.authority.append(dns.rrset.from_text(
                        "bing.com.", 60, "IN", "SOA",
                        "ns1.bing.com. hostmaster.bing.com. 1 3600 600 86400 60",
                    ))
            elif mode[0] == "empty_a":
                # Missing A record on A query must still fail closed.
                pass
            elif mode[0] == "servfail_aaaa":
                reply.set_rcode(dns.rcode.SERVFAIL)
            return reply

        proxy = make_proxy(upstream=upstream)

        # 1. AAAA NODATA returns NOERROR + CNAME + SOA, zero faults and zero tray popups.
        res_aaaa = await proxy.resolve(query("www.bing.com", "AAAA"))
        assert res_aaaa.rcode() == dns.rcode.NOERROR
        assert len(res_aaaa.answer) == 1
        assert res_aaaa.answer[0][0].target.to_text() == "strict.bing.com."
        assert len(res_aaaa.authority) == 1
        assert proxy.faults == []
        assert proxy.tray.notices == []

        # 2. A query still resolves CNAME + A cleanly.
        res_a = await proxy.resolve(query("www.bing.com", "A"))
        assert res_a.rcode() == dns.rcode.NOERROR
        assert res_a.answer[0][0].target.to_text() == "strict.bing.com."
        assert res_a.answer[1][0].address == "204.79.197.220"

        # 3. Missing A record on A query fails closed with SERVFAIL + fault.
        mode[0] = "empty_a"
        proxy.cache.clear()
        res_bad_a = await proxy.resolve(query("www.bing.com", "A"))
        assert res_bad_a.rcode() == dns.rcode.SERVFAIL
        assert proxy.faults == ["safesearch_unavailable"]

        # 4. Upstream SERVFAIL on AAAA still fails closed with SERVFAIL + fault.
        mode[0] = "servfail_aaaa"
        res_bad_aaaa = await proxy.resolve(query("www.bing.com", "AAAA"))
        assert res_bad_aaaa.rcode() == dns.rcode.SERVFAIL
        assert len(proxy.faults) == 2

    asyncio.run(check())


def test_windows_acceptance_dns_script_requires_noerror_answers_and_ascii():
    """P1-5: Acceptance harness must remain pure ASCII and reject NXDOMAIN/SERVFAIL/empty answers."""
    from pathlib import Path
    script_path = Path(__file__).resolve().parents[2] / "packaging" / "run-windows-acceptance.ps1"
    raw = script_path.read_bytes()
    assert all(b < 128 for b in raw), "run-windows-acceptance.ps1 must stay pure ASCII for PowerShell 5.1"
    text = raw.decode("ascii")
    assert "noerror_with_answers" in text
    assert "$e20NoErr -eq 20" in text
    assert "$d.nt6_tongdai111[0] -eq 'NOERROR' -and $nt6Ans -ge 1" in text
    assert "safesearch_bing_aaaa" in text
    for group in ("education", "child_entertainment", "social_media", "games", "doh", "simulated_blocked_10"):
        assert f"'{group}'" in text


def test_expired_policy_concurrent_dns_queries_emit_single_notice_without_storm():
    """Concurrent DNS queries while policy is expired must notify exactly once, never (xN)."""
    import time as _time

    async def check():
        slow_calls = []

        class SlowTray(Tray):
            def notice(self, decision):
                slow_calls.append(decision)
                _time.sleep(0.05)
                super().notice(decision)

        proxy = make_proxy(
            tray=SlowTray(),
            trusted_now=lambda: NOW + timedelta(days=8),
            notice_cooldown_seconds=5.0,
        )
        queries = [proxy.resolve(query(f"site-{i}.example", "A")) for i in range(12)]
        responses = await asyncio.gather(*queries)
        assert all(r.rcode() == dns.rcode.NOERROR for r in responses)
        assert proxy.faults == ["dns_policy_expired_filtering_suspended"]
        assert len(slow_calls) == 1
        assert len(proxy.tray.notices) == 1

    asyncio.run(check())


def test_dns_proxy_survives_tcp_wait_closed_and_udp_sendto_oserror_without_failing():
    """F-P1-10 regression: OSError/ConnectionResetError during TCP writer.wait_closed() or
    UDP transport.sendto() must not set proxy.failed or terminate the DNS proxy."""
    async def check():
        proxy = make_proxy()

        class ResettingReader:
            async def readexactly(self, n):
                raise ConnectionResetError(10054, "connection reset by peer")

        class ResettingWriter:
            def __init__(self):
                self.closed = False
            def close(self):
                self.closed = True
            async def wait_closed(self):
                raise ConnectionResetError(10054, "socket already reset")

        writer = ResettingWriter()
        assert proxy.spawn(proxy._connection(ResettingReader(), writer), operation="tcp_ipv4_client", pool="tcp")
        await asyncio.gather(*tuple(proxy.tasks), return_exceptions=True)
        assert writer.closed is True
        assert not proxy.failed.is_set()
        assert proxy.failure_info is None

        class FailingTransport:
            def is_closing(self):
                return False
            def sendto(self, data, addr):
                raise OSError(10054, "UDP sendto failed")

        wire = query("www.school-education.example", "A").to_wire()
        assert proxy.spawn(proxy._datagram(FailingTransport(), wire, ("127.0.0.1", 55555)), operation="udp_ipv4_query", pool="udp")
        await asyncio.gather(*tuple(proxy.tasks), return_exceptions=True)
        assert not proxy.failed.is_set()
        assert proxy.failure_info is None

    asyncio.run(check())


def test_dns_proxy_handles_underscore_cname_targets_allowed_and_blocked():
    """F-P1-10 regression: legitimate CDN/cloud underscore-bearing CNAME targets must not
    trigger ValueError -> false SERVFAIL/fault, while underscore CNAMEs targeting blocked
    domains must still be refused."""
    async def check():
        blocked_domain = CORPUS["blocked_50"][0]

        async def upstream(q):
            reply = dns.message.make_response(q)
            qname = q.question[0].name.to_text().rstrip(".").lower()
            if qname == "cdn-site.example":
                reply.answer.append(dns.rrset.from_text(
                    q.question[0].name, 60, "IN", "CNAME", "_edge.akamaiedge.example."
                ))
                reply.answer.append(dns.rrset.from_text(
                    "_edge.akamaiedge.example.", 60, "IN", "A", "203.0.113.10"
                ))
            elif qname == "sneaky-alias.example":
                reply.answer.append(dns.rrset.from_text(
                    q.question[0].name, 60, "IN", "CNAME", f"_track.{blocked_domain}."
                ))
                reply.answer.append(dns.rrset.from_text(
                    f"_track.{blocked_domain}.", 60, "IN", "A", "203.0.113.11"
                ))
            return reply

        proxy = make_proxy(upstream=upstream)

        # Allowed underscore CDN CNAME resolves NOERROR with zero faults.
        allowed_res = await proxy.resolve(query("cdn-site.example", "A"))
        assert allowed_res.rcode() == dns.rcode.NOERROR
        assert proxy.faults == []

        # Blocked underscore CNAME target is refused cleanly without triggering upstream fault.
        blocked_res = await proxy.resolve(query("sneaky-alias.example", "A"))
        assert blocked_res.rcode() == dns.rcode.REFUSED
        assert proxy.faults == []

    asyncio.run(check())


def test_dns_proxy_tcp_inflight_cap_does_not_starve_udp_queries():
    """F-P1-10 regression: saturating TCP connections must not exhaust UDP inflight slots."""
    async def check():
        proxy = make_proxy(max_inflight=12)
        gate = asyncio.Event()

        async def idle_tcp():
            await gate.wait()

        tcp_accepted = 0
        for _ in range(12):
            if proxy.spawn(idle_tcp(), operation="tcp_ipv4_client", pool="tcp"):
                tcp_accepted += 1
        assert 1 <= tcp_accepted < 12

        # Even with TCP pool completely full, UDP queries are still accepted.
        udp_ran = []

        async def fast_udp():
            udp_ran.append(True)

        assert proxy.spawn(fast_udp(), operation="udp_ipv4_query", pool="udp") is True
        await asyncio.sleep(0.01)
        assert udp_ran == [True]

        gate.set()
        await asyncio.gather(*tuple(proxy.tasks), return_exceptions=True)

    asyncio.run(check())


