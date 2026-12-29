# Milestones 5–6: authentication and lab trust

Use Python 3.13 and the locked dependencies in [Windows development](windows-development.md).
Provision the server data-encryption and Ed25519 signing keys separately through
the environment. No certificate command enrolls a device, resets a database or
sets production credentials. Existing installations gain new separate PIN and
extension tables through schema creation; no legacy records are converted.

## Child PIN and extension access

1. Enroll a device using the parent-controlled installation procedure in
   [service provisioning](../agent/SERVICE.md). Do not paste its access or refresh
   token into a browser, URL, page or extension.
2. Open `/parent/v1-auth.html` over HTTPS, sign in with a v1 parent account and
   set a 6–12 digit PIN on the enrolled device UUID. The API is
   `PUT /api/v1/devices/{device_id}/child-pin`, JSON `{"pin":"<digits>"}`,
   requiring the parent session cookie and `X-CSRF-Token`. Foreign devices return
   404. This provisions the child's read-only principal if needed. PIN resets
   are audited without recording the PIN or its hash in the audit.
3. Open `/child/v1.html`. Enter the device UUID and its PIN. The UUID is a public
   device selector, not a credential; this is a per-device PIN, not a hardware
   attestation. A PIN for another device has no authority. No username, account
   password, agent bearer or browser fingerprint is accepted by
   `POST /api/v1/auth/child-login` (JSON `device_id`, `pin`). The PIN is Argon2id
   hashed. Five failures lock that device's PIN for fifteen minutes; the shared
   IP limit is twenty login attempts per fifteen minutes. Both limits survive
   restarts. Parent PIN reset is the local recovery path; no universal PIN exists.
4. The child session is device-bound, expires absolutely after twelve hours,
   and uses Secure/HttpOnly/SameSite=Lax cookies and synchronizer CSRF. Login
   rejects foreign origins. Reports/audit use the child's owned canonical rows.
5. With the extension installed, click **Connect timing extension**. The page
   calls `POST /api/v1/auth/extension-credential` with the child cookie/CSRF,
   then hands only the resulting opaque extension token to the extension. A
   new issuance replaces that device's previous extension token. It expires
   twelve hours after issuance, has no refresh capability, and is hashed in
   SQLite. It is stored only in extension session storage; no agent secret
   crosses the page or IPC boundary. The v1 bridge accepts only the HTTPS
   `/child/v1.html` page at the token's server origin.

The extension bearer authorizes exactly these operations:

| Endpoint | Permission and stored data |
| --- | --- |
| `POST /api/v1/extension/pulse` | Scoped active `domain`/`browser` observation (or empty liveness signal); stores one receipt timestamp and relays the hostname transiently. Rejects URLs, text, durations and identity claims. Service observation alone measures usage. |
| `GET /api/v1/extension/status` | Bound device ID and latest policy version only. |
| `GET /api/v1/extension/policy` | Device-scoped navigation policy snapshot (`DomainFilter` parity, zero agent credentials) for complementary MV3 cached-page blocking ([extension-navigation-blocking.md](./extension-navigation-blocking.md)). |
| `GET /api/v1/extension/notices` | Latest twenty blocked app/domain F3 notices for this device only. |

It cannot read reports, other devices, signed agent policy envelopes or agent status, submit
activity/usage/appeals, acknowledge or issue commands, rotate credentials, enroll
or access WebSockets. Its popup displays status and notices. In v1 mode the
extension pins the household HTTPS origin (`trustedOrigin` / optional `chrome.storage.managed.serverOrigin`)
and retires its legacy redirect rules and static adult rules: the visible
SYSTEM agent owns authoritative DNS filtering and its immutable safety exemptions,
while MV3 rules complement it for cached-page navigation. This mode persists across
browser restarts; reconnect after extension token expiry or browser restart.

