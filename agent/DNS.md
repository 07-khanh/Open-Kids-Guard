# Local DNS Proxy and Domain Classification

Authoritative reference for `DNSProxy`, `DomainFilter`, SafeSearch mapping, and
reversible Windows DNS/browser Secure DNS settings (NT2, NT6, F2/F3, Appendix).
For dataset curation details (`421` entries), see [dns_data/README.md](./dns_data/README.md);
for complementary cached-page browser blocking, see
[docs/extension-navigation-blocking.md](../docs/extension-navigation-blocking.md);
for current test baselines and pending native `AMD64` acceptance (`F-P0-05`), see
[docs/progress.md](../docs/progress.md) and [docs/windows-acceptance.md](../docs/windows-acceptance.md).

## Components and composition

- [DNSProxy](./dns_proxy.py) binds UDP and TCP exclusively to `127.0.0.1:53`
  and, when IPv6 loopback is supported, `::1:53` (disabling Winsock
  `SIO_UDP_CONNRESET` via `WSAIoctl` with bounded UDP listener recovery, separate
  TCP/UDP inflight pools, in-place `replace_filter()` reloads on policy updates,
  and 60-second `domain_query` coalescing while preserving every `blocked_domain`).
  Pass `port=0` for an OS-selected test port, or an explicit lab test port. DNS
  settings activation is rejected on any port other than 53, and IPv6 DNS is
  pointed to `::1` only when both `::1:53` UDP and TCP listeners are active.
- [DomainFilter](./domain_filter.py) consumes an already verified effective
  canonical [Policy](../shared/contracts/policy.py), the bundled classification
  table and PSL, and installation-controlled school/emergency destinations.
  `school_portals` must be provisioned explicitly. Provision the actual local
  school and emergency-service domains before deployment; no wildcard TLD
  exemptions or guessing from school-like names.
- [WindowsDNSDriver and SettingsTransaction](./dns_settings.py) isolate
  privileged adapter/browser changes from packet processing. Imports do not
  change settings or require Windows. Interface indexes must be supplied
  explicitly, covering every enabled adapter used by the child.
- [TrayNotices](./tray_notices.py) provides the existing acknowledged GUI queue.
  Blocking notice/visibility checks run off the networking event loop. Activity
  and fault sinks are asynchronous host callbacks; failures stop the supervised
  proxy. No device credentials are passed to the tray.

The host composes the component as follows:

```python
filtering = DomainFilter(
    verified_policy,
    school_portals=installed_school_domains,
    emergency_domains=installed_emergency_domains,
    used_seconds=trusted_category_or_domain_usage,
)
proxy = DNSProxy(
    filtering,
    upstream=Upstream(configured_lan_resolver_ip),
    activity_sink=durable_activity_sink,
    fault_sink=security_fault_sink,
    tray=acknowledged_visible_companion,
    trusted_now=trusted_time_from_counter,
    settings=SettingsTransaction(windows_driver, protected_durable_journal),
)
await proxy.run()  # cancel and await on host stop/uninstall
```

`trusted_category_or_domain_usage(category, domain)` is required: return trusted
consumed seconds for the category when `domain is None`, otherwise for the named
domain budget. The DNS component does not estimate usage from DNS counts.
Use `defaults_6_11()` when constructing the signed effective default policy.
The existing time worker remains responsible for overall quota/schedule rules;
domain allowances do not waive those restrictions. Supply prospective verified
policies by replacing the filter on the same event loop, preserving the installed
permanent safety set and trusted usage source.

The service runtime ([service_runtime.py](./service_runtime.py)) composes and
supervises `DNSProxy` directly alongside `EnforcementWorker`, swapping filters
in place via `replace_filter()` on policy updates without dropping port 53.
`start()/close()` are also available for controlled test lifecycles.

## Decisions and wire behavior

1. Safety: `tongdai111.vn` and its subdomains (plus `moet.gov.vn` and
   `bocongan.gov.vn`), installation-provisioned school and emergency
   destinations, then the effective policy's school destinations. (*Factual
   correction:* Hotline 111's website is `tongdai111.vn`; `111.vn` and its
   observed redirect destination `vietsi.net` are deliberately **not** exempted.)
   Ordinary policy updates cannot remove installed exemptions. Safe queries
   bypass domain/category limits, DoH blocks and SafeSearch rewriting, including
   restrictions on aliases returned for that safe query. OS emergency access
   remains outside DNS and must be preserved by the service.
