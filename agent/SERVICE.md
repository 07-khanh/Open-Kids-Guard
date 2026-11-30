# Milestone 5: OGK-Agent service integration

This change follows the **four-part integration scope in the user's Milestone 5
request**. The older milestone table in ../AGENTS.md calls authentication
Milestone 5; it has not been renumbered. No database reset, legacy migration,
content inspection, relay, third-party telemetry, installer bundle, or complete
server profile-deletion workflow is introduced here.

## Components and trust boundaries

| Component | Entry point / responsibility |
| --- | --- |
| SCM service | `python -m agent.windows_service`; pywin32 ServiceFramework, LocalSystem |
| Source runner | `python -m agent.service_cli --config <path>`; explicit configuration, no discovery/TOFU |
| Cross-platform diagnostics | Same runner with `--diagnostic --data-dir <private-dir>`; ephemeral DNS port, no process termination or native locking |
| Companion | `python -m agent.child_tray --handoff <path>`; standard user, native Win32 icon and Tk dialogs |
| Composition | `service_runtime.py`: existing EnforcementWorker, DNSProxy and reversible DNS settings transaction |
| Persistence | `local_cache.py`: SQLite WAL/FULL, AES-GCM values with unique nonces and record-key AAD, separately DPAPI-wrapped random data key |
| Network | `secure_transport.py`: one HTTPX client, concurrent requests, serialized token rotation, WSS; CA/hostname validation plus SHA256 SPKI pins |

The service never runs Tk in session zero. It waits before logon without
collecting or enforcing, launches the companion into the active console session,
and only enables workers after authenticated icon visibility and startup-notice
acknowledgement. A new service start creates a new UUID/token bound to the user's
SID and Windows session. Logoff/session change stops the service; a restart is
required for a new user, rather than silently observing concurrent users.

`%ProgramData%\OGK-Agent` has a protected SYSTEM/Administrators ACL. The separate
`%ProgramData%\OGK-Agent-IPC\<session>` handoff grants the selected SID read/execute
only; only SYSTEM/Admin can modify it. The service removes the token file on the
first authenticated GUI heartbeat. Device access/refresh tokens never enter this
file or any IPC response. Same-user malware is outside this token's isolation
guarantee.

The GUI samples visibility/session/input state on its Tk thread and sends native
executable basenames only. The networking thread cannot renew liveness from a
GUI sample older than two seconds. Service visibility requires a heartbeat less
than six seconds old. On loss, app/time restrictions and collection suspend,
DNS forwarding becomes unfiltered and DNS settings are restored while recovery
is attempted. After at most fifteen seconds the service cancels workers, closes
listeners, restores DNS settings, invalidates IPC and stops. Explorer's
TaskbarCreated message triggers icon re-registration; icon health also uses
Shell_NotifyIconGetRect. An accessible overflow icon counts as present.

## Parent-controlled provisioning and launch

The supported HTTPS launcher, child PIN pages, scoped extension credentials,
certificate generation and staged/retired trust commands are documented in
[Milestones 5–6 authentication and trust](../docs/auth-and-trust.md).

Use the existing versioned server under `/api/v1`, served over provisioned TLS
1.2+. The server uses its existing environment-provided encryption/signing keys
and clean-schema creation; this change adds command/grant tables without copying
or resetting existing data. Provision accounts and enroll through the existing
authenticated APIs. Publish the signed initial policy before starting the agent.

Supply a SYSTEM/Admin-only `%ProgramData%\OGK-Agent\service.json`:

```json
{
  "server_url": "https://192.168.1.10:8443/api/v1",
  "ca_file": "C:\\OGK\\lab-ca.pem",
  "tls_pins": ["sha256/<base64 SHA256 of server SubjectPublicKeyInfo>"],
  "signing_keys": {"sign-v1": "<base64 raw 32-byte Ed25519 public key>"},
  "identity": {
    "parent_id": "<enrolled parent UUID>",
    "child_id": "<enrolled child UUID>",
    "device_id": "<server-issued device UUID>"
  },
  "dns_upstream": "192.168.1.1",
  "interface_indexes": [12],
  "python_executable": "C:\\OGK\\.venv\\Scripts\\python.exe",
  "provision_file": "C:\\OGK-private\\bootstrap.json"
}
```

The placeholders above are not usable keys or credentials. Trust the CA, SPKI
pin and signing key through parent-controlled installation/out-of-band
verification **before** sending any credentials. SPKI is the DER public key,
not a hash of the PEM certificate. Pin overlap is an explicit administrator
configuration operation; the network cannot replace pins. Proxies, redirects,
HTTP and environment-provided HTTP proxies are disabled.

The separately provisioned, SYSTEM/Admin-only bootstrap file contains:

