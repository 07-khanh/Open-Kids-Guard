# OpenGuard Kids — Setup & Onboarding Overhaul (Plan & Progress)

> **Branch:** `feature/setup-onboarding` (branched from stable `main` at `17b5cd2`)
> **Isolation Policy:** `main`, `MMT-Report/`, core enforcement, security invariants, API contracts, and SQLite schema remain untouched. All runtime tests use isolated temporary databases, keys, certificates, and non-default ports (and Windows VM snapshots before installer/DNS/uninstall tests).

---

## 1. Target Workflow: Desktop-to-Desktop Household Setup

OpenGuard Kids primarily manages **Windows 10/11 desktops and laptops** on a household LAN, controlled from a parent's desktop/laptop (Windows, macOS, or Linux). Onboarding must NEVER require a smartphone or camera at any stage.

### Before vs. After (Desktop-to-Desktop Flow)

```mermaid
flowchart LR
    subgraph Before["Previous Flow (High Friction)"]
        B1["Install Python 3.13 + CLI password"] --> B2["QR-first pairing screen (code below fold)"]
        B2 --> B3["Manual PowerShell Get-FileHash + ASCII .bat"]
        B3 --> B4["Single form with Interface Index / DNS"]
        B4 --> B5["300s 404 policy wait -> orphan/duplicate device"]
        B5 --> B6["Separate /v1-auth.html re-login + 36-char UUID"]
    end

    subgraph After["Target Desktop-to-Desktop Flow (Phases 1–4)"]
        A1["GUI Server Wizard & Tray (zero Python on Win)"] --> A2["Desktop Pairing View: LAN URL + Copy + Safety Code + Full SHA-256 + 8-char Code"]
        A2 --> A3["Child 4-Step Wizard: Address-Only LAN Discovery + Auto-detect public-trust.zip"]
        A3 --> A4["Out-of-Band Trust Verify -> Resumable Enroll -> Auto-Poll 1-Click Policy v1"]
        A4 --> A5["Genuine 5-Point Runtime Health Check + Inline Child PIN + Pre-filled ?device_id= Link"]
    end
```

---

## 2. Security & Architectural Invariants

1. **Out-of-Band Trust Verification:** Grouped Safety Codes (`A1B2 · C3D4 · E5F6 · 7890`) improve visual readability **strictly alongside** the full 64-character SHA-256 certificate fingerprint — never replacing it.
2. **Address Discovery Separated from Trust (P1 in Phase 2):** Address-only LAN discovery supplies candidate `https://<ip>:<port>` hints only (handling multiple servers, multiple adapters, AP-isolation, and manual fallback). It NEVER installs certificates, skips verification, or transmits pairing credentials.
3. **No Silent Security Bypasses:** Zero silent root CA installation, zero silent TOFU, zero TLS validation bypasses. Any optional local OS cert trust requires explicit parent confirmation AFTER out-of-band SHA-256 verification and records the exact thumbprint for clean removal on uninstall.
4. **Privilege Separation & DPAPI:** Interactive wizards/installers never touch `LocalCache` or DPAPI. Pending-enrollment checkpoints live under `SYSTEM`/Administrators NTFS ACLs and are securely deleted upon completion. `OGKAgentService` (`LocalSystem`) remains the sole DPAPI key owner.
5. **macOS / Windows Architecture Honesty:** Primary development host is Apple Silicon macOS (`arm64`); macOS/Linux server workflows (`KhoiDong_ChaMe.sh`, `.venv`) remain fully preserved with zero Windows-only imports in shared backend code. Windows ARM64 VM tests are recorded strictly as ARM64 smoke tests — never claimed as native Windows AMD64 verification.

---

## 3. Onboarding Completion Levels

The Parent Dashboard checklist derives its state strictly from live server data per child profile and selected device (multi-child and multi-device isolated):

| Level | Required For | State Derived From |
| --- | --- | --- |
| **1. Bảo vệ cốt lõi (Core Protection)** | Screen-time limits, weekly schedules, app blocking, DNS filtering | Child profile exists + Device enrolled & heartbeating (`last_seen`) + Signed policy v1 published |
| **2. Góc của con (Child Portal)** | Child viewing personal reports, appeals, and extension auth | Core Protection + Per-device 6–12 digit Child PIN configured (`has_pin`) |
| **3. Tiện ích trình duyệt (Browser Extension)** | Complementary cached-page blocking & foreground domain timing | Child PIN configured + Extension connected from `/child/?device_id=...` (optional enhancement) |

---

## 4. Phased Implementation Plan & Progress Tracker

