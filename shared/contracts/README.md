# MMT protocol v1 — Canonical wire contracts

> **Current integration status:** All v1 contracts in `shared/contracts/` are now
> live in `/api/v1` ([backend/SERVER_CORE.md](../../backend/SERVER_CORE.md)) and
> `OGK-Agent` ([agent/SERVICE.md](../../agent/SERVICE.md),
> [agent/ENFORCEMENT.md](../../agent/ENFORCEMENT.md),
> [agent/DNS.md](../../agent/DNS.md)). Historical "future" phrasing in the
> original contract-freeze text below is preserved for specification traceability;
> for current test baselines and pending native `AMD64` acceptance (`F-P0-05`),
> see [docs/progress.md](../../docs/progress.md) and
> [docs/windows-acceptance.md](../../docs/windows-acceptance.md).

**Milestones 5–6 authentication update:** the v1 child login now takes a device
UUID and per-device PIN, never an account password or agent bearer. The extension
has a separate opaque capability for scoped timing pulses, device status,
device-scoped navigation policy snapshots, and device-only block notices. See
[authentication and trust](../../docs/auth-and-trust.md) and
[extension navigation blocking](../../docs/extension-navigation-blocking.md) for
exact endpoints, TTLs, persisted limits, revocation semantics, HTTPS launch, and
administrator-controlled TLS/signing-key overlap. These additions do not alter
F3 event fields or policy signing bytes.

Milestone 10 extends the pulse with a domain/browser observation, without client
duration or device identity claims; see [offline and timing operations](../../docs/offline-and-timing.md).

**Implementation update:** the explicitly authorized Milestone 5 agent integration
now consumes these contracts through the versioned `/api/v1` server and the
authenticated loopback service. See [agent service integration](../../agent/SERVICE.md)
for implemented paths, IPC observation/operation extensions, offline behavior,
provisioning, tests and Windows acceptance still required. The text below records
the original contract-freeze scope; its “future” statements are historical and
do not replace that implementation status.

These side-effect-free Pydantic contracts are the canonical target for subsequent
milestones, not a claim that the legacy API, database, Windows service, DNS proxy,
or IPC server already implements them. Import from `shared.contracts` submodules.
Do not replace the live legacy schemas with these models without an explicit
adapter and the relevant milestone's authorization. All contract models reject
unknown fields, validate defaults, and are frozen. IDs are UUIDs, wire datetimes
are timezone-aware ISO 8601 normalized to UTC, durations are nonnegative strict
integer seconds, and executable names are Windows basenames ending in `.exe`.

## Requirements and acceptance mapping

| Requirement | Canonical contract / evidence |
| --- | --- |
| NT1, F5 visibility | `ipc.TrayHeartbeat`, `TrayState`; stop-on-liveness-failure contract below |
| NT2, F3 | `events.ActivityEvent` exact seven fields; closed nested batch; content inspection removed |
| NT3, NT4 | `ipc.ChildAppeal`, `BlockExplanation`; timing-only extension pulse |
| NT5, F4 ownership/audit | `identity.Ownership`, `Principal`, RBAC helper; `events.AuditLog` |
| NT6 | `policy.NT6Allowlist` cannot disable hotline or OS emergency exemptions |
| F1 weekday/weekend, week schedule | `policy.DailyQuotas`, 336-bit `weekly_schedule` |
| F1 clock tamper | `events.ClockTamperEvent`, separate from restricted F3 event types |
| F2 identity/categories/SafeSearch | `AppRule`, `DomainRule`, all six `CategoryRule`s, `SafeSearchMapping` |
| F4 policy integrity/offline TTL | `Policy`, `SignedPolicyEnvelope`, `sign_policy`, `verify_policy` |
| F4 heartbeat/urgent delivery | `commands.HeartbeatRequest`, `HeartbeatResponse`, discriminated `Command` |
| F5 ownership isolation | Query-level checks required in later routes; model/helper tests alone do not secure the legacy API |
| F3 deletion | `WipeLocalData`, narrow wipe delivery and acknowledgement contract below |

## Ownership and authorization

One provisioned household has one parent, many children, and many devices per
child. Every device carries both parent and child references. Duplicate IDs and
cross-parent links are invalid. A parent reads/writes only owned resources;
child-view reads only its own reports and audit; admin manages installation and
accounts without implicit activity access. `permits_child_resource` specifies
that decision; later routes must derive principals from authentication and apply
ownership in database queries. Never accept caller-supplied roles as authority.

