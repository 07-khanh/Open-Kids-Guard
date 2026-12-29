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
| **Phase 5** | **P0 (Release Blockers)** | Root-cause fixes for Windows 10 AMD64 acceptance PR (`559f936`): `TimeEnforcer.remaining()` quota exhaustion crash (`M2`), stale Windows adapter `InterfaceIndex` after offline reboot (`M4`), `SyncEngine` online wipe-ack cancellation race (`M5`), independent Edge/Chrome browser tests (`Block 1 Node`), and measured-monotonic `ClockTamper` (`M10`) | **Implemented & Review-Hardened** *(native AMD64 re-verification pending; release gate `F-P0-05` remains OPEN)* | `c82b7a3`, `635222a`, `629de68`, `fae4ce5`, `85932f3`, `f1d7b29` |
| **Phase 6** | **P0** | Synchronized `origin/main` (`559f936`) non-destructively into `feature/setup-onboarding` (`d371dc7`), compiled & end-to-end verified Inno Setup 6 installers on Windows 11 ARM64 VM (`OGK-Server-Setup-arm64.exe` & `OGK-Agent-Setup-arm64.exe`), fixed `--service-name` uninstall isolation & Vietnamese installer UX, archived 23 real screenshots in `docs/evidence/onboarding-screenshots/`, and prepared reproducible native AMD64 handoff | **Release Candidate Ready for Native AMD64 Acceptance** *(gate `F-P0-05` remains OPEN)* | `d371dc7`, *(Phase 6 final commit)* |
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
  - Native AMD64 re-verification of **M2** (180 s quota exhaustion lock + `+15m` grant re-arm + schedule boundary), **M4** (full offline VirtualBox reboot with adapter index change), **M5** (online deletion without manual restart + concurrent two-device quota & simultaneous offline reconciliation), and **Block 1 Node** (independent Edge and Chrome passes on Windows 10).
  - **M1** remaining manual checks: Chrome/Edge cache/BFCache variants, browser restart persistence, fallback & NT6 exemption matrix.
  - **M3**: Complete 1-hour physical measurement (45 min active + 10 min idle + 5 min locked).
  - **Phase 6 Native AMD64 Packaging**: Compiling `OGK-Agent-Setup-x64.exe` & `OGK-Server-Setup-x64.exe` via Inno Setup 6 (`ISCC.exe`) on native AMD64 and capturing native install/UAC/Apps & Features/upgrade/uninstall screenshots.

### Phase 6 Checkpoint (Review Hardening, Branch Sync, Inno Setup 6 Verification & Teammate AMD64 Handoff)
- **Phase 5 Review Concerns Resolved (`f1d7b29`):**
  1. **Measured Monotonic `ClockTamper` (`packaging/run-windows-block2.ps1`):** Replaced fixed 60 s ceiling with `[System.Diagnostics.Stopwatch]::StartNew()` (immune to `Set-Date` wall-clock jumps), bounding active usage strictly to `0 <= delta <= ceil(measured_monotonic_sec) + 5s`.
  2. **Fail-Closed Multi-NIC Adapter Recovery (`agent/dns_settings.py`):** Tier-3 legacy fallback now rebinds **only** when candidate count matches strictly (`len(candidates) == unresolved_without_meta`). Ambiguous multi-NIC legacy setups (e.g., Ethernet + Wi-Fi without saved GUID/Name) fail closed with `RuntimeError` rather than modifying an unrelated NIC; `restore()` also refuses unmatched/ambiguous adapters and retains the recovery journal.
  3. **Independent Edge & Chrome Browser Verification (`frontend-tests/browser_child_login.test.cjs`):** Registers separate named test cases (`real browser [Edge]` and `real browser [Chrome]`) whenever both are installed; Chrome can never mask an Edge failure.
  4. **Exhausted / Interrupted Wipe-Ack Recovery (`backend/tests/test_phase5_windows_fixes.py`):** Added regression tests verifying 3-attempt retry exhaustion (`ConnectError`), mid-flight `CancelledError`, SQLite tombstone `wipe_token` persistence, child-state resurrection rejection, and clean replay upon reconnection.
