# Offline operation and time enforcement

This is the operational contract for Milestones 9–10. It supplements
[the wire contracts](../shared/contracts/README.md) and [trust provisioning](./auth-and-trust.md).
No database reset, production credential replacement, or Windows release acceptance
is implied by these changes.

## Queue limits and collection gaps

The protected SQLite outbox admits up to **100 MiB of charged queue storage**.
Each row is charged its sealed payload, identifier/kind lengths, and 512 bytes for
indexes, age metadata and page overhead. The charge is maintained transactionally
with SQLite triggers, including after restart/deletion. WAL checkpointing and a
4-MiB journal-size target limit routine journal growth; filesystem allocation,
SQLite free pages, counter state and the command journal are separate from the
queue admission budget. This is not a promise that the entire installation uses
at most 100 MiB.

Ordinary activity is limited to 90% of the budget. Security, appeals, block/lock
and quota-warning records can use the final 10%. Existing queued records are
never evicted to admit newer traffic. At complete saturation the new record is
refused, and durable collection-gap counters record its kind and any critical
event type. Quota state, usage reconciliation and command receipts remain writable
outside bulk collection admission. A rejected appeal returns HTTP 503 so the UI
does not report it as queued. Reconnect and retry the request.

Raw activity, appeals and security queue payloads expire after **30 trusted elapsed
days**. Expiry is an explicit retention deletion: bounded cumulative gap counters
preserve counts by kind/reason and critical event type; original subjects, free text
and diagnostic fields are removed. Thus critical occurrence evidence survives
raw retention and capacity pressure. These counters survive restarts, are uploaded
idempotently by cumulative maximum, and are readable by the owning parent and child
at `GET /api/v1/children/{child_id}/collection-health`. They remain until installation
wipe; no hostnames or free text enter these counters. Raw security records are
separate from F3 activity and use their own typed schema and stable event IDs.

The companion displays an acknowledged degraded-collection explanation when gap
counts change, with repeated notices limited to once per minute. Failure to display it follows the existing visible-operation stop
contract. Collection can resume after capacity is available, with earlier gaps
still visible. The thirty-day window and byte limit are independent upper bounds;
high-volume outages can reach the byte limit earlier.

Retention uses the persisted trusted-time high-water mark from the boot-relative
clock, including sleep. A wall-clock rollback cannot renew records. An uncertain
reboot suspends parental restrictions and day resets until server reconciliation
or explicit parent recovery. Unknown ages in an older cache start at its first
trusted maintenance instant; existing payloads/counters are preserved. Command
receipts are protocol state, not expiring activity: they survive until the server
acknowledges them (and may be delivered again safely).

Measured on CPython 3.13.7/macOS, 2026-11-30: 1,000 representative F3 domain
intervals use **308,000 sealed bytes / 864,000 charged bytes**. At a worst-case
uncoalesced rate of one interval per second, ordinary 90% capacity holds 109,226
such intervals (about 30.3 hours). With 60-second foreground and DNS
`domain_query` coalescing enabled (`agent/enforcement_worker.py`,
`agent/dns_proxy.py`), routine 30-day offline volume stays well below the 100-MiB
cap (`< 10 MiB` in regression estimates), while scaled saturation tests still
verify the 10% critical reserve, exact accounting, retention boundary, restart,
gap evidence, and untouched quota state. Actual Windows storage/timing
observations belong to the pending native `AMD64` acceptance run (`F-P0-05`).

## Local parent recovery

Recovery is a parent-controlled elevated Windows administrator action; there is
no universal password, child IPC bypass, or permission to change clocks from the
extension. The staging command cannot decrypt SYSTEM's DPAPI cache. SYSTEM consumes
the request on its next service start from the existing SYSTEM/Administrators-only
installation directory.

1. Sign in with the parent's local Windows administrator account and open an
   elevated PowerShell in the project directory. Stop the service:
   `Stop-Service OGKAgentService`. The command refuses to stage recovery while it
   is running. Preserve the existing protected directory and cache key.
2. Verify current UTC using the trusted household server or a parent-controlled
   out-of-band clock. Do not simply accept the child's Windows clock.
3. For ambiguous reboot/reset only, stage the verified instant:

   ```powershell
   # Frozen Windows bundle:
   & 'C:\Program Files\OGK-Agent\OGK-Agent.exe' recover --trusted-time "2026-11-30T10:00:00Z"
   # Source development environment:
   .\.venv\Scripts\python.exe -m agent.local_recovery --trusted-time "2026-11-30T10:00:00Z"
   ```

   Replace the example timestamp with the actual verified instant immediately
   before running. The instant must not precede the last trusted counter anchor.
4. To resume restrictions after seven-day policy expiry, first obtain a fresh
   signed envelope from the parent-authenticated HTTPS
   `PUT /api/v1/devices/{device_id}/policy` operation (CSRF required). Keep the
   binding, use the next policy version, current issue time and exactly seven-day
   expiry. Copy only its returned envelope to a parent-controlled file, then run:

   ```powershell
   # Frozen Windows bundle:
   & 'C:\Program Files\OGK-Agent\OGK-Agent.exe' recover --trusted-time "2026-11-30T10:00:00Z" --policy "C:\Parent\fresh-policy.json"
   # Source development environment:
   .\.venv\Scripts\python.exe -m agent.local_recovery --trusted-time "2026-11-30T10:00:00Z" --policy "C:\Parent\fresh-policy.json"
   ```

   Provision signatures on the server; never copy signing private keys or agent
   refresh tokens to the browser/companion. Without a fresh valid policy, recovery
   restores trusted time but **expired restrictions remain suspended**.
