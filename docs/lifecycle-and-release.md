# Lifecycle, legal use, and release operations

This implements SPEC F3/F5 and confirmed decisions 5, 34 and 35. The approved
offline interpretation is immediate server erasure plus a visible pending agent
wipe until authenticated reconnection; an unreachable device cannot be erased
synchronously. See [privacy inventory](../PRIVACY.md),
[Windows acceptance](./windows-acceptance.md), and [contracts](../shared/contracts/README.md).

## Transparent, lawful use

Use only on a parent-controlled household/lab installation and computers whose
owners have authorized installation. Obtain and record informed parent/guardian
consent before enrollment, explain the purpose, collected fields, retention,
rules, emergency access and deletion to the child in age-appropriate language,
and provide the child report/audit and appeal interfaces. Follow applicable law,
including the SPEC's reference to Vietnam Decree 13/2023; enrollment is a consent
checkpoint, not a substitute for assessing local legal requirements. For a lab
demo use consenting adults and synthetic child identities. Do not test on real
children or another person's computer without consent.

Covert monitoring, hidden services/icons, inspecting messages/email/documents,
screenshots, keystroke logging, arbitrary TLS interception and third-party
telemetry are prohibited. Do not enable legacy content-inspection components.
Disclose the agent startup and its visible tray icon; inability to maintain
visibility stops collection/enforcement after bounded recovery. Emergency OS
functions and immutable school/111/rescue exemptions remain mandatory. Native
Windows lock does not itself provide web access: demonstrate the documented
alternate emergency path before accepting that interpretation of SPEC NT6.

## Retention operation

The main backend lifespan starts the retention worker in both v1-provisioned and
legacy installations. It runs immediately, then hourly, in a background thread
with a fresh SQLite transaction. Failures log an error and retry on the next
hour; monitor that log locally. No request-body logging or external monitoring
service is needed. At the scheduled pass, delete activity strictly older than
90 × 86400 seconds UTC; the exact cutoff survives. Maximum scheduled delay is
one hour while the server is healthy. A stopped server cleans up on restart.

Activity envelope attribution (`v1_domain_attribution`) and additive activity
metadata (`v1_activity_metadata`) are deleted first. Audit and requests
(including pending requests) last 90 days; request state (`v1_request_states`)
and structured request context (`v1_request_contexts`) are deleted with the
request. Undated pre-contract requests expire at the first pass because their
age cannot be established. Security diagnostics last 30 days, matching the
existing upload window. Legacy activity/alerts/requests receive the same 90-day
cleanup. Expired browser sessions/capabilities and IP throttle windows are
pruned. Policy versions, quota counters, command receipts, enrolled identities,
and path-free device app inventory snapshots (`v1_device_app_inventory`) remain
for profile operation/replay protection until profile deletion; they contain no
activity subject history beyond the separately bounded records.

For an immediate pass, with the server's MMT_DB_PATH and keys configured:

```sh
python -m backend.scripts.retention
```

This shares the worker transaction, prints only deletion counts, and never
creates schema, seeds records, asks for a password or resets a database. Ensure
the additive schema explicitly with `python -m backend.scripts.database
create-schema` before deployment. The new wipe table requires no column changes
or legacy migration. Do not run seed/reset on an existing installation.

## Delete all child data

In the parent dashboard select the child, choose **Xóa toàn bộ dữ liệu của con
tôi**, read the irreversible deletion confirmation and accept it. Ownership,
parent role, session and CSRF are checked by the server. One BEGIN IMMEDIATE
transaction removes activity, attribution, activity metadata, security/audit,
requests/state/context, quotas/grants, policies, commands, pairings, child-view
accounts and sessions, PINs, extension capabilities, device app inventory,
device access/refresh credentials and devices, then the child. A transaction
failure rolls all of this back. Sibling and foreign profiles are unaffected.
The transient browser relay is also cleared.

Only minimal wipe tombstones survive: opaque device/deletion/parent bindings,
request time, the bound wipe command, hashes of previously issued
device secrets, and an eventual receipt/completion time. Their command retains
the opaque child binding needed by the device; it contains no child name,
activity, feedback, PIN, fingerprint or ordinary credential authority.
They are separate from the deleted device tables and cannot authorize enrollment,
refresh, policy retrieval, reports, uploads, child sessions or extension pulses.

