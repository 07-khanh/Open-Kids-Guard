# OpenGuard Kids — Phase 5B Native AMD64 Windows 10/11 Acceptance Handoff (`F-P0-05`)

> **Release Gate Status:** **`F-P0-05` is OPEN.** Do **not** tag a release, merge into `main`, or declare the application release-ready until every mandatory native `AMD64` check below (clean x64 build + automated harnesses + **M1–M6**) is executed with recorded evidence and signed off in [docs/windows-acceptance.md](./windows-acceptance.md).
>
> **Current Phase 5A Baseline (`feature/setup-onboarding`):** Phase 5A Steps 1–4 remediated Agent thread safety & online/offline sync (`P5-P0-02`, `P5-P1-01`, `P5-P2-01`, `P5-P2-04`), DNS/Extension parity, request handling & reporting accuracy (`P5-P1-03`, `P5-P1-04`, `P5-P1-07`, `P5-P2-07`), Web/Extension validation, state & `Cache-Control: no-store` (`P5-P1-08`, `P5-P2-02`, `P5-P2-06`, `P5-P2-08`), locale-independent Vietnamese date/24h time pickers (`vi-datetime.js`), and DNS uninstall restoration, clean-venv Server/Agent packaging, `active-release.txt` lifecycle & Child Tray request ordering (`P5-P1-02`, `P5-P1-05`, `P5-P2-05`, `P5-P1-06`). Windows 11 **ARM64** two-VM smoke builds & integration tests are recorded in [docs/handoff.md](./handoff.md); **they do not close `F-P0-05`**.

---

## 1. Required Windows Environment & Prerequisites

- **Hardware / OS (Mandatory):** Native **Intel or AMD x64 (`AMD64`)** running **Windows 11 x64** and/or **Windows 10 x64**. *(Do not use ARM64 emulation; `run-windows-acceptance.ps1` must NOT emit `[WARN-NON-X64]`.)*
- **Two-Device Requirement:** Two enrolled Windows x64 child devices (two PCs or two x64 VMs) on the same trusted private LAN as one HTTPS parent server (`KhoiDong_ChaMe.bat` on a parent machine or separate VM).
- **Software Prerequisites (x64):**
  - **Python 3.13 x64** with **Tk/Tcl** enabled (`winget install Python.Python.3.13 --architecture x64`).
  - **Node.js LTS x64** (`winget install OpenJS.NodeJS.LTS --architecture x64`).
  - **Google Chrome** and **Microsoft Edge** (current stable x64 builds — *both* browsers are required).
  - **Git for Windows**.
- **Test Accounts & Data Isolation (No Real Children's Data):**
  - One Administrator account (e.g. `ogk-admin`) for installation, builds, and elevated harnesses.
  - One **standard non-Administrator** local account `child-test` (member of `Users` only, **never** `Administrators`) for interactive desktop testing and real OS ACL denial proof.
  - **Disposable test backend DB only** (never use a personal or production database).
  - If using VMs, take snapshots before starting (`S0-clean` pre-install, `S1-built` post-build, `S2-enrolled` post-enrollment).

---

## 2. Optional Remote SSH Setup (Minimizes Manual Commands)

If you want the coding agent (or a remote operator on the LAN) to run the non-GUI build, update, `Preflight`, `Service`, `Retention`, `Tests`, `DNS`, `RapidAdd15m`, `ClockTamper`, and `DnsRollback` stages unattended, run once in an elevated PowerShell:

```powershell
Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
Start-Service sshd; Set-Service -Name sshd -StartupType Automatic
New-ItemProperty -Path 'HKLM:\SOFTWARE\OpenSSH' -Name DefaultShell `
  -Value 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -PropertyType String -Force | Out-Null
Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq 'Public' } | Set-NetConnectionProfile -NetworkCategory Private
# Paste authorized ed25519 public key into C:\ProgramData\ssh\administrators_authorized_keys, then:
icacls.exe C:\ProgramData\ssh\administrators_authorized_keys /inheritance:r /grant 'Administrators:F' /grant 'SYSTEM:F'
Restart-Service sshd
```

> **Session 0 Limit:** OpenSSH runs in Session 0 (non-interactive). **Always** run `AppBlock`, `Acls`, `CaiDat_MayCon.bat`, and browser/tray checks from an **interactive desktop session** (logged in on the console/RDP as desktop user, with an elevated PowerShell window where required).

---

## 3. Ordered Build, Server & Automated Acceptance Commands

### Step 1 — Checkout Exact Revision & Clean-Venv Build of Native `AMD64` Artifacts
In an elevated PowerShell on the native `AMD64` test PC (with Python 3.13 x64, Node.js LTS x64, and Inno Setup 6 installed):

```powershell
git clone https://github.com/07-khanh/Open-Kids-Guard.git C:\OGK\MMT-Project
Set-Location C:\OGK\MMT-Project
git checkout feature/setup-onboarding
git rev-parse --short HEAD