5. Run `Start-Service OGKAgentService`. SYSTEM verifies signature, device/owner
   binding, key ID and version before changing state, consumes the request, records
   a security event and displays a recovery explanation through the visible tray.
   Consumption, usage history, outbox, command ordering and replay protection
   survive. Recovery carries consumption into the current high-water day; it never
   grants a fresh quota. Existing daily grants stay bound to their original period.
6. Confirm the genuine tray icon, recovery notice and remaining time. Reconnect to
   reconcile shared usage and deliver the recovery/gap evidence. An invalid request
   stops startup; inspect the service log, remove the unconsumed
   `%ProgramData%\OGK-Agent\parent-recovery.json` as administrator and stage a
   corrected request. Never delete the cache to obtain a new budget.

The request digest prevents replay from reapplying a recovery. A copied old request
cannot establish trust after another boot. Recovery never rewrites trust pins or
encryption keys and never resets a server database.

## Days, schedules and temporary exceptions

The quota period ID remains UUIDv5 of `mmt-quota:{child_id}:{YYYY-MM-DD}`. Agent and
server share the same persisted day/boundary logic. A timezone change immediately
changes the schedule's local slots, but its reset interpretation takes effect at
the next midnight in the previous reset zone. The high-water quota date cannot
decrease: moving east cannot cause an immediate fresh quota; moving west cannot
revisit an already consumed day. The persisted reset boundary survives restart.
Repeated DST slots are evaluated on each occurrence; skipped slots never occur.
Warnings inspect the next real UTC boundary's local slot, including DST jumps.

Parents create an explicit device schedule exception with their normal session
and CSRF token:

```http
POST /api/v1/devices/{device_id}/commands
Content-Type: application/json
X-CSRF-Token: <session CSRF token>

{"action":"schedule_exception","expires_at":"2026-11-30T11:30:00Z"}
```

The expiry must be future UTC and at most seven days away. The authenticated
command has scope `device_schedule`, durable delivery/acknowledgements, sequence
ordering and a parent/IP audit record with the expiry. It survives restart and
expires automatically at the trusted instant; older deliveries cannot extend a
newer exception. It overrides only weekly schedule restrictions. Quota, manual
lock, application/domain rules and emergency exemptions keep their own precedence.
`unlock` still clears only manual lock; `add_15m` still changes the named shared
daily budget. To shorten/cancel an exception, issue a newer exception with the
desired near-future expiry. This API is the operational control flow; broad
dashboard replacement remains in its separately authorized milestone.

## Browser-domain timing

Chrome/Edge workers send only the active tab hostname and declared browser basename
to `POST /api/v1/extension/pulse`, with the existing device-bound twelve-hour scoped
extension bearer and cookies omitted. No URL path/query, page content, client
duration, clock or device identity is accepted. The service polls an agent-only
relay once per second, binds observations to the foreground browser, and accepts
them locally for at most three seconds. The relay retains full hostnames only in
bounded transient memory for ten seconds and rechecks credential expiry/revocation.
Revoked credentials, lost contact, hidden windows, stale pulses and unsupported
foreground apps fall back to executable attribution. Overall service timing
continues without extension/dashboard login, including while offline.

Only unlocked, non-idle service-measured intervals feed attribution. Domain
intervals **replace** browser executable intervals and never increment overall
screen time. Reports contain the bundled-PSL registrable domain only. Domain rule
and category budget counters are persisted per trusted quota day; full hosts are
used transiently for most-specific rule/category selection. DNS query counts do
not create duration. Daily domain/category counters reset on the same period as
overall time. Emergency exemptions remain first. Extension observations provide
attribution, never authority to replenish or extend a quota.

## Verification boundary

[The offline/timing regressions](../backend/tests/test_offline_timing.py), existing
[service tests](../backend/tests/test_agent_service.py),
[enforcement tests](../backend/tests/test_agent_enforcement.py) and both extension
suites cover the implemented paths, retries, ownership, DST/timezones, queue volume,
recovery, domain replacement and schedule expiry. Physical Windows VM measurements
remain: outage/restart/reconnect, sleep/reboot, three-minute quota, five-second
schedule boundary and ±30 seconds/hour timing. Other milestones' Windows service,
DPAPI/ACL, visibility, browser certificate and packaging release gates remain
recorded in [docs/progress.md](./progress.md) and [docs/audit.md](./audit.md).

Historical Milestones 9–10 baseline (2026-11-30, macOS arm64, CPython 3.13.7):
`.venv/bin/python -m pytest -v` **297 passed in 31.27 seconds**;
`node --test browser-extension/tests/*.test.cjs` **9 passed**. For current
automated test baselines and pending native `AMD64` measurements (`F-P0-05`),
see [docs/progress.md](./progress.md) and [docs/windows-acceptance.md](./windows-acceptance.md).