## Signed policy

The envelope is `{policy: Policy, signature: base64}`. The policy includes
`schema_version=1`, UUID policy/parent/child/device IDs, increasing `policy_version`,
trusted `key_id`, `issued_at`, `expires_at`, timezone, quotas, schedule, executable
rules, domain/category rules, permanent exemptions, and SafeSearch mappings.
`expires_at - issued_at` is exactly seven days. Daily quota zero means no ordinary
usage; `daily_limit_seconds=null` on an app/domain means no separate target limit,
never an exemption from overall quota. Category settings are explicit; no hidden
age-policy defaults are injected by the parser. Provision the approved 6–11-year
defaults and curated dataset in the DNS/classification milestone.

Sign **every policy field**, including IDs, key/version, defaults, and validity:
validate `Policy`, serialize with Pydantic `model_dump(mode="json")`, then Python
`json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=True,
allow_nan=False).encode("utf-8")`. UTC datetimes use Pydantic's normalized `Z`
representation. This is MMT's versioned JSON encoding, not a general RFC 8785
claim. Ed25519 signs these bytes; the outer signature is canonical standard base64
of exactly 64 bytes. The detached signature itself is not signed. No floats occur
in the policy. Future serializers must pass these Python serialization vectors.

`verify_policy` requires a pretrusted key map, trusted aware time, expected
parent/child/device IDs, and the persisted minimum version. Unknown keys, modified
bytes, future/expired policies, wrong ownership, invalid structures and rollback
fail closed. Do not fetch trust from the envelope. At equal versions, consumers
must reject conflicting policy bodies; re-delivery is allowed. Key rotation is a
separate trusted provisioning operation. Keep TLS pinning independently.

Schedule indexing is `weekday * 48 + hour * 2 + minute // 30`, Monday=0; `1` means
allowed and `0` locked, using half-open local-time slots. Saturday/Sunday use the
weekend quota. Repeated DST times use the same local slot; skipped slots never
occur. Timezone changes are prospective and cannot create an extra reset.

Permanent exemptions precede all web/app restrictions: explicitly provisioned
school portals, `tongdai111.vn` and subdomains, and OS emergency functionality.
They have no disable flag. (*Factual note:* `SPEC.md` NT6 names Vietnam's
National Child Protection Hotline `111`, whose website is `tongdai111.vn`.
Earlier draft contract/doc text mistakenly listed `111.vn`; `111.vn` and its
observed redirect destination `vietsi.net` are **not** exempted, and `SPEC.md`
itself is preserved unchanged.)

**Legacy `hotline_domain="111.vn"` compatibility & deployment order:** Existing
signed `schema_version=1` envelopes that were signed with `"hotline_domain":
"111.vn"` remain readable and verifiable via `LegacyPolicy` inside
`SignedPolicyEnvelope` over their **exact original canonical signed bytes**
(never rewritten before signature verification), with all signature, device
binding, 7-day validity, and anti-rollback checks enforced. Runtime enforcers
(`DomainFilter` and `extension_policy`) always apply `PERMANENT_SAFE`
(`tongdai111.vn`, `moet.gov.vn`, `bocongan.gov.vn`) and never grant an
effective exemption for `111.vn` or `vietsi.net`. All new policy publications
(`PUT /api/v1/devices/{id}/policy`, `sign_policy`, appeal approvals, and
`PolicyEditor`) require `"tongdai111.vn"`. Deploy in order: **(1) upgrade and
restart backend → (2) upgrade Windows agent bundle and reload extension → (3)
publish next policy version `vN+1` in `/parent/`** — preserving all device
credentials, DPAPI keys, consumed quota, outbox, and history with no reset or
re-pairing. **Rollback limitation:** before publishing `vN+1`, rolling back
backend or agent to a pre-correction build remains possible; **after**
publishing `vN+1` (`"tongdai111.vn"`), rolling back to a pre-correction build
is unsupported without resetting/re-provisioning because older builds reject
`"tongdai111.vn"` and anti-rollback blocks reverting to `vN`.

Native Windows lock preserves OS emergency
functions, but prevents ordinary same-device browser access to `tongdai111.vn`
or school websites while locked. Safety-domain exemptions remain enforced
whenever browsing is available. A separate unrestricted emergency device is an
operational fallback, not proof of compliance if SPEC NT6 is interpreted as
requiring same-device website access during lock; mark that conflict honestly
rather than building a custom lock screen or claiming unverified emergency
browsing capability.

