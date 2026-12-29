# v1 dashboards, reports and curated filtering

## Launch and upgrade

Use the existing HTTPS launcher and locally provisioned keys/certificates in
[authentication and trust](./auth-and-trust.md). No credentials are embedded in
the HTML. Serve the dashboards from the **same origin** as the API:

- `/parent/`: parent sign-in, owned child/device selection, 2-step QR/code pairing wizard (`/api/v1/server/binding-info`), policy editor (including shared desktop `AppGroup` budgets), urgent commands, expiry-bound schedule exceptions, request review, reports, and lifecycle deletion.
- `/parent/v1-auth.html`: device-bound child PIN provisioning/reset.
- `/child/`, `/child/index.html`, `/child/v1.html`: device PIN login, scoped
  extension handoff, own reports, requests/responses and rule-change history.
- `/kids/`: public-only LAN setup download page (`OGK-Agent-Windows.zip`, `public-trust.zip`, certificate SHA-256 fingerprint, zero secrets).

The duplicate Tkinter dashboards are retired with synchronous instructions to
use these pages. This does not retire the visible Windows tray/dialog companion.
The pages use vanilla JavaScript modules and shared API/report helpers, with no
CDN, remote fonts, frontend framework or telemetry. This follows decision #3;
the instructor's framework-example interpretation remains recorded in the
[contract baseline](../shared/contracts/README.md), without claiming approval.

For an existing clean v1 database, stop the server and explicitly ensure missing
clean-schema tables (including `v1_request_states` and `v1_domain_attribution`) before restarting:

```sh
.venv/bin/python -m backend.scripts.database create-schema
```

Use the normal externally provisioned data/signing-key environment and target
`MMT_DB_PATH`. This runs additive `create_all` only, preserves records and does
not seed, reset, ALTER tables or perform legacy-data migrations. Existing request
rows have unknown creation timestamps and an inferred pending/answered state;
the UI labels missing times as not recorded. No existing database was changed
while implementing or testing this feature. Fresh test databases are disposable.

## Policy and commands

The parent selects an owned device and edits weekday/weekend minutes, all 336
half-hour schedule slots, enrolled executable name/hash pairs, domain/category
actions and daily limits. Blank per-rule limits mean unlimited for that rule;
these never waive overall quota, schedule or a manual lock. Immutable NT6
exemptions precede blocking. Actual household school/rescue domains must be
provisioned; a Ministry of Education default does not identify a child's school.
The editor preserves signed bindings, timezone and SafeSearch configuration,
creates a fresh policy ID and exact seven-day lifetime, and increments the
published version by one. Concurrent stale edits receive HTTP 409 and must be
reloaded. Key IDs must be configured on the server and trusted by the agent.

Commands use the existing SQLite queue over authenticated WSS and sixty-second
heartbeat, with expiry, sequence ordering and durable receipts. The dashboard
polls device contact status (`GET /api/v1/children/{child_id}/devices`),
delivery state and pending wipe status every three seconds (and on tab
visibility return or manual refresh) without discarding unsaved policy edits;
existing device option labels and the selected-device contact status update in
place while preserving the selected device and unsaved editor fields, and
command states show pending/applied/expired/failed. Lock/unlock controls affect manual lock;
+15 minutes affects the shared child quota once, until household midnight.
A schedule exception requires a future explicit expiry within seven days and
only waives the selected device's schedule. Existing agent command replay,
restart and ordering protections remain in force. Publication/poll intervals
are protocol targets; physical Windows latency acceptance remains pending.

Requests never bypass a rule on submission. A parent can reply, deny, approve
+15 minutes/manual unlock, or publish an explicit domain/enrolled-app allowance. The latter
requires a selected device and explicit domain; it retains the domain's curated
category, and the resulting policy change has full old/new audit evidence.
App approval additionally requires a verified executable name and SHA-256 and replaces conflicting name OR hash rules, retaining unrelated blocks. It never waives global quota, schedule or manual locks.
A request decision and any command/grant/policy are committed atomically under
the existing SQLite transaction. A second or simultaneous approval receives
409 and cannot grant time twice. Free-text reasons/feedback remain AES-GCM
encrypted; decision metadata is separately queryable. Existing agent appeals
and child HTML requests share the same history. All mutations require a valid
parent/child session and synchronizer CSRF token, with role/ownership checks.
No device bearer or refresh credential enters a dashboard.

## Report contract

`GET /api/v1/children/{child_id}/reports?days=7` defaults to the last seven
household dates including today. `days` is 1–90; optional `start=YYYY-MM-DD`
selects a bounded date range entirely within the last ninety household days.
Timezone comes from the owned household synchronized with the active policy
timezone and read-only `QuotaPeriodState` (never from a caller-supplied zone),
ensuring `today_quota` usage and `+15m` grants match `heartbeat()` across
non-default timezones and prospective timezone changes.
`daily` and Monday-based `weekly` contain overall/attributed/app/domain seconds
and separate app/domain block counts, plus boolean `has_telemetry` flags (also
included at top level and on `today_quota`) so dashboards distinguish missing
telemetry ("Chưa có dữ liệu") from confirmed zero activity ("0 phút"). Reports
use an authenticated WAL read snapshot instead of reserving the urgent-command writer lock; a concurrent-write regression verifies delivery remains available while a report is open. `top_apps` and `top_domains` are independent
ten-item rankings sorted by duration, then name. `category_seconds` aggregates
domain intervals; `blocked_attempts` counts blocked events, not time.