| Phase | Priority | Deliverables | Status | Commit(s) |
| --- | --- | --- | --- | --- |
| **Phase 1** | **P0** | Desktop-to-desktop Parent Web Onboarding (LAN URL + Copy + optional collapsed QR), 3s auto-poll, 1-click preselected initial policy confirmation, 3-level resumable checklist, inline Child PIN modal (with in-modal re-auth fallback & pre-filled `?device_id=` card), `/kids/` polish | **Completed & Verified** | `be536bc`, `12b3045` |
| **Phase 2** | **P0/P1** | Child 4-Step Desktop Setup Wizard (`setup_wizard.py`), Address-Only LAN Discovery (P1), Resumable Enrollment recovery (`pending-enrollment.json` + access-token refresh vs. revocation), Genuine 5-Point Runtime Health Check (`health_check.py`), Vietnamese Error Translator (`error_messages.py`), Maintenance/Repair/Clean-Uninstall GUI (`maintenance_gui.py`) | **Implemented & ARM64 GUI Smoke-Captured** *(native AMD64 pending)* | `2d79b4f` (+ edge-case hardening in `c147caa`) |
| **Phase 3** | **P1** | Graphical 5-Step Server Setup Wizard (`server_gui.py`), Server System Tray Controller (`server_tray.py`), Safe Network/Port/Private-Firewall Pre-Flight (`server_preflight.py`), Standalone Windows Server packaging (`server_entry.py`, `windows-server.spec`, `build-server-windows.ps1`) | **Implemented & ARM64 GUI Smoke-Captured** *(native AMD64 build pending)* | `c147caa` |
| **Phase 4** | **P1** | Windows Inno Setup 6 installers (`installer-agent.iss`, `installer-server.iss`), `CaiDat_MayCon.bat` CMD syntax bug fix, bundled `browser-extension/` + guided Extension Setup Assistant (`extension_guide.py`) + `/kids/extension.zip` & `/kids/agent-setup.exe`, lock-safe versioned upgrades + rollback + DNS-safe `-Mode Uninstall` in `install-windows.ps1`, actual frozen PyInstaller smoke builds & stripped-`PATH` offline HTTPS startup verification | **Implemented & ARM64 Smoke-Built** *(Inno Setup `.exe` compilation & native AMD64 acceptance pending)* | `f394ab5` |
| **Phase 5** | **P0 (Release Blockers)** | Root-cause fixes for Windows 10 AMD64 acceptance PR (`559f936`): `TimeEnforcer.remaining()` quota exhaustion crash (`M2`), stale Windows adapter `InterfaceIndex` after offline reboot (`M4`), `SyncEngine` online wipe-ack cancellation race (`M5`), Windows Edge headless runner hardening (`Block 1 Node`), and `ClockTamper` monotonic active-delta verification (`M10`) | **Implemented & ARM64 VM-Verified** *(native AMD64 re-verification pending; release gate `F-P0-05` remains OPEN)* | `c82b7a3`, `635222a`, `629de68`, `fae4ce5` |
| **Phase 6** | **P0** | Full regression, clean-VM installation (fresh + upgrade + repair + uninstall), native Windows AMD64 Inno Setup `.exe` build & full acceptance run, release verification | Pending | — |
| **Phase 7** | **P1** | Merge `feature/setup-onboarding` into `main` and synchronize `MMT-Report` | Pending *(do not start before Phase 6 gate closes)* | — |
| **Deferred (Post-Release)** | **P2/P3** | Optional: macOS `.app` Server bundle, Chrome Web Store / Edge Add-ons publication, Authenticode code signing | Deferred | — |

---

## 5. Acceptance Criteria (Desktop-to-Desktop)

1. **Zero Smartphone / Camera Requirement:** A parent configures both Parent PC and Child Windows PC using only LAN URLs, copyable links, address-only discovery, out-of-band Safety Code + full SHA-256 verification, and 8-character pairing codes.
2. **Zero 300s Deadlock & Zero Orphan Devices:** Interruptions on either Parent PC (browser refresh/close) or Child PC (network drop, wizard close, timeout, Windows reboot) resume cleanly from real state without creating duplicate devices.
3. **Genuine Runtime Health Evidence:** Health verification probes live Windows service state (`LocalSystem`), authenticated server connectivity, valid signed policy, local `127.0.0.1:53` DNS resolution, and visible tray companion — reporting honest `Đạt` / `Đang chờ` / `Chưa xác minh` / `Lỗi` states.
4. **Clean Upgrade & Uninstall:** Locked `servicemanager.pyd` upgrades succeed via versioned releases; uninstall restores DNS and Chrome/Edge DoH policies via `SettingsTransaction.restore()`.

---

## 6. Phase Verification Log

### Phase 1 Checkpoint (`be536bc` + Desktop-to-Desktop UX Revision)
- **What changed:**
  - Removed QR from primary pairing flow (tucked into optional collapsed `<details id="binding-qr-optional">`), prioritized LAN download URL + Copy button + Safety Code + full SHA-256 + visible pairing code above/near the fold.
  - Added 3 explicit completion level pills (`Bảo vệ cốt lõi`, `Góc của con`, `Tiện ích trình duyệt`) and verified multi-child/multi-device state isolation.
  - Added 3s auto-poll, 1-click preselected initial policy confirmation, inline Child PIN modal with automatic in-modal re-auth fallback, and `/kids/` polish.
- **Full Automated Test Results (Phase 1 Checkpoint):**
  - `design-system/generate.py --check`: **PASS** (13 files)
  - `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs`: **36 passed, 0 failed, 1 skipped** (*skip reason:* `browser_child_login.test.cjs` headless browser launch blocked by test environment)
  - Full `pytest` suite (463 tests): **462 passed, 0 failed, 1 skipped** (*skip reason:* `backend/tests/test_agent_provisioning.py:878` — `pwsh`/`powershell` not installed on macOS host; Windows AST parse remains a Windows check)