2. Known DoH endpoint names and subdomains are refused, even under an ordinary
   allow rule. Chrome and Edge machine policy `DnsOverHttpsMode=off` disables
   their supported Secure DNS setting. Arbitrary DoH, direct IPs, VPNs and other
   browsers are outside this guarantee; no broad firewall rule is added.
3. Most-specific domain label rule wins, then the matched category default.
   Matching is exact or dot-delimited subdomain matching, never substrings.
   `ask` and `block` return DNS `REFUSED` with no addresses, emit
   `blocked_domain`, and queue an explanation with reason/author (coalescing
   concurrent/repeated queries for the same registrable domain, reason, and
   author within a short cooldown window while keeping distinct blocked domains
   visible). An appeal does not mutate policy or immediately bypass the refusal.
4. Default ages 6–11: education and uncategorized allowed; games/social require
   parent permission; age-inappropriate blocked; entertainment allowed for
   1,800 seconds/day. A signed effective rule can declare another allowance.
   Existing wire enum values `social` and `unclassified` represent social media
   and uncategorized respectively; no incompatible schema rename is introduced.
5. Google uses `forcesafesearch.google.com`; Bing uses `strict.bing.com`.
   Query-domain lists are explicit signed policy (include `www`/regional names
   such as `www.google.com.vn` when declaring support). A/AAAA return a CNAME to
   the forced target plus its upstream address records (preserving valid `NOERROR`
   NODATA + authority SOA for IPv4-only targets such as `strict.bing.com` on
   `AAAA` queries without raising a false `SERVFAIL`). CNAME queries return
   that forced target; other types, including HTTPS/SVCB hints, get no address
   answers for mapped names. Synthetic answers never assert DNSSEC AD.
   Missing/failed SafeSearch `A` resolution returns `SERVFAIL` plus a visible
   fault, never an ordinary search answer. Aliases (including underscore-bearing
   CDN CNAME/DNAME targets) are checked against current policy; aliases into a
   mapped search name get `SERVFAIL` rather than leak ordinary search addresses.
6. Upstream is an explicit numeric LAN/lab resolver. UDP truncation retries
   over TCP. Positive replies use a bounded 2,048-entry in-memory TTL cache,
   capped at one hour. Reply TTLs decrease on hits; expired entries are purged
   on forwarding and each supervisor tick. Cached aliases are checked against
   the current policy. No negative replies are cached. Timeouts, mismatched
   replies and resolution faults produce `SERVFAIL` and a visible fault.
7. F3 events have exactly seven canonical fields, `duration_sec=0`, and only a
   PSL-derived registrable domain in `subject`. DNS queries convey no browsing
   duration. Public suffixes/single-label names have no registrable domain and
   produce no activity record. Full DNS names remain transient in packet/cache
   memory and are cleared on shutdown. No URLs, titles or content are collected.
8. Trusted policy expiry suspends DNS restrictions and collection and gives a
   visible expiry notice. The host must provide the persisted trusted clock;
   system wall time is not an acceptable replacement.

Ordinary upstream DNS necessarily sends the queried DNS name to the configured
resolver. It is DNS resolution, not a classification/history/telemetry service.
No public resolver default, cloud classification request or third-party history
upload is used.

## Settings, failure and recovery

Bind both listeners and verify a visible companion before changing settings.
Persist the complete original selected-adapter DNS configuration and both
browser policy values/types/absence to the host's atomic durable protected
journal **before** any mutation. The journal exposes `read`, `write`, and `clear`;
it belongs in the service's protected installation storage. Do not substitute
the tests' in-memory journal in deployment.

The Windows driver redirects selected interfaces to IPv4 loopback (including
AAAA queries), disables Chrome/Edge Secure DNS and flushes the OS DNS cache.
Restoration uses original static DNS address order or DHCP origin per address
family, restores policy values/types/absence, and flushes again. It changes no
other registry values. Browser processes must refresh their policies/caches;
restart browsers for acceptance and verify their policy pages.