# Verify native AMD64 & Python 3.13 x64
$env:PROCESSOR_ARCHITECTURE  # Must print: AMD64

# 1. Build OGK-Agent in a brand-new, isolated venv
py -3.13 -m venv C:\Temp\ogk-x64-agent-venv
powershell -ExecutionPolicy Bypass -File packaging\build-windows.ps1 `
  -Python C:\Temp\ogk-x64-agent-venv\Scripts\python.exe -RequireInstaller

# 2. Build OGK-Server in a separate brand-new, isolated venv (bundling Agent packages for /kids/)
py -3.13 -m venv C:\Temp\ogk-x64-server-venv
powershell -ExecutionPolicy Bypass -File packaging\build-server-windows.ps1 `
  -Python C:\Temp\ogk-x64-server-venv\Scripts\python.exe -IncludeAgentPackage -RequireInstaller
```
**Expected:** `exit 0` for both builds; `design-system/generate.py --check` (`17 files`); `dist\OGK-Agent\OGK-Agent.exe self-check` passes; `dist\OGK-Server\OGK-Server.exe --self-check --no-tk` exits `0` (verifying `vi-datetime.js` & `browser-extension/worker.js`); PE machine `0x8664` (`AMD64`); artifacts produced: `OGK-Agent-Setup-x64.exe`, `OGK-Agent-Windows.zip`, `OGK-Server-Setup-x64.exe`, `OGK-Server-Windows-x64.zip` (plus `.sha256` & CSV); zero `.db`, `secrets.json`, keys, or logs inside `dist\`.

> **Smart App Control (Windows 11):** Authenticode code signing is deferred post-release (`NotSigned`). On Windows 11 hosts where Smart App Control (`VerifiedAndReputableDesktop`) is enforced, unsigned PyInstaller/Inno Setup binaries are blocked by Code Integrity (Event ID `3077`/`3033`). **Do not disable Smart App Control on a personal host**; run packaging, acceptance harnesses, and M1–M6 inside isolated native `AMD64` Windows VMs (with Smart App Control off inside the VM).

For running the automated test suite in Step 4 (or standalone source `pytest` on Windows), create `.venv` with all locked requirements and **always run `pytest` from an Elevated PowerShell (Administrator)** because `WindowsProtectedFiles` tests verify real `SYSTEM` + `Administrators` DACLs via `SetNamedSecurityInfo`:
```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements\backend.txt -r requirements\windows-agent.txt -r requirements\dev.txt
```

### Step 2 — Start Isolated Trusted-LAN HTTPS Backend
On the parent host (or separate disposable directory on the LAN):

```powershell
# Provisions distinct keys + local TLS 1.2+ cert + public-trust\ outside the repo
# Prompts once for a >=10-character test parent password (do not reuse personal passwords)
.\KhoiDong_ChaMe.bat
```
Record the printed LAN HTTPS URL (`https://<LAN-IP>:8008`), certificate SHA-256 fingerprint, and `public-trust\` folder (`cert.pem`, `trust.json`, `VERIFICATION.txt`). Verify `https://<LAN-IP>:8008/kids/` serves `OGK-Agent-Windows.zip` and `public-trust.zip`.

### Step 3 — Clean Guided Installation & Enrollment (Interactive Desktop)
1. Create standard non-Admin account `child-test` (if not already present):
   ```powershell
   net user child-test /add *
   ```