Rule ordering: emergency exemptions; manual lock/schedule/overall quota; then
device-specific over child-specific over category defaults, with the most-specific
domain label match within a scope. At equal specificity, block > ask > allow;
duplicate targets within a compiled policy are rejected. Compile inheritance to
one effective per-device policy before signing. Blocked executable name **or**
hash matches win; an allow rule needs an enrolled hash, not a familiar name alone.
Grants override only their named budget/restriction. Unlock clears manual lock
only. Warn at ten/five/one minute; the last sixty seconds are the saving grace,
not an additional minute. Schedule warnings precede the boundary; enforce within
five seconds. Immediate manual lock has no extra grace.

SafeSearch supports Google (`forcesafesearch.google.com`) and Bing
(`strict.bing.com`). Query-domain lists are explicit signed configuration,
including supported regional domains; provider target names are validated.
The future DNS proxy must apply these to both A/AAAA resolution, avoid cached
unfiltered answers and never silently fall back to unfiltered provider answers
when a SafeSearch target fails. Return SERVFAIL plus visible fault in that case.
The separately approved whole-proxy failure policy restores prior DNS settings
and reports the loss of filtering. No HTTPS interception.

## Activity, audit and security

ActivityEvent has **only** `ts`, `device_id`, `child_id`, `type`, `subject`,
`duration_sec`, `policy_id`. Its enum is exactly F3's nine event types. No URL,
title, document, keypress, text, screenshot, credential or arbitrary metadata
field is accepted. Domain events accept canonical lowercase ASCII/IDNA hostnames
only; app events accept executable basenames only; machine-level events use
`mmt-agent.exe`. No full paths, queries, fragments, ports, IP literals or window
titles. The domain producer must reduce to a registrable domain with the bundled
Public Suffix List before upload; lexical validation alone cannot establish the
public-suffix boundary. PSL dataset provisioning belongs to Milestone 12.

`app_start` is instantaneous. `app_stop` carries a completed attributed interval;
`domain_query` uses zero duration for actual DNS queries and nonzero duration for
completed foreground browser attribution. `ts` is the interval's end; its start
is `ts - duration_sec`. Other events have zero duration. Split intervals at quota
period/policy/foreground boundaries. Do not infer browsing duration from DNS
query counts. Maintain one Windows overall usage counter; browser attribution
replaces browser executable attribution for the same interval, never adds to it.
Later ingestion must enforce interval accounting, not blindly sum every event.

`ActivityBatch` binds a device/child and contains at most 500 wrappers of
`{idempotency_key, event}` plus `batch_id`. Keep event keys stable across retries
and batch regrouping. Deduplicate by enrolled device plus event key. Identical
retries return duplicate; a reused key with different content returns conflict
without replacing/counting it. Return one receipt per submitted key. A batch
cannot mix device/child identities or repeat a key. Authentication must match
the batch scope. Counter updates and dedupe receipts commit atomically later.

`AuditLog` contains actor, time, source IP, parent/child scope, action and typed
before/after snapshots. No arbitrary request/DB dumps. `SecurityEvent` and
`ClockTamperEvent` carry allowlisted diagnostic codes/times, never activity content.
They are separate storage/ingestion channels, not extra F3 event types.

## Heartbeat, commands and quotas

Future backend paths: POST `/v1/heartbeat`, GET `/v1/policy`, POST `/v1/events/batch`,
and authenticated WSS `/v1/commands`. None is wired into the legacy app yet.
Heartbeat is every sixty seconds with device/child IDs, timestamp, current policy
version (zero before first policy), quota period, local usage, last command
sequence, tray visibility and acknowledgements. Response returns server time,
latest policy version, authoritative quota snapshot and ordered pending commands.
The local usage field is reconciliation information, **not** an additive counter
update on each heartbeat. Commands use the same schema via WSS or heartbeat.