Partial apply rolls back. Listener, visibility or durable-output failure stops
the supervised proxy; normal cancellation also closes listeners, cancels active
handlers and restores settings. A missing visible icon stops operation even
without incoming queries. No silent enforcement continues. Faults use fixed
codes, avoiding queried names in diagnostic output. A host must map fault codes
to separate `dns_unavailable` security events and child-visible localized text.
If restoration fails, retain the journal, report the failure, and retry on local
administrator recovery. On crash/reboot, restore a pending journal before
re-activation; uninstall must restore it too. The service recovery lifecycle is
a separate integration gate and cannot be simulated by `finally` on power loss.

Restoring prior DNS deliberately makes filtering unavailable until recovery;
this availability trade-off must be visible to parent and child. Isolated
upstream/SafeSearch resolution errors are request-level faults and keep the
proxy active. Safety exemptions cannot make an unreachable upstream or a native
Windows lock screen provide browser access; that acceptance ambiguity remains
as recorded in the existing contract.

## Safe datasets and evidence

[categories.csv](./dns_data/categories.csv) contains 421 entries: 239 neutral
reserved `.example` scenarios and 182 real service/publisher domains, covering
all six categories. See the [directory notes](./dns_data/README.md) for curation,
category aliases and review limits. No real age-inappropriate domains are added,
visited or resolved; that category is strictly `.example` and loader-enforced.
[generate_corpus.py](./dns_data/generate_corpus.py) deterministically rebuilds
synthetic rows, [corpus.json](./dns_data/corpus.json), and the five-entry known
[DoH endpoint list](./dns_data/doh.txt), preserving the real directory.
The DoH names are real DNS service endpoints; tests evaluate them locally.

The Appendix fixtures contain 20 education, 10 child entertainment, 8 social,
7 games, 5 DoH and 10 neutral simulated blocked names (60 total). The separate
50-name blocking set contains 20 social, 20 games and those 10 simulated names.
This preserves both the Appendix's 60 grouped cases and F2's 50 blocked cases.

[public_suffix_list.dat](./dns_data/public_suffix_list.dat) is the complete
upstream MPL-2.0 snapshot identified by its version/commit header. It includes
ICANN/private suffixes, wildcard rules and exceptions. Updates are explicit
maintainer downloads from `https://publicsuffix.org/list/public_suffix_list.dat`,
reviewed and tested before bundling; there is no runtime download. SafeSearch
mapping and DoH-list updates likewise require reviewed bundled/signed changes.

Run from the repository root:

```sh
.venv/bin/python agent/dns_data/generate_corpus.py
.venv/bin/python -m pytest -v
```

[DNS tests](../backend/tests/test_dns_proxy.py) cover exact/subdomain matching,
label lookalikes, CNAMEs, PSL wildcards/exceptions/private suffixes/IDNA, exact F3
events, budgets, expiry, both SafeSearch providers/A/AAAA/failure paths, known
DoH, NT6 priority, cache aging/current-policy checks, malformed requests,
timeouts/mismatches, real UDP/TCP loopback sockets, upstream TCP fallback,
visibility/output failure, shutdown and reversible adapter transactions.
All network tests use local fake DNS; they do not alter system DNS or browsers.

Historical Milestone 12 baseline (macOS/CPython 3.13.7): `.venv/bin/python -m pytest -v`
completed with **208 passed** (including 38 DNS cases; synthetic corpus **50/50**
blocked, **0/20** educational false positives). For current automated test
baselines and preliminary Windows 11 ARM64 DNS corpus runs, see
[docs/progress.md](../docs/progress.md) and [docs/windows-acceptance.md](../docs/windows-acceptance.md).

Native Windows 10/11 x64 (`AMD64`) acceptance (`F-P0-05`) remains required with
standard-user Chrome and Edge, actual UDP/TCP port 53, IPv4/IPv6 adapter behavior,
policy refresh, `nslookup` and browser SafeSearch, static/DHCP restoration,
partial apply, service crash/restart and uninstall, icon loss, and explanation
display. Check NT6 destinations under conflicting policy and verify the active
adapter has no alternate IPv6 resolver bypass.

## Integrated v1 directory and counters (2026-11-30)