2. On Child Device #1 (non-elevated desktop session), download/extract `OGK-Agent-Windows.zip` from `https://<LAN-IP>:8008/kids/` (or copy `dist\OGK-Agent-Windows.zip`) and **double-click `CaiDat_MayCon.bat`**.
3. Accept the UAC prompt, verify the certificate SHA-256 fingerprint out-of-band in the setup wizard, enter the 10-minute pairing code from `/parent/`, and publish Policy `v1` in `/parent/` (set generous daily quota e.g. `480 min` and open schedule during automated harnesses; enable Google & Bing SafeSearch; keep `games`/`social` = `ask`, `age_inappropriate` = `block`, `education`/`entertainment`/`unclassified` = `allow`).
4. Confirm `OGKAgentService` is installed under `C:\Program Files\OGK-Agent` (never a user-writable folder), `sc.exe qfailureflag OGKAgentService` shows `FALSE` (`0`), and the visible shield tray icon appears.
5. Verify lock-safe upgrade preserves `%ProgramData%\OGK-Agent`:
   ```powershell
   powershell -ExecutionPolicy Bypass -File packaging\install-windows.ps1 -Mode Update -UseVersionedRelease -SkipWizard
   ```

### Step 4 — Automated Acceptance Harness Block 1 (Interactive Elevated PowerShell)
Keep the desktop unlocked with `OGKAgentService` + visible tray companion running:

```powershell
$Ev1 = "C:\OGK\evidence\amd64-block1"
powershell -ExecutionPolicy Bypass -File packaging\run-windows-acceptance.ps1 -Stage All -OutputDir $Ev1
```
**Covers:** `Preflight` (native `AMD64`, OS/Chrome/Edge versions, all 5 `.ps1` AST checks, `self-check`), `Service` (`LocalSystem`, `icacls`, `bootstrap.json` absent, `LocalSystem` DPAPI isolation), `DNS` (live 3-corpus + SafeSearch + NT6 `tongdai111.vn` + diagnostics delta), `Retention` (disposable 90-day DB), and `Tests` (`pip check`, all `578` Windows `pytest`, all `57` Node tests with Chrome & Edge installed).

> **Note on Educational-Domain DNS Results:** Distinguish **false blocking** (`REFUSED` from `OGKAgentService`, must be **`0/20`**) from **transient upstream ISP/LAN resolver `SERVFAIL`**. If an external domain returns transient `SERVFAIL` (not `REFUSED`), verify directly against the upstream resolver (`nslookup <domain> <upstream-ip>`) and re-run `-Stage DNS` once.

### Step 5 — Automated Acceptance Harness Block 2 (Interactive Elevated Desktop PowerShell)
**MUST run from an interactive desktop PowerShell window** (not Session 0 SSH) so `AppBlock` launches `game.exe` in Session 1 and `Acls` runs the real `child-test` OS probe:

```powershell
$Ev2 = "C:\OGK\evidence\amd64-block2"
powershell -ExecutionPolicy Bypass -File packaging\run-windows-block2.ps1 -Stage All -OutputDir $Ev2
```
*(Prompts securely for the test parent password; for non-interactive SSH re-runs of non-GUI stages like `RapidAdd15m`, `ClockTamper`, or `DnsRollback`, you may set `$env:OGK_TEST_PARENT_PW` transiently in the shell — it is cleared in `finally`.)*

**Covers (including prioritized outstanding checks):**
- `RapidAdd15m`: 6× rapid `+15m` grants (`6/6 applied`, `0` failures, `<= 5 s`).
- `Acls`: Real OS `Access Denied` as standard user `child-test` on both `C:\Program Files\OGK-Agent` and `C:\ProgramData\OGK-Agent`.
- `AppBlock`: Interactive Session 1 policy sync (`<= 60 s`), renamed `game.exe` SHA-256 termination (`<= 10 s`), and binary-replacement hash-cache invalidation (`v2` allowed). Also test a renamed executable containing spaces/Unicode characters (verifies `F-P0-02` live).
- `Visibility`: **Live verification of `8dca802` visibility-stop fix** — Explorer restart survival, companion kill → service stop **`<= 20 s` (expected `~16 s`)**, SCM does **not** restart after 10 s, and DNS restores off `127.0.0.1`.
- `ClockTamper`: `-3h` clock shift retains consumed quota (`used_before == used_after`), restores real clock, and uploads `clock_rollback` `SecurityEvent`.
- `DnsRollback`: Orderly stop restores adapter DNS and Chrome/Edge `DnsOverHttpsMode`.

---

## 4. Phase 5B — Native Windows 10/11 x64 Acceptance Checklist (M1–M6)

Execute every gate **M1–M6** on clean native Windows 10/11 `AMD64` machines/VMs (snapshots `S0-clean` -> `S1-built` -> `S2-enrolled`) using synthetic test data only. Do **not** test on production/personal data or ARM64 emulation.