Command actions are `lock_now`, `unlock`, `add_15m`, `wipe_local_data`, `schedule_exception`, with UUID
`command_id`, device/child binding, increasing per-device `sequence`, issue and
expiry times. `add_15m` is exactly 900 seconds for the shared child/day `period_id`;
device ID identifies the delivery target. `wipe_local_data` also has `deletion_id`.
Acknowledgements bind command/device/sequence and report pending/applied/expired/
failed; failed requires a safe error code. Duplicate deliveries do not reapply.
Check trusted time, binding, expiry and persisted receipts before applying.
Apply lock/unlock as ordered desired state so stale locks cannot undo newer
unlocks. Do not drop an unapplied grant/wipe solely because a higher unrelated
sequence arrived; process each ID once. Online urgent delivery/apply target is
under five seconds. Delivery expiry is not a grant's lifetime: grants end at
household midnight; wipe requests may be reissued until acknowledged.

`schedule_exception` is a device-only `device_schedule` override whose explicit
`expires_at` is both its delivery deadline and override end. Parent issuance
requires a future expiry within seven days, records actor/IP/expiry in audit, and
uses a separate persisted sequence to prevent stale exceptions extending newer
ones. It never bypasses quota/manual locks or app/domain rules. Trusted expiry
continues offline and through restart; an uncertain boot does not enable it.

Milestones 9–10 add `SecurityBatch` with stable `security_event_id` deduplication,
separate from the exact seven F3 fields. Thirty-day security/activity/appeal queue
retention and 100-MiB charged admission preserve quota and protocol state and
leave explicit, durable collection-gap/critical-occurrence counters. See
[queue sizing, local recovery and control procedures](../../docs/offline-and-timing.md).
The extension timing capability now accepts only `domain` (canonical hostname or
null) and `browser` (`chrome.exe` or `msedge.exe`, default Chrome), with no claimed
duration or identity. Full hosts pass through a bounded transient relay; only
registrable domains and configured-rule/category counters persist. An agent
observation expires locally after three seconds, and service-measured foreground
intervals replace browser executable attribution without changing overall usage.

While online use the authoritative child-wide quota; concurrent devices consume
device-seconds. On disconnect preserve the last confirmed remaining quota minus
unacknowledged local usage, then deduct local elapsed usage independently. Never
reserve per-device allocations. Offline overspend across devices is accepted and
reported. New trusted local days use cached weekday/weekend settings. On reconnect
upload pending intervals once, reconcile all device usage, then enforce the
nonnegative shared remainder; exhaustion locks without minting new quota/grace.
Retain over-budget usage for honest reports. Server-issued period IDs prevent a
rollback/timezone change from creating fresh grants or resets.

Count unlocked activity until five minutes without input, even for audible video.
Use monotonic time for intervals and a persisted trusted server-time anchor for
policy expiry/day boundaries. After an ambiguous offline reboot retain consumed
quota; no speculative reset. Require trusted reconciliation/local parent recovery.
After seven days since authenticated policy issuance suspend parental restrictions
and display expiry; OS emergency access always remains available. No wall-clock
rollback can restart the TTL.

For deletion revoke normal access immediately, delete server data, and expose
only narrowly scoped wipe delivery/acknowledgement authority for that deletion.
The agent wipes cached activity/identity and policy state, acknowledges without
activity upload, then discards the wipe credential. Show pending until receipt;
reject late ordinary uploads to prevent resurrection. No remote-shell command.

## Loopback IPC

HTTP binds **only** `127.0.0.1:8765`; endpoints are enumerated in `ipc.IPC_ENDPOINTS`:

| Method/path | Request | Response |
| --- | --- | --- |
| GET `/v1/tray/remaining-time` | authenticated session headers | `RemainingTime` |
| GET `/v1/tray/block-explanation` | authenticated session headers | next `BlockExplanation`, or 204 |
| POST `/v1/tray/appeals` | `ChildAppeal` | queued `AppealReceipt` |
| POST `/v1/tray/heartbeat` | `TrayHeartbeat` | `TrayState` |

Every request requires `Authorization: Bearer <local-token>`, `X-MMT-Session-ID`,
and `X-MMT-Windows-Session-ID`. Compare the token in constant time against the
service's active session record. `require_local_session` specifies the peer,
Host, Origin and token/session checks; no proxy-forwarded identity is trusted.
Reject arbitrary origins/Host values even from loopback. Native tray requests
can omit Origin; browser requests must have exactly `http://127.0.0.1:8765`.
No wildcard CORS, query-string tokens, tokens in logs, or privileged device tokens.
SecretStr masks diagnostics; never serialize a LocalSession to an ordinary API.