- **Host & VM Availability Verified:** Apple Silicon macOS (`arm64`) primary dev host with `UTM.app` installed (suitable for Windows ARM64 smoke testing only; native Windows AMD64 verification requires a separate x64 machine).
- **Verification Scope:** Full Python + Node suites + live local webview visual verification with simulated child enrollment (NOT native Windows x64 verification).
- **Remaining Limitations:** Child-side resumable enrollment, address-only LAN discovery, genuine 5-point runtime health check, and Maintenance GUI are implemented in Phase 2; native Windows installers in Phases 3–4.

### Phase 2 Checkpoint (Child 4-Step Wizard, Address-Only LAN Discovery, Resumable Enrollment, Genuine Health Check & Maintenance GUI)
- **What changed:**
  - `shared/lan_discovery_v1.py` & `backend/app/bootstrap.py`: Added address-only HTTPS LAN discovery on UDP `8890` (`ogk-v1-https`) supporting multiple servers, multiple adapters, AP-isolation fallback, and strict `trusted=False` boundary (never establishes trust or sends credentials).
  - `agent/enroll.py`: Added protected `pending-enrollment.json` checkpoint right after `POST /api/v1/enroll`, `inspect_enrollment_state()`, `resume_pending_enrollment()`, `cancel_pending_enrollment()`, `PendingPolicyError`, and `EnrollmentRevokedError` — recovering cleanly from policy timeouts, network drops, wizard restarts, and Windows reboots without creating orphan or duplicate devices.
  - `agent/setup_wizard.py`: Redesigned as a conventional 4-step desktop installer (`1. Kết nối máy chủ` → `2. Xác thực chứng chỉ` → `3. Ghép đôi thiết bị` → `4. Kiểm tra sức khỏe`), hiding `Interface Index` & `DNS mạng LAN` under a collapsed Advanced Settings drawer, auto-detecting `public-trust.zip`, displaying grouped Safety Code alongside full 64-char SHA-256, and adding explicit parent-confirmed local Windows cert trust with recorded thumbprint lifecycle tracking.
  - `agent/health_check.py`: Implemented genuine 5-point runtime verification (Windows SCM `LocalSystem` service, CA+SPKI-pinned TLS connectivity + `cache.key`, signed policy + IPC `127.0.0.1:8765`, live UDP DNS probe to `127.0.0.1:53`, and user-session `--companion` tray process) plus redacted diagnostic export (`sanitize_diagnostic_text`).
  - `agent/error_messages.py`: Actionable Vietnamese error translator preserving redacted technical details.
  - `agent/maintenance_gui.py` + `agent/bundle_entry.py` + `agent/bundle_check.py` + `packaging/windows-agent.spec`: Desktop Maintenance, Repair & Clean Uninstall tool guaranteeing `SettingsTransaction.restore()` for DNS/DoH restoration and recorded cert thumbprint cleanup.
- **Full Automated Test Results (Phase 2 Checkpoint):**
  - `design-system/generate.py --check`: **PASS** (13 files)
  - `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs`: **36 passed, 0 failed, 1 skipped** (*skip reason:* `browser_child_login.test.cjs` headless browser launch blocked by test environment)
  - Full `pytest` suite (470 tests): **469 passed, 0 failed, 1 skipped** (461 passed in sandbox + 8 loopback-socket tests passed outside sandbox; *skip reason:* `backend/tests/test_agent_provisioning.py:878` — `pwsh`/`powershell` not installed on macOS host, Windows AST parse remains a Windows check)
  - Live Tkinter GUI smoke test: All 4 wizard steps (`780×650`) and Maintenance GUI (`740×620`) instantiated and rendered cleanly with zero design-token or Tk thread-safety errors.
- **Verification Scope & Remaining Limitations:**
  - Verified via full automated Python + Node regression suites + live macOS Tkinter instantiation.
  - CLI `screencapture` on macOS was blocked by macOS Screen Recording TCC permission (`could not create image from rect`), so visual bitmap screenshots of the Tkinter wizard should be captured during interactive inspection on macOS or inside the Windows UTM ARM64 VM.
  - Actual Windows SCM, LocalSystem DPAPI, `certutil`, `127.0.0.1:53` DNS proxy, and clean uninstall runtime verification remain pending execution on the Windows ARM64 VM (smoke) and native Windows AMD64 machine (release acceptance).
- **Next Step:** Phase 3 (Graphical Server Setup Wizard, System Tray Controller, Private-Network Firewall helper & Standalone Windows Server packaging).

### Phase 3 Checkpoint (Phase 2 Edge-Case Hardening + Server Setup Wizard, Tray Controller & Standalone Packaging)
- **Phase 2 Security & Recovery Edge Cases Hardened (`backend/tests/test_phase2_edge_cases.py`):**
  - Ordinary `access_token` expiry (HTTP 401) during paused setup now calls `POST /api/v1/auth/refresh`, rotates and persists tokens in `pending-enrollment.json`, and resumes cleanly; true revocation (refresh also returns 401) cleans the checkpoint and raises `EnrollmentRevokedError`.
  - Lost response / crash before checkpoint persistence recovers cleanly via parent re-pair (`POST /api/v1/devices/{id}/pairing`) reusing the exact same device ID (zero duplicates).
  - Pre-existing certificates (`certutil -verifystore Root`) and certificates shared with a local `OGK-Server` are preserved during uninstall.
  - Partial/failed DNS restoration keeps `dns-settings-journal.json` intact and prevents premature data directory deletion.
  - Verified `WindowsProtectedFiles` ACL call on Windows checkpoint staging and health-check false-positive guards.