### M1 — Clean Installation, Trust Binding, Chrome & Edge Extension (`F2.3`, `F2.5`, `F-P0-04`, `P5-P1-03`, `P5-P2-02`)
- **Pre-conditions:** Clean x64 Parent host + clean x64 Child Device #1 (`S0-clean`), non-Admin account `child-test`, Chrome x64 and Edge x64 installed, no Python/Node required on target install machines.
- **Artifacts:** `OGK-Server-Setup-x64.exe`, `OGK-Agent-Setup-x64.exe` (downloaded via `/kids/`), `C:\Program Files\OGK-Agent\_internal\extension` (or `/kids/extension.zip`), `public-trust.zip`.
- **Actions:**
  1. Run `OGK-Server-Setup-x64.exe` on Parent host, finish first-run setup wizard, verify `https://<LAN-IP>:8008/parent/` and `/kids/` (`Cache-Control: no-store` on `/api/v1/*`, `/kids/` detects `x64` and offers `OGK-Agent-Setup-x64.exe` with matching SHA-256).
  2. Verify date/time pickers on Edge (`en-US` locale): Reports `Tùy chỉnh` and Overview `Cho phép ngoài lịch` modal display `dd/mm/yyyy` and 24-hour `HH:mm` (no `mm/dd/yyyy`, no `AM/PM`, no raw HTTP 422).
  3. On Child Device #1, install `OGK-Agent-Setup-x64.exe` (and separately verify `CaiDat_MayCon.bat` from `OGK-Agent-Windows.zip`), confirm certificate SHA-256 fingerprint out-of-band, pair device, and publish Policy `v1`.
  4. Load bundled extension in **both** Chrome and Edge, sign in at `/child/` with device PIN, and test: (a) disk cache, memory cache, BFCache Back/Forward, and open-tab redirect to `blocked.html`; (b) DNS vs Extension parity (`UNCLASSIFIED=block` + `EDUCATION=allow` keeps education sites accessible); (c) SafeSearch on Google & Bing; (d) `tongdai111.vn` exempt even when explicitly blocked; (e) expired policy clears DNR rules without wiping a still-valid 12h credential and recovers automatically on server reconnect; (f) zero duplicate companion popups while connected, single fallback popup when extension disabled/InPrivate.
- **Expected outcomes:** Both installers exit `0` with no console flash; `OGKAgentService` (`LocalSystem`) & visible tray icon run cleanly; both Chrome and Edge enforce cached-page blocks identically with zero URL path/query leakage; Child Tray shows Online consistently with Parent Dashboard.
- **Evidence to collect:** Installer exit codes, SHA-256 hashes, `sc.exe qc OGKAgentService`, `icacls` output, screenshots of `/kids/`, Edge `en-US` date pickers, `blocked.html` URL/UI in Chrome & Edge, Parent Activity Report showing `browser_navigation` blocks separated from `dns_filter` technical counts.
- **PASS / FAIL criteria:** PASS only if ALL sub-checks pass on native `AMD64` in both Chrome and Edge with zero path/query leaks and zero unhandled errors; any silent failure, wrong arch detection, or DNS/Extension mismatch is FAIL.
- **Recovery:** Revert Child VM to `S0-clean` (or run M6 clean uninstall) if enrollment aborts mid-wizard.

### M2 — Quota Warnings, Automatic Lock, Remote Controls, Schedule Boundary & Child Requests (`F1.1`, `F1.2`, `F1.4`, `P5-P1-04`, `P5-P2-01`)
- **Pre-conditions:** Child Device #1 enrolled (`S2-enrolled`), logged in as `child-test`, Parent Dashboard open on Parent host.
- **Artifacts:** Installed `OGK-Agent.exe` (`AMD64`), `OGK-Server.exe` (`AMD64`), Parent & Child Web portals.
- **Actions:**
  1. Publish 3-minute test quota (`180s`), wait for 1-minute warning and 3-second Vietnamese pre-lock explanation, confirm native Windows lock at `180s` (no `AttributeError` crash).
  2. Unlock & issue `+15m` (`add_15m`) from Parent Dashboard; immediately disconnect LAN briefly or verify Child Tray + enforcement both reflect `+900s` without double-counting; confirm warnings re-arm.
  3. Set weekly schedule boundary (or `Cho phép ngoài lịch` modal expiry); verify 5m/1m advance warnings, 60s save-work grace on live tightening, and lock `<= 5 s` after boundary.
  4. Issue remote `Khóa ngay` and `Mở khóa`; measure end-to-end latency.
  5. Submit structured requests from Child Web (website appeal, app appeal, +15m request, site-limit/curfew message) and verify newest-first order in Child Tray, Child Web, and Parent Inbox; approve/deny from Parent Inbox and confirm resulting policy/command actually enforces on Child Device #1.
