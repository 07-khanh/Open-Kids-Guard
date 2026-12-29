# Windows 10/11 x64 release acceptance and two-device demonstration

Status: **not executed on native Windows 10/11 `AMD64` (`F-P0-05` OPEN)**. Run on both Windows 10 x64 and Windows 11 x64, using
Python 3.13 and declared current Chrome/Edge versions. Record actual OS builds,
browser versions, bundle SHA-256, test date, tester, observed/expected result,
elapsed measurement and local evidence path for every checkbox. A checklist
entry without evidence is pending, not a pass. Do not use real children's data.

Prerequisites: [trust provisioning](./auth-and-trust.md),
[service operation](../agent/SERVICE.md), [offline timing](./offline-and-timing.md),
[dashboard/report operation](./v1-dashboards-and-reports.md),
[DNS implementation](../agent/DNS.md), [lifecycle/legal use](./lifecycle-and-release.md).
Use one trusted-LAN HTTPS server, two separately enrolled Windows devices for
one synthetic child, a separate sibling profile, and a non-administrator child
account on each device. Keep a consenting administrator and emergency phone or
separate unrestricted emergency device available. No public relay or telemetry.

> **Automated Windows evidence collector:** After building/installing on Windows
> 10/11 x64, run the non-destructive harness
> [packaging/run-windows-acceptance.ps1](../packaging/run-windows-acceptance.ps1)
> (`powershell -ExecutionPolicy Bypass -File packaging/run-windows-acceptance.ps1 -Stage All`,
> or per-stage `Preflight`, `Service`, `DNS`, `Retention`, `Tests`) to capture
> OS/browser/SHA-256 inventory, PowerShell AST checks, `self-check`
> (`dns_udp_connreset_disabled`, `dns_in_place_reload`, `command_skew_guard`),
> SCM/ACL/`LocalSystem` DPAPI isolation, live 3-corpus DNS + SafeSearch + NT6
> checks with diagnostics diff, isolated disposable-DB 90-day retention, and
> native Windows pytest/Node logs into `%TEMP%\ogk-acceptance-evidence-<timestamp>\summary.md`.
> This harness never resets or alters any live database.

## Build and installation (decision 5; milestones 6/7/14)

1. On a clean Windows x64 host install CPython 3.13 (including Tk), create
   `.venv` with `py -3.13 -m venv .venv`, then run
   `powershell -ExecutionPolicy Bypass -File packaging/build-windows.ps1`.
   Review the script before choosing the execution-policy exception. It installs
   locked runtime/build sets, runs pip check and builds an onedir bundle.
   Build requirements are separate from production runtime requirements;
   `requirements/compile.py` recompiles all four input/lock sets with pip-tools.
2. Check `dist/OGK-Agent/OGK-Agent.exe` and its entire `_internal` directory,
   the DNS corpus/PSL, tzdata, Tk runtime, cryptography and pywin32 DLLs are
   present. Inspect PyInstaller's warnings and exercise hidden imports before
   accepting the build. Record hashes from `dist/windows-bundle-sha256.csv`.
   Optionally sign using the lab's separately managed Authenticode certificate;
   record signing verification. No credentials, private keys, bootstrap,
   database, content inspector or AI model belongs in the distributable.
3. Copy the **whole directory** to `C:\Program Files\OGK-Agent`, using an
   administrator. Apply inherited read/execute for Users and full control only
   for SYSTEM/Administrators; children must not write the executable, DLLs or
   parent directory. Check `icacls` output. Retain console diagnostics; do not
   introduce hidden operation. A service executable is not an interactive UI.
4. Copy the parent-verified server certificate (`cert.pem`) and public trust
   bundle (`trust.json`, generated with `--include-signing-keys`) to the child
   device after out-of-band fingerprint verification. In the parent dashboard
   generate a one-time pairing code, then in an elevated terminal run the
   frozen enrollment helper to stage `%ProgramData%\OGK-Agent\service.json` and
   the protected bootstrap file (omit `--code` to enter it via prompt without
   shell history):

   ```powershell
   & 'C:\Program Files\OGK-Agent\OGK-Agent.exe' enroll `
     --server https://192.168.1.10:8008/api/v1 `
     --ca-file C:\OGK\lab-ca.pem `
     --trust-bundle C:\OGK\trust.json `
     --dns-upstream 192.168.1.1 `
     --interface-index 12
   ```

   For a brand-new device, the helper enrolls over pinned TLS, prints only the
   new `device_id`/`child_id` (never tokens or private keys), and waits while
   the parent publishes policy version 1 in `/parent/`. It verifies the signed
   policy and authenticated server time before writing `service.json` and
   `bootstrap.json` under `SYSTEM`/Administrators-only ACLs, refuses implicit
   replacement of existing state, and does not create `agent.sqlite3` or wrap a
   DPAPI key. `python_executable` is omitted for the frozen build (which
   launches its own executable with `--companion`) and required only for source
   launches (`python -m agent.enroll ... --python-executable C:\OGK\.venv\Scripts\python.exe`).
   Paths and CA files must be readable by SYSTEM; secrets must be SYSTEM/Admin only.
5. In an elevated terminal run:

   ```powershell
   & 'C:\Program Files\OGK-Agent\OGK-Agent.exe' --startup auto install
   & 'C:\Program Files\OGK-Agent\OGK-Agent.exe' start
   sc.exe qc OGKAgentService
   ```

   Confirm LocalSystem, signed/protected configuration, correct binary path and
   no uncontrolled restart loop. Provisioning/DPAPI wrapping must occur as
   SYSTEM, not as the installing administrator. After successful provisioning,
   securely remove the bootstrap plaintext. Source `python -m
   agent.windows_service` remains the development alternative, not bundle proof.
