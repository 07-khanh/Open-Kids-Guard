# Privacy notice and field inventory

This household/lab system collects usage metadata to help a parent and child
understand computer use and apply visible, agreed rules. **Zero third-party
telemetry. Zero content inspection.** It does not collect page text, full URLs,
window titles, keystrokes, screenshots, messages, emails or document contents.
The extension reads only the active/navigating top-level tab hostname for timing,
complementary cached-page navigation blocking (`webNavigation` +
`declarativeNetRequest`), and browser-only blocked-navigation reporting
(`POST /api/v1/extension/blocked-navigation`), using device-scoped policy
snapshots from the trusted LAN server and a 12-hour device-scoped bearer token
stored in `chrome.storage.local[v1Session]` (so protection survives MV3
service-worker suspension and browser restarts within the 12-hour TTL; cleared
immediately on `401`, token expiry, or manual disconnect; no URL paths, query
strings, page DOM, or titles are read). Full hostnames are transient for
DNS/enforcement; reporting uses a bundled Public Suffix List to retain
registrable domains. Unknown domains are allowed by default.

Data travels only to the parent-controlled HTTPS LAN server and authenticated
127.0.0.1 IPC. The server's `/kids/` setup page and `/api/v1/server/binding-info`
endpoint expose only public-trust artifacts (`OGK-Agent-Windows.zip`,
`public-trust.zip`, certificate SHA-256 fingerprint, Ed25519 public keys, and
verified LAN addresses) with zero secrets or child data. Legacy UDP port `8889`
LAN broadcast discovery is disabled by default on provisioned v1 HTTPS servers.
Ordinary DNS forwarding to the configured LAN/lab resolver and
SafeSearch DNS queries are necessary name resolution, separate from prohibited
telemetry; the resolver can see those queries. No cloud history, classification,
analytics, relay or crash-reporting service is used. Installing dependencies at
build time is not an activity-data transmission path.

P = owning parent; C = device-bound child-view of its own reports/audit/requests;
A = installation administrator (accounts/installation only, no automatic child
activity access); S = backend/service processing. Parents cannot read another
parent's resources, children cannot read siblings, and extensions have only
pulse/status/device-notice scope. Administrator filesystem/key access is a
privileged operational responsibility, not an activity API role; any broader
access must be explicitly authorized and audited. Keep a local access record
without copying activity into logs.

The table lists every persisted v1 column individually. JSON document fields
are expanded in the protocol inventory below. Repeated foreign keys are listed
because each persisted copy has an ownership or delivery purpose. The separate
legacy schema is retired from the active v1 portals and is described below;
legacy data is never automatically copied into v1.

See [legal-use and lifecycle procedures](./docs/lifecycle-and-release.md) for
consent/child notice, prohibition on covert monitoring, deletion, backup expiry
and restore safeguards. Backups are disabled by default; opt-in local encrypted
backups expire within seven days and all pre-deletion copies must be destroyed
on profile deletion. See [Windows acceptance](./docs/windows-acceptance.md) for
the pending build and VM checks. Consent and deletion do not authorize additional
content collection.

Storage codes: SQL = queryable SQLite metadata under server filesystem ACLs and
full-disk encryption; it is **not** whole-database AES encryption. GCM = per-field
AES-GCM with unique nonce/key ID, external environment-provided server key.
HASH = one-way SHA-256 random-capability digest, or Argon2id password/PIN hash.
Policy integrity is Ed25519, independently of TLS and the encryption key.
All profile-scoped retention below ends immediately on profile deletion, except
minimal wipe tombstones. Cleanup runs at startup and hourly; deadlines describe
the data age at cleanup, so allow up to one hour scheduling delay. Pending wipe
status remains visible while an offline device has not acknowledged erasure.