- **Expected outcomes:** Exact quota lock at `180s`, schedule lock `<= 5 s`, remote lock/unlock `<= 5 s`, `+15m` reflected consistently across Tray and Agent, Child Tray requests sorted newest-first, approved domain/app/time requests take effect automatically.
- **Evidence to collect:** Measured latencies (ms/s), screenshots of 1-min warning / pre-lock notice / Child Tray request order / Parent Inbox decision + audit trail, `startup-diagnostics.log` excerpt.
- **PASS / FAIL criteria:** PASS if quota locks cleanly at deadline, schedule/urgent commands apply `<= 5 s`, no double-grant occurs, and all request types apply/reject accurately; any crash, missed lock, or inverted Tray ordering is FAIL.
- **Recovery:** Publish generous quota (`480 min`) and open schedule via `/parent/` (or local `OGK-Agent.exe recover` if locked offline).

### M3 — Physical 1-Hour Timing Accuracy & Application Control (`F1.3`, `P5-P0-02`, `P5-P1-08`, `P5-P2-04`)
- **Pre-conditions:** Child Device #1 (`S2-enrolled`) logged in as `child-test`, generous daily quota (`480 min`), independent stopwatch ready.
- **Artifacts:** Installed `OGK-Agent.exe` (`AMD64`), benign test executables (including one with spaces/parentheses in filename and a renamed copy for SHA-256 testing).
- **Actions:**
  1. Start physical stopwatch: actively interact with desktop for ~45 min, leave completely idle for 10 min (must stop charging after 5 min idle), and lock Windows for 5 min (must charge `0 s`).
  2. During active usage, verify newly launched benign app appears in Parent `+ Thêm ứng dụng` inventory without manual hash entry; block it (and test an executable with spaces/parentheses); verify renamed copy with identical SHA-256 is also terminated and grouped under one app identity in Reports.
  3. Compare `overall_seconds` and Top 10 user apps (separated from `Ứng dụng hệ thống & nền`) between Parent Web and Child Web.
- **Expected outcomes:** Active-time drift `<= ±30 s/hr`; idle >5m and locked intervals add `0 s`; SHA-256 rename blocking succeeds without `AccessDenied` notification storms; Parent and Child reports agree.
- **Evidence to collect:** Stopwatch log (start/idle/lock/end timestamps), Parent & Child report screenshots, `app-inventory` picker screenshot, `Block 2 AppBlock` log.
- **PASS / FAIL criteria:** PASS if `|reported_active - stopwatch_active| <= 30 s`, Parent/Child totals match, and SHA-256 app blocking & grouping pass; drift `> 30 s` or unthrottled fault storms is FAIL.
- **Recovery:** Remove test app block rules in `/parent/` after capture.

### M4 — Offline Operation, Reboot Persistence, Interface-Index Shift & Reconnect (`F-P1-16`, `F4.5`, `P5-P1-01`)
- **Pre-conditions:** Child Device #1 (`S2-enrolled`) online with active policy `vN` and recorded `used_seconds > 0`.
- **Artifacts:** Installed `OGK-Agent.exe` (`AMD64`), `startup-diagnostics.log`, network adapter toggle (disable/enable NIC or disconnect virtual LAN).
- **Actions:**
  1. Disconnect Child Device #1 from LAN; confirm Child Tray transitions honestly to offline state while cached DNS (`REFUSED` on blocked domains, `NOERROR` on `tongdai111.vn`) and app/time enforcement continue.
  2. Reboot Child Device #1 **while still offline** (including if Windows changes the network adapter `InterfaceIndex`); log in as `child-test` after waiting 15–20s at the Windows sign-in screen.
  3. Verify `OGKAgentService` stays `Running` (zero pre-login `WTSQueryUserToken 1008` crash, zero stale-index DNS snapshot crash), consumed quota did not reset, and `dns-settings-journal.json` exists in `%ProgramData%\OGK-Agent`.
  4. Reconnect LAN; observe automatic token refresh (`401` -> `/auth/refresh`), heartbeat (`200 OK`), WSS reconnect, outbox drain without duplicate events, and Child Tray returning to Online automatically without restarting the service.