Dashboard logout/expiry does not revoke the independent extension credential or
device access/refresh tokens, stop the SYSTEM agent, or reset counters. Extension
pulses do not charge overall usage; Windows session observation owns that
counter even with no dashboard or extension. PIN reset, device removal and
re-pairing revoke child sessions and extension credentials. Re-pairing removes
the old PIN, requiring parent provisioning again. PIN reset alone leaves agent
credentials and timing intact.

These small authentication pages do not implement the later reporting charts,
policy editor or command dashboards described under Milestones 8 and 13.

## TLS launch and initial trust

From the repository root, with `MMT_DATA_KEY` and `MMT_SIGNING_KEY` already
provisioned as distinct base64 32-byte keys:

```sh
python -m backend.scripts.lab_tls --out lab-tls --host localhost --host 127.0.0.1 --host 192.168.1.10 --include-signing-keys
python -m backend.serve --cert lab-tls/cert.pem --key lab-tls/key.pem --port 8008
```

Replace the example IP with the server's actual LAN address. SANs must cover
every name/IP clients use. The helper creates a new directory, never overwrites
one, and writes an EC private key, self-signed lab certificate and public
`trust.json`. The JSON contains a SHA256 certificate fingerprint, SHA256 SPKI
pins and, with the option shown, raw Ed25519 public keys keyed by ID. It prints
only public material. TLS and Ed25519 keys are different keys for different
purposes. Keep the TLS private key on the server, restricted to its service
account/administrator; on Windows provision restrictive directory ACLs before
generation (POSIX file modes alone do not establish Windows ACLs).

`backend.serve` requires certificate/key arguments or `MMT_TLS_CERT` and
`MMT_TLS_KEY`, including when started through the Windows batch launcher. Missing
or invalid TLS fails before listening. Uvicorn's server SSL context explicitly
requires TLS 1.2 or newer. The original `backend.app.main:app` target remains.
When a v1 database is already provisioned (e.g. via `setup_server.py` or
`backend.scripts.database seed`), `backend.serve` skips the legacy
`MMT_PARENT_PASSWORD` prompt automatically; unprovisioned legacy launches still
require it. Provision v1 accounts using `setup_server.py` or the explicit
database administration commands.

An administrator must verify certificate fingerprints and signing public keys
through a trusted local/out-of-band channel before copying public material to
the agent or sending enrollment credentials. Copy the verified certificate and
public `trust.json` to the agent device, then stage `%ProgramData%\OGK-Agent\service.json`
and the bootstrap file with `OGK-Agent.exe enroll --server https://<lan-ip>:8008/api/v1 --ca-file <cert.pem> --trust-bundle <trust.json> --dns-upstream <resolver-ip> --interface-index <idx>`
(or `python -m agent.enroll ... --python-executable <venv-python>` for source
launches; see [service provisioning](../agent/SERVICE.md)). Agents require both
CA/hostname validation and a pin match before HTTP or WSS authentication bytes.
A pin match alone does not bypass CA validation. Browsers also need the verified
local certificate trusted through their OS/browser certificate store. Discovery
supplies addresses only and never installs trust.

## Operational overlap and retirement

Trust updates run locally as the administrator in the protected config directory,
not through child IPC or discovery. The directory and all CA/trust files must be
writable only by SYSTEM/Administrators. Stop/restart the agent around each
configuration change so pooled HTTP connections and WSS sessions cannot retain
a retired pin. This controlled restart uses the normal visible-service lifecycle.

1. Create a fresh signing seed outside source control. Set `MMT_SIGNING_KEYS` to
   a JSON object mapping `sign-v1` and `sign-v2` to the old and next base64 seeds.
   Keep `MMT_SIGNING_KEY_ID=sign-v1` while staging. The map replaces the single
   `MMT_SIGNING_KEY` setting entirely; the active ID must exist in it. Each
   requested policy `key_id` must be in this map, and its seed must differ from
   the data-encryption key. Publish may explicitly use either configured ID.
2. Generate a fresh next TLS directory using the helper above, with
   `--include-signing-keys`, producing a public bundle containing both signing
   keys and the next TLS pin. Verify the bundle locally/out of band. Never copy
   signing seeds or TLS private keys to agents.