6. **Repeatable developer bundle update procedure (preserves `%ProgramData%\OGK-Agent`):**
   Use the small lock-safe developer updater [packaging/update-windows.ps1](../packaging/update-windows.ps1)
   (this is a developer helper, separate from the pending guided end-user
   installer below). It requires an elevated PowerShell window, verifies the
   newly built `dist\OGK-Agent` bundle with `OGK-Agent.exe self-check` before
   touching the running installation, stops `OGKAgentService`, waits for
   `Stopped` plus zero `OGK-Agent` processes, probes **every existing file**
   under `C:\Program Files\OGK-Agent` with an exclusive write handle before
   copying (`tasklist /m servicemanager.pyd` is printed only as supplemental
   diagnostic context and never treated as proof that all files are unlocked),
   mirrors with bounded no-retry `robocopy /MIR /R:0 /W:0 /COPY:DAT /DCOPY:DA`
   to preserve destination NTFS ACLs and leave `%ProgramData%\OGK-Agent`
   untouched, verifies installed SHA-256 + `self-check` before restarting, and
   never starts a partially updated bundle or kills Event Log / unrelated
   processes.

   Why locks happen: pywin32 registers `EventMessageFile = ...\servicemanager.pyd`
   under `HKLM\SYSTEM\CurrentControlSet\Services\EventLog\Application\OGKAgentService`,
   so running `Get-WinEvent` in the same PowerShell session, keeping Event
   Viewer open, or Windows Event Log (`svchost.exe`) can keep `servicemanager.pyd`
   mapped after the service stops. Always run updates from a **fresh elevated
   PowerShell window** that has not called `Get-WinEvent`, with Event Viewer
   closed:

   ```powershell
   # Standard developer update (preserves startup type and %ProgramData%\OGK-Agent)
   powershell -ExecutionPolicy Bypass -File packaging\update-windows.ps1

   # Update and verify installed bundle, but leave OGKAgentService stopped
   powershell -ExecutionPolicy Bypass -File packaging\update-windows.ps1 -NoStart

   # If svchost.exe (Windows Event Log) holds a lock and reboot is required:
   # -PrepareRebootOnLock switches Automatic startup to Manual on lock so reboot
   # does not immediately auto-start OGKAgentService and recreate the same lock.
   powershell -ExecutionPolicy Bypass -File packaging\update-windows.ps1 -PrepareRebootOnLock
   Restart-Computer
   # After reboot, open a fresh elevated PowerShell (do not run Get-WinEvent first):
   powershell -ExecutionPolicy Bypass -File packaging\update-windows.ps1 -StartupType Automatic
   ```

   **Windows verification status for `packaging/update-windows.ps1`: pending.**
   Only static invariant checks ran on macOS (`pwsh` is not installed on the
   macOS build host). PowerShell AST parsing, live elevation/source checks,
   service stop/process-exit waiting, exclusive lock detection on locked files,
   bounded `robocopy` failure handling, `Automatic` → `Manual` → `Automatic`
   reboot recovery, ACL preservation, and `%ProgramData%\OGK-Agent`
   preservation must be verified on Windows.

   **Existing-installation transition for the `tongdai111.vn` hotline correction
   (no re-pairing, cache deletion, key replacement, or DB reset):**
   1. Upgrade and restart the backend first (reads/verifies existing `LegacyPolicy`
      envelopes over their original `"111.vn"` bytes while enforcing effective
      `tongdai111.vn` exemptions and rejecting `"111.vn"` on new publications).
   2. Rebuild and update the Windows agent bundle with `packaging\update-windows.ps1`
      and reload the unpacked `browser-extension\` (the upgraded agent starts cleanly
      from its cached legacy policy while preserving credentials, DPAPI key, quota,
      outbox, and history, and immediately enforces `tongdai111.vn` without exempting
      `111.vn` or `vietsi.net`).
   3. Open `/parent/` and publish the next policy version `vN+1` (`PolicyEditor`
      loads the legacy policy and submits `"hotline_domain": "tongdai111.vn"`).
      The agent downloads and persists `vN+1` on the next sync.
   - *Rollback limitation:* Rolling back backend or agent to a pre-correction
     build is only possible **before** publishing `vN+1`. Once `vN+1`
     (`"tongdai111.vn"`) is published and persisted, pre-correction builds cannot
     validate it and anti-rollback rejects reverting to `vN`.

## Trust and credential acceptance (milestone 6)

- [ ] Real HTTPS/WSS accepts only installed CA + expected pin, refuses TLS 1.1,
  untrusted CA, unknown/retired pin **before sending credentials**, redirects and
  environment proxies. Record packet/endpoint observations without tokens.
- [ ] Old/new pin and signing-key overlap works; retirement rejects old material.
  Tampered/wrong-device/expired/rollback policies fail visibly.
- [ ] SYSTEM can reopen cache after reboot. A standard user and the installing
  administrator under another DPAPI identity cannot decrypt the SYSTEM key.
  Inspect ACLs after atomic configuration replacement and key/cache creation.
- [ ] Access expiry rotates refresh once; replay revokes the family. Removal,
  PIN reset and re-pairing revoke relevant sessions/extension access. Browser
  certificate trust and Chrome/Edge PIN handoff work without agent tokens.

## Service, visibility and session acceptance (milestone 7)

- [ ] Boot before login collects/enforces nothing. On standard-user logon,
  observe startup notice and genuine notification-area icon, including overflow.
  Verify the child can open remaining time, reports, audit and appeals.
- [ ] Stop/kill/freeze companion, remove its icon, restart Explorer and test
  hidden-icon settings. Observe bounded recovery then visible stop within the
  agreed visibility deadline (15 seconds); no ongoing silent enforcement or
  collection, and SCM recovery does not defeat the stop.
- [ ] Other sessions cannot read handoff files or reuse loopback tokens. Token
  rotates on service/session restart and handoff disappears on pickup. Reject
  remote peers, forged Origin/Host and mismatched session IDs.
- [ ] Logoff, fast user switching and RDP/concurrent sessions: support is one
  active console session per device; mismatches must stop the current service
  run safely, not observe a different user. Record actual behavior and restart
  through administrator action if required. Do not claim concurrent-session
  coverage beyond this declared scope.
- [ ] Orderly stop, crash/reboot and lost Explorer restore DNS and leave no
  orphan companion or privileged IPC capability.

## Synchronization, offline and time (milestones 8/9/10)

- [ ] Use a stopwatch/monotonic trace to measure publish-to-application ≤60s and
  connected lock/unlock/grant ≤5s over real WSS, then repeat during outbox drain,
  disconnect/reconnect and token rotation. Show pending/applied/expired/failed
  states, stale lock ordering and no double grant after duplicate delivery.
- [ ] Set three-minute quota: saving grace is the final minute, lock at 180s,
  no extra minute. Separate long-quota run shows 10/5/1-minute warnings.
  Schedule warns 60s before boundary and locks within 5s after it. Immediate
  remote lock adds no grace. Preserve emergency OS functions.
- [ ] Measure one hour of known unlocked input activity with independent timer;
  absolute error ≤30 seconds/hour. Stop timing after five minutes without input,
  including audible video; locked time/sleep adds zero. Timing continues after
  browser/dashboard logout/expiry and with extension disabled. Domain timing
  replaces browser attribution; it never adds to overall device-seconds.
- [ ] Repeat across suspend/resume, process/service restart, reboot, midnight,
  wall clock +/-3h, household timezone changes and a DST repeated/skipped slot.
  No second daily reset; ambiguous reboot/reset requires reconciliation or
  local parent recovery. Daily grants expire at household midnight.
- [ ] Disconnect LAN on both devices, use them concurrently, restart/reboot,
  reconnect in both orders. Online quota is shared device-seconds; offline
  counters are independent and may overspend. Upload/reconciliation applies
  each interval exactly once and reconnect exhaustion locks promptly.
- [ ] Exercise seven trusted days offline using a controlled lab elapsed-time
  harness (record method separately from wall clock edits): visibly fail open,
  retain emergency access, do not renew cached policy. Local recovery preserves
  consumed quota/replay state. Physical elapsed/sleep/reboot measurements are
  still required even if the long-duration harness passes.
- [ ] Fill protected queue to 100 MiB and age samples beyond 30 trusted days.
  Preserve quota, critical occurrence evidence and receipts; show degraded
  collection and documented retention loss, drain stable IDs exactly once.

## Apps and DNS (milestones 11/12)

- [ ] On child-owned benign test processes, block by name OR enrolled SHA-256,
  rename the binary and verify hash recognition, replace/update it and verify
  cache invalidation. Enroll/update hashes through parent policy editor with
  `Get-FileHash -Algorithm SHA256`; no familiar filename is proof of safety.
- [ ] Acknowledge the child-visible reason/author before termination. Simulate
  access denied/unreadable executable and companion loss during hashing: visible
  fault and safe stop. Never terminate emergency/system/foreign-session processes.
- [ ] Bind UDP/TCP 127.0.0.1:53; test A/AAAA, CNAME chains, TTL expiry, timeouts
  and port conflicts. Verify both IPv4/IPv6 adapters and configured LAN upstream.
- [ ] Chrome/Edge Secure DNS controls refresh correctly and previous settings
  are recorded/restored. Test bypass scope honestly: no comprehensive arbitrary
  DoH/VPN prevention claim. No cloud classification, interception or arbitrary
  HTTPS redirection. Refusal has a companion explanation without extension.
- [ ] Verify Google/Bing SafeSearch DNS mappings with nslookup **and browsers**,
  including mapping failure, proxy failure/crash, reboot and uninstall restoration.
- [ ] Execute the safe 50-domain blocking corpus: ≥48/50 (≥95%); separately run
  twenty education domains: 0/20 false positives; and separately run and report
  the 60-entry Appendix corpus (20 education, 10 child entertainment, 8 social,
  7 games, 5 DoH, 10 neutral simulated blocked). Record exact dataset/version,
  expected/actual results and configured policies for each set separately. The
  current synthetic unit-test results do not prove browser filtering. Never
  visit or submit real adult domains. Keep six categories and ≥200 curated
  entries. Appeals must not instantly bypass a block.
- [ ] **Cached-page navigation blocking (implemented in `browser-extension/`;
  live Windows Edge/Chrome acceptance pending — see
  [extension-navigation-blocking.md](./extension-navigation-blocking.md)):**
  Verify blocking of previously cached pages in Chrome/Edge across disk cache,
  memory cache, Back/Forward (BFCache) navigation, already-open active and
  background tabs, and live policy updates (block and unblock), while preserving
  immutable NT6 emergency/school exemptions and parity with the agent's
  `DomainFilter` decisions. Verify explicit `connected`/`offline_cached`/
  `expired`/`disconnected` status (including reconnect guidance after full
  browser restart), no duplicate companion + extension notices when active, and
  independent agent DNS enforcement when the extension is disabled or removed.

## Lifecycle, uninstall and recovery (milestone 14)

- [ ] Insert dated synthetic activity at 90 days minus/plus one second in a
  disposable lab database. Observe startup/hourly automatic cleanup and CLI
  trigger; recent activity survives, old attribution goes, audit/requests 90d
  and security 30d expire. Never change a production clock or reset its database.
- [ ] On the parent portal delete the child with one device online and one
  offline. Server activity, policy, requests, sessions, PIN and extension/device
  credentials disappear immediately; both devices show pending wipe until
  applied. Sibling data survives. Late offline uploads and refresh cannot
  resurrect the profile. Bring the second device back after access expiry.
- [ ] Interrupt network after local wipe but before receipt; restart the service
  and confirm only narrow receipt retry, then applied status. Replay the receipt
  and attempt use for upload: duplicate receipt succeeds; upload is rejected.
  Check protected local outbox/history/counters/tokens are gone and DNS restored.
- [ ] Complete backup inventory expiry and deletion/restore rejection tests from
  the lifecycle guide. No deleted profile returns through an old snapshot.
- [ ] Stop with `OGK-Agent.exe stop`; verify resolver/browser settings restored
  (including after simulated crash/reboot), then `OGK-Agent.exe remove`. If DNS
  restoration fails, retain the protected journal and use the recovery steps in
  DNS/service docs before removing files. Never delete the rollback journal first.
- [ ] With SCM stopped/removed, administrator removes the installation directory,
  protected ProgramData cache/bootstrap/handoff and any lab-specific firewall or
  trust material installed solely for this application. Do not remove shared
  certificates or unrelated firewall/DNS settings. Confirm normal networking,
  no process/service/listener/scheduled recovery remains and no user data survives.
- [ ] Reinstall into fresh protected paths requires explicit new enrollment,
  fresh bootstrap and consent; no old tombstone reset or production-key fallback.
  Test failed install/start/upgrade and recover through source launcher/local
  administrator tools without weakening TLS, ACLs or visible operation.

## User-friendly installation, onboarding and dashboard usability (code & automated tests complete; live Windows 10/11 x64 verification **pending**)

Status: **code & automated tests complete (2026-12-16); live Windows 10/11 x64
verification pending** (required before final Windows 10/11 x64 release sign-off).
Implemented tooling: `backend/scripts/setup_server.py` (auto-invoked by
`KhoiDong_ChaMe.bat`/`.sh`), `packaging/install-windows.ps1`, `OGK-Agent.exe setup`
(`agent/setup_wizard.py`), `parent-app/onboarding-guide.js`, and responsive
dashboard updates (`v1-reports.js`, `v1.css`, `policy-editor.js`).

- [ ] Guided Windows installation (`packaging/install-windows.ps1`) and enrollment
  wizard (`OGK-Agent.exe setup`) plus guided server launcher (`KhoiDong_ChaMe.bat`)
  remove routine need for manual Terminal/PowerShell commands, manual JSON editing,
  manual file copying, or manual `icacls`/permission commands during normal
  household setup.
- [ ] Guided flow preserves explicit administrator consent/elevation,
  parent-verified server trust (out-of-band SHA-256 fingerprint/SPKI pin
  confirmation before credentials; no silent TOFU or discovery-installed trust),
  `LocalSystem` DPAPI binding (`cache.key` created by `SYSTEM` before
  `bootstrap.json` cleanup) and protected ACLs, and mandatory visible child
  operation.
- [ ] Guided installer/updater (`packaging/install-windows.ps1`) stops
  `OGKAgentService`, waits for `SERVICE_STOPPED` and zero remaining `OGK-Agent`
  processes before modifying binaries, detects external locks on
  `servicemanager.pyd` / `_internal\*` (such as Event Log `EventMessageFile`
  readers), avoids partial overwrites (`-UseVersionedRelease` immutable release
  swap or `-PrepareRebootOnLock` reboot-scheduled swap), explicitly requests an
  administrator restart when an OS process holds a lock without killing Event Log,
  and sets safe SCM recovery (`failureflag 0`).
- [ ] Parent and child dashboard usability checks pass on desktop and mobile
  browsers (live device contact and command-state/`error_code` refresh without
  discarding unsaved policy edits, live 4-step guided onboarding checklist,
  unsaved-edit indicator, schedule presets, child summary cards, and clear
  status/error messages).

## Separate compatibility observations (Windows ARM64 in UTM — does not satisfy x64 acceptance)

Observed 2026-12-01 on Windows ARM64 in UTM running the x64-built frozen bundle
(after fixing console-less Uvicorn logging in `438102e`):

- `OGKAgentService` (`LocalSystem`) starts and stays `RUNNING` using the
  installed `C:\Program Files\OGK-Agent\OGK-Agent.exe` bundle.
- Startup notice and tray icon appear, child panel opens, remaining time
  decreases, parent dashboard shows recent contact, and the `+15 minutes`
  command applied and increased remaining time. `bootstrap.json` was removed
  while `agent.sqlite3`, `cache.key`, and `service.json` remained intact.
- **DNS fresh-lookup vs. cached-page observation (2026-12-01):** Clean-state
  Edge requests for blocked `example.com` are blocked by the agent DNS proxy
  (**DNS enforcement working for tested fresh lookups**). Normal Edge still
  displays previously visited `example.com` from `(disk cache)` with `0 B`
  transferred without making a DNS query (**cached-page blocking unresolved**,
  planned via browser-extension navigation blocking alongside the independent
  DNS agent).
- **C1 partial observations (2026-12-02 – 2026-12-03):**
  - Corrected hotline exemption check **passed**: `tongdai111.vn` remained
    accessible despite an explicit block rule (while `111.vn` and `vietsi.net`
    are not exempted).
  - Extension `ON` blocked cached navigation to `example.com` and prefilled the
    child appeal form; however, remaining C1 checks stay **pending/partial**
    until re-verified live on Windows: omnibox autocomplete (`ex...`)
    duplicate-notice suppression vs. unprotected InPrivate/extension-disabled
    fallback notices, stale-session/CSRF request submission feedback,
    extension disable/re-enable reconnection on already-open `/child/` tabs,
    and a configured `nt6_allowlist.school_portals` conflicting-block check.
- **C2 SafeSearch and DNS corpus observations (2026-12-03):**
  - **SafeSearch:** Google (`forcesafesearch.google.com`) and Bing
    (`strict.bing.com`) DNS and browser checks **passed**.
  - **Corpus Run #1 (intermittent failure):** `Set1-blocked_50`: `50/50
    REFUSED`; `Set2-education_20`: `14 NXDOMAIN`, `1 timeout`, `5
    ConnectionResetError`; `Set3 Appendix`: `60/60 ConnectionResetError`.
    Immediately afterward, `OGKAgentService` stayed `RUNNING` with IPv4/IPv6
    UDP port 53 bound to PID `5080`; without restarting, `nslookup` returned
    `REFUSED` (blocked synthetic domain) and `NXDOMAIN` (educational domain)
    through both the agent and upstream `192.168.64.1`, and no matching new
    failure appeared in `startup-diagnostics.log`.
  - **Corpus Run #2 (targeted diagnostic retest — passed):** `Set1-blocked_50`:
    `50/50 REFUSED`; `Set2-education_20`: `20/20 NXDOMAIN` (`0/20` false
    positives); `Set3 Appendix`: `60/60` matched (`education 20/20 NXDOMAIN`,
    `child_entertainment 10/10 NXDOMAIN`, `social_media 8/8 REFUSED`,
    `games 7/7 REFUSED`, `doh 5/5 REFUSED`, `simulated_blocked_10 10/10
    REFUSED`). No `LIVE FAILURE DIAGNOSTIC` block was triggered.
  - **Remaining C2 uncertainties and hardening (updated 2026-12-16):** Run #1's
    timeout and `ConnectionResetError` burst was **not reproduced** in Run #2;
    candidate cause (2) was confirmed in code (`SyncEngine.accept_policy()`
    unconditionally triggered `on_policy()` / `policy_changed` on unchanged
    policy redelivery after transient disconnects, tearing down and rebinding
    `DNSProxy` and Windows DNS settings). Fixed in code (`agent/sync_engine.py`,
    `agent/service_runtime.py`, `agent/dns_proxy.py`, `agent/startup_diagnostics.py`):
    unchanged policy redeliveries no longer fire `on_policy()`, genuine policy
    updates now swap `DNSProxy.filter` in-place via `replace_filter()` without
    closing port 53 or flapping Windows DNS settings, and redacted runtime DNS
    lifecycle transitions (`dns_proxy_started`, `dns_filter_reloaded`,
    `dns_visibility_suspended`/`resumed`, `dns_udp_recovery_scheduled`/`completed`,
    `dns_proxy_stopped`) are logged to `startup-diagnostics.log` with zero
    queried domain names or secrets. Candidate causes (1) and (3) remain
    instrumented rather than claimed eliminated until verified live on Windows,
    and `dns_udp_connreset_disabled` via `OGK-Agent.exe self-check --no-tk`
    remains **pending** until actual Windows output is recorded.
- **C3 checkpoint 1 — renamed-executable SHA-256 blocking (2026-12-03, elevated interactive account):**
  - Baseline: standalone WinForms test executable copied/renamed to `game.exe`
    stayed running without the test block rule (`BASELINE OK`).
  - Enforcement: after enrolling its SHA-256 under the different process name
    `enrolled_original.exe` and syncing policy, launching `game.exe` displayed
    the companion block notice and terminated the application; `Get-Process game`
    returned nothing.
  - Event evidence: connected extension notices confirmed `type="blocked_app"`,
    `subject="game.exe"`, `duration_sec=0`.
  - **Remaining unverified:** standard-user (non-administrator) acceptance,
    native Windows 10/11 x64 acceptance, and hash-cache invalidation on binary
    replacement/update remain **pending**.
- **Resolved in code; live Windows re-verification pending — failed `add_15m` commands & `v1_quota_grants` accounting (observed 2026-12-03, fixed 2026-12-16):**
  - Six `add_15m` commands were issued within ~22 seconds for device
    `1e1264e2-1b51-4e72-91ed-8c35ba2f6a5a`: sequences `8, 10, 11, 13` recorded
    `status="applied"`, while sequences `9` and `12` recorded `status="failed"`
    with `ack_error_code="untrusted_command_time"` (for seq `9`:
    `issued_at=2026-12-03T03:06:12.134977Z`, `ack_ts=2026-12-03T03:06:12.106484Z`;
    for seq `12`: `issued_at=2026-12-03T03:06:26.300436Z`,
    `ack_ts=2026-12-03T03:06:26.258645Z`; historical sequence `3` on `2026-12-02`
    showed the same pattern).
  - Read-only verification against `v1_quota_grants` confirmed that both failed
    commands (`seq 9` and `seq 12`) still have `+900s` rows (`+1800s` total)
    included in server `limit_seconds` (`8100s` total in `v1_quota_grants` for
    `2026-12-03` vs. `6300s` across the 7 `applied` commands).
  - **Root cause & fix (2026-12-16):**
    1. `TrustedClock.reconcile()` anchors `server_time` after HTTP heartbeat
       RTT, leaving `clock.now()` ~25–50 ms behind server UTC; fast WSS
       delivery then failed `instant < command.issued_at` with zero skew
       tolerance. `CommandProcessor.apply()` (`agent/sync_engine.py`) now allows
       a bounded 5-second skew tolerance matching `TrustedClock.reconcile()`,
       while still rejecting uncertain post-reboot clocks, expired commands,
       and >5-second future timestamps.
    2. `commands.create()` inserted `v1_quota_grants` at issuance without
       removing or excluding grants whose `PendingCommand` ended in `failed` or
       `expired`. `backend/app/services/commands.py` and
       `backend/app/services/core.py` now revoke `QuotaGrant` rows on terminal
       `failed`/`expired` transitions, expire overdue child grants before
       summing `limit_seconds`, restore grants idempotently if a late `applied`
       ack arrives after server expiry, and defensively exclude any historical
       `failed`/`expired` `PendingCommand` rows via `outerjoin` without
       requiring a DB reset.
    3. Verified on CPython 3.13.7/macOS (2026-12-16): full pytest **382 passed,
       1 skipped** (375 sandboxed + 7 loopback/TLS), Node **22 passed, 1 skipped**,
       `pip check` passed. Live Windows rapid `add_15m` re-verification **passed**
       on Windows 11 ARM64 (2026-12-19, below); native Windows 10/11 x64
       re-verification remains **pending**.
- **Comprehensive ARM64 compatibility & regression run (2026-12-16 – 2026-12-19, Windows 11 Home Build 26300 `Arch=ARM64`, Python 3.13.17 64-bit, Node v26.14.0, Edge `159.0.4402.55`, Chrome not installed):**
  - **Preflight & Bundle self-check (`OGK-Agent.exe` SHA-256 `9F7D042FCC57F47434B1FCCB2291FED18BBEC120A5B1241843516AB90455F2A5`):**
    PowerShell AST **0 parse errors** across `install-windows.ps1`,
    `update-windows.ps1`, `build-windows.ps1`, `run-windows-acceptance.ps1`.
    `self-check` **passed** with `dns_udp_connreset_disabled=True`,
    `dns_ipv6_listening=True`, `dns_in_place_reload=True`,
    `command_skew_guard=True`.
  - **Guided server & lock-safe updater:** `backend.scripts.setup_server --launch`
    provisioned clean HTTPS/keys/public-trust on macOS; `install-windows.ps1 -Mode Update`
    stopped `OGKAgentService`, confirmed 0 remaining `OGK-Agent` processes and 0
    locked files, preserved `C:\ProgramData\OGK-Agent`, verified installed
    `self-check`, and started `OGKAgentService` (`LocalSystem`, Session 0 + Session 1
    companion running cleanly with `CREATE_NO_WINDOW` fix `1f7b49f`).
  - **DNS, SafeSearch, NT6 & Retention (`run-windows-acceptance.ps1`):**
    `Set1 blocked_50`: **50/50 REFUSED (0 errors)**; `Set2 education_20`:
    **0/20 REFUSED (0 errors)**; Google & Bing SafeSearch **PASS**;
    `tongdai111.vn` **`NOERROR` PASS**; `startup-diagnostics.log` delta during
    corpus run: **0 new restart/error lines**; Disposable 90-day Retention CLI
    **PASS** (`v1_activity: 1` purged, `keep.example` survived).
  - **Windows automated test suites:** `pip check` clean; Node tests **24/24
    passed (0 skipped, including real headless browser test)** on 2026-12-19
    (and relaxed Windows 15.6 ms timer budget in `076c8d2`); Windows `pytest -v`
    **392 passed, 0 failed** (`112.40 s`, after fixing weekday-hardcoded
    assertions in `e2c5b85` and adding pre-lock + heartbeat resilience tests).
  - **Phase C1 Edge extension & NT5/NT6 checks:** All 6 checks **passed**
    (disk cache, open tabs, BFCache, omnibox dedup vs. InPrivate fallback,
    unblock + `tongdai111.vn`/school portal exempt vs. `111.vn`/`vietsi.net`
    blocked, stale-session/CSRF inline error feedback, disable/re-enable bridge
    reattach, full browser restart `OFF` notice, and parent/child summary-card
    report parity).
  - **Automated Block 2 evidence (`run-windows-block2.ps1`, `ogk-block2-evidence-20261219-141056` & `ogk-block2-evidence-20261219-151746`):**
    - Rapid 6× `add_15m`: **PASS — 6/6 `applied`**, `0` `untrusted_command_time`
      failures, latency **`min=646 ms, max=3,038 ms`** (≤5s).
    - Policy publish → in-place DNS reload: **PASS — `v34` synced in `51.7 s`**
      (≤60s) via `dns_filter_reloaded` without dropping port 53.
    - C3 renamed executable SHA-256 (`game.exe` enrolled under
      `enrolled_original.exe`): baseline **PASS**, termination within 10s
      **PASS**, binary-replacement hash-cache invalidation (`v2` stayed running
      5s with new SHA-256) **PASS**.
    - M7 visibility & recovery: Explorer restart recovery **PASS** (`Service=Running`,
      `OGKProcesses=2`), companion kill → service stop **PASS (`7.6 s`, ≤15s)**,
      SCM recovery did **not** restart after 10s **PASS**, DNS restored off
      `127.0.0.1` (`8=192.168.64.1`) **PASS**.
    - M10 `-3h` clock rollback: **PASS** (`used_before=2711s`, `used_after=2711s`,
      clock restored).
    - Orderly stop DNS & Secure DNS rollback: **PASS** (`8=192.168.64.1`,
      `EdgeDoH=(absent/restored)`, `ChromeDoH=(absent/restored)`).
    - Standard non-admin account `child-test` ACL denial (`ogk-block2-evidence-20261219-151746`):
      **PASS** (`InAdministrators=False; ProgramDataDenied=True; ProgramFilesWriteDenied=True`).
  - **Pre-lock explanation, quota warning/lock & pre-login reboot checks (2026-12-19 – 2026-12-21):**
    - Schedule boundary lock (`1f1c17c`): confirmed visually that the topmost
      Vietnamese explanation window (`"Đã đến giờ nghỉ theo lịch. Máy sẽ khóa sau vài giây."`)
      stays readable for ~3 seconds before native Windows lock (`LockWorkStation`),
      and heartbeat reconnect locking + 10s retry backoff + diagnostics were
      hardened in `d7b2d71`.
    - Live quota warning & deadline lock (2026-12-21, `v49` `weekday_seconds=660`
      → restored `v51` `5400` s): confirmed 1-minute warning popup followed by
      3-second Vietnamese explanation popup and native Windows lock at the exact
      quota boundary (`660 s` / `664 s` cumulative), plus clean `node --test`
      verification after `076c8d2`.
    - Real Windows reboot with 15–20 s pre-login wait (2026-12-21): **PASS** —
      zero `WTSQueryUserToken (1008)` pre-login errors on boot; retained shutdown
      DNS recovery journal replayed cleanly on startup (`15:42:27Z event=dns_proxy_started
      port=53 ipv6_listening=True udp_connreset_disabled=True`) and heartbeats
      resumed (`22:43:08+07:00`). Observed shutdown-time `ImportError` on lazy
      `win32event` load during OS teardown; fixed by preloading `win32event` in
      `launch_companion` and guarding `stop_companion`.
- These compatibility notes are recorded separately; **all** native Windows
  10/11 x64 (`AMD64`) checklist items above, physical 1-hour accuracy check,
  two-device demo, and Chrome browser checks remain **pending**.

### Wave 4 Stage 1 — Preliminary Windows ARM64 Verification (`546fad2`, 2026-12-24)

> **Status:** **Preliminary Windows ARM64 verification only** (UTM VM,
> `Microsoft Windows 11 Home Build 26300`, `Arch=ARM64`, x64 Python `3.13.17`
> under Prism emulation, Node `v26.14.0`, Edge `159.0.4402.78`, `Chrome=not-found`).
> **`F-P0-05` remains OPEN** until Stage 2 executes on native Intel/AMD `AMD64`
> Windows 10/11 hardware/VMs.

- **Architecture-independent defects caught & fixed in Stage 1:**
  1. `546fad2`: `design-system/generate.py --check` failed on Windows Git CRLF
     checkouts and emitted backslash paths (`\`). Fixed with `\r\n` → `\n`
     normalization on text checks and `.as_posix()` output + CRLF regression test.
  2. `5cc9af2`: `backend/app/bootstrap.py:113` raised `NameError: name 'os' is
     not defined` on real provisioned v1 HTTPS server startup (`MMT_ENABLE_LEGACY_DISCOVERY`
     check). Fixed by importing `os` + provisioned-startup regression test.
  3. `88afa4d`: `packaging/run-windows-block2.ps1` now accepts an optional
     `OGK_TEST_PARENT_PW` environment override (still cleared in `finally`) so
     authorized non-interactive SSH runs do not hang on `Read-Host -AsSecureString`.
  4. `8dca802`: Investigated the `22.0 s` visibility-stop latency (not emulation):
     `CompanionBridge.visible()` stayed `True` for `6 s` after `last_seen`, and
     `AgentService.supervise()` only began its `15 s` `recovery_seconds` timer
     *after* `visible()` flipped `False` (`6 s + 15 s + ~1 s teardown = ~22 s`),
     causing deterministic failure against the `<= 20 s` harness threshold.
     Fixed `supervise()` to anchor `missing_since` at `bridge.last_seen` when
     `icon_visible` was `True` and heartbeats ceased (while preserving the full
     `15 s` recovery window during Explorer restarts), with a unit regression test.
- **Connected & Offline Stage 1 ARM64 Matrix (`ogk-utm`, `192.168.64.2`, isolated test DB):**
  - `Preflight` (`run-windows-acceptance.ps1`): **PASS** (`exit 0`, `[WARN-NON-X64]` banner, all 5 `.ps1` AST checks `0` errors).
  - `Tests` (`pip check`, `pytest`, `Node`): **PASS** (`460/460` Windows `pytest`, `0` skipped; `36/36` Node).
  - `Service` & `Retention`: **PASS** (`LocalSystem=True; Running=True`, `bootstrap.json=False`, `LocalSystem` DPAPI isolation, disposable 90-day retention).
  - `build-windows.ps1` & `install-windows.ps1 -Mode Update -UseVersionedRelease`: **PASS** (`exit 0`, `OGK-Agent-Windows.zip` SHA-256 `4a829c76...`, `2000/2000` files updated, `self-check` passed, `C:\ProgramData\OGK-Agent` preserved; built with x64 wheels under Prism emulation — native `AMD64` build still required in Stage 2).
  - **Connected DNS 3-corpus, SafeSearch & NT6 (`v52`):** **PASS (0% false blocking)** — `blocked_50` **50/50 `REFUSED`**, `education_20` **20/20 `NOERROR`+answers** (`0` `REFUSED`), Appendix `education` **20/20**, `social_media` **8/8**, `games` **7/7**, `doh` **5/5**, `simulated_blocked_10` **10/10**, Google & Bing SafeSearch `CNAME/A/AAAA` **PASS**, NT6 `tongdai111.vn` `NOERROR`+1 answer **PASS**, `0` diagnostics errors. *(Note: during the first run `dictionary.com` returned upstream `SERVFAIL` — not `REFUSED` — and resolved cleanly on rerun; during the second run 1 `child_entertainment` domain saw transient upstream `SERVFAIL`, again `0` `REFUSED`. Zero false-positive blocks occurred.)*
  - **Emergency Command Latency & Additional-Time Grants (`RapidAdd15m`):** **PASS** (`6/6 applied`, `0` failures, **`min=87 ms, max=2935 ms`** ≤ 5 s).
  - **Policy Publish → In-Place Sync (`AppBlock`):** **PASS** (`v53` synced in `21.1 s` ≤ 60 s).
  - **App Filtering & SHA-256 Matching (`AppBlock`):** **PARTIAL** — Baseline (`game.exe` allowed) **PASS**, hash-cache invalidation (`v2` allowed) **PASS**; `C3 Renamed SHA-256 Termination` returned `FAIL` over SSH Session 0 because `Start-Process` launched `game.exe` in Session 0 while `WindowsProcesses` intentionally monitors interactive Session 1 only. Must be executed from an interactive desktop PowerShell window in Stage 2.
  - **Clock Rollback (`ClockTamper`, `-3h`):** **PASS** (`used_before=303s == used_after=303s`, clock restored, `clock_rollback` `SecurityEvent` verified in server `v1_security`).
  - **Offline Caching, 7-Day Fail-Open, & Reconnect Recovery:** **PASS** — Verified 7-day fail-open on expired `2026-12-01` cache; verified offline cached DNS enforcement (`facebook.com`/`roblox.com` `REFUSED`, `tongdai111.vn`/`khanacademy.org` `NOERROR`) while backend was stopped; verified automatic `401` → `POST /api/v1/auth/refresh` (`200 OK`) → heartbeat + WSS `/api/v1/commands` reconnect when backend returned.
  - **Visibility & DNS Rollback (`DnsRollback`, `Visibility`):** **PARTIAL (fix `8dca802` code-verified; awaiting live verification from a rebuilt Windows `.exe` in Stage 2)** — Explorer restart recovery **PASS**, SCM non-loop **PASS** (`stayed_stopped_after_10s=True`), orderly & visibility-stop DNS/DoH rollback **PASS** (`8=192.168.64.1`); stop latency was `22.0 s` before `8dca802` (`8.2 s` on rerun overlapping Explorer recovery). `8dca802` eliminates the 6 s + 15 s double-wait in code and unit tests (`test_supervise_visibility_stop_anchors_at_last_heartbeat_avoiding_6s_plus_15s_double_wait`), pending live execution on the newly built native `AMD64` executable.
  - **Standard-User ACL Probe (`Acls`):** **PARTIAL** — `child-test` `InAdministrators=False` **PASS**; Session 0 child probe exited `-1073741502` over non-interactive SSH (must run interactively in Stage 2).
  - **Clean Install (`CaiDat_MayCon.bat` / `/kids/`), Chrome + Edge Extension Live Checks, 1-Hour Stopwatch, Native `AMD64` Build, Two-Device Demo:** **NOT RUN** in Stage 1 (`Chrome=not-found` on VM; requires interactive desktop & native `AMD64` hardware in Stage 2).

### Wave 4 Stage 2 — Reproducible Native `AMD64` Teammate Handoff Procedure (`F-P0-05`)

> **Self-contained teammate handoff:** See [docs/windows-amd64-handoff.md](./windows-amd64-handoff.md) for the complete, copy-paste-ready native `AMD64` build, automated harness, manual desktop test, evidence collection, and cleanup runbook.

Run on a **native Intel/AMD x64 (`AMD64`) Windows 10/11** computer (plus a
second x64 Windows PC/VM for the Two-Device Demo) using synthetic test data only:

1. **Prerequisites (Elevated PowerShell on native `AMD64` Windows 10/11):**
   - Install x64 Python 3.13 (with Tk), Node.js LTS, Google Chrome, and Microsoft Edge.
   - Clone/checkout the exact release-candidate commit (`git checkout main` at `>= 546fad2`).
   - Create `.venv`: `py -3.13 -m venv .venv`, then install locked sets:
     `.\.venv\Scripts\python.exe -m pip install -r requirements\backend.txt -r requirements\windows-agent.txt -r requirements\dev.txt`.
2. **Build the real `AMD64` release artifact:**
   - `powershell -ExecutionPolicy Bypass -File packaging\build-windows.ps1`
   - Verify `exit 0`, `dist\OGK-Agent\OGK-Agent.exe self-check`, `dist\windows-bundle-sha256.csv`, and `dist\OGK-Agent-Windows.zip`.
3. **Start the trusted-LAN HTTPS server (parent host or separate disposable DB):**
   - Run `KhoiDong_ChaMe.bat` (or `.\.venv\Scripts\python.exe -m backend.scripts.setup_server --launch`) with a fresh disposable test DB and export `public-trust\`.
4. **Clean Guided Install & Enrollment (Child Device #1 + #2):**
   - Create non-Admin local account `child-test`.
   - Test `packaging\CaiDat_MayCon.bat` (non-elevated double-click → UAC) and `/kids/` download flow; complete enrollment and publish policy `v1` in `/parent/`.
   - Verify `install-windows.ps1 -Mode Update` (and `-UseVersionedRelease`) preserves `%ProgramData%\OGK-Agent`.
5. **Run Automated Native `AMD64` Harnesses (with `child-test` logged in & unlocked):**
   - `powershell -ExecutionPolicy Bypass -File packaging\run-windows-acceptance.ps1 -Stage All` (confirm **no** `[WARN-NON-X64]` banner, `0` failures, `exit 0`: Preflight, Service/DPAPI, 3-corpus DNS + SafeSearch + NT6, Retention, 460/460 `pytest`, 36/36 Node).
   - `powershell -ExecutionPolicy Bypass -File packaging\run-windows-block2.ps1 -Stage All` (confirm `0` failures, `exit 0`: `RapidAdd15m` ≤5s, `Acls`, `AppBlock` SHA-256 rename & cache invalidation ≤60s, `Visibility` ≤20s & no SCM loop, `ClockTamper` `-3h`, `DnsRollback`).
6. **Execute Manual Observations & Measurements:**
   - Chrome + Edge unpacked extension (`blocked.html` disk/memory/BFCache, SafeSearch, no duplicate companion popups, pinned origin rejection).
   - Physical 1-hour timing stopwatch (`≤ ±30 s/hr` incl. >5 min idle & lock exclusion), 3-min quota + `+15m` warning re-arm, schedule boundary lock (`≤5 s`), offline reboot recovery, and Two-Device Demo (shared quota, offline overspend reconciliation, online+offline deletion wipe, clean uninstall DNS restoration).
7. **Record Evidence:** Paste all measured timings, OS/browser versions, `OGK-Agent-Windows.zip` SHA-256, and harness `summary.md` results into this file and close `F-P0-05` in [docs/audit.md](./audit.md).

## Manual two-device demo and sign-off

1. Record consent, versions and installation/trust evidence. Show both genuine
   tray icons, child transparency and absence of covert/content inspection.
2. Display one child's online shared quota across two devices; demonstrate
   simultaneous use charges two device-seconds per second and separate app/domain
   reports agree between parent and child, including requests and policy audit.
3. Publish a policy; time ≤60s. Issue lock and +15m; time ≤5s and show exactly-once
   delivery. Exercise schedule, safe app/domain block, explanation, appeal and
   immutable emergency destination exemptions whenever browsing is available.
   Note honestly that native Windows lock preserves OS emergency functions but
   prevents ordinary same-device browser access; a separate emergency device is
   an operational fallback, not proof of compliance if SPEC NT6 requires
   in-lock website access.
4. Disconnect both devices, demonstrate independent offline use/accepted possible
   overspending, restart, reconnect, deduplicate and reconcile without new quota.
5. Delete the profile with one device offline; show immediate server erasure,
   pending wipe, quarantined uploads, reconnect wipe and durable acknowledgement.
6. Uninstall both devices and prove DNS/normal networking restoration. Record all
   measured values and unresolved failures. Release sign-off requires every
   relevant Windows 10/11/browser row above, the actual Windows-built directory
   bundle and this two-device demonstration; automated macOS tests alone cannot
   close those gates.

### Wave 4 Stage 2 — AMD64 lab execution (2026-12-26 to 2026-12-27)

**Release gate `F-P0-05` remains OPEN.** Tested checkout
`17b5cd2131e81fa5eb8c1a4b71edbc7588f0abaa` on VirtualBox with native AMD-V on
an AMD Ryzen 7 5800H host. The child VM ran Windows 10 Home x64 build 19045
with Python 3.13.14 (64-bit, Tk 8.6), Node 26.15.1 (x64), Git 2.56.1,
Chrome 159.0.8154.113 and Edge 159.0.4402.78. Lab snapshots
`S0-clean`, `S1-built` and `S2-enrolled` isolate the test changes.

| Handoff check | Result | Evidence |
| --- | --- | --- |
| Native build and download | PASS | Build and full self-check passed, including all 13 design assets. PE machine `0x8664`. The ZIP and its copy downloaded via the HTTPS `/kids/` page had SHA-256 `2bf61482e794f83a2688ecfdd1a9f11f3b4b0200f283c68721fe1ee71af6e71c`. The executable SHA-256 was `00253107edb57f6cdda38a4629286411635b40d143c189ba00a237ceb59891f8`. |
| Trusted-LAN deployment | PASS | The Linux parent host used the project's HTTPS provisioning code and a disposable DB on a VirtualBox host-only LAN. `https://192.168.56.1:8008/kids/` delivered the installer and public trust archive. Certificate fingerprint `0A:7E:A9:3F:77:25:58:C9:63:C4:34:BE:3C:8F:08:42:0E:99:1B:5F:78:36:5D:D0:5B:0C:9C:78:E4:E9:15:FB` was checked against the wizard before pairing. |
| Guided installer batch | FAIL | The packaged `CaiDat_MayCon.bat` accepted UAC and copied the validated executables. CMD emitted `'Quan' is not recognized` in the menu and `. was unexpected at this time.` before the wizard. The documented `OGK-Agent.exe setup --trust-dir` command opened the wizard and allowed the remaining checks. |
| Enrollment and update | PASS | The isolated parent published signed policy v1. A visible companion and a `LocalSystem` service started from Program Files, and the setup removed its bootstrap file. `Update -UseVersionedRelease -SkipWizard` preserved the ProgramData cache key and service configuration. No file lock arose to force the versioned-directory fallback. |
| Block 1 preflight, service, retention and DNS | PASS | Native AMD64 and all five PowerShell AST checks passed. Service-account DPAPI rejected the interactive user. Blocked corpus returned 50/50 REFUSED, educational corpus resolved 20/20 with zero false blocks, all Appendix groups passed, Google and Bing CNAME/A/AAAA passed, NT6 resolved, and DNS diagnostics had zero new entries. Isolated 90-day retention and pip check passed. |
| Block 1 Windows pytest | PASS | 462 passed, with 8 warnings, in 257.46 seconds. |
| Block 1 Windows Node | FAIL on default Edge launch; Chrome retry PASS | The unchanged Block 1 command yielded 35 passed and 1 failed. Its real-browser case reported `Browser exited early (0)`. Using the installed Chrome as the test runner's browser in a separate Windows run yielded 36/36 without changing the test files. |
| Block 2 rapid grants and ACL | PASS | Six grants applied in 63–2,865 ms. Windows denied the standard `child-test` user both ProgramData enumeration and Program Files writes. |
| Block 2 app SHA-256 filter | PASS | Policy sync took 21.9 s. The renamed v1 app terminated within 10 s, then the v2 replacement at the same path stayed running for 5 s. The same checks passed for `Tro chơi đổi tên.exe`, with 1.8 s policy sync. |
| Block 2 visibility stop (`8dca802`) | PASS | Explorer restarted while the service stayed running. After terminating the companion, the service stopped in 15.8 s, stayed stopped at the 10 s SCM observation, and restored adapter DNS. |
| Block 2 clock rollback | PARTIAL | The harness passed its no-replenishment check with 653 s before and 664 s after a three-hour clock change. The clock was restored, and the backend recorded `clock_rollback` events. The two report readings differ by 11 s, so this run leaves the handoff's exact-equality criterion open. |
| Block 2 orderly stop | PASS | Adapter DNS was restored off loopback, and the Edge and Chrome DoH policy values returned to their original absent state. |