| Persisted field | Purpose | Retention | Storage protection | Access |
| --- | --- | --- | --- | --- |
| `v1_households.id` | Stable record identity | Installation lifetime | SQL | P; A installation metadata |
| `v1_households.timezone` | Interpret prospective household schedule and daily boundaries | Installation lifetime | SQL | P; A installation metadata |
| `v1_accounts.id` | Stable record identity | Account lifetime; child-view erased with child | SQL | A account metadata; S hashes/lockout; P own login |
| `v1_accounts.username` | Local account sign-in identifier | Account lifetime; child-view erased with child | SQL | A account metadata; S hashes/lockout; P own login |
| `v1_accounts.password_hash` | Verify password without retaining plaintext | Account lifetime; child-view erased with child | HASH | A account metadata; S hashes/lockout; P own login |
| `v1_accounts.role` | Enforce parent, child-view or installation-admin permissions | Account lifetime; child-view erased with child | SQL | A account metadata; S hashes/lockout; P own login |
| `v1_accounts.household_id` | Installation ownership boundary | Account lifetime; child-view erased with child | SQL | A account metadata; S hashes/lockout; P own login |
| `v1_accounts.parent_id` | Authorize the owning parent | Account lifetime; child-view erased with child | SQL | A account metadata; S hashes/lockout; P own login |
| `v1_accounts.child_id` | Bind records to the child profile | Account lifetime; child-view erased with child | SQL | A account metadata; S hashes/lockout; P own login |
| `v1_accounts.failures` | Persist failed-login/PIN count | Account lifetime; child-view erased with child | SQL | A account metadata; S hashes/lockout; P own login |
| `v1_accounts.locked_until` | Persist fifteen-minute lockout deadline | Account lifetime; child-view erased with child | SQL | A account metadata; S hashes/lockout; P own login |
| `v1_children.id` | Stable record identity | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_children.parent_id` | Authorize the owning parent | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_children.name` | Display the child profile name | Until profile deletion; operational/replay state | GCM | P/C own transparency where exposed; S |
| `v1_devices.id` | Stable record identity | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_devices.child_id` | Bind records to the child profile | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_devices.parent_id` | Authorize the owning parent | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_devices.fingerprint` | Enrollment metadata only; never device authentication | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_devices.revoked` | Reject revoked device or token authority | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_devices.last_seen` | Show most recent authenticated device contact | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_login_rates.ip` | Throttle local sign-in source address | One day since throttle window start | SQL | S only |
| `v1_login_rates.window` | Persist throttle window start | One day since throttle window start | SQL | S only |
| `v1_login_rates.attempts` | Persist source-IP attempt count | One day since throttle window start | SQL | S only |
| `v1_sessions.digest` | Authenticate an opaque capability by SHA-256 digest | 12h absolute; cleanup on next hourly pass | HASH | S only; bearer cookie to session holder |
| `v1_sessions.account_id` | Bind session to authenticated local account | 12h absolute; cleanup on next hourly pass | SQL | S only; bearer cookie to session holder |
| `v1_sessions.csrf_digest` | Verify synchronizer CSRF token | 12h absolute; cleanup on next hourly pass | HASH | S only; bearer cookie to session holder |
| `v1_sessions.expires` | Enforce credential/pairing expiry | 12h absolute; cleanup on next hourly pass | SQL | S only; bearer cookie to session holder |
| `v1_sessions.device_id` | Bind records or credentials to one enrolled device | 12h absolute; cleanup on next hourly pass | SQL | S only; bearer cookie to session holder |
| `v1_pairings.digest` | Authenticate an opaque capability by SHA-256 digest | 10m usable; row until use/re-pair/profile deletion | HASH | P pairing code; S digest; enrolling agent submits code |
| `v1_pairings.child_id` | Bind records to the child profile | 10m usable; row until use/re-pair/profile deletion | SQL | P pairing code; S digest; enrolling agent submits code |
| `v1_pairings.parent_id` | Authorize the owning parent | 10m usable; row until use/re-pair/profile deletion | SQL | P pairing code; S digest; enrolling agent submits code |
| `v1_pairings.device_id` | Bind records or credentials to one enrolled device | 10m usable; row until use/re-pair/profile deletion | SQL | P pairing code; S digest; enrolling agent submits code |
| `v1_pairings.expires` | Enforce credential/pairing expiry | 10m usable; row until use/re-pair/profile deletion | SQL | P pairing code; S digest; enrolling agent submits code |
| `v1_device_tokens.digest` | Authenticate an opaque capability by SHA-256 digest | 15m access / 30d refresh authority; digests until profile deletion for reuse protection | HASH | S only; originating agent receives plaintext once |
| `v1_device_tokens.device_id` | Bind records or credentials to one enrolled device | 15m access / 30d refresh authority; digests until profile deletion for reuse protection | SQL | S only; originating agent receives plaintext once |
| `v1_device_tokens.family` | Detect refresh-token family reuse | 15m access / 30d refresh authority; digests until profile deletion for reuse protection | SQL | S only; originating agent receives plaintext once |
| `v1_device_tokens.kind` | Distinguish access versus rotating refresh authority | 15m access / 30d refresh authority; digests until profile deletion for reuse protection | SQL | S only; originating agent receives plaintext once |
| `v1_device_tokens.expires` | Enforce credential/pairing expiry | 15m access / 30d refresh authority; digests until profile deletion for reuse protection | SQL | S only; originating agent receives plaintext once |
| `v1_device_tokens.used` | Detect reuse of consumed refresh token | 15m access / 30d refresh authority; digests until profile deletion for reuse protection | SQL | S only; originating agent receives plaintext once |
| `v1_device_tokens.revoked` | Reject revoked device or token authority | 15m access / 30d refresh authority; digests until profile deletion for reuse protection | SQL | S only; originating agent receives plaintext once |
| `v1_policies.id` | Stable record identity | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_policies.device_id` | Bind records or credentials to one enrolled device | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_policies.version` | Reject policy rollback | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_policies.envelope` | Ed25519-signed effective policy and ownership bindings (expanded below) | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_audit.id` | Stable record identity | 90 days from ts | SQL | P/C own transparency where exposed; S |
| `v1_audit.parent_id` | Authorize the owning parent | 90 days from ts | SQL | P/C own transparency where exposed; S |
| `v1_audit.child_id` | Bind records to the child profile (nullable; `NULL` for parent-scoped `data_deleted` records containing zero child PII) | 90 days from ts | SQL | P/C own transparency where exposed; S |
| `v1_audit.ts` | Order and expire records at their UTC event time | 90 days from ts | SQL | P/C own transparency where exposed; S |
| `v1_audit.document` | Typed canonical protocol state (expanded below); not arbitrary content | 90 days from ts | SQL | P/C own transparency where exposed; S |
| `v1_activity.delivery_id` | Deduplicate delivery without altering the seven F3 event fields | 90 days from ts | SQL | P/C own transparency where exposed; S |
| `v1_activity.device_id` | Bind records or credentials to one enrolled device | 90 days from ts | SQL | P/C own transparency where exposed; S |
| `v1_activity.child_id` | Bind records to the child profile | 90 days from ts | SQL | P/C own transparency where exposed; S |
| `v1_activity.ts` | Order and expire records at their UTC event time | 90 days from ts | SQL | P/C own transparency where exposed; S |
| `v1_activity.type` | Explain the allowed activity/security event kind | 90 days from ts | SQL | P/C own transparency where exposed; S |
| `v1_activity.subject` | App basename or PSL-minimized registrable domain; fixed basename for machine events | 90 days from ts | SQL | P/C own transparency where exposed; S |
| `v1_activity.duration_sec` | Measure completed app/domain interval in seconds | 90 days from ts | SQL | P/C own transparency where exposed; S |
| `v1_activity.policy_id` | Explain which signed policy produced the event | 90 days from ts | SQL | P/C own transparency where exposed; S |
| `v1_activity.canonical` | Exact seven-field F3 event for deduplication and shared reports | 90 days from ts | SQL | P/C own transparency where exposed; S |
| `v1_requests.id` | Stable record identity | 90 days from RequestState.created_at; undated expires on cleanup | SQL | P/C own transparency where exposed; S |
| `v1_requests.child_id` | Bind records to the child profile | 90 days from RequestState.created_at; undated expires on cleanup | SQL | P/C own transparency where exposed; S |
| `v1_requests.reason` | Child-authored request or appeal; never inspected content | 90 days from RequestState.created_at; undated expires on cleanup | GCM | P/C own transparency where exposed; S |
| `v1_requests.feedback` | Parent-authored response to the child | 90 days from RequestState.created_at; undated expires on cleanup | GCM | P/C own transparency where exposed; S |
| `v1_domain_attribution.delivery_id` | Deduplicate delivery without altering the seven F3 event fields | With activity (90 days) | SQL | P/C own transparency where exposed; S |
| `v1_domain_attribution.category` | Classify measured domain duration before hostname minimization | With activity (90 days) | SQL | P/C own transparency where exposed; S |
| `v1_activity_metadata.delivery_id` | Join additive metadata to its closed F3 activity row | With activity (90 days) | SQL | P/C own transparency where exposed; S |
| `v1_activity_metadata.source` | Distinguish confirmed `browser_navigation` blocks from `dns_filter` episodes | With activity (90 days) | SQL | P/C own transparency where exposed; S |
| `v1_activity_metadata.app_sha256` | Group verified renamed executables in reports without storing file paths | With activity (90 days) | SQL | P/C own transparency where exposed; S |
| `v1_heartbeat_usage.device_id` | Bind records or credentials to one enrolled device | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_heartbeat_usage.period_id` | Identify quota day without permitting duplicate resets | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_heartbeat_usage.used_seconds` | Cumulative device-seconds; independent of app/domain intervals | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_request_states.request_id` | Bind request state or audit to its request | With request (90 days) | SQL | P/C own transparency where exposed; S |
| `v1_request_states.device_id` | Bind records or credentials to one enrolled device | With request (90 days) | SQL | P/C own transparency where exposed; S |
| `v1_request_states.created_at` | Creation UTC for retention and chronological state | With request (90 days) | SQL | P/C own transparency where exposed; S |
| `v1_request_states.status` | Display pending/applied/failed/expired command or request decision state | With request (90 days) | SQL | P/C own transparency where exposed; S |
| `v1_request_states.decided_at` | Decision UTC for accountability | With request (90 days) | SQL | P/C own transparency where exposed; S |
| `v1_request_states.command_id` | Bind grant/request/receipt to exactly one command | With request (90 days) | SQL | P/C own transparency where exposed; S |
| `v1_request_contexts.request_id` | Bind structured appeal target to its request | With request (90 days) | SQL | P/C own transparency where exposed; S |
| `v1_request_contexts.target_type` | Distinguish structured `domain`, `app`, or `time` appeal target | With request (90 days) | SQL | P/C own transparency where exposed; S |
| `v1_request_contexts.subject` | Validated registrable domain or executable basename (zero URLs or paths) | With request (90 days) | SQL | P/C own transparency where exposed; S |
| `v1_request_contexts.block_kind` | Distinguish policy/category/site-limit/curfew block context for parent review | With request (90 days) | SQL | P/C own transparency where exposed; S |
| `v1_commands.id` | Stable record identity | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_commands.device_id` | Bind records or credentials to one enrolled device | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_commands.sequence` | Order device commands and reject stale manual changes | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_commands.document` | Typed canonical protocol state (expanded below); not arbitrary content | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_commands.status` | Display pending/applied/failed/expired command or request decision state | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_commands.acknowledgement` | Durable bound command result; no activity content | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_commands.wipe_digest` | Authorize only the bound wipe receipt | Until profile deletion; operational/replay state | HASH | P/C own transparency where exposed; S |
| `v1_quota_grants.command_id` | Bind grant/request/receipt to exactly one command | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_quota_grants.child_id` | Bind records to the child profile | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_quota_grants.period_id` | Identify quota day without permitting duplicate resets | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_quota_grants.seconds` | One-time named quota increment | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_child_pins.device_id` | Bind records or credentials to one enrolled device | Until profile deletion; operational/replay state | SQL | S hash only; P sets/resets PIN |
| `v1_child_pins.pin_hash` | Verify device-bound child PIN with Argon2id | Until profile deletion; operational/replay state | HASH | S hash only; P sets/resets PIN |
| `v1_child_pins.failures` | Persist failed-login/PIN count | Until profile deletion; operational/replay state | SQL | S hash only; P sets/resets PIN |
| `v1_child_pins.locked_until` | Persist fifteen-minute lockout deadline | Until profile deletion; operational/replay state | SQL | S hash only; P sets/resets PIN |
| `v1_extension_credentials.digest` | Authenticate an opaque capability by SHA-256 digest | 12h absolute; cleanup on next hourly pass | HASH | S; originating child browser only |
| `v1_extension_credentials.device_id` | Bind records or credentials to one enrolled device | 12h absolute; cleanup on next hourly pass | SQL | S; originating child browser only |
| `v1_extension_credentials.expires` | Enforce credential/pairing expiry | 12h absolute; cleanup on next hourly pass | SQL | S; originating child browser only |
| `v1_extension_credentials.last_pulse` | Expire transient browser attribution and show freshness | 12h absolute; cleanup on next hourly pass | SQL | S; originating child browser only |
| `v1_security.id` | Stable record identity | 30 days from ts | SQL | S; broader diagnostic access requires explicit authorization and audit |
| `v1_security.device_id` | Bind records or credentials to one enrolled device | 30 days from ts | SQL | S; broader diagnostic access requires explicit authorization and audit |
| `v1_security.child_id` | Bind records to the child profile | 30 days from ts | SQL | S; broader diagnostic access requires explicit authorization and audit |
| `v1_security.ts` | Order and expire records at their UTC event time | 30 days from ts | SQL | S; broader diagnostic access requires explicit authorization and audit |
| `v1_security.document` | Typed canonical protocol state (expanded below); not arbitrary content | 30 days from ts | SQL | S; broader diagnostic access requires explicit authorization and audit |
| `v1_quota_periods.child_id` | Bind records to the child profile | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_quota_periods.document` | Typed canonical protocol state (expanded below); not arbitrary content | Until profile deletion; operational/replay state | SQL | P/C own transparency where exposed; S |
| `v1_collection_health.device_id` | Bind records or credentials to one enrolled device | Until profile deletion; operational/replay state | SQL | P minimized gap counts; S |
| `v1_collection_health.document` | Typed canonical protocol state (expanded below); not arbitrary content | Until profile deletion; operational/replay state | SQL | P minimized gap counts; S |
| `v1_device_app_inventory.device_id` | Bind path-free discovered app catalog to one enrolled device | Until profile deletion; operational/replay state | SQL | P own device picker; S |
| `v1_device_app_inventory.updated_at` | Record last verified inventory sync timestamp | Until profile deletion; operational/replay state | SQL | P own device picker; S |
| `v1_device_app_inventory.document` | Path-free app catalog (`process_name`, `display_name`, `sha256`, `observed_names`, `source`; zero file paths or window titles) | Until profile deletion; operational/replay state | SQL | P own device picker; S |
| `v1_deletion_wipes.device_id` | Bind records or credentials to one enrolled device | Pending: until applied; completed: 90 days | SQL | P opaque status; bound agent wipe/receipt only; S digests |
| `v1_deletion_wipes.parent_id` | Authorize the owning parent | Pending: until applied; completed: 90 days | SQL | P opaque status; bound agent wipe/receipt only; S digests |
| `v1_deletion_wipes.deletion_id` | Group minimal wipe delivery after erasure | Pending: until applied; completed: 90 days | SQL | P opaque status; bound agent wipe/receipt only; S digests |
| `v1_deletion_wipes.created_at` | Creation UTC for retention and chronological state | Pending: until applied; completed: 90 days | SQL | P opaque status; bound agent wipe/receipt only; S digests |
| `v1_deletion_wipes.command` | Typed bound wipe command only; opaque former child ID required for binding | Pending: until applied; completed: 90 days | SQL | P opaque status; bound agent wipe/receipt only; S digests |
| `v1_deletion_wipes.delivery_digests` | SHA-256 former bearer digests usable ONLY for wipe retrieval/receipt | Pending: until applied; completed: 90 days | HASH | P opaque status; bound agent wipe/receipt only; S digests |
| `v1_deletion_wipes.prior_receipts` | Digest, command ID and sequence of already-issued wipe tickets; receipt-only authority during deletion race | Pending: until applied; completed: 90 days | HASH + SQL bindings | S; former ticket holder may acknowledge only its exact wipe |
| `v1_deletion_wipes.acknowledgement` | Durable bound command result; no activity content | Pending: until applied; completed: 90 days | SQL | P opaque status; bound agent wipe/receipt only; S digests |
| `v1_deletion_wipes.completed_at` | Expire completed wipe receipt after 90 days | Pending: until applied; completed: 90 days | SQL | P opaque status; bound agent wipe/receipt only; S digests |