```json
{
  "trusted_time": "<authenticated server UTC ISO timestamp>",
  "tokens": {"device_id": "<UUID>", "child_id": "<UUID>", "access_token": "<opaque token>", "refresh_token": "<opaque token>"},
  "policy": {"policy": "<complete Policy object, not this string>", "signature": "<base64 Ed25519 signature>"}
}
```

The service validates signature, binding, version and lifetime, then stores
credentials, policy and counter in the protected cache. Bootstrap provisioning
runs **as SYSTEM** so DPAPI uses the service account, not the installing
administrator. Remove the external bootstrap file after successful provisioning;
it is never read again while the cache is provisioned. The service does not
silently reset/reprovision an existing cache or a wipe tombstone. Back up and
recover keys using the administrator-controlled process; no universal password
or plaintext key fallback exists.

Encrypted records carry the `OGK1` format and a SHA256-derived key ID, both bound
into GCM authentication data along with the record key. Local encryption and
policy-signing keys are independent. Rotate local encryption only with the
service stopped, as SYSTEM: retain a protected recoverable copy of the old
key/database, decrypt and re-seal every record under a fresh DPAPI-wrapped key
and key ID in a separate protected directory, verify all records, then switch
directories atomically. Never replace just `cache.key` on a populated database.
There is no automatic live key rotation or destructive fallback in this milestone.

Install pywin32 in the configured Windows Python environment, then from an
administrator terminal in the source checkout:

```powershell
.venv\Scripts\python.exe -m agent.windows_service --startup auto install
.venv\Scripts\python.exe -m agent.windows_service start
# Stop/remove require administrator action:
.venv\Scripts\python.exe -m agent.windows_service stop
.venv\Scripts\python.exe -m agent.windows_service remove
```

The source checkout/Python must be readable/executable by the child, while all
secrets remain in protected ProgramData. The CLI enforcing path also requires
SYSTEM for WTSQueryUserToken; use SCM for normal operation. Do not reuse a cache
between administrator CLI and SYSTEM accounts. Source packaging/install ACLs
and a signed PyInstaller bundle remain release acceptance work.

For macOS/Linux **diagnostics**, set `OGK_DEVELOPMENT_KEY` to a privately
provisioned base64 AES key and run:

```sh
python -m agent.service_cli --diagnostic --data-dir ./private-agent-data --config ./private-service.json
# In another terminal, use the handoff path printed by the runner:
python -m agent.child_tray --diagnostic --handoff ./private-agent-data/diagnostic-session.json
```

This uses an encrypted cache and a visible Tk window. It does not claim native
Windows enforcement parity. It still requires real HTTPS trust configuration,
enrolled credentials, a signed policy and a trusted-time bootstrap. Credentials
and development keys must not be committed. `agent_main.py` now delegates to this
runner; the old interactive pairing/hosts/kiosk/supervisor launcher is not the
new service entry point.

## Synchronization and offline semantics

Heartbeat and outbox/report synchronization run in separate tasks. Heartbeat
starts on a sixty-second cadence; uploads/report pagination cannot hold up WSS
commands or heartbeat. The server polls its durable command queue at 250ms for
WSS and also returns commands through heartbeat. Native-lock explanation and
execution each require a companion acknowledgement with a two-second deadline.
The under-five-second connected target is subject to Windows VM/network timing
acceptance; local integration tests verify prompt delivery.

Ed25519 validation covers the frozen canonical signed bytes. Unknown keys,
tampering, wrong ownership/device binding, older versions, and conflicting bodies
at the same version are rejected without replacing the cache. Expired cached
policies are still signature/binding checked; they cannot activate restrictions.

Expiry uses a persisted authenticated time anchor plus Windows boot GUID and
GetTickCount64 (including sleep), never adjustable wall time. Same-boot process
restart retains elapsed expiry. An ambiguous offline reboot suspends restrictions
until authenticated reconciliation; it never grants a renewed seven-day TTL or
speculative daily quota. The cached counter retains consumption across reboot.
After exactly seven days from policy issuance, app/time/DNS parental restrictions
suspend and the UI shows expired-policy status. NT6 safety destinations and OS
emergency functionality remain exempt. Native lock does not provide a web
browser on the secure desktop; the assessor's alternate emergency-web access
interpretation remains as documented in the frozen contracts.

Usage is cumulative **per device/day** and server updates use max(), not addition.
Concurrent devices charge device-seconds. The agent retains the last confirmed
child-wide remainder and subtracts local usage since the submitted baseline
(including usage during the network round trip). Offline devices spend this
baseline independently; cross-device outage overspend is accepted. Reconnection
reconciles historical local counters and the current shared snapshot. F3 uploads
do not charge overall usage a second time. Add-15-minute grants are persisted
once on the server for the child/period, and the recipient immediately refreshes
the authoritative shared snapshot. No second local 900-second addition occurs.