- **Phase 3 Implemented Components:**
  - `backend/app/settings.py` & `backend/app/services/binding.py`: Frozen PyInstaller-safe asset (`sys._MEIPASS`) and staged installer lookup (zero hardcoded developer paths; macOS/Linux source workflows preserved).
  - `backend/scripts/server_preflight.py`: Safe `127.0.0.1` port conflict probe (never kills unrelated processes or triggers premature Windows Firewall prompts), multi-adapter & loopback-only detection, UDP `8890` discovery probe, TLS SAN mismatch alerts, least-privileged Private-only Windows Firewall helper (`profile=private`, explicit consent), per-user HKCU autostart, and read-only SQLite stats.
  - `backend/scripts/server_gui.py`: 5-step Graphical Server Setup Wizard (Preflight & existing-install preservation → Parent account → LAN & Private firewall → HTTPS & Safety Code + full SHA-256 + explicit `CurrentUser\Root` browser trust → Real TLS startup verification & Tray handoff).
  - `backend/scripts/server_tray.py`: `ManagedServerProcess` (Start/Stop/Restart + real TLS readiness verification) + native Win32 Tray Icon & Desktop Control Window (closing window hides to tray without stopping the server; explicit confirmation required to stop & exit; redacted diagnostics export).
  - `backend/server_entry.py`, `packaging/windows-server.spec`, `packaging/build-server-windows.ps1`: Standalone Windows `OGK-Server.exe` (`--onedir`, `upx=False`, offline `--self-check`, explicit `AMD64` vs `ARM64` `[WARN-NON-X64]` architecture labeling).
- **Verification Matrix (Strictly Distinguished by Platform):**
  - **Automated Regression Suites (macOS arm64):** `design-system/generate.py --check` (**13/13 PASS**); full Node suite (**36 passed, 0 failed, 1 skipped** — headless browser blocked by sandbox); full Python `pytest` suite across 479 collected tests (**478 passed, 0 failed, 1 skipped** — 470 passed in sandbox + 8 real loopback socket tests passed outside sandbox; 1 skip: `test_agent_provisioning.py:878` no `pwsh` on macOS).
  - **Live Managed HTTPS Lifecycle (macOS arm64):** Verified `ManagedServerProcess` start → TLS 1.2+ handshake → restart → stop on isolated temp state.
  - **Windows 11 ARM64 VM Interactive Desktop Smoke Capture (`ogk-utm`, `ARM64`, Session 1):** Captured actual Windows 11 desktop screenshots of Child Wizard Steps 1–4, Maintenance GUI, Server Wizard Steps 1–5, and Server Tray Controller; visual inspection caught & fixed premature `0.0.0.0` pre-flight Windows Firewall prompt (switched probe to `127.0.0.1`) and missing `'danger'` button variant in `agent/ui_theme.py`.
  - **Native Windows 10/11 AMD64 Verification:** **PENDING** (requires native x64 build & acceptance run; ARM64 VM smoke evidence is NOT claimed as native AMD64 acceptance).

### Phase 4 Checkpoint (Windows Inno Setup Installers, Bundled Extension, `CaiDat_MayCon.bat` Fix, Lock-Safe Rollback & Frozen Smoke Builds)
- **What changed:**
  - `packaging/CaiDat_MayCon.bat`: Fixed BOTH Windows 10 AMD64 teammate-reported `cmd.exe` defects:
    - Escaped `&` (`^&`) in the header banner (`Cai Dat ^& Quan Ly May Con`) eliminating `'Quan' is not recognized`.
    - Removed unescaped `)` inside `if not "%errorlevel%"=="0" (...)` blocks eliminating `. was unexpected at this time.`.
    - Updated fallback menu to pass `-UseVersionedRelease` on update, launch `OGK-Agent.exe health-check` / `maintenance`, and run `-Mode Uninstall` on clean uninstall.
  - `packaging/installer-agent.iss` & `packaging/installer-server.iss`: Added UTF-8-BOM Inno Setup 6 installers with inline Vietnamese UI (`compiler:Default.isl` — compiles cleanly on stock Inno Setup 6 with zero external `.isl` downloads), Apps & Features registration, Start Menu shortcuts, and auto-launch handoff:
    - `OGK-Agent-Setup-<arch>.exe`: Admin UAC (`PrivilegesRequired=admin`), stages frozen bundle into `{tmp}` and delegates to hardened `install-windows.ps1 -Mode Auto -UseVersionedRelease -SkipWizard`, launches `OGK-Agent.exe setup` on fresh installs, and runs `install-windows.ps1 -Mode Uninstall -KeepInstallDir` during uninstall (prompting before deleting `%ProgramData%\OGK-Agent` and surfacing a warning if exit code `2` indicates incomplete DNS restoration).
    - `OGK-Server-Setup-<arch>.exe`: Per-user (`PrivilegesRequired=lowest`, `PrivilegesRequiredOverridesAllowed=dialog`), installs to `{localappdata}\Programs\OGK-Server`, preserves `%LOCALAPPDATA%\OGK-Server` on upgrades, cleans HKCU autostart on uninstall, and explicitly confirms before deleting household data.
  - `packaging/install-windows.ps1`: Added `-Mode Uninstall` (`--headless-uninstall` + exit code `2` journal preservation), `-RemoveData`, `-KeepInstallDir` (for Inno Setup uninstaller coexistence), `-DisableVersionedRelease` (making lock-safe versioned release automatic on locked updates while preserving `-UseVersionedRelease` and `-PrepareRebootOnLock`), `/XF unins*.exe unins*.dat active-release.txt /XD scripts releases` so `robocopy /MIR` never removes Inno Setup's uninstaller or `scripts\`, and automatic rollback of failed versioned release directories.
  - `agent/extension_guide.py`, `agent/bundle_entry.py`, `agent/bundle_check.py`, `agent/setup_wizard.py`, `agent/maintenance_gui.py`: Added 6-step Chrome/Edge Browser Extension Setup Assistant (`OGK-Agent.exe extension-guide`), wired from Setup Wizard Step 4, Maintenance GUI, and Start Menu; added `--headless-uninstall` / `--remove-data` CLI flags to `maintenance_gui.py`.
  - `packaging/windows-agent.spec`, `packaging/windows-server.spec`, `backend/app/services/binding.py`, `backend/app/kids_app.py`: Bundled `browser-extension/` (excluding `tests/`) into both frozen bundles (`extension/` in Agent, `browser-extension/` in Server), added `/kids/extension.zip` (deterministic ZIP), `/kids/agent-setup.exe` (primary `.exe` download with `OGK-Agent-Windows.zip` fallback), and included both in `/kids/SHA256SUMS.txt`.
  - `packaging/build-windows.ps1` & `packaging/build-server-windows.ps1`: Added automatic `ISCC.exe` detection/compilation (`-RequireInstaller` optional), offline `self-check --no-tk`, `*-build-info.json` metadata, and honest `Win32_OperatingSystem.OSArchitecture` ARM64 host detection (emitting `[WARN-NON-X64]` even when invoked from an x64-emulated Python process on Windows 11 ARM64).
