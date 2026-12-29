# Server database, security, RBAC and core APIs

Authoritative reference for the OGK-Server v1 backend (`/api/v1`, **49 HTTP endpoints + 1 WebSocket `/commands` = 50 routes**, backed by **23 `v1_*` SQLite tables / 110 columns** inventoried in [PRIVACY.md](../PRIVACY.md)). For current test baselines and release status, see [docs/progress.md](../docs/progress.md) and [docs/audit.md](../docs/audit.md).

## Provisioning

Use Python 3.11+; verification for this change used Python 3.13.7. Install
[requirements.txt](requirements.txt) in a virtual environment. Supply separate
32-byte keys as canonical base64 in `MMT_DATA_KEY` and `MMT_SIGNING_KEY`.
Generate each independently, for example with `openssl rand -base64 32`.
`MMT_DATA_KEY_ID` defaults to `data-v1`; `MMT_SIGNING_KEY_ID` defaults to `sign-v1`.
Provision these keys outside source control, along with the parent's password.
Missing/malformed keys fail provisioning; equal encryption/signing keys are rejected.

Stop the server. Set `MMT_DB_PATH` to a new database path, then run:

```sh
python -m backend.scripts.database seed
```

The command prompts for the parent password (10–1024 characters); automation can
supply `MMT_SEED_PASSWORD`. The parent username is `parent`. Stable UUIDs create
one household, one parent, one demo child and two devices without credentials.
No usable agent token or production key is seeded. Ciphertexts and password salts
are random; deterministic means stable demo identities and relationships.

Existing databases are refused. An intentional reset requires **both** flags:

```sh
python -m backend.scripts.database seed --reset --confirm-reset
```

This explicitly drops all known legacy and v1 tables in the selected database.
It is never called by startup. There are no legacy-data migrations into v1.
Do not run administration commands concurrently with the server. Local recovery:

```sh
python -m backend.scripts.database reset-password parent
python -m backend.scripts.database add-account installer --role admin
python -m backend.scripts.database add-account child-reader --role child-view --child-id CHILD_UUID
```

Recovery clears persisted lockout, replaces the Argon2id hash, revokes every
account session, and records an audit entry for each affected owned child.
Child-view accounts require device-authenticated login; possession of a child
password alone grants no session. Admin account management is local, with an
authenticated account-list API; admins have no implicit activity access.

Launch through the preserved `backend.app.main:app` target using HTTPS and a
locally provisioned certificate. Session cookies are always Secure, including
when developers accidentally connect over HTTP. Serve the browser client from
the same HTTPS origin. No third-party identity provider or telemetry is used.

## API and runtime boundary