## Typed JSON and wire-field inventory

These are the expanded contents of `canonical`, `document`, `envelope`, `command`
and encrypted local protocol records above. F3's exact seven fields already
appear individually as activity columns: `ts`, `device_id`, `child_id`, `type`,
`subject`, `duration_sec`, `policy_id`; the JSON copy has the same purposes,
90-day retention and P/C access. A server timestamp is UTC; a duration is seconds.
The optional category and delivery IDs stay in the envelope, never in `subject`.

| Field (qualified by record) | Purpose | Retention | Protection | Access |
| --- | --- | --- | --- | --- |
| DeliveredEvent.idempotency_key | Exactly-once server insertion on retry | Activity 90d | SQL/server ACL; local GCM | S; bound agent |
| DeliveredEvent.attribution_category | Preserve six-category attribution after minimization | Activity 90d | SQL/local GCM | P/C/S |
| ActivityBatch.schema_version | Validate wire format | In flight; not stored as a batch | TLS | S/agent |
| ActivityBatch.batch_id | Match receipt to upload | In flight / queued retry ≤30d | TLS/local GCM | S/agent |
| ActivityBatch.device_id | Bind batch to authenticated device | In flight / queued retry ≤30d | TLS/local GCM | S/agent |
| ActivityBatch.child_id | Reject mixed-profile batch | In flight / queued retry ≤30d | TLS/local GCM | S/agent |
| ActivityBatch.events | Bounded list of minimal events | Retry queue ≤30d; server 90d | TLS/GCM/SQL | P/C events; S |
| BatchReceipt.batch_id | Bind upload acknowledgement | Delivery transaction only | TLS | S/agent |
| BatchReceipt.receipts | Per-event idempotency_key and accepted/duplicate/conflict/deleted_profile status | Delivery transaction only | TLS | S/agent |
| AuditLog.audit_id | Stable audit record identity | 90d | SQL/local GCM | P/C/S |
| AuditLog.ts | Change time | 90d | SQL/local GCM | P/C/S |
| AuditLog.actor.principal_id | Identify authenticated actor | 90d | SQL/local GCM | P/C/S |
| AuditLog.actor.role | Explain actor authority | 90d | SQL/local GCM | P/C/S |
| AuditLog.actor.parent_id | Actor ownership scope | 90d | SQL/local GCM | P/C/S |
| AuditLog.actor.child_id | Optional child-view actor scope | 90d | SQL/local GCM | P/C/S |
| AuditLog.source_ip | Explain origin of rule/credential changes | 90d | SQL/local GCM | P/C/S |
| AuditLog.parent_id | Bind owning parent | 90d | SQL/local GCM | P/C/S |
| AuditLog.child_id | Bind affected child | 90d | SQL/local GCM | P/C/S |
| AuditLog.action | Allowlisted change kind | 90d | SQL/local GCM | P/C/S |
| AuditLog.before | Previous allowlisted snapshot (fields below) | 90d | SQL/local GCM | P/C/S |
| AuditLog.after | Resulting allowlisted snapshot (fields below) | 90d | SQL/local GCM | P/C/S |
| AuditSnapshot.policy | Exact signed rule values, expanded below | Audit 90d | SQL/local GCM | P/C/S |
| AuditSnapshot.role | Changed permission | Audit 90d | SQL/local GCM | P/C/S |
| AuditSnapshot.child_id | Affected profile binding | Audit 90d | SQL/local GCM | P/C/S |
| AuditSnapshot.device_id | Affected device binding | Audit 90d | SQL/local GCM | P/C/S |
| AuditSnapshot.enabled | Before/after enabled state | Audit 90d | SQL/local GCM | P/C/S |
| AuditSnapshot.grant_seconds | Named quota change | Audit 90d | SQL/local GCM | P/C/S |
| AuditSnapshot.schedule_expires_at | Explicit exception deadline | Audit 90d | SQL/local GCM | P/C/S |
| AuditSnapshot.request_id | Bind request decision | Audit 90d | SQL/local GCM | P/C/S |
| AuditSnapshot.request_status | Explain decision state | Audit 90d | SQL/local GCM | P/C/S |
| AuditSnapshot.command_action | Explain exact command/review action | Audit 90d | SQL/local GCM | P/C/S |
| SecurityEvent.security_event_id | Deduplicate diagnostics | Server/queue ≤30d | SQL/local GCM | S |
| SecurityEvent.ts | Time/retention of fault | Server/queue ≤30d | SQL/local GCM | S |
| SecurityEvent.device_id | Bind diagnostic to device | Server/queue ≤30d | SQL/local GCM | S |
| SecurityEvent.child_id | Bind diagnostic to profile | Server/queue ≤30d | SQL/local GCM | S |
| SecurityEvent.type | Allowlisted clock/visibility/network/enforcement fault | Server/queue ≤30d | SQL/local GCM | S |
| SecurityEvent.policy_id | Identify rejected/effective rule version | Server/queue ≤30d | SQL/local GCM | S |
| SecurityEvent.reason_code | Fixed diagnostic code; no free-form content | Server/queue ≤30d | SQL/local GCM | S |
| ClockTamperEvent.previous_wall_time | Compare prior trusted expectation | Server/queue ≤30d | SQL/local GCM | S |
| ClockTamperEvent.observed_wall_time | Diagnose wall-clock tampering | Server/queue ≤30d | SQL/local GCM | S |
| ClockTamperEvent.elapsed_monotonic_sec | Explain trusted elapsed time | Server/queue ≤30d | SQL/local GCM | S |
| CollectionHealth.gaps | Counts by fixed kind/admission-or-retention-loss; no raw subjects | Profile lifetime | SQL/local GCM | P/C/S |
| Policy.schema_version | Validate canonical signing format | Profile lifetime; cache until replacement/wipe | Ed25519 + SQL/local GCM | P/C/S/agent |
| Policy.policy_id | Stable signed-policy identity | Same | Same | Same |
| Policy.parent_id | Signature ownership binding | Same | Same | Same |
| Policy.child_id | Signature profile binding | Same | Same | Same |
| Policy.device_id | Signature device binding | Same | Same | Same |
| Policy.policy_version | Reject tampering/rollback | Same | Same | Same |
| Policy.key_id | Select trusted signing public key | Same | Same | Same |
| Policy.issued_at | Validate issuance | Same | Same | Same |
| Policy.expires_at | Seven-day offline deadline | Same | Same | Same |
| Policy.timezone | Household IANA schedule/reset zone | Same | Same | Same |
| Policy.daily_quotas.weekday_seconds | Weekday overall budget | Same | Same | Same |
| Policy.daily_quotas.weekend_seconds | Weekend overall budget | Same | Same | Same |
| Policy.weekly_schedule | 336 half-hour allowed slots | Same | Same | Same |
| Policy.app_rules[].process_name | Enrolled executable basename | Same | Same | Same |
| Policy.app_rules[].sha256 | Recognize enrolled renamed binary | Same | Same | Same |
| Policy.app_rules[].action | Allow/ask/block decision | Same | Same | Same |
| Policy.app_rules[].daily_limit_seconds | Optional named app allowance | Same | Same | Same |
| Policy.app_rules[].group | Optional desktop application group (`study`, `games`, `entertainment`, `social`, `other`) | Same | Same | Same |
| Policy.app_group_rules[].group | Shared desktop application group identifier | Same | Same | Same |
| Policy.app_group_rules[].daily_limit_seconds | Optional shared daily budget across enrolled apps in that group | Same | Same | Same |
| Policy.domain_rules[].domain | Explicit domain-label rule | Same | Same | Same |
| Policy.domain_rules[].category | Rule's six-category classification | Same | Same | Same |
| Policy.domain_rules[].action | Allow/ask/block decision | Same | Same | Same |
| Policy.domain_rules[].include_subdomains | Label-boundary inheritance | Same | Same | Same |
| Policy.domain_rules[].daily_limit_seconds | Optional named domain allowance | Same | Same | Same |
| Policy.category_rules[].category | One of six required classifications | Same | Same | Same |
| Policy.category_rules[].action | Default category decision | Same | Same | Same |
| Policy.category_rules[].daily_limit_seconds | Optional category allowance | Same | Same | Same |
| Policy.nt6_allowlist.school_portals | Parent-controlled immutable school safety destinations | Same | Same | Same |
| Policy.nt6_allowlist.hotline_domain | Fixed tongdai111.vn safety destination (Hotline 111; 111.vn / vietsi.net are not exempted) | Same | Same | Same |
| Policy.nt6_allowlist.os_emergency | Always-on OS emergency exemption | Same | Same | Same |
| Policy.safesearch[].provider | Declared Google/Bing support | Same | Same | Same |
| Policy.safesearch[].query_domains | Provider DNS names to map | Same | Same | Same |
| Policy.safesearch[].cname | Required SafeSearch mapping | Same | Same | Same |
| SignedPolicyEnvelope.signature | Ed25519 signature over canonical policy | Same | Same | Same |
| Command.schema_version | Validate typed command format | Ordinary: profile lifetime; wipe: pending then 90d | SQL/local GCM + pinned TLS | S/bound agent; P status |
| Command.command_id | Exactly-once command identity | Same | Same | Same |
| Command.device_id | Delivery binding | Same | Same | Same |
| Command.child_id | Prevent cross-profile application | Same | Same | Same |
| Command.sequence | Ordering and replay rejection | Same | Same | Same |
| Command.issued_at | Command validity start | Same | Same | Same |
| Command.expires_at | Explicit action deadline (wipe delivery 100 years) | Same | Same | Same |
| Command.action | Only the named lock/unlock/grant/exception/wipe operation | Same | Same | Same |
| Add15Minutes.added_seconds | Fixed 900s increment | Profile lifetime; daily effect ends midnight | SQL/local GCM | P/C/S/agent |
| Add15Minutes.scope | Only child_daily_quota | Same | Same | Same |
| Add15Minutes.period_id | Prevent grant on another quota day | Same | Same | Same |
| ScheduleException.scope | Only device_schedule | Profile lifetime; effect until explicit expiry | SQL/local GCM | P/C/S/agent |
| WipeLocalData.deletion_id | Bind wipe to requested deletion | Pending then 90d after applied | SQL/local GCM | P status/S/agent |
| CommandAcknowledgement.command_id | Bind receipt to command | Ordinary profile lifetime; wipe pending then server 90d | SQL/local GCM | P status/S/agent |
| CommandAcknowledgement.device_id | Bind receipt to device | Same | Same | Same |
| CommandAcknowledgement.sequence | Reject wrong receipt ordering | Same | Same | Same |
| CommandAcknowledgement.ts | Application/result time | Same | Same | Same |
| CommandAcknowledgement.status | Pending/applied/expired/failed evidence | Same | Same | Same |
| CommandAcknowledgement.error_code | Fixed failure reason only | Same | Same | Same |
| HeartbeatRequest.schema_version | Validate heartbeat | In flight; counters/receipts stored separately | TLS/local GCM counters | S/agent |
| HeartbeatRequest.device_id | Device authentication binding | Same | Same | Same |
| HeartbeatRequest.child_id | Profile authentication binding | Same | Same | Same |
| HeartbeatRequest.ts | Agent's trusted time observation | Same | Same | Same |
| HeartbeatRequest.policy_version | Find newer effective policy | Same | Same | Same |
| HeartbeatRequest.period_id | Quota day binding | Same | Same | Same |
| HeartbeatRequest.local_used_seconds | Cumulative device use reconciliation | Profile lifetime quota state | SQL/local GCM | P/C aggregates; S/agent |
| HeartbeatRequest.last_command_sequence | Retry ordered command delivery | Profile lifetime replay state | SQL/local GCM | S/agent |
| HeartbeatRequest.tray_visible | Gate visible operation | In flight / live session | TLS/IPC | S/agent |
| HeartbeatRequest.acknowledgements | Bound command receipts | As receipt retention above | TLS/SQL/local GCM | S/agent; P status |
| HeartbeatResponse.server_time | Authenticated trusted-time anchor | Latest anchor until replacement/wipe | TLS/local GCM | S/agent |
| HeartbeatResponse.heartbeat_interval_sec | Fixed sixty-second cadence | In flight | TLS | S/agent |
| HeartbeatResponse.latest_policy_version | Trigger policy fetch | In flight | TLS | S/agent |
| HeartbeatResponse.quota.period_id | Match authoritative quota period | Latest snapshot until replacement/wipe | TLS/local GCM | P/C/S/agent |
| HeartbeatResponse.quota.day | Household reporting date | Same | Same | Same |
| HeartbeatResponse.quota.limit_seconds | Effective named daily budget | Same | Same | Same |
| HeartbeatResponse.quota.used_seconds | Shared device-seconds consumption | Same | Same | Same |
| HeartbeatResponse.quota.remaining_seconds | Explain available time | Same | Same | Same |
| HeartbeatResponse.commands | Durable pending typed commands | As command retention above | TLS/local GCM | S/agent; P status |
| ChildAppeal.request_id | Deduplicate voice/appeal | Local queue ≤30d; server request 90d | Local/server GCM reason | P/C/S |
| ChildAppeal.session_id | Bind local request to user session | Session; request contains resolved device, not IPC secret | Authenticated IPC | Agent/companion |
| ChildAppeal.kind | More-time or block appeal | Local queue ≤30d; request 90d | Local/server GCM | P/C/S |
| ChildAppeal.target_type | App versus domain appeal | Same | Same | Same |
| ChildAppeal.subject | Minimal basename/domain appeal target | Same | Same | Same |
| LocalSession.session_id | Rotate per-session IPC binding | Session only; handoff removed after pickup | ACL handoff; local bearer | SYSTEM + intended child SID |
| LocalSession.windows_session_id | Prevent cross-session control | Session only | Same | Same |
| LocalSession.user_sid | Intended Windows account binding | Session only | Same | Same |
| LocalSession.issued_at | Session issue time | Session only | Same | Same |
| LocalSession.token | Random loopback capability, never device refresh secret | Session only, rotated on restart | ACL handoff; never server | SYSTEM + intended child SID |
| SessionObservation.unlocked | Count only unlocked session | Latest sample in RAM | User-session/IPC boundary | Agent/companion |
| SessionObservation.idle_seconds | Stop at five minutes without input | Latest sample in RAM | Same | Same |
| foreground app basename | Attribute active app, not window title or path history | Latest observation; completed F3 interval ≤90d | Local GCM for interval | P/C reports; agent |
| foreground app PID | Resolve enrolled SHA-256 identity in the same user session without persisting paths | Latest sample in RAM (never persisted or uploaded) | Authenticated IPC | Agent/companion |
| active browser hostname/browser | Domain attribution; browser is chrome.exe/msedge.exe | Server RAM ≤10s; agent current observation only | Scoped TLS pulse; no persisted full hostname | Bound browser/agent; S |
| TimingPulse.navigation_enforcing / policy_version | Suppress duplicate companion popups only while the focused browser extension enforces the matching policy version | Server RAM ≤10s | Scoped TLS pulse | Bound browser/agent; S |
| Extension session & policy snapshot (`v1Session` in `chrome.storage.local`; active cache in `chrome.storage.session`) | Deliver device-scoped domain/category rules, immutable exemptions, and 12h bearer credential across MV3 worker suspension/browser restarts; cleared on `401`, token expiry, or manual disconnect (expired policy clears DNR immediately while keeping a still-valid credential so sync recovers when the server returns) | At most 12h credential TTL; policy expires per signed `expires_at` | Browser profile storage + scoped TLS; no agent credentials | Bound browser extension; S |
| Extension local status (`v1Status`, `trustedOrigin`, `everConnected`) | Display connected/offline/expired/disconnected state and pinned `/child/` origin | Browser `chrome.storage.local` (non-secret; zero tokens or browsing history) | Local browser profile storage | Child browser UI |
| DNS qname, qtype, answers, TTL | Resolve/block A/AAAA/CNAME; SafeSearch | RAM DNS cache until TTL/timeout/stop | Loopback DNS + LAN upstream | Agent/resolver |
| BlockExplanation.explanation_id | Match displayed notice/acknowledgement | Live bounded UI queue only | Authenticated IPC | Intended child/agent |
| BlockExplanation.session_id | Correct user session for notice | Same | Same | Same |
| BlockExplanation.target_type | Explain app versus domain block | Same | Same | Same |
| BlockExplanation.subject | Basename/domain being blocked | Same | Same | Same |
| BlockExplanation.reason_code | Explain rule/quota/schedule/manual lock | Same | Same | Same |
| BlockExplanation.rule_author | Parent authored the restriction | Same | Same | Same |
| BlockExplanation.policy_id | Explain effective rule version | Same | Same | Same |
| RemainingTime.session_id | Bind status to companion session | Live IPC response | Authenticated IPC | Child/agent |
| RemainingTime.child_id | Own-profile status binding | Same | Same | Same |
| RemainingTime.remaining_seconds | Child-visible time | Same | Same | Same |
| RemainingTime.source | Online shared/offline local/expired fail-open disclosure | Same | Same | Same |
| RemainingTime.locked | Explain active restriction | Same | Same | Same |
| TrayHeartbeat.ts | Bound liveness deadline | Latest sample | Authenticated IPC | Agent/companion |
| TrayHeartbeat.icon_visible | Enforce stop-on-no-visible-icon | Latest sample | Same | Same |
| TrayState.state | Visible/recovering/stopped | Latest sample | Same | Same |
| TrayState.reason_code | Fixed visibility failure explanation | Latest sample | Same | Same |