3. For self-signed certificate rotation, concatenate the verified old and next
   public PEM certificates into a new protected CA bundle (for example, Python
   `Path('overlap-ca.pem').write_bytes(Path('old/cert.pem').read_bytes() + Path('next/cert.pem').read_bytes())`).
   If a stable private CA signs both certificates, its existing CA bundle suffices.
   Stage trust on each agent:

   ```powershell
   # Frozen Windows bundle:
   & 'C:\Program Files\OGK-Agent\OGK-Agent.exe' trust --config "$env:ProgramData\OGK-Agent\service.json" --bundle next\trust.json --ca-file overlap-ca.pem
   # Source development environment:
   python -m agent.trust --config service.json --bundle next/trust.json --ca-file overlap-ca.pem
   ```

   This validates and atomically merges pins and key IDs while preserving
   identity, counters, credentials and unrelated configuration. A key ID cannot
   be rebound to different bytes. Malformed/empty trust leaves the file intact.
   Restart the agent, check visible startup and successful heartbeat before
   switching the server. Keep old and next material throughout the rollout.
4. Restart the server with its next certificate/key and
   `MMT_SIGNING_KEY_ID=sign-v2`. Publish a **higher-version** policy with
   `key_id=sign-v2` for every device, fetch it on every agent, and confirm
   heartbeats. During overlap agents accept either provisioned TLS pin and
   either signing ID; version, identity and lifetime checks still apply.
5. After every device has cached a next-key policy, prepare a verified final
   bundle containing only the next pin and `sign-v2` public key. Stop each agent,
   retire old trust, and restart:

   ```powershell
   # Frozen Windows bundle:
   & 'C:\Program Files\OGK-Agent\OGK-Agent.exe' trust --config "$env:ProgramData\OGK-Agent\service.json" --bundle final-trust.json --ca-file next\cert.pem --replace
   # Source development environment:
   python -m agent.trust --config service.json --bundle final-trust.json --ca-file next/cert.pem --replace
   ```

   Remove `sign-v1` from the server's environment map as well. Removed and
   unknown signing IDs are rejected, including cached policies. Removed TLS
   pins reject connections before bearer disclosure even if the CA still
   trusts the old certificate. Do not retire a signing key while an offline
   agent still needs a policy signed by it: bring that device online during
   overlap first. Do not reset its cache to work around a rejection.

There is no automatic network trust replacement or silent rollback. Before
retirement, a failed rollout can restore the old server certificate while
agents retain both pins. Publish only higher policy versions; key changes do
not reset the policy-version floor. After a compromise, deliberately remove
the compromised trust entry from the administrator-managed configuration and
restart affected services; do not maintain overlap with a compromised key.

## Acceptance evidence and remaining Windows checks

Historical Milestones 5–6 baseline (2026-11-30, macOS arm64, CPython 3.13.7):
`.venv/bin/python -m pytest -v` completed with **275 passed** (26.99 seconds);
the two Node extension suites completed with **8 passed**. For current automated
test baselines across tested revisions, see [docs/progress.md](./progress.md).

The Python acceptance suite covers persistent PIN/IP lockout, CSRF, ownership,
token scoping/revocation, dashboard-independent counter advancement and native
lock invocation (injected Windows adapter), key staging/retirement, signed
policy rollback, and real HTTPS/WSS pin checks before bearer disclosure. TLS
1.1 handshakes are rejected by the production launcher context. Node tests cover
the v1 HTTPS handoff, initially empty pulses, session expiry, and legacy-rule retirement.
Milestone 10 adds minimal domain/browser pulses and foreground attribution; current
verification and local parent recovery are recorded in
[offline and timing operations](./offline-and-timing.md).

Live Windows VM acceptance remains for SYSTEM DPAPI/ACL protection (including
trust-config replacement ACL inheritance), and Chrome/Edge certificate trust,
PIN page/extension handoff, popup notices, logout/expiry and agent continuity.
No Windows release acceptance is implied by the cross-platform tests.