The versioned application is mounted at `/api/v1` (with `/api/v1/docs`,
`/api/v1/redoc`, and `/api/v1/openapi.json` disabled by default unless
`MMT_ENABLE_API_DOCS=1` is set). Existing legacy routes and their schemas retain
captured compatibility fixtures (`test_api_compatibility.py`). **Once any v1
account exists, legacy HTTP APIs return 410, legacy WebSocket credentials are
rejected, and legacy UDP port 8889 discovery is disabled by default.** The v1
HTML portals (`/parent/`, `/child/`, `/kids/`) consume `/api/v1` directly over
same-origin HTTPS with security headers (`CSP`, `X-Frame-Options: DENY`,
`X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and HTTPS
`HSTS`). Legacy rollover and schema migration routines are skipped for
provisioned installations.

| Endpoint relative to `/api/v1` | Authentication / behavior |
| --- | --- |
| `POST /auth/login` | Parent/admin username and password; returns synchronizer CSRF token |
| `POST /auth/child-login` | Child-view credentials plus device access bearer bound to that child |
| `POST /auth/logout` | Session plus CSRF; deletes server session |
| `GET /children` | Owned children, or the child-view's own child only |
| `POST /children` | Parent session plus CSRF; encrypted name |
| `POST /children/{id}/pairing` | Owned child; single-use 8-character code, 600-second expiry |
| `POST /devices/{id}/pairing` | Re-pair owned device; revoke old credentials and child sessions immediately |
| `POST /enroll` | Redeems code and fingerprint metadata; returns device UUID and token pair |
| `POST /auth/refresh` | Rotates refresh token; old refresh reuse revokes its entire token family |
| `DELETE /devices/{id}` | Owned device; revoke all tokens and child sessions, append audit |
| `PUT /devices/{id}/policy` | Owned device; validated full Policy, next version, current issue time; sign and audit atomically |
| `GET /policy` | Device access bearer; latest signed envelope |
| `POST /heartbeat` | Device access bearer; exact frozen request/response, 60-second interval |
| `POST /events/batch` | Device access bearer; exact closed F3 batch and per-event receipts |
| `GET /children/{id}/audit` | Parent or that child-view; same actor/IP/time/before/after records |
| `GET /children/{id}/events` | Parent or that child-view; same seven-field activity records |
| `POST /requests` | Device bearer; encrypted reason, no arbitrary activity payload |
| `GET /admin/accounts` | Admin only; IDs, usernames, roles, never hashes or activity |

Session-protected writes require `X-CSRF-Token`; supplied Origin must match the
request origin. Login also rejects a foreign Origin. Device token endpoints do
not authenticate with cookies. Sessions are random, hashed in SQLite, and expire
absolutely after 43,200 seconds, with HttpOnly/Secure/SameSite=Lax cookies scoped
to `/api/v1`. Login state persists: five wrong passwords lock the account for
900 seconds; an IP may attempt at most twenty logins per fixed 900-second window,
including unknown usernames. No password or device secret is returned by reads.
IP identity uses the ASGI peer, never manually parsed forwarding headers; configure
Uvicorn's trusted proxies deliberately when putting a proxy in front of it.

Access tokens last 900 seconds; refresh tokens last thirty days. Only SHA-256
digests are stored. Rotation invalidates previous access tokens. Used refresh
records are retained for replay detection. Fingerprints never authorize requests.
Re-pairing is explicit by server-issued device ID, rather than inferring identity
from the fingerprint. Enrollment and device revocation append child-readable audit.

Ownership is applied in SQL queries before selecting child/device/report/audit
resources. Child-view is read-only for activity/policy audit; admins cannot inherit
parent permissions. Foreign keys and composite child/parent constraints protect
the v1 ownership chain; SQLite foreign-key enforcement is enabled for v1
transactions. Write transactions use `BEGIN IMMEDIATE` and a ten-second busy
timeout to serialize single-use transitions, lockout, versions and event
deduplication, while Argon2id hashing/verification executes outside `BEGIN IMMEDIATE`
(3-phase login/PIN flow) and read-only `GET` routes, reports, and idle WebSocket
checks use WAL `BEGIN` snapshots so urgent-command writes are never blocked.
SQLite connections use WAL. Legacy tables are retained for compatibility tests,
not populated from the v1 ownership model.

## Policy, events and heartbeat semantics

Policy serialization/signatures use the existing
[canonical v1 contracts](../shared/contracts/README.md). A server-provisioned
Ed25519 private seed signs the entire policy. The configured key ID must match;
issue time must be within sixty seconds of server time, versions increase exactly
by one, and policy UUIDs are unique. Full before/after policies, actor, source IP
and UTC timestamp are committed with each change. The public key must be delivered
out of band over a trusted installation path; downloading a key beside a policy
does not establish trust. Existing contract verification rejects tampering,
rollback, invalid validity windows and binding mismatches.

F3 records retain exactly the seven specification fields. Delivery UUIDs stay in
the envelope. Types, executable basenames, domain syntax and integer durations
are validated by the frozen contracts; URLs, arbitrary fields and mixed-device
batches are rejected. Policy IDs must reference a policy issued to the
authenticated device. First delivery returns `accepted`; an identical replay
returns `duplicate`; a reused delivery UUID with changed content returns
`conflict` without changing the existing record. Invalid batches roll back all
new records. The SQL primary key plus transaction protects concurrent retries.
Reports expose attributed F3 intervals without deriving overall quota from them.
Registrable-domain aggregation using the bundled PSL belongs to later reporting
work; the existing contract accepts canonical hostnames, not URLs.

Heartbeat returns the latest policy version, a sixty-second polling interval,
the authoritative shared child quota snapshot, and ordered pending commands.
Before a first heartbeat, publish a policy. The current period UUID is deterministically
UUIDv5(`NAMESPACE_URL`, `mmt-quota:{child_uuid}:{household-local-ISO-date}`). A
mismatched period gets 409 with `expected_period_id`. Per-device cumulative
observations never decrease within a period and are summed per child; F3 uploads
do not increment this counter. Durable urgent commands (`lock_now`, `unlock`,
`add_15m`, `schedule_exception`, `wipe_local_data`) and post-commit `policy_updated`
wakeups are delivered over authenticated WSS `/api/v1/commands` (using per-device
`asyncio.Event` wakeups and read-only WAL snapshots) with heartbeat fallback and
durable command acknowledgements. See [offline and timing](../docs/offline-and-timing.md)
and [lifecycle and release](../docs/lifecycle-and-release.md) for offline
reconciliation, 90-day retention, and atomic profile erasure.

## Encryption and key rotation

[crypto.py](app/crypto.py) encrypts child names, request reasons and feedback at the
SQLAlchemy type boundary with AES-256-GCM, a fresh random 96-bit nonce, an explicit
key ID and authenticated key-ID metadata. SQLite raw values contain only the key
ID and base64(nonce + ciphertext + tag). Tampering or a wrong key fails decryption;
there is no plaintext fallback. IDs and minimal reporting fields remain queryable.

Keep encryption and Ed25519 signing keys separate. Encryption-key rotation requires
a stopped-server, explicitly reviewed re-encryption operation: decrypt every field
with the old key, encrypt with new nonces/key ID, verify, then atomically switch the
environment. That rotation tool is not supplied here. Changing the environment key
alone makes existing data unreadable. Retain protected old keys for backups until
backup expiry is implemented. Signing rotation requires provisioned old/new public
key trust overlap on agents; the server does not auto-trust a policy's key ID.

## Verification

Run `python -m pytest -q` from the repository root. Tests use isolated databases
and temporary encryption/signing keys. They cover lockout and IP limits, absolute
session expiry, cookie flags, CSRF, logout revocation, parent/child/admin isolation,
multiple devices, pairing expiry/single use, access/refresh expiry, rotation/reuse,
re-pairing/revocation, signed policy verification/rollback, complete audit reads,
strict F3 inputs, retries/conflicts/atomic rollback, concurrent claims/uploads,
WAL/encryption/tampering, explicit deterministic seeding and local recovery.
Compatibility fixtures are not regenerated: the test explicitly allows the new
mount and continues comparing the legacy route/OpenAPI/portal baselines.