The current [classification directory](./dns_data/README.md) supplements the
original synthetic fixtures with 182 real learning/children's publisher,
social/game and safety destinations (421 entries total). All age-inappropriate
entries remain `.example`. Fixture regeneration preserves the curated rows.

The [service composition](./service_runtime.py) now supplies persisted
[measured browser-domain counters](./browser_timing.py) to `DomainFilter`.
Authenticated extension observations decorate foreground, unlocked/non-idle
elapsed time; DNS counts never create duration. Category attribution travels in
a narrow delivery envelope before PSL minimization, so reporting retains the
same category used locally without persisting the browsing hostname. Parent
and child share the [v1 dashboards and reporting contract](../docs/v1-dashboards-and-reports.md).
The earlier component-only integration note is historical; Windows browser and
network acceptance remains pending as listed above.

## DNS-only limitations, notice behavior, and fresh-browser testing

This system performs **DNS-only** domain/category filtering with zero TLS
interception and zero browser page inspection (confirmed decisions 30 and 33).
Two consequences must be understood and verified honestly during browser testing:

1. **Pre-navigation / omnibox prefetch lookups:** Chrome and Edge issue
   speculative DNS prefetch/preconnect queries while a user types in the address
   bar or hovers links. A DNS proxy cannot distinguish speculative prefetch from
   explicit user navigation, so [BlockNoticeManager](./notice_manager.py) uses
   accurate wording ("A connection to this domain was blocked" / "Kết nối tới
   tên miền ... đã bị chặn"), keeps at most one non-modal explanation window
   open at a time without stealing focus on updates, deduplicates repeated
   `(subject, reason, author, policy_id)` events, suppresses identical dismissed
   block notices for 60 seconds, and retains a bounded recent-block history.
2. **First-load cached display vs. fresh network request:** `Clear-DnsClientCache`
   clears Windows' OS resolver cache (`Dnscache`), **not** an already-running
   browser's internal host cache, HTTP/BFcache, or pooled keep-alive HTTP/2 /
   QUIC connections. A first load after publishing a new block rule can also
   occur during the ≤60s policy heartbeat window before the new policy version
   is applied. To distinguish a cached display from a genuine enforcement bypass:
   - Confirm the target `policy_version` is already active on the agent (via
     `/parent/` or extension status) **before** testing navigation.
   - In Edge/Chrome, clear internal DNS and sockets (`edge://net-internals/#dns`
     → **Clear host cache**, `edge://net-internals/#sockets` → **Flush socket
     pools**), then open a fresh InPrivate/Incognito window with DevTools
     Network tab (**Disable cache** checked) and navigate to the test domain.
   - A fresh network request must fail DNS resolution (`ERR_NAME_NOT_RESOLVED` /
     `REFUSED`) with no remote IP connection; if DevTools shows `(disk cache)`
     or `(memory cache)` / `(bfcache)` without a new DNS lookup, the browser
     served local cache rather than bypassing DNS enforcement.

### Confirmed observation and boundary (2026-12-01)

- **Fresh-lookup DNS enforcement (working for tested lookups):** On Edge clean-state
  requests (cleared caches / InPrivate with **Disable cache**), blocked `example.com`
  lookups are refused by the agent's DNS proxy.
- **Cached-page blocking (unresolved at the DNS layer; complementary extension
  implemented, live browser acceptance pending):** Normal Edge still displays
  previously cached `example.com` from `(disk cache)` with `0 B` transferred because
  no DNS lookup occurs. Complementary MV3 navigation blocking alongside the independent
  DNS agent is documented in
  [docs/extension-navigation-blocking.md](../docs/extension-navigation-blocking.md)
  (without TLS interception or page-content inspection); live Edge/Chrome verification
  remains pending execution.
- **Independent DNS agent & extension-unavailable fallback:** The Windows `LocalSystem`
  agent remains the independent, authoritative DNS enforcer. When the browser extension
  is unavailable (disabled, uninstalled, not permitted in InPrivate/Incognito, or not
  connected), fresh DNS lookups and uncached reloads remain blocked by the agent, while
  already-cached pages in browser disk/memory cache or BFCache may remain viewable until
  evicted or reloaded over the network.