- **Expected outcomes:** Offline reboot succeeds cleanly without service stop; quota persists; reconnect reconciles clock and uploads queued events exactly once.
- **Evidence to collect:** Pre/post-reboot `used_seconds`, `Get-NetIPInterface` index comparison, `startup-diagnostics.log`, Windows Application Event Log (`0` OGK errors), Parent Dashboard `last_seen` timestamp.
- **PASS / FAIL criteria:** PASS if service auto-starts cleanly offline, preserves quota, survives adapter index changes, and reconnects automatically; any startup crash or stuck-offline Tray while Parent shows Online is FAIL.
- **Recovery:** Reconnect virtual NIC; if DNS was interrupted by an external test fault, run `OGK-Agent.exe maintenance` or `install-windows.ps1 -Mode Uninstall` to verify rollback.

### M5 — Two-Device Shared Quota, Upgrade Lifecycle, Revoke/Re-pair & Profile Deletion (`F4.1`, `F3.4`, `F4.5`, `P5-P2-05`)
- **Pre-conditions:** Parent host running `OGK-Server.exe` (`AMD64`) + TWO native x64 Child Devices (#1 and #2) enrolled under the same synthetic child profile (plus a separate sibling profile).
- **Artifacts:** `OGK-Agent-Setup-x64.exe`, `packaging/install-windows.ps1`, `packaging/update-windows.ps1`.
- **Actions:**
  1. **Upgrade safety:** On Child Device #1, run `install-windows.ps1 -Mode Update -UseVersionedRelease -SkipWizard` and verify `active-release.txt`, Start Menu shortcut target, `unins000.exe` preservation, and 100% `%ProgramData%\OGK-Agent` preservation (zero re-pairing).
  2. **Simultaneous online shared quota:** Use Device #1 and Device #2 concurrently for 3–5 minutes; verify shared quota charges `~2 device-seconds/second`.
  3. **Simultaneous offline overspend & exact-once reconciliation:** Disconnect both devices, use both offline, reconnect in sequence; verify exact-once event upload and prompt lock if reconciled total exhausts quota.
  4. **Revoke & re-pair:** Revoke a test device in `/parent/`, verify old credential receives `401` and stops syncing, then re-enroll via `OGK-Agent.exe setup` (verifying existing `OGKAgentService` updates cleanly without `ERROR_SERVICE_EXISTS 1073`).
  5. **Online + offline deletion wipe:** Take Device #2 offline, trigger **Xóa toàn bộ dữ liệu của con tôi** in `/parent/`. Confirm server deletes child tables immediately (sibling intact), Device #1 wipes immediately and acknowledges, Device #2 shows `pending wipe`. Reconnect Device #2; confirm local cache wipes, receipt updates `pending wipe` -> `applied` without service restart, and late uploads return `401`.
- **Expected outcomes:** Versioned upgrade preserves all state and uninstaller; concurrent quota charges `2x`; revoked tokens rejected; online+offline wipe completes cleanly with zero data resurrection.
- **Evidence to collect:** `active-release.txt` & `.lnk` target inspection, Parent shared-quota screenshots, `v1_deletion_wipes` / UI `pending wipe` -> `applied` screenshots, `401` verification log.
- **PASS / FAIL criteria:** PASS only when concurrent two-device quota, lock-safe upgrade, revoke/re-pair, and online+offline deletion all succeed with sibling profile untouched; data loss on upgrade or failed wipe receipt is FAIL.
- **Recovery:** Revert both child VMs to `S2-enrolled` or `S0-clean` after capturing evidence.

### M6 — Clean Uninstallation & Guaranteed DNS / DoH Restoration (`P5-P1-02`, `P5-P2-05`)
- **Pre-conditions:** Record original IPv4/IPv6 DNS (both a DHCP adapter case and a manual static DNS case such as `8.8.8.8`/`1.1.1.1`) and Chrome/Edge `DnsOverHttpsMode` registry state before installing Agent on Child Device #1 & #2.
- **Artifacts:** Windows Installed Apps (`unins000.exe`), `packaging/CaiDat_MayCon.bat` (`Uninstall`), `OGK-Agent.exe maintenance`.
- **Actions:**
  1. **Normal uninstall (DHCP & static DNS):** Uninstall via Windows Installed Apps (`unins000.exe`) on Device #1 (DHCP baseline) and via `CaiDat_MayCon.bat` / `maintenance` on Device #2 (static DNS baseline).
  2. **Stopped/crashed service uninstall:** On a fresh snapshot (`S2-enrolled`), force-stop/kill `OGKAgentService` so DNS remains pointed at `127.0.0.1` and run uninstaller while the service is stopped; confirm restoration reads `dns-settings-journal.json` (and verify loopback-fallback path if journal is absent) and restores original DNS & browser DoH policies.
  3. **Post-uninstall checks:** Verify `sc.exe query OGKAgentService` returns `1060` (does not exist), zero `OGK-Agent` processes remain, `C:\Program Files\OGK-Agent` and `C:\ProgramData\OGK-Agent` are removed (only when DNS restore succeeded), adapter DNS matches pre-install DHCP/static baseline (NEVER `127.0.0.1`/`::1`), Chrome/Edge `DnsOverHttpsMode` matches pre-install state, and external HTTPS browsing succeeds.
  4. **Failure-honesty check (isolated VM):** Simulate a read-only/blocked restore condition or verify automated test coverage that uninstaller exits with code `2`, warns the user explicitly, and preserves `dns-settings-journal.json` without claiming success.
- **Expected outcomes:** Original IPv4/IPv6 DNS (DHCP vs static) and Chrome/Edge DoH restored accurately in both running-service and stopped-service uninstalls; zero stuck loopback DNS; normal internet connectivity verified immediately after uninstall.
- **Evidence to collect:** Pre-install and post-uninstall `Get-DnsClientServerAddress` (IPv4 & IPv6), registry dump of `HKLM:\SOFTWARE\Policies\{Google\Chrome,Microsoft\Edge}`, `sc.exe query OGKAgentService` (`1060`), external `Invoke-WebRequest https://example.com` (`200 OK`), uninstaller exit code.
- **PASS / FAIL criteria:** PASS if every adapter's original DHCP/static DNS and browser DoH match pre-install state, zero OGK service/files remain, and external HTTPS works; leaving `127.0.0.1`/`::1` or reporting success on failed restore is an immediate FAIL.
- **Recovery:** If a test fault leaves loopback DNS on a test VM, run `Set-DnsClientServerAddress -InterfaceIndex <idx> -ResetServerAddresses` and remove forced `DnsOverHttpsMode`, or revert VM to `S0-clean`.

---

## 5. Evidence Collection Instructions

Collect the following into a single evidence archive (`ogk-amd64-acceptance-<date>.zip`) and record the summary in [docs/windows-acceptance.md](./windows-acceptance.md):

1. `dist\windows-bundle-sha256.csv` and `dist\OGK-Agent-Windows.zip.sha256`.
2. Entire `C:\OGK\evidence\amd64-block1\` directory (`summary.md`, `self-check.json`, `scm-status.txt`, `acl-program-files.txt`, `dns-corpus-report.json`, `pytest.log`, `node.log`).
3. Entire `C:\OGK\evidence\amd64-block2\` directory (`summary.md` + stage logs).
4. Screenshots/notes for **M1–M6** (OS build numbers, Chrome & Edge versions, stopwatch readings, tray icon, `blocked.html`, two-device reconciliation & deletion wipe).
5. Only after **all** mandatory `AMD64` rows pass, update `F-P0-05` in [docs/audit.md](./audit.md) and [docs/progress.md](./progress.md).

---

## 6. Cleanup & Rollback Procedures

After finishing acceptance (or if aborting mid-test):

```powershell
# 1. Stop & remove Windows service (automatically restores adapter DNS and Chrome/Edge DoH policies)
Stop-Service OGKAgentService -ErrorAction SilentlyContinue
& 'C:\Program Files\OGK-Agent\OGK-Agent.exe' remove
# Verify DNS restored (must NOT be 127.0.0.1):
Get-DnsClientServerAddress -AddressFamily IPv4 | Where-Object { $_.ServerAddresses -contains '127.0.0.1' }

# 2. Remove installed binaries, ProgramData state, and temporary evidence
Remove-Item -Recurse -Force 'C:\Program Files\OGK-Agent', 'C:\ProgramData\OGK-Agent', 'C:\OGK\evidence' -ErrorAction SilentlyContinue

# 3. Remove isolated test account and disposable backend DB (on parent host)
net user child-test /delete
# If using a VM, revert cleanly to snapshot S0-clean.
```
