# OpenGuard Kids — Native AMD64 Windows 10/11 Acceptance Handoff (`F-P0-05`)

> **Release Gate Status:** **`F-P0-05` is OPEN.** Do **not** tag a release or declare the application release-ready until every mandatory native `AMD64` check below is executed with recorded evidence and signed off in [docs/windows-acceptance.md](./windows-acceptance.md).
>
> **Historical Tested Baselines:** macOS arm64 (`a4b2efd`, 2026-12-24): `461` passed / `1` macOS `pwsh` skip (`462` collected), `36/36` Node, `design-system/generate.py --check` (`13` files). Preliminary Stage 1 Windows 11 **ARM64** in UTM (`546fad2`, 2026-12-24): `460/460` passed Windows `pytest`, `36/36` Node. *(Target for Stage 2 native `AMD64` execution: `main` at `>= b245555`.)*
> **Visibility-Stop Fix (`8dca802`):** Code-verified by unit regression test (`test_supervise_visibility_stop_anchors_at_last_heartbeat_avoiding_6s_plus_15s_double_wait`); **awaiting live verification from a freshly built native `AMD64` `OGK-Agent.exe`**.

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

### Step 1 — Checkout Exact Revision & Build Native `AMD64` Artifact
In an elevated PowerShell on the native `AMD64` test PC:

```powershell
git clone https://github.com/07-khanh/Open-Kids-Guard.git C:\OGK\MMT-Project
Set-Location C:\OGK\MMT-Project
git checkout main
git rev-parse --short HEAD   # Must be >= a4b2efd (verify against handoff commit)

# Verify native AMD64 & Python 3.13 x64
$env:PROCESSOR_ARCHITECTURE  # Must print: AMD64
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements\backend.txt -r requirements\windows-agent.txt -r requirements\dev.txt

# Build real AMD64 PyInstaller bundle + SHA-256 CSV + OGK-Agent-Windows.zip
powershell -ExecutionPolicy Bypass -File packaging\build-windows.ps1
```
**Expected:** `exit 0`, `design-system/generate.py --check` (`13 files`), `dist\OGK-Agent\OGK-Agent.exe self-check` passes, `dist\windows-bundle-sha256.csv` and `dist\OGK-Agent-Windows.zip` (+ `.sha256`) created.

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
**Covers:** `Preflight` (native `AMD64`, OS/Chrome/Edge versions, all 5 `.ps1` AST checks, `self-check`), `Service` (`LocalSystem`, `icacls`, `bootstrap.json` absent, `LocalSystem` DPAPI isolation), `DNS` (live 3-corpus + SafeSearch + NT6 `tongdai111.vn` + diagnostics delta), `Retention` (disposable 90-day DB), and `Tests` (`pip check`, all `462` Windows `pytest`, all `36` Node tests).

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

## 4. Prioritized Manual Desktop & Two-Device Tests

| # | Test Area | Procedure | Quantitative Pass Threshold |
| --- | --- | --- | --- |
| **M1** | **Chrome & Edge Extension (`F2.3`, `F2.5`, `F-P0-04`)** | Load unpacked `browser-extension\` in **both** Chrome and Edge. Sign in on `https://<LAN-IP>:8008/child/` with device PIN. Test: (a) disk cache, memory cache, BFCache Back/Forward, and open-tab redirect to `blocked.html`; (b) SafeSearch on Google & Bing; (c) `tongdai111.vn` exempt even if explicitly blocked; (d) rogue origin cannot hijack extension; (e) zero duplicate companion popups while extension is connected, single fallback popup when extension disabled/InPrivate; (f) full browser restart shows honest `OFF` status. | Passes identically on **both** Chrome and Edge; `0` URL paths/queries leaked in `blocked.html`. |
| **M2** | **Quota Warnings, Lock & Schedule Boundary (`F1.1`, `F1.2`, `F1.4`)** | Set 3-minute test quota → observe 1-min warning, 3 s pre-lock Vietnamese explanation, and native Windows lock at deadline; grant `+15m` → verify warnings re-arm. Set schedule boundary → time lock after boundary. Issue urgent remote lock & unlock from `/parent/`. | Quota lock at deadline; schedule lock **`<= 5 s`** after boundary; urgent lock/unlock **`<= 5 s`**. |
| **M3** | **Physical 1-Hour Timing Accuracy (`F1.3`)** | With a real stopwatch, use the unlocked desktop actively for ~45 min, leave completely idle for 10 min (must stop counting after 5 min idle), and lock Windows for 5 min (must not count). Compare reported `overall_seconds` in `/parent/` and `/child/` against actual active seconds. | Drift **`<= ±30 s/hr`**; parent and child dashboards match. |
| **M4** | **Offline Reboot & Recovery (`F-P1-16`, `F4.5`)** | Disconnect child device from LAN, reboot Windows, log in as `child-test` (confirm cached DNS/app rules continue and consumed quota is preserved), then reconnect LAN and verify automatic clock reconciliation and queued event upload. | Zero quota reset on reboot; automatic reconnect & deduped upload without service restart. |
| **M5** | **Two-Device Demo & Profile Deletion (`F4.1`, `F3.4`, `F4.5`)** | Enroll Child Device #2 under the same child profile. (a) Use both online simultaneously → verify shared quota charges `2 device-sec/sec`. (b) Disconnect both, use offline, reconnect → verify exact-once reconciliation. (c) Take Device #2 offline, delete the child profile in `/parent/` → verify immediate server deletion, Device #1 wipes immediately, Device #2 shows `pending wipe`, then reconnect Device #2 → verify wipe executes, `pending wipe` transitions to `wiped`, and late uploads are quarantined. | Exact-once reconciliation; `pending wipe` → `wiped` verified; zero child data left after deletion. |
| **M6** | **Clean Uninstall & Rollback** | Stop and remove `OGKAgentService` on both devices, remove `C:\Program Files\OGK-Agent` and `C:\ProgramData\OGK-Agent`, and confirm normal internet DNS and Chrome/Edge Secure DNS policies are fully restored. | Adapter DNS off `127.0.0.1`; `DnsOverHttpsMode` restored; normal browsing works. |

---

## 5. Evidence Collection Instructions

Collect the following into a single evidence archive (`ogk-amd64-acceptance-<date>.zip`) and record the summary in [docs/windows-acceptance.md](./windows-acceptance.md):

1. `dist\windows-bundle-sha256.csv` and `dist\OGK-Agent-Windows.zip.sha256`.
2. Entire `C:\OGK\evidence\amd64-block1\` directory (`summary.md`, `self-check.json`, `scm-status.txt`, `acl-program-files.txt`, `dns-corpus-report.json`, `pytest.log`, `node.log`).
3. Entire `C:\OGK\evidence\amd64-block2\` directory (`summary.md` + stage logs).
4. Screenshots/notes for **M1–M6** (OS build numbers, Chrome & Edge versions, stopwatch readings, tray icon, `blocked.html`, two-device reconciliation & deletion wipe).
5. Only after **all** mandatory `AMD64` rows pass, update `F-P0-05` in [AUDIT.md](../AUDIT.md) and [PROGRESS.md](../PROGRESS.md).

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