- **Automated Regression Suite Results (Phase 4 Checkpoint):**
  - `design-system/generate.py --check`: **13/13 files up to date (PASS)**
  - `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs`: **36 passed, 0 failed, 1 skipped** (*skip reason:* `browser_child_login.test.cjs` headless browser blocked by macOS sandbox)
  - Full `pytest` suite (487 collected tests, including 8 new Phase 4 tests in `backend/tests/test_phase4_packaging.py`): **486 passed, 0 failed, 1 skipped** (478 passed in sandbox + 8 real loopback socket tests passed outside sandbox; *skip reason:* `backend/tests/test_agent_provisioning.py:878` — `pwsh` not installed on macOS host, covered by live Windows PowerShell AST verification below)
- **Actual Windows 11 ARM64 VM Smoke Build & Verification (`ogk-utm`, `WIN-PVDT5LE5C5D`, Windows 11 10.0.26300 ARM64 running x64 CPython 3.13.17 + PyInstaller 6.16.0 under Prism emulation):**
  - **PowerShell 5.1 AST Parse:** **6/6 PASS** (`build-server-windows.ps1`, `build-windows.ps1`, `install-windows.ps1`, `run-windows-acceptance.ps1`, `run-windows-block2.ps1`, `update-windows.ps1`).
  - **Live `cmd.exe` `CaiDat_MayCon.bat` Test:** **PASS** (exit code `0` on menu exit `[6]`, zero `'Quan' is not recognized`, zero `. was unexpected at this time.`).
  - **Built Smoke Artifacts (isolated `C:\Temp\ogk-p4-build`, cleaned after verification; `ISCC.exe` NOT installed on `ogk-utm`):**