After an ordinary request gets 401, the agent uses its locally protected refresh
secret over the same pinned TLS transport to fetch only its device-bound wipe.
An expired or revoked former secret is deliberately usable for this one purpose
so a removed/long-offline device or one with an ambiguous token rotation can
still erase its cache. Server time is reconciled before
applying the wipe. The command has a 100-year delivery window, with no policy
renewal or permission to enforce restrictions. The parent sees **pending wipe**
until an exactly bound `applied` receipt arrives. Failed receipts remain pending;
duplicate identical receipts are accepted, conflicting receipts are rejected.
An earlier wipe ticket already in flight at deletion retains only its exact
receipt binding, so removing the ordinary command queue cannot strand an agent
that has already erased itself. It cannot fetch a policy or upload data.
Receipts survive transient network failure in the encrypted agent tombstone and
are retried on service restart. The minimal completed server receipt expires
after 90 days. Pending tombstones do not expire automatically. For a permanently
lost/offline device, retain pending status and perform local administrator wipe
or disk destruction before claiming completion.

Quarantine is **reject without storing payload**: deleted normal credentials are
gone, so late events, requests, usage, security uploads, refresh and extension
pulses receive 401 before any persistence. No rejected child payload is retained
in a quarantine archive. A new profile receives new UUIDs and new credentials;
it cannot reactivate the deleted identities. Agent cache wipe clears outbox,
quarantine, policy, credentials, counters and history, checkpoints/truncates
its WAL and vacuums. Only authenticated wipe receipt evidence and the DNS
rollback journal (mirrored as non-secret `dns-settings-journal.json` under
SYSTEM/Admin ACLs alongside LocalSystem SQLite state so uninstall recovery
works even if the service is stopped) survive; network settings must be
restored before uninstall data removal, and uninstallation reports failure
(exit code `2`) rather than silently succeeding if DNS restoration fails.

Server erasure means logical removal from the live database in the committed
transaction. SQLite secure_delete clears freed pages, but active WAL readers,
filesystem snapshots and storage hardware are separate from logical deletion.
After readers finish, an administrator can run `PRAGMA wal_checkpoint(TRUNCATE)`
on the live database. Use encrypted disks and the backup procedures below;
do not claim forensic erasure of SSDs or unmanaged copies.

## Backups and restore expiry

There is no automatic backup/export feature and no third-party backup service.
Default: no backups. If an administrator opts in, use only an encrypted,
access-controlled local directory on the household/lab server. Use SQLite's
online backup API or stop the server cleanly; copying a live database without
its WAL is not a valid backup. Encryption/signing keys are separately protected,
never embedded in a public archive or in the agent bundle.

Keep a local inventory containing creation UTC, owner, encrypted path and a
hard expiry of seven days. Check this inventory daily and before/after every
backup; delete expired archives, snapshots, replicas and temporary restore
copies, including recycle/trash copies. Never extend expiry by copying/touching
an archive. No untracked offsite, cloud-sync or third-party copies are allowed.
Record a local success/failure result without activity or request payloads.

On profile deletion, immediately destroy **all backups that predate that
deletion**, including snapshots and exports, and create a new sanitized backup
only if needed. The dashboard does not claim to erase administrator-managed
copies. The operator must complete this step as part of the deletion procedure.
If an immutable medium cannot be selectively deleted, destroy the whole medium
or its dedicated encryption key; until then deletion is incomplete for backups.

Before restore, keep networking disabled and retain the current live minimal
deletion tombstones outside the restore target under administrator ACLs. Reject
any backup preceding a deletion or past its seven-day expiry. Never boot an old
database on the LAN to see what it contains. Restore into an isolated temporary
database; run retention, verify no deleted profile/device/account or credential
has returned, and preserve pending wipes. If the current deletion evidence is
lost or the archive's history cannot be verified, do not restore it: provision a
new clean installation and re-enroll with consent. Restore tests must include a
deleted-profile attempt, expired archive rejection and offline upload rejection.

## Verification and completion gate

Automated lifecycle tests cover the real mounted API/SQLite with foreign keys,
worker cleanup at the 90-day boundary, request/audit/security expiry, ownership
and CSRF, atomic rollback, multiple-device deletion, ordinary credential denial,
payload-free quarantine, pending/applied/conflicting receipts and agent cache
wipe. Run the full pytest and Node suites from the repository root. Test output
and exact counts are recorded in [docs/progress.md](./progress.md).

Windows-built directory bundle and physical/VM Windows acceptance execution are
pending release gates. This software/runbook does not constitute a deployed,
accepted Windows release. Other milestones' previously recorded gates remain.