Heartbeat response identity/schema fields repeat the request identity meanings.
Batch `event(s)` and receipt containers contain only the fields expanded here;
there is no arbitrary text payload. Tray heartbeat/state `session_id` repeats the
LocalSession binding. Form username/password/PIN and pairing-code plaintext are
in-memory TLS inputs only; server storage is the respective hash/digest. Child
names, request reasons and feedback are deliberately entered text, not extracted
from computer content. Do not put sensitive unrelated information in them.

## Local protection and operational state

All local SQLite state/outbox payloads use AES-GCM with unique nonces, a format
and key ID bound as authenticated data, and a SYSTEM DPAPI-wrapped local key.
Directory/WAL/SHM ACLs are SYSTEM/Admin only. The companion never receives the
cache or privileged credentials. Local metadata keys, outbox IDs/kinds/ages and
charged byte counters are queryable only inside that protected directory.

| Local field | Purpose | Retention | Protection | Access |
| --- | --- | --- | --- | --- |
| state.key | Typed state lookup; not activity subject | Until replaced/wipe | ACL | SYSTEM |
| state.value | Encrypted policy/counter/protocol snapshots below | Per value below | GCM + DPAPI/ACL | SYSTEM |
| outbox.id | Stable per-event/appeal/receipt retry ID | Raw queue ≤30 trusted days; ack until delivered | ACL; payload GCM | SYSTEM |
| outbox.kind | Route activity/security/appeal/ack | Same | Same | Same |
| outbox.value | Typed minimal event/appeal/receipt | Same | Same | Same |
| quarantine.id / kind / reason / value | Preserve permanently rejected (HTTP 422/409) outbox items without blocking valid sync or silently dropping evidence | Bounded ≤30 trusted days; erased on wipe | ACL; payload GCM + DPAPI | SYSTEM |
| outbox_age.id | Join admission age to queued delivery | With outbox | ACL | SYSTEM |
| outbox_age.added | Trusted age for thirty-day retention | With outbox | ACL | SYSTEM |
| queue_size.id | Fixed singleton counter identity | Installation lifetime | ACL | SYSTEM |
| queue_size.bytes | Enforce 100-MiB charged admission cap/reserve | Latest count | ACL | SYSTEM |
| clock.anchor | Authenticated UTC anchor | Latest anchor until wipe | GCM + DPAPI/ACL | SYSTEM |
| clock.tick | Elapsed boot-relative anchor | Same | Same | Same |
| clock.boot_id | Detect ambiguous reboot | Same | Same | Same |
| counter.trusted_time | Preserve consumed quota through rollback | Latest counter until wipe | GCM + DPAPI/ACL | SYSTEM; child remaining-time view |
| counter.period | High-water quota day | Same | Same | Same |
| counter.used_seconds | Own device cumulative use | Same | Same | Same |
| counter.warned | Avoid duplicate 10/5/1-minute warnings | Current quota day | Same | Same |
| counter.schedule_warned | Avoid duplicate schedule warning | Current boundary | Same | Same |
| counter.reset_state.day | No second daily reset | Latest high-water state | Same | Same |
| counter.reset_state.reset_at | Preserve trusted prospective midnight | Same | Same | Same |
| counter.reset_state.zone | Previous boundary's timezone | Same | Same | Same |
| usage[day] | Cumulative offline reconciliation by date | Until wipe; no app/domain subjects | Same | SYSTEM |
| quota.local_baseline | Reconcile local delta without copying shared use | Latest shared snapshot until wipe | Same | SYSTEM |
| domain_usage.day | Named-budget reset day | Current household day | Same | SYSTEM |
| domain_usage.domains | Minimized domain duration counters | Current household day | Same | SYSTEM |
| domain_usage.categories | Six-category duration counters | Current household day | Same | SYSTEM |
| app_usage.day | Named-app budget reset day | Current household day | Same | SYSTEM |
| app_usage.apps | Executable-basename foreground duration counters | Current household day | Same | SYSTEM |
| app_usage.hashes | Enrolled SHA-256 foreground duration counters (prevents multi-rename bypass; no file paths stored) | Current household day | Same | SYSTEM |
| app_usage.groups | Shared desktop application-group foreground duration counters | Current household day | Same | SYSTEM |
| command_state.sequence | Highest observed command sequence | Until wipe | Same | SYSTEM |
| command_state.manual_sequence | Order manual lock/unlock | Until wipe | Same | SYSTEM |
| command_state.manual_lock | Current manual restriction | Until cleared/wipe | Same | SYSTEM; child status |
| command_state.grants | Applied command IDs, period IDs and seconds | Until wipe; effect one day | Same | SYSTEM |
| command_state.schedule_sequence | Order schedule exceptions | Until wipe | Same | SYSTEM |
| command_state.schedule_until | Explicit schedule override expiry | Until replacement/wipe | Same | SYSTEM; child status |
| command:{id}.command | Deduplicate exact command bytes | Until wipe | Same | SYSTEM |
| command:{id}.ack | Durable application result | Until wipe | Same | SYSTEM |
| tokens.access_token | Agent-only fifteen-minute bearer | Until rotation/wipe | Same; never IPC/extension | SYSTEM |
| tokens.refresh_token | Agent-only thirty-day rotating bearer | Until rotation/wipe | Same; never IPC/extension | SYSTEM |
| tokens.device_id | Validate enrollment/refresh binding | Until wipe | Same | SYSTEM |
| tokens.child_id | Validate enrollment/refresh binding | Until wipe | Same | SYSTEM |
| tokens.access_expires_in | Access renewal metadata | Until replacement/wipe | Same | SYSTEM |
| tokens.refresh_expires_in | Refresh renewal metadata | Until replacement/wipe | Same | SYSTEM |
| tokens.token_type | Validate bearer credential format | Until replacement/wipe | Same | SYSTEM |
| refresh_pending | Detect ambiguous refresh rather than unsafe replay | Until resolved/wipe | Same | SYSTEM |
| collection_gaps | Cumulative fixed event/loss-kind counts | Until wipe | Same | SYSTEM; P/C counts |
| queue_pressure | Show degraded collection | Until resolved/wipe | Same | SYSTEM/companion |
| queue_time | Trusted retention high-water mark | Until wipe | Same | SYSTEM |
| local_recovery_request | Hash of parent-approved recovery request; prevent replay | Until wipe | GCM + DPAPI/ACL | SYSTEM |
| local_recovery_boot | Bind recovery to this boot identity | Until wipe | Same | SYSTEM |
| local_recovery_notice | Show parent recovery explanation | Until acknowledged/wipe | Same | SYSTEM/companion |
| transparency:events | Child-readable copy of F3 report | At most 90d by event ts while maintained; refreshed online | Same | Intended child via IPC |
| transparency:audit | Same parent/child change history | At most 90d by ts while maintained | Same | Intended child via IPC |
| transparency:requests | Same request/feedback history | At most 90d by created_at while maintained | Same | Intended child via IPC |
| transparency_time | Trusted last local snapshot-retention pass | Until wipe | Same | SYSTEM |
| dns_settings.adapters[].index | Restore only selected network adapter | Until successful restore | Same | SYSTEM |
| dns_settings.adapters[].family | Restore IPv4/IPv6 separately | Same | Same | Same |
| dns_settings.adapters[].servers | Restore previous resolver settings | Same | Same | Same |
| dns_settings.browser registry snapshots | Prior Secure DNS setting existence/type/value for declared browsers | Same | Same | Same |
| `dns-settings-journal.json` | Non-secret atomic mirror of `dns_settings` in `%ProgramData%\OGK-Agent` so elevated uninstall/recovery restores original DNS & browser DoH even when the LocalSystem service is stopped (zero tokens, keys, or child data) | Until confirmed DNS restore (preserved if restore fails) | SYSTEM/Admin NTFS ACL | SYSTEM/Admin |
| wiped.command | Only bound deletion evidence, not activity | Until administrator removes local installation | Same | SYSTEM |
| wiped.ack | Retry exact wipe receipt across restart | Same | Same | Same |
| wiped.wipe_token | Only receipt delivery; never ordinary upload authority | Until receipt accepted | Same | SYSTEM |
| config.server_url | Parent-provisioned LAN endpoint | Installation lifetime | SYSTEM/Admin ACL | SYSTEM/Admin |
| config.ca_file | Local trust anchor path | Installation lifetime | Same | Same |
| config.tls_pins | Verify old/new server SPKI overlap | Until explicit trust rotation/uninstall | Same | Same |
| config.signing_keys | Public verification key IDs and bytes | Until explicit rotation/uninstall | Same | Same |
| config.identity.parent_id | Parent-controlled enrollment binding | Until uninstall/re-enrollment | Same | Same |
| config.identity.child_id | Opaque enrollment binding | Until uninstall/re-enrollment | Same | Same |
| config.identity.device_id | Opaque device binding | Until uninstall/re-enrollment | Same | Same |
| config.dns_upstream | LAN/lab resolver address | Installation lifetime | Same | Same |
| config.interface_indexes | Explicit adapters managed/restored | Installation lifetime | Same | Same |
| config.python_executable | Source companion launcher path; frozen uses own executable | Installation lifetime | Same | Same |
| config.provision_file | External bootstrap path, never bundled | Installation lifetime; remove bootstrap after success | Same | Same |
| bootstrap.trusted_time | Parent-verified initial time | Remove bootstrap after successful SYSTEM provisioning | Same | Same |
| bootstrap.tokens | Initial agent-only opaque credentials (expanded above) | Same | Same | Same |
| bootstrap.policy | Initial signed envelope (expanded above) | Same | Same | Same |
| cache.key | Independent local AES key wrapped by SYSTEM DPAPI | Until key rotation/uninstall | DPAPI + ACL | SYSTEM |
| MMT_DATA_KEY / MMT_DATA_KEY_ID | Server AES-GCM key and identifier | Separately protected until rotation/destruction | Environment + server ACL; never bundled | Authorized server operator |
| MMT_SIGNING_KEY(S) / MMT_SIGNING_KEY_ID | Separate Ed25519 private signing keys/active ID | Until authenticated rotation/destruction | Environment + server ACL; never agent/extension | Authorized server operator |
| extension token/origin/protocol | Device-scoped timing/status/navigation-block/notice only | 12h authority (`chrome.storage.local[v1Session]` + active `chrome.storage.session`); cleared on `401`/expiry/disconnect | Local browser profile storage + TLS | Intended browser only |