The future service generates `secrets.token_urlsafe(32)` at user logon/recovery,
binds it to the Windows session and SID, and hands it off in a separate per-session
credential file readable only by SYSTEM/Administrators and the intended user SID
(user read-only). The protected main config/database stays SYSTEM/Admin-only.
Rotate and invalidate on logoff, service/companion restart or SID/session change;
remove the handoff file after pickup. Session ID is not itself authentication.
The same-user malware threat is outside this token's isolation guarantee.

The service derives child scope from enrollment. Appeals use the fixed labels
`Xin them gio` / `Con nghi trang nay bi chan nham`, a request ID and, for block
appeals, a minimal target. They do not unlock anything. The tray polls explanations
created by enforcement; the public IPC surface cannot request arbitrary popups.

The tray reports icon visibility every five seconds. Attempt recovery for at
most fifteen seconds, then stop monitoring/enforcement and report the fault;
never silently operate without visibility. Before an interactive session exists,
do not monitor/enforce a child's session. An overflow-area icon counts as present
if it is accessible to the user; a withdrawn widget does not. Windows VM
acceptance must test Explorer crash/recovery, logoff and fast user switching.

## Scope, verification and remaining external interpretation

Milestone 1 added contracts/signature helpers and active-path privacy cleanup.
The archived `agent/ai_filter` directory has since been deleted from the repository
(zero imports or files remain). `pulse.js` reads visibility only and sends an empty
timing signal. The backend and extension no longer accept content-warning messages.
Existing domain-category filtering stays active.

`unlock_request` (`duration_sec=0`) is emitted once per submitted child request/appeal
when the device has a published `policy_id` (deduplicated by `uuid5(NAMESPACE_URL,
"mmt-event:unlock_request:<request_id>")`; never manufactured before policy publication).
`override_granted` (`duration_sec=0`, `subject="mmt-agent.exe"`) separates **issued**
(recorded in `v1_audit` and `v1_commands` when the parent approves/issues) from
**effective/applied** (emitted as an F3 `ActivityEvent` deduplicated by
`uuid5(NAMESPACE_URL, "mmt-event:override_granted:<command_id>")` only when `unlock`,
`add_15m`, or `schedule_exception` is actually applied with `status="applied"`). Both
retain `v1_requests`/`v1_audit` records and are excluded from all usage totals.

Use Python 3.13.x for the initial tested environment (3.13.7 in this run); Windows
10/11 x64 service/browser acceptance remains a later milestone. Chrome/Edge are
the declared browsers; tests must include two devices, sleep/reboot/reconnect,
three-minute quotas and +/-30-second/hour measurement. Pure contracts and API
regressions run with `python -m pytest -q`; extension regressions use
`node --test browser-extension/tests/worker.test.cjs`.

The framework examples, native-lock website accessibility, grace interpretation,
and fifty-domain versus appendix-count interpretation still require assessor
confirmation if disputed. Implement the approved defaults above without claiming
external sign-off. This milestone does not provide runtime enforcement, RBAC query
integration, storage encryption, a DNS proxy or an IPC server.

## Milestones 8/12/13 dashboard and attribution additions

The v1 HTML portals now use the same owned reports/requests/audit APIs. See
[dashboard operations and report semantics](../../docs/v1-dashboards-and-reports.md)
for date bounds, independent overall counters, interval clipping, policy editing,
command states, CSRF and atomic approval behavior.

`DeliveredEvent` adds optional `attribution_category`, one of the six existing
`DomainCategory` values, **only** for positive-duration `domain_query` intervals.
This is narrow delivery-envelope metadata; `ActivityEvent` retains exactly its
seven F3 fields. The authenticated service computes the category using the
verified policy and bundled table **before** minimizing the transient hostname.
The local encrypted outbox retains the minimized event plus category; retries
reuse the same delivery ID and category. The server stores the category in a
separate `v1_domain_attribution` table. Conflicting metadata for an existing ID
returns `conflict` without changing either record. Ordinary DNS queries never
carry category-duration attribution. Old senders/queued events without this
optional field remain readable; reports fall back to the referenced policy/table
for those historic intervals. Their unrecorded subdomains cannot be reconstructed.
No content, full hostname, URL or caller-asserted elapsed time enters this field.

`AuditSnapshot` additionally permits typed request ID/status and command action;
`AuditLog.action` adds `request_reviewed` and `command_issued`. No free-text
feedback, credentials or arbitrary payload is added to audit snapshots. Existing
policy old/new snapshots, actor, timestamp and IP remain unchanged.