Each activity has a stable delivery UUID outside its exact seven F3 fields.
Partial receipts must match the full submitted batch; only accepted/duplicate
receipts remove events. Lost receipts retry the same event IDs. Conflicts and
deleted-profile receipts retain the queue and surface failure. Milestone 9 adds
100-MiB charged admission (including metadata/page overhead), a critical reserve,
thirty-trusted-day raw retention, separate deduplicated security uploads and
explicit durable collection-gap/critical-occurrence counters. Quota and protocol
state remain writable during pressure. See [queue sizing and elevated local parent
recovery](../docs/offline-and-timing.md) for measured capacity, visible degradation,
retention deletion evidence and the SYSTEM recovery procedure.

Command IDs, sequences, desired manual-lock state, grant identities and receipts
survive restart. Stale manual lock/unlock deliveries cannot undo newer desired
state, including native callbacks. Unrelated older grants/wipes are not discarded
because of a higher sequence. Unlock only clears manual lock; schedule/quota
still apply. Wipe removes child policy, tokens, counters, events, appeals and
report cache; it retains only a narrow acknowledgement tombstone and any DNS
rollback journal until restoration. The one-purpose hashed server wipe capability
can acknowledge after ordinary token revocation; lost receipts can retry on
restart without restoring ordinary upload credentials. This is agent-side wipe
delivery, not a claim that the later server child-deletion workflow is complete.

## IPC and child views

All endpoints bind exclusively to `127.0.0.1:8765`, require local bearer token,
UUID session and Windows-session headers, and reject other peers, Host values
and browser Origins. Access logging and proxy-header trust are disabled.

The original remaining-time, block-explanation, appeal and heartbeat endpoints
remain available. Heartbeat accepts additional typed `unlocked`, `idle_seconds`
and optional executable-basename `foreground_app` observations. Missing
observations mean locked/idle; they never infer usage. `/v1/tray/operations`
returns service-created explanation/native-lock operations;
`/v1/tray/display-receipt` acknowledges actual display/execution. The public IPC
surface cannot submit operations. `/v1/tray/context` supplies household timezone;
`/v1/tray/transparency/{events,audit,requests}` exposes child-scoped server data.

The Win32 icon opens a Tk child panel with remaining time, both appeal forms,
today's usage in household timezone, policy change history and request feedback.
Appeals are durable/idempotent and never unlock immediately. Foreground
attribution uses basenames and completed intervals, separately from the overall
counter. No title, URL, screenshot, keystroke or content is read. DNS queries
carry zero browsing duration. Milestone 10 connects scoped extension hostname
observations through a transient authenticated relay. Only service-measured
foreground intervals feed domain/category counters; domain intervals replace
browser executable attribution without charging overall usage again. Reports
persist only registrable domains. Explicit expiry-bound `schedule_exception`
commands override only device schedule restrictions. See [timing and exception
controls](../docs/offline-and-timing.md) for scope, expiry, period IDs and DST rules.

Server additions are confined to the versioned API: authenticated WSS commands,
parent-owned command issue/state, command receipts, narrow wipe receipts,
cumulative usage reconciliation, device status, idempotent appeals and scoped
transparency pages. Parents can read `/children/{child_id}/requests` and reply
through `PATCH /children/{child_id}/requests/{request_id}` using the existing
parent session and CSRF token; feedback is encrypted and appears in the child's
next transparency refresh. A reply alone does not grant time or change policy.
Legacy route/OpenAPI compatibility baselines are unchanged.

## Acceptance evidence and Windows gate

Run `.venv/bin/python -m pytest -v`. The service integration suite uses real
SQLite and mounted server APIs, real local TLS/WSS sockets and an injected
desktop. It covers signature/rollback rejection, lost batch receipts, shared
two-device offline reconciliation, grant deduplication, token rotation, wipe,
IPC auth/Origin/Host/session checks, display receipts, expiry and liveness cleanup.
These tests do **not** constitute Windows platform acceptance.

Before presenting an installed demo as complete, test Windows 10/11 x64:

1. SCM boot before login, standard-user login, actual DPAPI account binding,
   inherited DB/WAL/SHM ACLs, read-only handoff and rotation/removal.
2. Actual visible/overflow icon, startup notice, both appeal forms, explanations,
   reports/audit, Explorer crash/restart, GUI freeze, process crash and fifteen-second
   failsafe. Verify DNS resolver/browser settings restore even after wipe/crash.
3. Logoff, fast user switching and session separation; no background observation
   of a second session. Test orderly SCM stop and deliberate recovery options;
   no restart loop may defeat a visibility stop.
4. Three-minute quota, five-second schedule/urgent-command deadlines and
   +/-30-second/hour timing; sleep/reboot, wall-clock edits and household rollover.
5. Real TLS pin mismatch before credentials, access-token expiry/rotation,
   tampered policy rejection, outage/restart/reconnect and two-device overspend.
6. School/111 DNS and OS emergency exemptions, DNS failure/restore, Chrome/Edge
   SafeSearch and the existing safe-domain blocking/education corpora.