| Artifact | Target PE / Host OS | Size | SHA-256 | Verification Status |
| --- | --- | --- | --- | --- |
| `OGK-Agent\OGK-Agent.exe` (`--onedir` dir: 57.15 MB) | x64 PE on ARM64 VM (Prism) | 10,740,496 B (10.24 MB) | `7b8ab4248e82c60b02601afd29793ba085702ea7e7c4972ea44074a770664a41` | `self-check --no-tk` PASS; `_internal\extension\manifest.json` verified (ARM64 VM smoke only) |
| `OGK-Agent-Windows.zip` | x64 PE on ARM64 VM (Prism) | 29,269,469 B (27.91 MB) | `0c5b9f6750efad777816e412780c3926d488c3dde59f9b61bc6bc0616b340e58` | Bundled with fixed `CaiDat_MayCon.bat` + `install-windows.ps1` (ARM64 VM smoke only) |
| `OGK-Server\OGK-Server.exe` (`--onedir` dir: 92.70 MB) | x64 PE on ARM64 VM (Prism) | 14,691,917 B (14.01 MB) | `3a0cfa3f96112e121586bcaab44b6d80fecbb420e2987b4c4eb6b665f5f1ec3b` | `--self-check --no-tk` PASS (24 modules, `parent_app`/`child_app`/`assets`, Argon2id, PSL); `_internal\browser-extension\manifest.json` + staged `packages\OGK-Agent-Windows.zip` verified |
| `OGK-Server-Windows-x64.zip` *(built on ARM64 host)* | x64 PE on ARM64 VM (Prism) | 63,319,712 B (60.39 MB) | `8ecab5af63faafb5aaa7d1f39552f57f7200e7f4c03ac2b3b1ec81ed92f62fca` | Offline startup verified on stripped `PATH` (ARM64 VM smoke only — **NOT** native AMD64 release build) |
| `OGK-Agent-Setup-x64.exe` / `OGK-Server-Setup-x64.exe` | Native AMD64 (Inno Setup 6) | *Pending* | *Pending* | **NOT YET COMPILED** (`ISCC.exe` not installed on `ogk-utm`; requires native Windows AMD64 build with Inno Setup 6) |

  - **Stripped-`PATH` Offline Startup Test (`PATH=C:\Windows\System32;C:\Windows`, ZERO Python on PATH):** Frozen `OGK-Server.exe --serve` booted cleanly against an isolated temp state directory and served HTTPS TLS 1.2+ with HTTP 200 on `/parent/` (46,293 B), `/kids/` (4,193 B), `/kids/agent-windows.zip` (29,269,469 B), `/kids/extension.zip` (31,950 B), and `/kids/SHA256SUMS.txt` (888 B).
  - **Preserved Windows 11 Interactive Desktop Screenshots (14 total in conversation artifacts `win_arm64_screenshots/`):**
    - 11 existing Phase 2/3 screenshots preserved untouched (`win_child_step1_server.png`..`win_child_step4_health.png`, `win_child_maintenance.png`, `win_server_step1_preflight.png`..`win_server_step5_ready.png`, `win_server_tray.png`).
    - 3 new Phase 4 `PrintWindow` screenshots verified visually: `win_p4_extension_guide.png` (6-step Chrome/Edge assistant), `win_p4_maintenance_updated.png` (live 5-point health panel + red danger uninstall button + Extension Guide button), `win_p4_server_wizard_frozen.png` (Step 1 Preflight with all 4 green `Đạt` pills and zero premature Windows Firewall prompt).
- **Remaining Release Blockers (Deferred to Phase 5 / Phase 6 — NOT Modified in Phase 4):**
  1. **Critical (`agent/enforcement_worker.py:245`):** `AttributeError: TimeEnforcer has no attribute remaining` when daily usage quota is exhausted (Windows 10 AMD64 acceptance blocker).
  2. **Critical (`agent/dns_settings.py`):** Offline reboot failure when Windows reassigns adapter Interface Index (e.g., `12 -> 13`), producing an empty PowerShell DNS snapshot and service startup failure.
  3. **Incomplete Native AMD64 Verification:** Default Edge test failure (vs Chrome 36/36), clock rollback exact-equality check, extension fallback/restart/cache/exemption checks, 1-hour physical measurement, concurrent 2-device quota & offline reconciliation, and delayed deletion acknowledgement without manual restart.
  4. **Native Windows AMD64 Inno Setup Compilation & Install/Upgrade/Uninstall Screenshots:** Compiling `OGK-Agent-Setup-x64.exe` and `OGK-Server-Setup-x64.exe` with Inno Setup 6 (`ISCC.exe`) on a native Windows 10/11 AMD64 machine and capturing installer wizard, UAC, progress, Apps & Features, repair, and uninstall screenshots (see Section 8 handoff below).