Public classification corpus, PSL and SafeSearch mappings are bundled reference
data, not collected browsing history. Hash caches and observed executable paths
are transient file-identity checks with file-change invalidation, not a persisted
path/window-title history. A stopped/offline machine cannot run maintenance; its
retention pass runs at the next trusted service opportunity, without using an
adjustable wall clock. Agent wipe removes all child snapshots and queues;
configuration's opaque installation bindings and rollback journal are removed
by the administrator at uninstall. Wipe acknowledgement remains pending until
the agent confirms; that condition is not hidden from the parent.

## Legacy data and disposal

Legacy tables are separate and inactive in the v1 parent/child dashboards. They
are not a supported alternative to v1 authentication and do not receive copies
of v1 profiles. Existing legacy records are not silently migrated or reset.
Legacy `minimal_telemetry_logs` fields (`id`, `device_id`, `app_name`, `domain`,
`duration_seconds`, `timestamp`) serve usage reporting and expire after 90d;
legacy `alert_logs` fields (`id`, `device_id`, `target_value`, `reason`, `category`,
`is_web`, `attempt_count`, `timestamp`) serve block explanations and expire after
90d. Legacy `child_requests` fields (`id`, `device_id`, `request_type`,
`target_detail`, `reason_from_child`, `status`, `parent_feedback`, `created_at`)
serve requests/feedback and expire after 90d. These historical fields are SQL
plaintext under server ACLs, **not** retrospectively encrypted by v1. Legacy
profile/account/device/rule configuration is retained until the operator's
explicit legacy retirement/reset on a stopped server; it has no justified place
in a new clean deployment. No v1 deletion claims to identify unrelated legacy
profiles by matching a name. Use an empty explicitly provisioned database for a
new installation, and securely retire historical databases/backups with consent.

Database administrators must protect local logs, SQLite WAL/SHM, backups and
filesystem snapshots as carefully as the database itself. Live SQL erasure is
not a claim of forensic SSD erasure. Follow the documented seven-day local
backup maximum and immediate pre-deletion-copy destruction. Do not log request
bodies, bearer tokens, PINs or child reasons in reverse proxies/access logs.
No privacy notice authorizes covert monitoring or increases the collection
scope beyond the frozen contracts.
