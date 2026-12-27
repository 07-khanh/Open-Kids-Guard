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
| **Phase 1** | **P0** | Desktop-to-desktop Parent Web Onboarding (LAN URL + Copy + optional collapsed QR), 3s auto-poll, 1-click preselected initial policy confirmation, 3-level resumable checklist, inline Child PIN modal (with in-modal re-auth fallback & pre-filled `?device_id=` card), `/kids/` polish | **Completed & Verified** | `be536bc`, *(Phase 1 UX revision commit below)* |
| **Phase 2** | **P0/P1** | Child 4-Step Desktop Setup Wizard (`setup_wizard.py`), Address-Only LAN Discovery (P1), Resumable Enrollment recovery (`pending-enrollment.json` + staged-service resume), Genuine 5-Point Runtime Health Check (`health_check.py`), Vietnamese Error Translator (`error_messages.py`), Maintenance/Repair/Clean-Uninstall GUI (`maintenance_gui.py`) | **In Progress** | — |
| **Phase 3** | **P1** | Graphical Server Setup Wizard, System Tray Controller, Private-Network Firewall helper & Standalone Windows Server packaging (`OGK-Server.exe`) | Pending | — |
| **Phase 4** | **P1** | Windows Agent Inno Setup Installer (`OGK-Agent-Setup.exe`), bundled `browser-extension/`, automatic lock-safe versioned upgrades, *Apps & Features* registration | Pending | — |
| **Phase 5** | **P2/P3** | Optional: macOS `.app` Server bundle, Chrome Web Store / Edge Add-ons publication, Authenticode code signing | Deferred | — |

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