- **Branch Synchronization (`d371dc7`):** Non-destructively merged `origin/main` (`559f936`, teammate's Wave 4 Stage 2 report in `docs/windows-acceptance.md`) into `feature/setup-onboarding` with zero conflicts, preserving all prior commits; `main` remains untouched at `17b5cd2`.
- **Inno Setup 6.7.3 Graphical Installer Compilation & End-to-End Verification (`ogk-utm`, Windows 11 ARM64 VM under Prism x64 emulation — smoke verification ONLY, `verified_amd64: false`):**
  - Fixed `--service-name` forwarding in `agent/maintenance_gui.py` (`perform_clean_uninstall`) and `packaging/install-windows.ps1` (caught during isolated uninstall verification).
  - Polished Vietnamese Inno Setup UI (`DisableWelcomePage=no`, `ClickNext`, `ClickFinish`, `WizardReady`, `ReadyLabel2b`, `UninstallAppFullTitle`, escaped `&&`, removed extra English `"Select Setup Install Mode"` popup from `installer-server.iss`).
  - **Built ARM64 VM Smoke Artifacts (`dist\`, cleaned after verification):**

| Artifact | Target PE / Build Host | Size | SHA-256 | Verification Status |
| --- | --- | --- | --- | --- |
| `OGK-Agent-Setup-arm64.exe` | Inno Setup 6.7.3 on ARM64 VM | 25,285,573 B (24.11 MB) | `04f33aa183bfcf60a56782a4299d35b5e80daa843dd19696b1e8b74f31e210cd` | Compiled cleanly (`verified_amd64: false`); Welcome & Ready GUI captured in Session 1 |
| `OGK-Agent-Windows.zip` | x64 PE on ARM64 VM (Prism) | 29,280,624 B (27.92 MB) | `0d0ee125d914f11d78d3df67761a49be9c2181876f6107545d37a3318e7e50c5` | Fallback ZIP + fixed `CaiDat_MayCon.bat` + `install-windows.ps1` verified |
| `OGK-Server-Setup-arm64.exe` | Inno Setup 6.7.3 on ARM64 VM | 83,501,113 B (79.63 MB) | `a77d555e55911b510dc793fac37bd780d0fed961f8a7df85132306e7987b916a` | End-to-end clean install, Start Menu (3 shortcuts), Apps & Features, stripped-`PATH` zero-Python/Git/Node HTTPS serving (`/parent/`, `/kids/`, `/kids/agent-setup.exe`, `/kids/agent-windows.zip`, `/kids/extension.zip`, `/kids/SHA256SUMS.txt` all HTTP 200), upgrade/repair, and clean uninstall PASS (`verified_amd64: false`) |
| `OGK-Server-Windows-arm64.zip` | x64 PE on ARM64 VM (Prism) | 88,059,167 B (83.98 MB) | `1ef4ae0d5ee243b54605eb377a8186f9ff3a70531a988c0b08684fa1cad9ae84` | Fallback portable ZIP (`verified_amd64: false`) |

- **Preserved Project-Accessible Screenshot Inventory (`docs/evidence/onboarding-screenshots/`, 23 PNGs, 1.1 MB total):**
  - **Parent Web Onboarding (3):** `web_p1_pairing_desktop.png`, `web_p1_policy_confirm.png`, `web_p1_pin_and_checklist.png`
  - **Server Graphical Installer & Uninstaller (4):** `win_p6_server_installer_welcome.png`, `win_p6_server_installer_ready.png`, `win_p6_server_installer_finish.png`, `win_p6_server_uninstall_confirm.png`
  - **Server Setup Wizard & System Tray (7):** `win_server_step1_preflight.png`, `win_p4_server_wizard_frozen.png`, `win_server_step2_account.png`, `win_server_step3_lan_fw.png`, `win_server_step4_cert.png`, `win_server_step5_ready.png`, `win_server_tray.png`
  - **Agent Graphical Installer (2):** `win_p6_agent_installer_welcome.png`, `win_p6_agent_installer_ready.png`
  - **Child 4-Step Wizard, Extension Guide & Maintenance (7):** `win_child_step1_server.png`, `win_child_step2_trust.png`, `win_child_step3_pair.png`, `win_child_step4_health.png`, `win_p4_extension_guide.png`, `win_child_maintenance.png`, `win_p4_maintenance_updated.png`

### Phase 7 Checkpoint (Live Server VM Forensics, HTTPS Hang Fix, Clean Init, Browser TLS Trust & Cross-VM LAN Discovery)
- **Live Read-Only Forensics on Failing `95deba1` Server VM (`WIN-OGK-SERVER`):**
  - Captured read-only `GetThreadWaitChain`, `PeekNamedPipe` (zero bytes drained), `netstat`, certificate store, firewall, and SQLite metadata while `PID 5544` / `PID 9520` were deadlocked:
    - `PID 9520` main thread (`TID 4292`, asyncio event loop) was blocked in kernel `WaitReason = Executive` (`WctStatusBlocked`).
    - Parent `PID 5544` handle `0x4E4` held **4,253 bytes** jammed in the undrained 4 KB Windows anonymous `stderr` pipe: 253-byte Uvicorn startup banner + 10 consecutive `WindowsProactorEventLoop` `_ProactorBasePipeTransport._call_connection_lost()` `ConnectionResetError: [WinError 10054]` tracebacks triggered by Edge resetting untrusted/idle TLS sockets.
    - `ogk.db` contained `Demo child` (`...0003`) and 2 unpaired placeholder devices (`...0004`, `...0005`, `v1_device_tokens = 0`) created by `setup_server.py` calling `seed`.
    - Active cert (`CN=localhost`, missing `KeyUsage`/`EKU`/`SKI`) was absent from `CurrentUser\Root`, and Step 4 ran `certutil` synchronously on the Tk UI thread with a 15 s timeout.
- **Root-Cause Fixes Implemented on `feature/setup-onboarding`:**
  1. **`a6d084b` — Eliminate HTTPS Deadlock, Remove Demo Seed & Harden Browser TLS Trust:**
     - `backend/scripts/server_tray.py`: Removed `stderr=subprocess.PIPE` entirely; redirected child server `stdin=DEVNULL`, `stdout/stderr` to rotating disk log `state_dir/logs/server-runtime.log` (2 MB rotation, redacted tail in diagnostics). Added genuine 5-state application-level HTTPS health probing (`starting`, `healthy`, `unresponsive`, `error`, `stopped`) with periodic non-blocking Tray polling, consistent Local + LAN URLs, and live Browser HTTPS trust status/button.
     - `backend/serve.py`: Overrode `TLSConfig.get_loop_factory()` to select `asyncio.SelectorEventLoop` on `win32` (preventing CPython `ProactorEventLoop` `WinError 10054` callback floods), set `use_colors=False` and `timeout_keep_alive=15`, and guarded `None` stdio in frozen `console=False` builds.
     - `backend/app/security.py`: Monotonically cached `core_provisioned()` per `(database.DB_PATH, id(database.SessionLocal))` so `authorize_request` avoids synchronous SQLite I/O on the asyncio event loop for static/dashboard requests.
     - `backend/scripts/database.py`, `backend/server_entry.py`, `backend/scripts/setup_server.py`, `backend/app/routers/core.py`, `parent-app/onboarding-guide.js`: Added clean production `init-household` (`--init-db`) creating parent account only (**0 children, 0 devices**, zero `Demo child`) while preserving `seed` for lab tests and `--create-schema` for upgrades; added `enrolled` flag to device responses and guarded `onboarding-guide.js` against counting unpaired placeholders.
     - `backend/scripts/lab_tls.py`, `backend/scripts/server_preflight.py`, `backend/scripts/server_gui.py`: Added RFC 5280 `CN=OpenGuard Kids Family Server`, `KeyUsage` (`digitalSignature`, `keyCertSign`, `cRLSign`), `ExtendedKeyUsage (serverAuth)`, `SKI`, `AKI`; added `check_server_cert_trusted_windows()` thumbprint verification, async 90 s trust installation with Edge/Chrome restart guidance, and Windows `Public` network profile warning (keeping firewall least-privileged `Private`-only).
  2. **`250f7b2` — Health Probe Route Fix:** Switched `probe_server_health()` from `HEAD /kids/` (which returned HTTP 405) to `HEAD /parent/` (HTTP 200 on provisioned servers), caught during live installed-EXE verification on `WIN-OGK-SERVER`.
  3. **`52e76bd` & `55e991d` — Cross-VM Windows LAN Discovery Fixes:** Derived IPv4 subnet-directed broadcast (e.g., `192.168.64.255`) when Windows `psutil.net_if_addrs()` leaves `addr.broadcast=None`, added least-privileged `Private`-only `UDP 8890` firewall rule alongside `TCP 8008`, and handled Windows Winsock `SIO_UDP_CONNRESET` / `WSAECONNRESET (10054)` in `shared/lan_discovery_v1.py`. Verified live zero-config discovery from Child VM (`192.168.64.2`) finding Parent VM (`WIN-OGK-SERVER` at `192.168.64.3:8008`, `trusted=False`).
- **Verification Evidence (`55e991d`, ARM64 VM smoke verification — `F-P0-05` native AMD64 gate remains OPEN):**
  - **Automated Suites (macOS `arm64`):** `design-system/generate.py --check` **13/13 PASS**; `node --test` **35/35 PASS**; `pytest` **499 passed, 1 skipped** (`test_agent_provisioning.py:878` no `pwsh` on macOS) + 1 pre-existing timezone-date-offset failure in untouched `test_v1_dashboards.py:101` when run during `00:00–12:00 +07:00` (New York calendar day behind Ho Chi Minh).
  - **Installed Frozen-EXE Verification on `WIN-OGK-SERVER` (`192.168.64.3`, ARM64 VM Prism x64 emulation):**
    - Upgrade preservation over `95deba1` DB: **PASS** (all 3 existing child rows + `secrets.json` preserved untouched).
    - Clean uninstall + clean install (`OGK-Server-Setup-arm64.exe`): **PASS** (`--init-db` created 1 parent, **0 children, 0 devices**; zero `Demo child`).
    - Real Microsoft Edge trusted HTTPS (zero `--ignore-certificate-errors`): **PASS** on both `https://localhost:8008/parent/` (parent login + **0/5** empty onboarding verified) and `https://192.168.64.3:8008/parent/`.
    - Cross-VM LAN (`192.168.64.2` → `192.168.64.3:8008`): TCP 8008 `True`, HTTPS `/kids/` HTTP `200` (`35ms`), zero-config UDP `8890` discovery found `WIN-OGK-SERVER (192.168.64.3:8008, prefix 2ac878f3, trusted=False)`.
    - **30-Minute Installed-EXE Continuous HTTPS Soak Test (`1,807.4 s`, 30 samples):** **15,967 HTTPS requests**, **0 errors**, **12 full login/logout cycles**, **435 abrupt `SO_LINGER=0` TLS resets (29 bursts × 15)**, **`max_close_wait = 0`**, **`win10054_count = 0`**, **`traceback_count = 0`** across `1,004,626` B of `server-runtime.log`, flat RAM (`123.5 MB` → `114.1 MB`), flat handles (`309` → `291`), clean stop/restart (`5.6 ms` probe).
  - **Rebuilt & Staged `55e991d` ARM64 VM Smoke Artifacts (`C:\OGK-UX-Review\` on both VMs, `verified_amd64: false`):**
    - `OGK-Server-Setup-arm64.exe` (`83,518,380` B) — SHA-256: `d7e7696cb3e58798ef739d971153ccd2809ee178a543691069fdf6e9467a05ca`
    - `OGK-Server-Windows-arm64.zip` (`88,074,631` B) — SHA-256: `9d1233c2d175167a27396efa1971f4f5a2c97c44b3000695af48cfaea25ef1ac`
    - `OGK-Agent-Setup-arm64.exe` (`25,283,571` B) — SHA-256: `fcb4aaede72ef02d5db2b2f6c6e2c54c26f8ce4d7358d0e3ac7f87a3c1764e07`
    - `OGK-Agent-Windows.zip` (`29,282,448` B) — SHA-256: `131df9e9361f906ade2e9fe2a5ce39013cf7b249babde88ecf1b76c9a424ed9c`

### Phase 8A Checkpoint (Functional Remediation After Two-VM Manual Onboarding Review)
- **Commit (`d4eff00` on `feature/setup-onboarding`):** Fixed functional defects D1–D5 discovered during manual graphical testing across `WIN-OGK-SERVER` (`192.168.64.3`) and `WIN-PVDT5LE5C5D` (`192.168.64.2`), while keeping `main` (`17b5cd2`), `MMT-Report`, and `F-P0-05` (native AMD64 release gate) untouched.
- **Confirmed Root Causes & Fixes:**
  1. **D1 — Child Login Links Using `localhost` (`PASS`):**
     - *Root Cause:* `parent-app/script.js` generated PIN modal quick-links and `Copy Child Link` URLs from `${location.origin}/child/?device_id=...`, producing `https://localhost:8008/...` whenever Parent Dashboard was opened locally from Server Control Center.
     - *Fix:* Exposed SAN-validated `primary_origin` and `child_url` from `backend/app/services/binding.py:build_binding_info()` (ignoring untrusted Host headers); added `extractValidatedRemoteOrigin()` and `buildRemoteChildPortalUrl()` in `parent-app/device-status.js` and wired `parent-app/script.js` to resolve LAN origins via `/api/v1/server/binding-info` (cached per session, cleared on logout, with safe fallback).
  2. **D2 — Browser Extension Opening `192.168.64.1` Gateway Instead of Server (`PASS`):**
     - *Root Cause:* Read-only Edge `Local Extension Settings` forensics on `WIN-PVDT5LE5C5D` proved the unpacked extension held stale persisted `v1Status.last_origin = "https://192.168.64.1:8008"` from a prior lab run. `worker.js:resolveTrustedV1Origin()` pinned to that stale origin, and `notices.html`/`notices.js` had no UI to invoke `reset-trusted-origin`.
     - *Fix:* Kept `F-P0-04` origin pinning intact (zero token transmission to mismatched origins); wired an explicit `#reset-origin` button (`Đổi địa chỉ máy chủ đã lưu`) in `browser-extension/notices.html` & `notices.js` (hidden when connected or when `managed_origin` is enforced by enterprise policy); updated `worker.js:resetTrustedOrigin()` to clear `everConnected` and re-attach `connect.js` to already-open `/child/` tabs; labeled `#reconnect` with the pinned host (`Mở Góc của con (<host>)`).
  3. **D3 — Browser Extension Refusing Connection After Child Login (`PASS`):**
     - *Root Cause (Dual Mechanism):* (a) Stale `192.168.64.1` origin pinning caused `worker.js:connect()` to return bare `false` (`rejected`) without explaining the origin mismatch; (b) when Windows browser HTTPS cert trust was skipped (D4), MV3 service worker `fetch()` threw an unhandled TLS `TypeError` (service workers do not inherit tab-level "Proceed unsafe" clicks), also collapsing into bare `rejected`.
     - *Fix:* Updated `browser-extension/worker.js:connect()`, `browser-extension/connect.js`, and `child-app/extension-connect.js` to return and surface distinct structured rejection reasons (`origin_mismatch` with pinned origin hint + reset instructions, `network_or_tls_error` with Windows browser cert-trust guidance, `auth_rejected` with PIN re-login guidance) while keeping unauthorized origins/invalid sessions strictly rejected.
  4. **D4 — Child Browser HTTPS Trust Verification (`PASS` — Classified as Skipped Optional Step + Prerequisite Recovery Added):**
     - *Forensics:* Server cert (`CN=OpenGuard Kids Family Server`, SHA-1 `1C84E2ABD925B88D52C4EC9E5BA6590338F996C0`, SHA-256 `18:40:a5:fc:...`) is valid RFC 5280 with SAN `localhost, 127.0.0.1, 192.168.64.3`, `KeyUsage`, `EKU (serverAuth)`, `SKI`, `AKI`. Certificate store inspection on `WIN-PVDT5LE5C5D` confirmed it was absent from both `CurrentUser\Root` and `LocalMachine\Root` (Step 2 optional trust button was skipped).
     - *Fix:* Added read-only `is_cert_trusted_in_windows_stores()` in `agent/setup_wizard.py` and `inspect_browser_cert_trust()` + live trust banner & explicit Administrator-authorized recovery button (displaying full SHA-256 confirmation, NEVER silent) in `agent/extension_guide.py`, plus clarified in Step 2 that browser cert trust is required for Browser Extension HTTPS sync.
  5. **D5 — Misleading Extension First-Install Popup Status (`PASS`):**
     - *Root Cause:* `worker.js:reconcileV1OnWorkerWake()` unconditionally overwrote disconnected status with `reason = "browser_restarted"` whenever `last_origin` existed, and popup text did not separate browser extension protection from independent core Agent protection.
     - *Fix:* Preserved `not_connected` and `revoked_or_expired_token` across worker wakes in `worker.js` (tracking `everConnected`), and updated `notices.js` to report distinct, honest Vietnamese states (`not_connected`, `browser_restarted`, `revoked_or_expired_token`/`auth_rejected`, `awaiting_policy`, `offline_cached`, `expired`, `connected`) while explicitly noting that core Agent DNS/time protection runs independently.
  6. **Section 5 — `/kids/` Download Regression Check (`PASS`):**
     - Verified all 5 endpoints (`/kids/agent-setup.exe`, `/kids/agent-windows.zip`, `/kids/public-trust.zip`, `/kids/SHA256SUMS.txt`, `/kids/extension.zip`) deliver HTTP `200` over LAN HTTPS with exact byte-for-byte SHA-256 matches and zero secrets in `public-trust.zip`. No download streaming endpoint was modified.
- **Verification Results (`d4eff00`, ARM64 VM smoke verification — `F-P0-05` native AMD64 gate remains OPEN):**
  - **Automated Suites (macOS `arm64`):** `design-system/generate.py --check` **13/13 PASS**; `node --test` **37/37 PASS**; `pytest` **501 passed, 1 skipped** (`test_agent_provisioning.py:878` no `pwsh` on macOS) + 1 pre-existing timezone-date-offset failure in untouched `test_v1_dashboards.py::test_reports_household_zone_and_dst_interval_split` during `00:00–12:00 +07:00`.
  - **Real-Binary & Real-Edge Verification (`WIN-OGK-SERVER` isolated port `8458` + `WIN-PVDT5LE5C5D`, zero cert-bypass flags, live household untouched):**
    - Isolated `d4eff00` `OGK-Server.exe --init-db` + `--serve` + all 5 `/kids/` downloads matching `d4eff00` SHA-256s: **PASS**.
    - Real Microsoft Edge (genuine `CurrentUser\Root` trust, zero `--ignore-certificate-errors`): first-time popup honest `not_connected` (**PASS**), Parent Dashboard on `https://localhost:8458/parent/` generating `https://192.168.64.3:8458/child/?device_id=...` (**PASS**), stale `192.168.64.1` `origin_mismatch` + popup `#reset-origin` reset (**PASS**), Child PIN login + extension connect + v1 policy sync (**PASS**), live `declarativeNetRequest` redirect of `https://example.com/` → `blocked.html?kind=blocked&host=example.com&v=1` (**PASS**).
    - Browser restart reconnection: **PASS** in automated extension worker/popup regression suite (`browser-extension/tests/v1.test.cjs`); **PARTIAL** in headless Edge (`--headless=new --load-extension` did not reload CLI-side unpacked extension on second headless launch — verify visually during manual interactive Edge review).
    - `WIN-PVDT5LE5C5D` frozen `d4eff00` `OGK-Agent.exe self-check --no-tk` + bundled `_internal\extension` + read-only `inspect_browser_cert_trust()` accurately returning `untrusted` with exact SHA-256: **PASS**.
- **Final Phase 8A (`d4eff00`) Staged ARM64 VM Artifacts (`C:\OGK-UX-Review\` on BOTH `WIN-OGK-SERVER` and `WIN-PVDT5LE5C5D`, `verified_amd64: false`):**

| Artifact | Size | SHA-256 |
| --- | --- | --- |
| `OGK-Server-Setup-arm64.exe` | 83,532,009 B | `370053a3c67840bee7bf43232be3c75ad63de6bead719b83c598287fa795ffed` |
| `OGK-Server-Windows-arm64.zip` | 88,091,829 B | `f965ffee2e4f76cf509545b8dd648fea5718b96d921abf103c1dc04f95610699` |
| `OGK-Agent-Setup-arm64.exe` | 25,292,880 B | `add5850753c6e39b769c5b98ef636a57fd37cef72ffe3efe7c4a7ab46fd6cb3d` |
| `OGK-Agent-Windows.zip` | 29,287,410 B | `8632ec4ce18fa93788a987ab9d62f25c02e6c467cbff25b1beea6c56c88b0ab5` |
| `OGK-Browser-Extension.zip` | 33,121 B | `1fc6ac9d2022f640b463d198fdf7c1c58e7b23f8a038587e1894278d88dbb008` |

### Phase 8B UX/UI Backlog & Phase 8B.1 Implementation Checkpoint
All 13 UX/UI polish items from the manual two-VM review were implemented at source level in **Phase 8B.1** on `feature/setup-onboarding` (keeping Phase 8A commits `d4eff00`/`9881603`, `main` `17b5cd2`, and `MMT-Report` untouched; zero SSH/VM modifications performed while Parent VM account is locked):

- **Phase 8B.1 Commits:**
  1. `386d9bf` — **Branded Windows Installers & Localization (`design-system/generate.py`, `packaging/assets/*.bmp`, `packaging/installer-server.iss`, `packaging/installer-agent.iss`):**
     - Added zero-dependency deterministic 24-bit BMP generation to `design-system/generate.py` (17 generated assets verified by `--check`) producing distinct OpenGuard Kids branded artwork (`164×314` sidebar + `55×58` header) for Server and Agent installers.
     - Replaced invalid `StatusExtractingFiles` with valid Inno Setup 6 Vietnamese `[Messages]` keys (`StatusExtractFiles`, `StatusCreateDirs`, `StatusCreateIcons`, `StatusCreateRegistryEntries`, `StatusRunProgram`, `StatusRollback`, `ApplicationsFound`, etc.), removed redundant copy, added `[Code]` `InitializeWizard()` fresh-vs-upgrade messaging preserving existing data, and explicitly clarified that protection starts only after pairing and initial policy confirmation.
  2. `01d19b9` — **Desktop GUIs & Certificate Trust Presentation (`backend/scripts/server_preflight.py`, `backend/scripts/server_tray.py`, `backend/scripts/server_gui.py`, `agent/setup_wizard.py`, `agent/extension_guide.py`):**
     - Added `read_cert_fingerprints()` & `read_ca_windows_sha1()` and `CREATE_NO_WINDOW` for Windows read-only `certutil`/`netsh` probes (eliminating console flashes without suppressing OS security dialogs).
     - Upgraded Server Control Center (`server_tray.py`) with a DPI-safe scrollable body, dynamic `wraplength`, separate Parent-local vs LAN (`/parent/`, `/kids/`) URL rows with one-click Copy actions, collapsible SHA-256 & Windows SHA-1 technical details, and explicit explanation of why Windows Security Warning displays SHA-1 while OGK displays SHA-256.
     - Refined Server Step 4 and Agent Step 2 cert verification (plain Vietnamese explanation, Copy SHA-256, collapsible SPKI/signing-key details, matching Windows SHA-1 shown before OS confirmation).
     - Separated Step 4 **5-item Core Agent Protection** from the **Browser Extension next step** (prominent CTA to `agent/extension_guide.py`); upgraded `extension_guide.py` with interactive **Microsoft Edge** / **Google Chrome** step tabs, `manifest.json` folder guidance, stale-origin recovery, and completion verification cues.
  3. `20ec1f0` & `07e6f21` — **Web Onboarding & Extension Popup (`backend/app/kids_app.py`, `backend/app/assets/v1.css`, `parent-app/binding-wizard.js`, `parent-app/onboarding-guide.js`, `parent-app/index.html`, `parent-app/script.js`, `child-app/index.html`, `child-app/v1.html`, `child-app/v1.js`, `child-app/extension-connect.js`, `child-app/child.css`, `browser-extension/notices.*`):**
     - Simplified `/kids/` to lead with the recommended Windows installer + `public-trust.zip` + 3 ordered steps + dedicated `#extension` section (Chrome/Edge + `manifest.json`), tucking fallback ZIP, `SHA256SUMS.txt`, PowerShell `Get-FileHash`, SPKI, and API URLs into `<details>`. Zero download streaming endpoints modified.
     - Collapsed completed Step 1 & Step 2 pairing instructions inside `<details id="binding-completed-steps">` once `boundDevice && policyPublished`, showing a focused completion state with PIN CTA and Extension guide link.
     - Refined Inline Child PIN Modal to distinguish initial creation vs update, hide redundant `<select>` for single-device children, and transition upon save to a dedicated **Success View** (hiding the edit form) displaying the Phase 8A LAN Child URL + Copy + **"Xong"** + **"Đổi lại mã PIN"**.
     - Refined Child Login to hide pre-identified UUIDs behind a calm `✓ Đã nhận diện sẵn máy tính này` chip (with `Đổi mã thiết bị` fallback and `sessionStorage` only — preserving zero `localStorage`), focus `Mã PIN`, and add a *"Quên mã PIN?"* note.
     - Added a context-sensitive Browser Extension setup/reconnect card + Chrome/Edge inline drawer to Child Home using silent `probeExtensionBridge()` (never falsely claiming uninstalled vs disabled) and refined `notices.html`/`notices.js` with a dedicated `#agent-note` separating browser extension state from independent core Agent protection.
- **Phase 8B.1 Local Verification (macOS `arm64` — NOT native Windows graphical verification):**
  - `design-system/generate.py --check`: **17/17 PASS** (locally verified).
  - `node --test`: **38/38 PASS** (locally verified).
  - `pytest` (full suite outside sandbox): **504 passed, 1 skipped** (`test_agent_provisioning.py:878` no `pwsh` on macOS), **1 pre-existing timezone-date-offset failure** in untouched `test_v1_dashboards.py::test_reports_household_zone_and_dst_interval_split` (locally verified).
  - Local macOS Chrome headless responsive layout & UI transition checks (`/kids/`, `/parent/` PIN modal success view, `/child/` pre-identified login + Home extension drawer at `1280×800`, `768×800`, `390×844`): **PASS** (zero horizontal overflow; locally verified on macOS — Windows DPI/Inno/Tkinter/Edge verification deferred to Phase 8B.2).

### Phase 8B.2 Build & Two-VM Graphical Acceptance Status (Combined 8A + 8B.1)
- **Final Combined Build Commit (`2dc6706` on `feature/setup-onboarding`):** Includes `7b54163` (clarifying prefilled device ID & separating architectural Agent independence from verified runtime health) and `2dc6706` (Inno Setup 6.7.3 `TWizardForm.ReadyLabel` fix).
- **Build & Packaging Verification (`WIN-PVDT5LE5C5D`, ARM64 VM — `verified_amd64: false`):**
  - Compiled `OGK-Agent-Setup-arm64.exe`, `OGK-Agent-Windows.zip`, `OGK-Server-Setup-arm64.exe`, `OGK-Server-Windows-arm64.zip`, and `OGK-Browser-Extension.zip` cleanly via PyInstaller 6.16.0 + Inno Setup 6.7.3 with **zero Inno Setup warnings** (`ISCC` loaded all 4 branded BMPs and all Vietnamese `[Messages]` keys cleanly) and **zero fixture/preview files** (`DIST_AUDIT=CLEAN`).
  - **Final Staged `2dc6706` Artifacts (`C:\OGK-UX-Review\` on BOTH `WIN-OGK-SERVER` and `WIN-PVDT5LE5C5D`):**

| Artifact | Size (bytes) | SHA-256 |
|---|---|---|
| `OGK-Server-Setup-arm64.exe` | 83,524,288 | `78db4f7a2b955d52c07d9223b364aa16375c6f7c0b37b39dc7fd746e91877b62` |
| `OGK-Server-Windows-arm64.zip` | 88,098,045 | `b70a9b6d95665393deb380b221b6599435a9ccd5a2914588f797abb3ce8271d7` |
| `OGK-Agent-Setup-arm64.exe` | 25,283,344 | `2b30233d2a4f13a80d4408782ef9565ce1f8366feec79ebfbc734c1f12a6a159` |
| `OGK-Agent-Windows.zip` | 29,290,013 | `07cf916b6fe4dfed2cf7d70fe4ff66aa96fdd4a197b10a7c04242953fa315290` |
| `OGK-Browser-Extension.zip` | 33,176 | `f418313cdff57eb759ca829237fa454205990d3d01978c8336189916a203a2f0` |

- **Automated Non-Destructive Frozen-Binary Verification on `WIN-OGK-SERVER` (`2dc6706`, isolated port `8458`, live household untouched):**
  - Staged SHA-256 verification on both VMs: **PASS**.
  - Isolated `2dc6706` `OGK-Server.exe --init-db` + `--serve` + `/kids/` real `24.1 MB` `arm64` metadata + all 5 `/kids/` downloads matching `2dc6706` SHA-256s: **PASS**.
  - Real HTTPS Parent Dashboard (`https://localhost:8458/parent/`) → PIN modal single-device readonly pill & dedicated success state emitting exact SAN LAN URL `https://192.168.64.3:8458/child/?device_id=...`: **PASS**.
  - Headless Microsoft Edge (trusted Windows `CurrentUser\Root`, zero cert bypasses): first-time popup honest `not_connected` + `#agent-note` (**PASS**), prefilled Child login (`Đã điền sẵn mã thiết bị (cần nhập mã PIN)`, UUID hidden) (**PASS**), Child Home honest extension card + stale `.1` origin rejection + popup reset + connect + v1 sync (**PASS**), `https://example.com/` → `blocked.html?kind=blocked&host=example.com&v=1` (**PASS**).
  - Targeted Phase 7 TLS-reset stability check on `2dc6706` `OGK-Server.exe`: **50 HTTPS requests + 30 abrupt `SO_LINGER=0` TLS resets, 0 errors, 0 `CLOSE_WAIT`, 0 `WinError 10054`, 0 tracebacks** (**PASS**).
- **Interactive Desktop Graphical Acceptance & Post-Manual-Test Remediation (Tracked in [docs/handoff.md](./handoff.md)):**
  - Two-VM Windows ARM64 manual acceptance on `2dc6706` completed and logged P0/P1/P2 findings in [docs/handoff.md](./handoff.md) (`MT-09`, `MT-01`–`MT-08`, `UX-01`–`UX-12`).
  - **Post-Manual Phase 1 (`MT-09`, commit `4c90f36`):** Fixed `OGKAgentService` IPC Uvicorn socket leak (`WinError 10048` / `SystemExit: 3`) across Windows account switches (`agent/service_runtime.py`, `agent/service_platform.py`, `agent/service_cli.py`). **VERIFIED PASS on Windows ARM64 (`WIN-PVDT5LE5C5D`)** across all 14 Admin + Standard User (`OGKChild`) acceptance criteria (`0` Event Log errors, `5` clean `session_changed` transitions, reboot persistence confirmed).
  - **Native Windows `AMD64` release gate (`F-P0-05`) remains OPEN.**

### Phase 8B.2 Deferred Two-VM Manual Acceptance Checklist
Execute after Parent VM (`WIN-OGK-SERVER`) account access is restored and fresh Phase 8B.1 installers + extension artifacts are rebuilt from the final `feature/setup-onboarding` commit:

| # | Acceptance Check | Scope | Expected Result |
|---|---|---|---|
| 1 | **Fresh Installer Branding & Localization** | Server + Agent `.exe` | Custom OGK shield/server & shield/monitor BMP artwork visible; zero English progress strings (`StatusExtractFiles` etc. in Vietnamese); fresh install copy never implies protection is active before setup completes. |
| 2 | **In-Place Upgrade & Data Preservation** | Server + Agent `.exe` | Re-running installers over existing installations shows *"Nâng cấp"* copy and preserves parent accounts, children, paired devices, policies, and TLS certs untouched. |
| 3 | **Windows Setup Wizards & DPI Scaling** | Server Wizard + Tray + Agent Wizard | Verify 100% and 125%/150% DPI scaling: zero clipped labels, scrollable Server Control Center, distinct Local vs LAN Copy buttons, zero cmd console flash on read-only cert probes. |
| 4 | **Certificate Verification & Browser Trust Recovery** | Parent VM + Child VM | Confirm SHA-256 + matching Windows SHA-1 thumbprint match OS Security Warning dialog; verify user-authorized trust recovery in `OGK-Agent.exe extension-guide` (Run as Admin) removes Edge `"Not secure"` after Edge restart. |
| 5 | **Parent-to-Child LAN Links (Phase 8A D1 + 8B.1 PIN Success)** | Parent Web on `localhost` | Creating/updating Child PIN transitions modal to dedicated success view (form hidden) showing `https://<server-lan-ip>:8008/child/?device_id=...` with working Copy + *"Đổi lại mã PIN"*. |
| 6 | **Actual `/kids/` Downloads & SHA-256 Verification** | Child VM over LAN | Primary installer EXE, `public-trust.zip`, `#extension` ZIP, and collapsed fallback ZIP + `SHA256SUMS.txt` download with matching sizes & SHA-256s. |
| 7 | **Pairing Completion & Policy Sync** | Parent + Child VMs | After pairing & initial policy v1 confirmation, completed Step 1/2 pairing instructions collapse cleanly; Agent Step 4 separates 5/5 core health from Browser Extension next step. |
| 8 | **Child Login & Guided Extension Setup** | Child VM Edge | Opening LAN `?device_id=...` link hides raw UUID behind ready chip, focuses PIN input; after login, Child Home shows honest extension setup/reconnect card with Edge/Chrome `manifest.json` steps. |
| 9 | **Trusted Origin Init, Stale-Origin Reset & Real Edge Sync** | Child VM Edge | First-time popup shows honest `not_connected` (never `browser_restarted`) + independent Agent note; stale `.1` origin triggers actionable `origin_mismatch` + popup *"Đổi địa chỉ máy chủ đã lưu"* recovery; connecting syncs policy v1 (`Đang bảo vệ`). |
| 10 | **Website-Filtering Smoke Test & Interactive Edge Restart** | Child VM Edge | Blocked test domain redirects to `blocked.html`; closing & reopening interactive Edge shows accurate restart status, `#reconnect` points to `https://<server-lan-ip>:8008/child/?device_id=...`, and PIN reconnection restores `Đang bảo vệ`. |
| 11 | **Native Windows AMD64 Release Gate (`F-P0-05`)** | Native x64 PC/VM | Remains **OPEN** — ARM64 UTM verification is smoke verification only and does NOT substitute for native AMD64 acceptance (Section 8 below). |

---

## 8. Native Windows 10/11 AMD64 Release Verification Handoff (Teammate Checklist)

> **Target Branch:** `feature/setup-onboarding` (synchronize via `git fetch --all && git checkout feature/setup-onboarding`; verify exact HEAD commit hash recorded in the final Phase 6 handoff message).
> **Release Gate Policy:** `F-P0-05` MUST remain **OPEN** until every mandatory row below is recorded with actual OS builds, SHA-256 checksums, logs, measurements, and screenshots on **native Windows 10/11 AMD64** (ARM64 VM smoke tests do NOT close `F-P0-05`).

### 8.1 Environment & Prerequisites
- Native Windows 10/11 x64 (`AMD64`, e.g., VirtualBox/VMware with AMD-V/VT-x or physical x64 PC) with clean VM snapshots (`S0-clean`, `S1-built`, `S2-enrolled`).
- Build host tools: CPython 3.13 (64-bit x64 with Tk), Git, Node.js (current LTS), **Inno Setup 6** (`ISCC.exe`), Google Chrome + Microsoft Edge.
- Clean-PC offline test target (or snapshot without Python/Git/Node installed) for verifying zero-dependency `OGK-Server-Setup-x64.exe` and `OGK-Agent-Setup-x64.exe`.
- Synthetic test child profiles only; never use real children's data.

### 8.2 Reproducible Native AMD64 Build Commands
```powershell
git fetch --all
git checkout feature/setup-onboarding
py -3.13 -m venv .venv

# 1. Build OGK-Agent + OGK-Agent-Setup-x64.exe + fallback ZIP
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build-windows.ps1 -RequireInstaller

# 2. Build OGK-Server + OGK-Server-Setup-x64.exe (embedding Agent .exe & .zip)
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build-server-windows.ps1 -IncludeAgentPackage -RequireInstaller
```
**Build Gate Checks:**
- Zero `[WARN-NON-X64]` warning in build logs.
- `dist\OGK-Agent-build-info.json` and `dist\OGK-Server-x64-build-info.json` both show `"host_arch": "AMD64"` and `"verified_amd64": true`.
- Record sizes and SHA-256 of `OGK-Agent-Setup-x64.exe`, `OGK-Agent-Windows.zip`, `OGK-Server-Setup-x64.exe`, and `OGK-Server-Windows-x64.zip`.

### 8.3 Verification Criteria Definitions
- **PASS:** Every expected behavior observed with matching log/checksum/screenshot evidence on native AMD64.
- **FAIL:** Crash, unhandled exception, security invariant regression, failed assertion, or unrecovered network/DNS disruption.
- **PARTIAL:** Primary path works but one or more sub-checks remain open or unverified (cannot close `F-P0-05`).
- **NOT TESTED:** Not yet executed on native AMD64 (treated as open).

### 8.4 Mandatory Native AMD64 Test Matrix

| ID | Scope | Procedure | Expected Result & Required Evidence |
| --- | --- | --- | --- |
| **I1** | **Server Graphical Installer (Clean PC, No Python)** | Run `OGK-Server-Setup-x64.exe` on a clean Windows x64 VM without Python/Git/Node. Complete 5-step Server Wizard → System Tray. | Installs to `%LOCALAPPDATA%\Programs\OGK-Server`, registers Apps & Features & Start Menu, boots HTTPS without Python, serves `/kids/agent-setup.exe` & `/kids/extension.zip`. Capture: installer progress, Apps & Features entry, Server Wizard & Tray. |
| **I2** | **Agent Graphical Installer, Upgrade & Uninstall** | Download `OGK-Agent-Setup-x64.exe` from `/kids/`, verify SHA-256, install as Admin, complete 4-step Child Wizard + Extension Guide. Re-run installer over running service (locked upgrade). Uninstall via Apps & Features. | UAC prompt, `C:\Program Files\OGK-Agent` ACLs (`Users:RX`), auto-launch 4-step wizard, upgrade preserves `ProgramData`, uninstall restores DNS/DoH cleanly. Capture: host-side UAC prompt, progress bar, Apps & Features entry, uninstall completion. |
| **I3** | **Batch Fallback (`CaiDat_MayCon.bat`)** | Extract `OGK-Agent-Windows.zip` and run `CaiDat_MayCon.bat` as Admin. | Zero `'Quan' is not recognized` or `. was unexpected at this time.`; cleanly installs and launches Setup Wizard. Capture console output. |
| **B1** | **Block 1 Harness & Independent Edge/Chrome Node Tests** | `powershell -ExecutionPolicy Bypass -File packaging\run-windows-acceptance.ps1 -Stage All` | Native AMD64 preflight, 6/6 PowerShell AST, DPAPI isolation, 50/50 blocked + 20/20 edu DNS, SafeSearch, NT6, 90-day retention, full Windows `pytest`, AND **both** `real browser [Edge]` and `real browser [Chrome]` PASS independently (attach `summary.md`). |
| **B2** | **Block 2 Harness (`ClockTamper` + ACL + App SHA-256 + Visibility + DNS)** | `powershell -ExecutionPolicy Bypass -File packaging\run-windows-block2.ps1 -Stage All` | Rapid grants, ACL denial, renamed SHA-256 app block & v2 invalidation, visibility stop + DNS restore, and `ClockTamper` (`0 <= delta <= ceil(measured_monotonic_sec) + 5s`, `clock_rollback` logged). Attach `summary.md`. |
| **M1** | **Chrome & Edge Browser Extensions** | Install bundled `extension/` in Chrome & Edge via `OGK-Agent.exe extension-guide`, connect via `/child/?device_id=...` + Child PIN. | Test blocked-domain redirect, BFCache/cached-tab blocking, full browser restart status honesty, DNS fallback & NT6 exemption matrix. |
| **M2** | **Quota Exhaustion, Lock, `+15m` Re-Arm & Schedule Boundary** | Publish 180 s daily quota policy; consume 180 s active time; grant `+15m`; test schedule boundary. | 1-min warning + pre-lock notice → Windows locks cleanly at 180 s with **zero `AttributeError`**, `OGKAgentService` stays `Running`; `+15m` unlocks & re-arms warnings; schedule boundary locks within 5 s. |
| **M3** | **Physical 1-Hour Measurement** | Run continuous 45 min active + 10 min idle + 5 min locked session against server reports. | Reported active duration matches physical 45 min within acceptable sampling tolerance; idle (>5 min) and locked intervals are not charged. |
| **M4** | **Offline Reboot & Adapter Index Shift** | Disconnect guest NIC(s), reboot Windows offline (verify `Get-NetAdapter` index shift if recreated, or test on multi-NIC + single-NIC), then reconnect. | `OGKAgentService` starts cleanly offline with zero `JSONDecodeError`, rebinds by `InterfaceGuid`, preserves DNS enforcement/restoration, and syncs on reconnect. |
| **M5** | **Two-Device Usage, Simultaneous Offline Reconciliation & Online Deletion** | Enroll Guest A & Guest B to one child; run concurrent usage & simultaneous offline reconnect; delete child while A is online and B is offline. | Concurrent quota converges accurately; **Guest A transitions to `applied` automatically WITHOUT manual service restart**; Guest B transitions to `applied` upon reconnect; late upload returns `401`. |
| **M6** | **Clean Uninstall Verification** | Uninstall via Apps & Features (or Maintenance GUI) on both guests. | SCM `1060`, OGK directories absent (if data removal chosen), Chrome/Edge `DnsOverHttpsMode` absent, external DNS & HTTPS 200 restored. |

### 8.5 Manual Capture Checklist (Screenshots Unavailable via Automated Session 1)
Capture these on the native AMD64 VM host/desktop and archive alongside `summary.md`:
1. Windows UAC secure-desktop prompt when launching `OGK-Agent-Setup-x64.exe` (capture from host VM window).
2. Inno Setup live extraction/progress bar during `OGK-Agent-Setup-x64.exe` installation.
3. Windows *Settings → Apps → Installed apps* showing **OpenGuard Kids Server (Máy chủ Gia đình)** and **OpenGuard Kids Agent (Bảo vệ máy con)**.
4. Agent uninstall data-retention prompt (`AskRemoveData`) and post-uninstall DNS restoration check (`ipconfig /all` + browser DoH registry absent).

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