Overall seconds come from the separate cumulative per-device counters joined by
the child's deterministic day/period IDs. Concurrent device use counts as
multiple device-seconds. `app_stop` and positive-duration `domain_query` events
are completed, end-stamped intervals; reports clip/split them at household
midnight, including DST boundaries. Zero-duration DNS events add no duration.
Browser-domain attribution replaces browser-executable attribution on the
agent, so app and domain attribution is never added to the overall counter.
Stable delivery IDs deduplicate uploads. Offline/delayed/pressure-lost intervals
may leave attribution below overall usage; zero or partial recent reports must
not be presented as proof of inactivity.

The service computes categories against the actual transient host and verified
policy, then places the category beside the minimized F3 event in a closed
delivery envelope. A separate `v1_domain_attribution` table retains that narrow
metadata. Reports therefore retain the same category as local allowance counters
even for a children's section of a broader publisher domain, without storing the
browsing subdomain. Retry conflicts cannot change accepted attribution. Historic
events without the optional category use the referenced policy/table as a
fallback; their unrecorded subdomain cannot be reconstructed. The seven F3 event
fields remain exact. The UI calls these website categories rather than inferring
inspected page content.

Both roles read the same owned report, request and audit endpoints through one
renderer. Child sessions see only their own child; parents only owned children;
installation administrators have no implicit activity access. Audit records
show actor ID/role, UTC timestamp (displayed locally), source IP and old/new
snapshots. Request decisions, urgent manual commands, grants, schedule exceptions
and policy changes are audited. Rendering uses text nodes/textContent; untrusted
names/reasons/feedback cannot inject HTML. Histories are paginated and the UI
loads all pages rather than silently stopping at 100 records.

## Dataset and timing

See the [bundled directory](../agent/dns_data/README.md) for the 421 entries,
category aliases, purpose-based curation, maintenance and safety limits.
Age-inappropriate entries remain exclusively reserved `.example` fixtures.
Fixture regeneration preserves the real directory. No public-site/adult-content
visits or third-party classification/history service are needed for tests.

The extension sends only a domain/browser observation through its scoped
capability. The transient relay expires observations and rechecks credentials;
the service validates foreground/unlocked/non-idle use and measures elapsed time.
Persisted domain/category counters feed DNS allowances and the same completed
F3 intervals feed reports. A missing/stale extension falls back to app attribution
while overall timing continues. Dashboard logout/expiry does not stop timing.

## Acceptance evidence

Automated verification covers report interval clipping and midnight/DST timezone
selection, top-ten separation, independent overall counters, upload retry
idempotency, parent/child consistency, ownership/admin isolation, CSRF, policy
editor serialization, safe DOM rendering and pagination, request approval races,
command receipts/expiry, non-blocking WAL report snapshots, explicit enrolled-app approval, real-domain default decisions, NT6 priority and fixture
preservation. Authenticated pulse → relay → foreground time → persisted budget →
F3 upload → report is tested for a real children's publisher and a neutral fixture.
DNS tests use local fake resolvers; the safe synthetic corpus remains 50/50
blocked and 0/20 educational false positives.

Only Windows VM browser/network validation remains for Milestones 8, 12 and 13:
Chrome/Edge certificate/PIN/extension integration; measured policy application
within sixty seconds and urgent delivery within five seconds across reconnect
and token rotation; actual port 53/IPv4/IPv6, browser Secure DNS refresh,
SafeSearch and resolver restoration on failure/crash/reboot/uninstall; visible
block explanations; and parent/child report/audit consistency in the real browser
workflow. Other milestones' service, storage, packaging, lifecycle and overall
release gates remain separately in force. No Windows release acceptance is
claimed by the automated suite.

### Recorded live-VM dashboard refresh issue (2026-12-01)

- **Observed issue:** After restarting `OGKAgentService` on Windows ARM64 in UTM,
  the service sent heartbeats as expected, but `/parent/` required a full page
  reload to display the updated device `last contact` timestamp because
  `children/{child_id}/devices` was fetched only in `loadChild()` and omitted
  from both `#refresh` and the three-second status poll.
- **Resolution:** Extracted `parent-app/device-status.js` to refresh device
  contact timestamps in place on both manual refresh (`#refresh`) and the
  three-second/visibility status poll without invoking `loadPolicy()` when the
  selected device is unchanged, preserving unsaved policy edits. Live browser
  re-verification after service restart remains part of Windows VM validation.

Historical Milestones 8, 12 and 13 baseline (2026-11-30, macOS arm64, CPython 3.13.7):
`.venv/bin/python -m pytest -v` **314 passed**; Node.js 24.15.0:
`node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs`
**13 passed** (`3` frontend, `10` extension); `pip check` clean. For current
automated test baselines across tested revisions, see [docs/progress.md](./progress.md).