| M1 Chrome and Edge extensions | PARTIAL | Both browsers loaded the unpacked extension, accepted the device PIN, connected the extension, and redirected to `blocked.html`. Both recorded URLs contain the hostname and policy metadata only, with no original path or query. The Chrome live-policy transition also produced a companion popup before the redirect. Cache variants, browser restart, and the full fallback and exemption matrix remain open. |
| M2 quota warning, lock and unlock | FAIL | Urgent lock and unlock acknowledgements arrived in 3.294 s and 1.132 s, and urgent lock displayed the Windows lock screen. The 180 s policy displayed the one-minute warning and the Vietnamese pre-lock explanation. At 180 s consumed, the desktop stayed open and the service stopped with `AttributeError: TimeEnforcer has no attribute remaining` at `agent/enforcement_worker.py:245`. The grant re-arm and schedule boundary remain open. |
| M3 physical one-hour measurement | PENDING | The complete 45-minute active, 10-minute idle and 5-minute locked measurement has yet to be recorded. |
| M4 offline reboot | FAIL | An offline Windows reboot exposed a service startup crash. The service stored adapter index 12 and Windows returned index 13 for the same named adapter after reboot. The stale index produced an empty PowerShell snapshot that `agent/dns_settings.py` failed to parse. Reconnecting both guest networks left the service stopped, and a manual restart reproduced the DNS error. A later test-only rebind allows other checks to proceed. See `observations/m4-offline-reboot-crash.png` and `observations/m4-interface-index-change.png`. |
| M5 two-device usage and deletion | PARTIAL | Two x64 devices enrolled to the same test profile. Deletion removed the profile and selected activity, security, policy and credential records immediately. A acknowledged after a manual service restart. B had both links down at deletion and changed from `pending wipe` to `applied` after reconnection without a service restart. A late security upload returned 401 and the erased tables stayed empty. The two guests were run sequentially to stay within host memory, so concurrent quota charging and simultaneous offline reconciliation remain open. |
| M6 clean uninstall | PASS | Both guests returned SCM 1060 after removal, both OGK directories were absent, and the Chrome and Edge DoH policy values were absent. Both guests resolved an external test domain with the original DNS and received HTTP 200 over HTTPS. |

The evidence archive is `ogk-amd64-acceptance-2026-12-26.zip`. It includes the
native harness outputs, build checksums and manual observations from this run.

Both isolated guests were shut down after removal. Guest A was restored to
`S0-clean`, and the original `TestMMT` VM was outside this run.

> **Release-Candidate Retest Tracking (`feature/setup-onboarding`, `F-P0-05` still OPEN):**
> Root-cause fixes for the Wave 4 Stage 2 findings (`CaiDat_MayCon.bat` CMD syntax,
> M2 `TimeEnforcer.remaining()` quota crash, M4 stale Windows `InterfaceIndex` across
> offline reboots, M5 online `wipe-ack` cancellation race, independent Edge/Chrome
> browser tests, and measured-monotonic `ClockTamper` bounds) plus Inno Setup 6
> graphical installers have been implemented and ARM64-VM smoke-tested on
> `feature/setup-onboarding`. **None of the Wave 4 Stage 2 failures above are marked
> resolved until re-verified on native Windows 10/11 AMD64** following the
> reproducible handoff checklist in [docs/onboarding-overhaul.md](./onboarding-overhaul.md).