### Phase 5 Checkpoint (Root-Cause Fixes for Windows AMD64 Acceptance Report `559f936`)
- **Branch Integration Strategy:** Local `main` (`17b5cd2`) and `origin/main` (`559f936`, which added 37 lines exclusively to `docs/windows-acceptance.md`) remain untouched and unmerged. All Phase 5 runtime fixes were committed as independent, cherry-pickable commits on `feature/setup-onboarding` without rebasing or rewriting Phases 1–4 (`be536bc`..`f394ab5`).
- **Root Causes Diagnosed & Fixed (4 Independent Commits):**
  1. **`c82b7a3` — M2 Quota Exhaustion Crash (`AttributeError: TimeEnforcer has no attribute remaining` at `agent/enforcement_worker.py:245`):**
     - *Root Cause:* `EnforcementWorker.step()` re-checks `self.counter.remaining() > 0` after `pre_lock_delay` (3.0 s in `AgentService`) in case `+15m` arrived mid-delay, but `TimeEnforcer` only computed `remaining` inside `_tick_locked()` and never exposed a `.remaining()` method (missed by unit tests that used default `pre_lock_delay=0.0`).
     - *Fix:* Added thread-safe `TimeEnforcer.remaining()` (sharing `_remaining_locked()` with `_tick_locked()`, honoring `remaining_override()`). Added regression tests in `backend/tests/test_phase5_windows_fixes.py` covering `pre_lock_delay > 0` quota lock, mid-delay `+15m` lock cancellation + warning re-arm, and schedule-boundary lock + mid-delay `schedule_override`.
  2. **`635222a` — M4 Offline Reboot Crash on Shifted Windows Adapter `InterfaceIndex` (`12 -> 13`):**
     - *Root Cause:* Windows does not guarantee stable `ifIndex` across reboots (whereas `InterfaceGuid` and `Name` persist even when `Status == Disconnected`). `WindowsDNSDriver.snapshot()` queried only the stored numeric `ifIndex`, crashed with `JSONDecodeError` on empty PowerShell output, and `restore()` did not remap a shifted index from a dirty-reboot journal.
     - *Fix:* Added `inspect_windows_adapters()` and 3-tier adapter identity resolution in `agent/dns_settings.py` (Tier 1: `InterfaceGuid`, Tier 2: `Name`, Tier 3: non-virtual physical fallback for legacy `17b5cd2` configs lacking saved GUID/Name, failing closed with `RuntimeError` if zero adapters exist). Captured `interface_adapters` during Windows enrollment (`agent/enroll.py`), persisted `adapter_identity` in `LocalCache` via `agent/service_cli.py`, and added GUID/Name fallback to `WindowsDNSDriver.restore()` and `agent/maintenance_gui.py`.
  3. **`629de68` — M5 Online Deletion Requiring Manual Service Restart on Device A:**
     - *Root Cause:* `SyncEngine.deletion_check()` and `_deliver()` set `self.wiped = True` *before* awaiting `POST commands/wipe-ack`. While the HTTP request yielded to the asyncio loop, sibling loops (`browser_loop`, `outbox_loop`, `websocket_loop`) saw `while not self.wiped:` exit, triggering `AgentService.run()`'s `asyncio.wait(..., FIRST_COMPLETED)` teardown and cancelling `POST commands/wipe-ack` in flight — leaving `wipe_token` in SQLite until a manual service restart retried it.
     - *Fix:* Added `self._wiping` flag so sibling loops yield cleanly while `POST commands/wipe-ack` executes (with 3-attempt bounded retry on transient network errors), setting `self.wiped = True` only in `finally:` right alongside `on_wipe_complete()`.
  4. **`fae4ce5` — Block 1 Windows Node Edge Launch Failure (`Browser exited early (0)`) & M10 Clock Rollback Clarification:**
     - *Root Cause (Edge):* `frontend-tests/browser_child_login.test.cjs` launched only the first Windows candidate (`msedge.exe`) with `--headless=new` without disabling Edge Startup Boost / Sidebar / extensions and without falling back to `--headless` or installed Chrome when Edge exits early with code `0`.
     - *Root Cause (M10 Clock Rollback):* `653 s` before vs. `664 s` after a 12 s sleep (`+11 s`) is `TimeEnforcer` working as designed — the monotonic clock legitimately tracked 11 s of real active unlocked desktop time while rejecting both the `-3h` backward jump (zero replenishment) and the `+3h` restore jump (zero `+10,800s` spike).
     - *Fix:* Hardened Edge/Chrome headless flags (`--disable-extensions`, `--disable-background-networking`, `--disable-sync`, `--no-service-autorun`, `--disable-features=msEdgeSidebarV2,msHubApps,StartupBoost`), added `OGK_TEST_BROWSER` override + `--headless` / next-browser fallback, and bounded `ClockTamper` in `packaging/run-windows-block2.ps1` to verify `usedAfter >= usedBefore` AND `usedAfter - usedBefore <= 60`.
- **Automated Regression & Windows 11 ARM64 VM Verification Results:**
  - **macOS `arm64` full automated suites:**
    - `design-system/generate.py --check`: **13/13 PASS**
    - `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs`: **36 passed, 0 failed, 1 skipped** (*skip:* headless browser blocked by macOS sandbox)
    - Full `pytest` suite (495 tests, including 8 new tests in `backend/tests/test_phase5_windows_fixes.py`): **494 passed, 0 failed, 1 skipped** (486 sandboxed + 8 real loopback-socket tests outside sandbox; *skip:* `test_agent_provisioning.py:878` no `pwsh` on macOS)
  - **Live Windows 11 ARM64 VM (`ogk-utm`, Prism x64 emulation — smoke verification ONLY, NOT native AMD64 acceptance):**
    - PowerShell 5.1 AST parse: **6/6 PASS** across all `packaging/*.ps1`
    - Read-only live `WindowsDNSDriver` stale-index recovery against real Windows `Get-NetAdapter`: **PASS** (Tier-1 GUID `9999 -> 8` and Tier-3 Legacy `9999 -> 8`, zero `JSONDecodeError`)
    - Windows Python 3.13.17 `pytest backend/tests/test_phase5_windows_fixes.py`: **8 passed, 0 failed** (1.15 s)
    - Windows `node --test frontend-tests/browser_child_login.test.cjs` on live `msedge.exe`: **2 passed, 0 failed, 0 skipped** (3.74 s)
- **Remaining Open Native AMD64 Acceptance Items (`F-P0-05` remains OPEN until executed on native Windows 10/11 AMD64):**
  - Native AMD64 re-verification of **M2** (180 s quota exhaustion lock + `+15m` grant re-arm + schedule boundary), **M4** (full offline VirtualBox reboot with adapter index change), **M5** (online deletion without manual restart + concurrent two-device quota & simultaneous offline reconciliation), and **Block 1 Node** (36/36 or 37/37 default run on Windows 10 Edge/Chrome).
  - **M1** remaining manual checks: Chrome/Edge cache/BFCache variants, browser restart persistence, fallback & NT6 exemption matrix.
  - **M3**: Complete 1-hour physical measurement (45 min active + 10 min idle + 5 min locked).
  - **Phase 4 / Phase 6**: Compiling `OGK-Agent-Setup-x64.exe` & `OGK-Server-Setup-x64.exe` via Inno Setup 6 (`ISCC.exe`) on native AMD64 and completing clean-VM install/upgrade/uninstall screenshots.

---

## 8. Native Windows AMD64 + Inno Setup 6 Build & Verification Handoff (Teammate Checklist)

Run on a **native Windows 10/11 AMD64** machine (with a VM snapshot taken BEFORE installer/upgrade/DNS/uninstall tests):

1. **Prerequisites:** Windows 10/11 AMD64, Python 3.13 (64-bit x64) `.venv`, and [Inno Setup 6](https://jrsoftware.org/isdl.php) (`ISCC.exe` at default `C:\Program Files (x86)\Inno Setup 6\ISCC.exe`).
2. **Checkout branch:** `git fetch && git checkout feature/setup-onboarding`
3. **Build Agent + Inno Setup Installer:**
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build-windows.ps1 -RequireInstaller
   ```
   Verify zero `[WARN-NON-X64]` warning, `dist\OGK-Agent-build-info.json` has `"verified_amd64": true`, and `dist\OGK-Agent-Setup-x64.exe` + `.sha256` exist.
4. **Build Standalone Server + Inno Setup Installer (bundling Agent `.exe` & `.zip`):**
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build-server-windows.ps1 -IncludeAgentPackage -RequireInstaller
   ```
   Verify `dist\OGK-Server-x64-build-info.json` has `"verified_amd64": true` and `dist\OGK-Server-Setup-x64.exe` + `.sha256` exist.
5. **Clean-VM Screenshot & Functional Checklist (capture PNGs for report evidence):**
   - Launch `OGK-Server-Setup-x64.exe` on a clean Windows PC **without Python installed** → capture Welcome, Ready, Progress, Finish, and auto-launched Server Setup Wizard + Tray handoff + *Apps & Features* entry.
   - Launch `OGK-Agent-Setup-x64.exe` → capture UAC confirmation (if captured from host VM screen), Welcome, Progress, Finish, auto-launched 4-step Child Wizard, bundled `extension-guide`, *Apps & Features* entry, locked-file upgrade (re-run installer over running `OGKAgentService`), and clean uninstall (verifying DNS/DoH restoration and data-retention dialog).

---

## 7. Manual Interactive Windows Verification & Screenshot Checklist

Run from an **interactive Windows desktop session (Session 1)** using isolated temporary state (`C:\Temp\ogk-verify\`) — never against production data:

| # | Target Screen / State | Command (from repo root with `.venv`) | Expected Verification & Screenshot |
| --- | --- | --- | --- |
| 1 | **Child Wizard Step 1 (Discovery + Multiple Servers + Manual URL)** | `.venv\Scripts\python.exe -m agent.setup_wizard --data-dir C:\Temp\ogk-verify\agent --step 1` | Click *"Tìm máy chủ trong mạng LAN"*; verify candidate server list (or clean fallback message on AP-isolation) + editable HTTPS URL + `public-trust.zip` selector. |
| 2 | **Child Wizard Step 2 (Out-of-Band Trust Verify)** | Select `public-trust.zip` → Next | Verify grouped Safety Code alongside full 64-char SHA-256 + SPKI pin + mandatory confirmation checkbox + optional Windows cert trust button. |
| 3 | **Child Wizard Step 3 (Pairing Code + Resumable Pending State)** | Confirm Step 2 → Next; test both fresh 8-char code + collapsed Advanced Settings AND restart after 404 timeout | Verify `Interface Index` & `DNS` hidden by default; on restart after timeout, verify Step 1 banner *"Phát hiện phiên thiết lập đang dang dở"* resumes without re-pairing. |
| 4 | **Child Wizard Step 4 (Genuine 5-Point Health Check)** | Complete Step 3 (or `--step 4`) | Wait 3–5s for live probes; verify honest `Đạt` / `Đang chờ` / `Lỗi` pills across all 5 items (Service, Pinned HTTPS, Signed Policy, DNS `127.0.0.1:53`, Tray Companion) + redacted diagnostic export. |
| 5 | **Maintenance & Repair GUI** | `.venv\Scripts\python.exe -m agent.maintenance_gui --data-dir C:\Temp\ogk-verify\agent` | Verify live 5-point health panel, Repair button, and red *"Gỡ cài đặt hoàn toàn & Khôi phục DNS"* button. |
| 6 | **Server Setup Wizard (Steps 1–5)** | `.venv\Scripts\python.exe -m backend.scripts.server_gui --state-dir C:\Temp\ogk-verify\server --port 8458` | Walk Steps 1–5; verify zero premature Windows Firewall prompt on Step 1, password >=10 chars on Step 2, LAN + explicit Private-only Firewall checkbox on Step 3, Safety Code + full SHA-256 on Step 4, live HTTPS startup on Step 5. |
| 7 | **Server System Tray Controller** | Click *"Chuyển sang Khay hệ thống"* (or `--tray`) | Verify green `Đang chạy (HTTPS)` pill, LAN URLs, household device counts, Stop/Restart controls, red Exit button, and closing window (X) keeps server running in tray. |
| 8 | **Standalone Windows Server Build (Native AMD64)** | `powershell -ExecutionPolicy Bypass -File packaging\build-server-windows.ps1 -IncludeAgentPackage` | Verify zero `[WARN-NON-X64]` warning on native AMD64, `OGK-Server.exe --self-check --no-tk` passes, and `OGK-Server.exe` boots offline with no Python installed. |
