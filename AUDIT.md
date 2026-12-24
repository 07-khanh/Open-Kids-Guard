# OpenGuard Kids — Comprehensive Pre-Release Audit

> **Audit Date:** 2026-12-24  
> **Audited Commit:** `d927092` (`main`)  
> **Baseline Documents:** [SPEC.md](./SPEC.md), [AGENTS.md](./AGENTS.md), [PROGRESS.md](./PROGRESS.md), [DESIGN.md](./DESIGN.md), [PRIVACY.md](./PRIVACY.md), [shared/contracts/README.md](./shared/contracts/README.md)  
> **Audit Policy:** Evidence-based inspection of actual production source code, packaging scripts, design assets, and live automated test execution. **No production code, tests, databases, or existing documentation were modified during this audit.**

---

## 1. Executive Summary

### Release-Readiness Verdict: **NO-GO (Not Ready for Release)**

OpenGuard Kids has a strong cryptographic, protocol, and privacy foundation: canonical Pydantic contracts, Ed25519-signed versioned policies with anti-rollback, TLS 1.2+ SPKI pinning with overlap rotation, Argon2id parent/child-PIN authentication with persistent lockouts, CSRF-protected HttpOnly/Secure/SameSite=Lax sessions, AES-GCM/DPAPI encrypted storage, zero content inspection / zero third-party telemetry, 100% column coverage in `PRIVACY.md` (`110/110` `v1_*` columns), and a clean offline design-system generator (`13/13` generated assets in sync).

However, inspecting the full codebase end-to-end — including the large recent UX, 2-step LAN binding, and design-system commits (`76fbd30`, `ffcb217`, `d927092`, totaling `+16,600` lines since `PROGRESS.md` was last updated) — uncovered **5 P0 (Critical)**, **16 P1 (High)**, **14 P2 (Medium)**, and **6 P3 (Low)** consolidated findings, **including an active automated test failure on `HEAD`**:

1. **LocalSystem privilege escalation in the new `/kids/` install flow (`F-P0-01`):** `OGK-Agent-Windows.zip` omits `install-windows.ps1`, and `/kids/` instructs parents to run `OGK-Agent.exe setup` directly from the extracted user-writable folder (`Downloads\`), registering `OGKAgentService` (`LocalSystem`) without copying to `C:\Program Files\OGK-Agent` or applying NTFS ACLs (directly violating SPEC F5).
2. **Trivial unprivileged bypass of SHA-256 app blocking that kills the entire Windows service (`F-P0-02`):** Renaming a SHA-256-blocked binary to a valid Windows filename containing characters outside `ProcessName`'s regex (e.g., `#game.exe` or Vietnamese letters like `tròchơi.exe`) raises an uncaught `pydantic.ValidationError` *before* `process.terminate()`, crashing `OGKAgentService` cleanly (no SCM restart) and restoring unfiltered DNS.
3. **Broken lock synchronization in `TimeEnforcer` (`F-P0-03`):** `agent/time_enforcer.py:200` overwrites `self._lock = threading.RLock()` *while holding `self._lock`* inside `_tick_locked()`, completely defeating thread mutual exclusion (compounded by unlocked cross-thread state mutations in `SyncEngine`).
4. **Arbitrary-website hijack of the browser extension (`F-P0-04`):** `connect.js` is injected into every `http(s)://*/child/*` page and `worker.js` never validates `message.origin` against a pinned household server origin (and accepts plain `http://` prior to first v1 connect). Any malicious site at `https://attacker.tld/child/` can disable all DNR blocking and exfiltrate every visited hostname every 4 seconds (violating SPEC Prohibited #3).
5. **Native Windows 10/11 x64 (`AMD64`), Chrome, 1-hour stopwatch, and Two-Device Demo gates remain unverified (`F-P0-05`):** All physical runs to date occurred on a single Windows 11 Home ARM64 VM in UTM with Edge only.
6. **Additional high-impact defects (`F-P1-01`–`F-P1-16`):** Revoked devices can be un-revoked via pre-revocation pairing codes; `delete_child()` falsely pre-completes new deletion wipes if an earlier manual wipe ran; `wipe_local_data` shutdown races cancel `POST commands/wipe-ack`; global SQLite `BEGIN IMMEDIATE` locks are held across Argon2id, multi-MB ZIP hashing, per-pulse `doh.txt` disk reads, and 17+ read-only `GET` endpoints; `test_legacy_safety.py` fails on `HEAD` (exposing a parent-wording leak in `child_tray.py`); `CaiDat_MayCon.bat` breaks after UAC elevation and double-launches the setup wizard; `setup_server.py --launch` clashes with `backend/serve.py`'s unconditional legacy password prompt; `OGKAgentService` lacks `SvcShutdown`; `DNSProxy` crashes on TCP/UDP `OSError` and flags underscore CNAMEs; companion daily limits ignore `+15m` grants; extension popup drops all timestamps; and the parent dashboard 3-second poller destroys open `<details>` menus.

**Bottom line:** The architecture is sound and does **not** require a rewrite. A focused **2–3 day stabilization pass** closing `F-P0-01`–`F-P0-04` and the P1 defects, followed by **1–1.5 days** of native Windows 10/11 x64 + Two-Device acceptance testing (`F-P0-05`), will bring OpenGuard Kids to genuine release readiness.

---

## 2. Overall Architectural Assessment

### Strengths
- **Protocol & cryptographic hygiene:** Closed, frozen Pydantic v2 contracts (`shared/contracts/`) with strict canonical Ed25519 signing bytes, monotonic policy versioning, 7-day offline TTL, pre-credential TLS 1.2+ SPKI pinning (`secure_transport.py`), and separated signing vs. AES-GCM encryption keys.
- **Privacy & transparency by construction:** Exact 7-field F3 `ActivityEvent` schema, PSL minimization, zero DOM/page-text/keystroke/screenshot inspection, immutable NT6 safety exemptions (`tongdai111.vn`, `moet.gov.vn`, `bocongan.gov.vn`, `school_portals`), and a 100%-complete `PRIVACY.md` database column inventory (`110/110`).
- **Process & privilege isolation design:** Proper separation between `LocalSystem` enforcement service (`windows_service.py`) and unprivileged user-session Win32 tray companion (`child_tray.py`) over an authenticated `127.0.0.1:8765` IPC boundary (`loopback.py`) with per-session handoff tokens and stop-on-no-visible-icon enforcement.
- **Zero-XSS offline web UI & design system:** Zero `innerHTML` / `eval` DOM sinks across all active JS; `design-system/generate.py` deterministically syncs tokens, terminology, SVGs, and PNG icons across all 4 surfaces with zero external CDN runtime dependencies.

### Systemic Weaknesses Identified
1. **Concurrency & locking discipline across boundaries:** Both the backend (global SQLite `BEGIN IMMEDIATE` held across CPU/disk work and read-only `GET`s) and the agent (`TimeEnforcer._lock` re-assignment, unlocked `SyncEngine` & `EnforcementWorker` thread sharing, `setup_wizard.py` off-thread Tk writes, and `wipe_local_data` shutdown races) exhibit concurrency hazards introduced across iterative hardening passes.
2. **Error-handling asymmetry in crash-sensitive agent loops:** Uncaught non-network exceptions (`pydantic.ValidationError` on filenames, `RuntimeError` on `refresh_pending`, `OSError` in DNS TCP/UDP shutdown, `503` on tray appeals) propagate out of worker tasks and cleanly exit `OGKAgentService`, defeating enforcement and restoring unfiltered DNS.
3. **Rapid recent feature additions outpaced end-to-end integration & verification:** Commits `76fbd30` and `d927092` added `/kids/`, `binding.py`, `setup_wizard.py`, `CaiDat_MayCon.bat`, `parent-views.js`, `child-views.js`, and `design-system/`, introducing regressions (`F-P0-01`, `F-P1-07`, `F-P1-08`, `F-P1-09`, `F-P1-13`, `F-P1-14`, `F-P1-15`, `F-P2-01`) and leaving documentation significantly behind implementation.
4. **Unretired legacy code footprint:** 16 legacy backend routers, 12 legacy service modules, 10 legacy tables, ~550 KB of unused static assets (`chart.umd.js`, `dashboard.css`, `dashboard.js`, unimported `fonts/`), ~200 lines of legacy extension protocol, and the unconditional UDP port 8889 discovery responder remain wired into the repo and runtime.

---

## 3. Automated Test Results

Executed live on `HEAD` (`d927092`) on **2026-12-24**, macOS (Darwin), CPython `3.13.7` (`.venv`), `pytest 9.2.0`, Node.js (with macOS Chrome available outside sandbox):

| Suite | Command | Passed | Failed | Skipped | Notes |
| --- | --- | ---: | ---: | ---: | --- |
| Dependency lock check | `.venv/bin/python -m pip check` | 1 | 0 | 0 | `No broken requirements found.` |
| Design system sync check | `.venv/bin/python design-system/generate.py --check` | 1 | 0 | 0 | `Design system assets are up to date (13 files checked).` |
| Python full suite (sandboxed) | `.venv/bin/python -m pytest -v` | 421 | 8* | 1** | *7 failures are sandbox loopback socket blocks; **1 is a genuine regression on `HEAD`** (`test_legacy_safety.py::test_tray_companion_formatters_hide_raw_json_and_explain_blocks_in_vietnamese`). **1 skipped (`test_update_windows_ps1_parses_with_powershell`, no `pwsh` on macOS). 40 deprecation warnings. |
| Python loopback/TLS subset (unsandboxed) | `.venv/bin/python -m pytest <7 loopback/TLS tests> -v` | 7 | 0 | 0 | All 7 real-socket TLS pin / UDP+TCP IPv4+IPv6 DNS / pin-rotation tests pass (8 warnings). |
| **Combined macOS Python Total** | *(430 collected)* | **428** | **1** | **1** | **1 confirmed regression failure on `HEAD` (`F-P1-07`).** |
| Node frontend + extension unit tests | `node --test frontend-tests/v1.test.cjs browser-extension/tests/v1.test.cjs browser-extension/tests/worker.test.cjs` | 30 | 0 | 0 | All 30 pass (`294 ms`). |
| Node real-browser Chrome test (unsandboxed) | `node --test frontend-tests/browser_child_login.test.cjs` | 2 | 0 | 0 | Passes outside sandbox (`3.18 s`; skips browser subtest inside sandbox). |
| **Combined macOS Node Total** | *(32 collected)* | **32** | **0** | **0** | ES imports, `/child/` CSRF/login, parent/child views, QR SVG, extension unit tests pass. |

### Verified vs. Unverified Boundaries
- **Verified by automated tests on macOS:** Pure protocol contracts, Ed25519 signing/verification, Argon2id/lockout/CSRF/RBAC, SQLite storage/retention/erasure logic, mocked/loopback HTTPS+WSS pinning, loopback UDP/TCP DNS proxy logic, offline queue/reconciliation logic, JS unit tests, and macOS headless Chrome login/layout checks.
- **Observed on Windows 11 Home ARM64 in UTM (compatibility observations only, not x64 release sign-off):** Basic x64 bundle service startup, tray icon/visibility stop, Edge C1 cached-page block, C3 app block, `-3h` clock tamper counter retention, `LocalSystem` DPAPI & `child-test` ACL denial (`docs/windows-acceptance.md`).
- **Unverified (requires native Windows 10/11 x64 + Chrome/Edge + Two Devices):** Native `AMD64` PyInstaller build & PowerShell AST/execution of all `packaging/*.ps1`, guided `/kids/` & `CaiDat_MayCon.bat` install/upgrade/uninstall, Chrome + Edge Secure DNS & SafeSearch, real public `education_20` `NOERROR`+answers, physical 1-hour stopwatch (`≤ ±30 s/hr`), 3-minute quota + post-grant warning re-arm, 7-day fail-open & 100-MiB queue harnesses, reboot/sleep/logoff recovery, and Two-Device Demo.

---

## 4. Requirement-Compliance Matrix (`SPEC.md`)

Status legend: `Verified (Automated)` · `Implemented — Windows x64 Verification Pending` · `Partially Compliant / Defect Found` · `Intentionally Deferred (Optional)`.

| Req ID | Requirement Summary (`SPEC.md`) | Implementation Location(s) | Automated Tests | Manual Acceptance Tests | Current Status | Remaining Gaps / Uncertainties |
| --- | --- | --- | --- | --- | --- | --- |
| **NT1** | Always-visible tray icon & startup notice; stop if icon cannot be shown | `agent/child_tray.py`, `agent/windows_service.py`, `agent/service_runtime.py`, `agent/loopback.py` | `test_agent_service.py`, `test_agent_enforcement.py`, `test_legacy_safety.py` | `docs/windows-acceptance.md` (W1, W4, M7) | **Partially Compliant / Defect Found** | `setup_wizard.py:320` omits `sc.exe failureflag OGKAgentService 0` (`F-P0-01`); `QueuePressure` 503 starves heartbeat (`F-P1-12`); native x64 Explorer/overflow/hidden-icon checks pending (`F-P0-05`). |
| **NT2 & Prohibited 1–4** | Data minimization (metadata only); no content inspection, stealth, or third-party telemetry | `shared/contracts/events.py`, `agent/domain_filter.py`, `browser-extension/pulse.js`, `PRIVACY.md` | `test_contracts.py`, `test_legacy_safety.py`, `browser-extension/tests/worker.test.cjs` | Native x64 packet/log capture (W2) | **Partially Compliant / Defect Found** | Core agent/backend compliant; **HOWEVER** extension origin hijack (`F-P0-04`) allows malicious sites to exfiltrate browsing history; `/events/batch` does not enforce server-side PSL minimization (`F-P2-04`); legacy UDP port 8889 discovery still broadcasts hostname (`F-P2-09`). |
| **NT3** | Child voice (`Xin thêm giờ`, `Con nghĩ trang này bị chặn nhầm`) recorded with parent feedback | `agent/child_tray.py`, `child-app/{index.html,v1.js,request-submit.js}`, `browser-extension/blocked.js`, `backend/app/routers/core.py` | `test_v1_dashboards.py`, `test_agent_service.py`, `frontend-tests/v1.test.cjs` | Live Chrome/Edge + tray appeal flow (W1, W2) | **Partially Compliant / Defect Found** | `blocked.html` appeal link drops `device_id` (`F-P1-14`); `child_tray.py:51` uses parent label `Đã duyệt` instead of child wording `Bố mẹ đã đồng ý` (`F-P1-07`); `QueuePressure` 503 crashes tray on appeal (`F-P1-12`). |
| **NT4** | Explainable blocking (reason + rule author, no silent/fake network errors) | `agent/notice_manager.py`, `agent/app_enforcer.py`, `agent/dns_proxy.py`, `browser-extension/{blocked.js,notices.js}` | `test_agent_enforcement.py`, `test_dns_proxy.py`, `test_companion_ui.py` | Live app/DNS/lock/extension demos (W2, W4) | **Partially Compliant / Defect Found** | Extension popup drops all timestamps and mislabels blocked apps (`F-P1-14`); `policy_eval.js` exposes `NT6`/`DNS-over-HTTPS` jargon (`F-P2-11`); `F-P0-02` breaks app block notice on non-ASCII/special filenames. |
| **NT5** | Two-way transparency: child sees same reports + parent rule-change audit log | `backend/app/services/core_reports.py`, `backend/app/assets/v1-reports.js`, `child-app/`, `agent/child_tray.py` | `test_v1_dashboards.py`, `test_server_core.py`, `frontend-tests/v1.test.cjs` | Parent/child live parity on x64 (W2, W5) | **Partially Compliant / Defect Found** | `child-views.js` shows full daily limit & 85% ring when telemetry is missing (`F-P1-13`); `core_reports.py` ignores `policy.timezone` (`F-P1-06`); `v1_collection_health` returns 403 to `child-view` despite `PRIVACY.md` (`F-P2-14`). |
| **NT6** | Permanent safety exemptions (`tongdai111.vn`, school portals, OS emergency calls) | `agent/domain_filter.py`, `agent/app_enforcer.py`, `shared/contracts/policy.py` | `test_dns_proxy.py`, `test_agent_enforcement.py`, `test_legacy_safety.py` | Native x64 `tongdai111.vn` `NOERROR`+answers & lock test (W2, W3) | **Implemented — Windows x64 Verification Pending** | Open instructor interpretation (`AGENTS.md` #26): native Windows lock preserves OS emergency calls but blocks same-device browser access to `tongdai111.vn`/school sites during lock. |
| **F1.1** | Daily quota (weekday & weekend), 3-min lock test | `agent/time_enforcer.py`, `backend/app/services/core.py` | `test_agent_enforcement.py`, `test_server_core.py` | Native x64 3-min lock & Two-Device Demo (W3, W5) | **Partially Compliant / Defect Found** | `TimeEnforcer._lock` overwritten every tick (`F-P0-03`); companion ignores `+15m` grants (`F-P1-13`); native x64 3-min & two-device tests pending (`F-P0-05`). |
| **F1.2** | Weekly 7×48 30-min schedule, lock ≤5 s outside allowed slots | `shared/contracts/policy.py`, `agent/time_enforcer.py`, `parent-app/policy-editor.js` | `test_agent_enforcement.py`, `test_contracts.py`, `frontend-tests/v1.test.cjs` | Native x64 stopwatch ≤5 s boundary (W3) | **Implemented — Windows x64 Verification Pending** | Pre-lock delay doesn't re-check `schedule_exception` (`F-P2-06`); native x64 stopwatch pending (`F-P0-05`). |
| **F1.3** | Active-only timing (excludes locked & >5 min idle), drift ≤ ±30 s/hr | `agent/time_enforcer.py`, `agent/enforcement_worker.py`, `agent/browser_timing.py` | `test_agent_enforcement.py`, `test_offline_timing.py` | Physical 1-hr stopwatch test on x64 (W3) | **Partially Compliant / Defect Found** | `TimeEnforcer._lock` bug (`F-P0-03`); unsynchronized `_time_loop`/`flush()` (`F-P2-06`); missing `SvcShutdown` drops up to 60s on shutdown (`F-P1-11`); 1-hr stopwatch unexecuted (`F-P0-05`). |
| **F1.4** | Warnings at 10, 5, 1 min; 60 s saving grace period | `agent/time_enforcer.py` | `test_agent_enforcement.py` | Native x64 3-min + `+15m` re-arm (W3) | **Implemented — Windows x64 Verification Pending** | Open instructor confirmation (`AGENTS.md` #24) that final 60 s of quota is the saving grace (not an extra +60 s). Native x64 pending. |
| **F1.5** | Clock rollback protection (-3 h: no quota gain, event recorded) | `agent/time_enforcer.py`, `agent/trusted_clock.py`, `agent/sync_engine.py` | `test_agent_enforcement.py`, `test_offline_timing.py` | `run-windows-block2.ps1 -Stage ClockTamper` (W3) | **Partially Compliant / Defect Found** | Logic verified in pytest, but `run-windows-block2.ps1` does not assert `clock_rollback` event emission (`F-P2-13`), and offline reboot triggers immediate fail-open (`F-P1-16`). |
| **F1.6** | *(Recommended)* App-group time budgets | `shared/contracts/policy.py`, `agent/app_enforcer.py`, `parent-app/policy-editor.js` | `test_agent_enforcement.py`, `test_contracts.py`, `frontend-tests/v1.test.cjs` | Native x64 multi-rename & app-group test (W4) | **Implemented — Windows x64 Verification Pending** | Duplicate app-group rows lack client validation (`F-P1-15`); native x64 verification pending (`F-P0-05`). |
| **F1.7** | *(Optional)* Task reward time bonus | Not implemented | — | — | **Intentionally Deferred (Optional)** | Deferred per `AGENTS.md` line 66 (`F-P3-06`). |
| **F2.1** | App allow/block by name + SHA-256 (renamed `notepad.exe` → `game.exe`) | `agent/app_enforcer.py` | `test_agent_enforcement.py` | `run-windows-block2.ps1 -Stage AppBlock` (W4) | **Partially Compliant / Defect Found** | **P0 bypass + service kill** when renamed binary contains characters outside `ProcessName` regex (`F-P0-02`). Native x64 pending. |
| **F2.2** | Terminate blocked process & show explanation (not silent) | `agent/app_enforcer.py`, `agent/notice_manager.py` | `test_agent_enforcement.py`, `test_companion_ui.py` | Native x64 standard child account (W4) | **Partially Compliant / Defect Found** | Same `F-P0-02` failure before termination; unthrottled `AccessDenied` popup storm on protected processes (`F-P2-07`). |
| **F2.3** | Local DNS proxy `127.0.0.1:53`, subdomain blocking, ≥95% on 50 domains, 0% FP on 20 edu | `agent/dns_proxy.py`, `agent/domain_filter.py`, `agent/dns_settings.py` | `test_dns_proxy.py` (50/50 & 0/20 mocked) | `run-windows-acceptance.ps1 -Stage DNS` (W2) | **Partially Compliant / Defect Found** | Uncaught TCP/UDP socket `OSError` crashes proxy; underscore CNAMEs cause false `SERVFAIL` (`F-P1-10`); unclean uninstall can leave DNS broken (`F-P2-09`); live x64 + Chrome/Edge pending (`F-P0-05`). |
| **F2.4** | 6-category classification (≥200 entries) + age 6–11 defaults; safe test corpus only | `agent/dns_data/{categories.csv,corpus.json,doh.txt}`, `agent/domain_filter.py` | `test_dns_proxy.py` (421 entries; `.example` only for age-inappropriate) | `run-windows-acceptance.ps1 -Stage DNS` (W2) | **Implemented — Windows x64 Verification Pending** | 421 curated entries verified; live x64 DNS resolution pending (`F-P0-05`). |
| **F2.5** | SafeSearch enforcement via DNS (`nslookup` + browser) | `agent/dns_proxy.py`, `shared/contracts/policy.py` | `test_dns_proxy.py` (incl. `AAAA` NODATA) | `nslookup` + Chrome/Edge live browsing (W2) | **Implemented — Windows x64 Verification Pending** | Live Chrome/Edge SafeSearch & DoH policy checks on native x64 pending (`F-P0-05`). |
| **F3.1** | Exact 7-field F3 event schema & 9 event types | `shared/contracts/events.py`, `agent/enforcement_worker.py`, `agent/dns_proxy.py` | `test_contracts.py`, `test_agent_enforcement.py`, `test_dns_proxy.py` | Native x64 live event volume check (W3) | **Partially Compliant / Defect Found** | Schema closed & enforced, but `/events/batch` lacks timestamp/duration bounds and server-side PSL enforcement (`F-P2-04`). |
| **F3.2** | Parent daily/weekly charts, top 10 apps/domains, blocks, requests | `backend/app/services/core_reports.py`, `parent-app/`, `v1-reports.js` | `test_v1_dashboards.py`, `frontend-tests/v1.test.cjs` | Live Chrome/Edge + mobile check (W2) | **Partially Compliant / Defect Found** | Report date filter causes multi-tab 422s (`F-P1-15`); timezone mismatch (`F-P1-06`); requests ordered by UUIDv4 (`F-P2-04`). |
| **F3.3** | Child `'Hôm nay em đã dùng gì'` friendly view | `child-app/`, `agent/child_tray.py` | `test_v1_dashboards.py`, `test_companion_ui.py`, `browser_child_login.test.cjs` | Live Chrome/Edge + Windows tray (W1, W2) | **Partially Compliant / Defect Found** | Hero ring shows full limit when today's telemetry is missing (`F-P1-13`); tray shows parent status wording (`F-P1-07`). |
| **F3.4** | 90-day auto-retention + simultaneous server & agent child deletion | `backend/app/services/{retention.py,lifecycle.py}`, `agent/sync_engine.py`, `agent/local_cache.py` | `test_lifecycle.py` | Two-device online+offline wipe (W5) | **Partially Compliant / Defect Found** | `delete_child()` falsely pre-completes wipe after an earlier manual wipe (`F-P1-02`); agent shutdown race cancels `wipe-ack` (`F-P1-03`); `bootstrap.json` left after wipe (`F-P2-09`). |
| **F3.5** | Accurate `PRIVACY.md` field table (purpose, retention, access) | `PRIVACY.md` | Verified programmatically (`110/110` `v1_*` columns) | Document review | **Verified (Automated)** *(minor doc gaps)* | All `110/110` SQL columns match. Minor gaps: `/kids/`, `/server/binding-info`, UDP 8889, and `v1_collection_health` `child-view` access (`F-P2-14`). |
| **F4.1** | `1 parent : n children : m devices` + 8-char 10-min enrollment | `backend/app/core_models.py`, `services/core.py`, `agent/enroll.py` | `test_server_core.py`, `test_agent_provisioning.py` | Two-Device Demo (W5) | **Partially Compliant / Defect Found** | Revoked device can be un-revoked via pre-revocation pairing code (`F-P1-01`); `allow_domain`/`allow_app` can target wrong device (`F-P2-10`). |
| **F4.2** | Policy effective ≤60 s; urgent commands ≤5 s via WebSocket | `backend/app/services/commands.py`, `routers/core.py`, `agent/sync_engine.py` | `test_agent_service.py`, `test_server_core.py` | Native x64 stopwatch measurements (W3, W5) | **Partially Compliant / Defect Found** | WSS push & 45s fallback exist, but `BEGIN IMMEDIATE` contention (`F-P1-04`) and 1s WSS loop without token refresh (`F-P2-06`) threaten SLA under load; `manual_lock` 3s delay leaves <2s margin (`F-P3-02`); x64 stopwatch pending. |
| **F4.3** | Versioned, integrity-verified policies (tamper & rollback rejected) | `shared/contracts/policy.py`, `backend/app/crypto.py`, `agent/sync_engine.py` | `test_contracts.py`, `test_trust_rotation.py`, `test_server_core.py` | Live rotation on x64 (W1) | **Verified (Automated)** *(rotation bug)* | Core Ed25519 verification solid; signing-key rotation breaks `dashboard.review()` (`F-P2-05`). |
| **F4.4** | Complete audit log (who, when, IP, old/new) visible to child | `backend/app/services/{core.py,lifecycle.py}`, `routers/core.py`, `v1-reports.js` | `test_server_core.py`, `test_lifecycle.py` | Live parent/child audit parity (W2) | **Verified (Automated)** *(minor gaps)* | Core mutations + zero-PII `data_deleted` audited; refresh-reuse revocation & CLI admin/childless resets not audited (`F-P2-03`). |
| **F4.5** | Offline caching, idempotent batch sync, documented fail-open expiry | `agent/local_cache.py`, `agent/sync_engine.py`, `agent/trusted_clock.py` | `test_offline_timing.py`, `test_agent_service.py` | Native x64 7-day, 100-MiB, Two-Device Demo (W4, W5) | **Partially Compliant / Defect Found** | Offline reboot immediately fails open (`F-P1-16`); `conflict` receipt head-of-line blocks outbox (`F-P1-12`); `refresh_pending` crashes service offline (`F-P1-11`); x64 harnesses pending (`F-P0-05`). |
| **F5.1** | Argon2id (≥10 chars), 5-fail/15 m lock, IP rate limit; *(optional TOTP)* | `backend/app/services/{core_auth.py,children.py}`, `routers/core.py` | `test_server_core.py`, `test_pin_extension.py` | Live browser lockout check | **Partially Compliant / Defect Found** | Argon2id/lockout strong, but unthrottled `child-view` username oracle (`F-P2-03`) and `BEGIN IMMEDIATE` held during Argon2id (`F-P1-04`). Optional TOTP deferred (`F-P3-06`). |
| **F5.2** | 12 h sessions, `HttpOnly`/`Secure`/`SameSite=Lax`, server logout, CSRF | `backend/app/services/core_auth.py`, `routers/core.py`, `v1-api.js` | `test_server_core.py`, `test_v1_dashboards.py`, `browser_child_login.test.cjs` | Chrome + Edge on x64 (W2) | **Partially Compliant / Defect Found** | Server enforcement strong; expired session `logout()` traps users in UI and `v1-auth.html` logout 403s before re-auth (`F-P1-15`); missing CSP/X-Frame-Options (`F-P2-02`). |
| **F5.3** | TLS 1.2+ & agent certificate/SPKI pinning | `backend/serve.py`, `agent/secure_transport.py`, `agent/trust.py` | `test_trust_rotation.py`, `test_agent_provisioning.py`, `test_agent_service.py` | CA trust + rotation on x64 (W1) | **Verified (Automated)** *(x64 pending)* | TLS 1.1 rejected & pre-credential SPKI pin verified; `setup_server.py` DHCP IP change causes SAN mismatch (`F-P1-09`). |
| **F5.4** | 15 m access + rotating refresh token, device-bound, revocation | `backend/app/services/core_auth.py`, `routers/core.py` | `test_server_core.py` | Token rotation across reconnect (W3) | **Partially Compliant / Defect Found** | Revoked device un-revokable via pre-revocation pairing code (`F-P1-01`); unbounded `v1_device_tokens` growth (`F-P1-05`). |
| **F5.5** | AES-GCM for sensitive fields; env/DPAPI keys; hashed secrets | `backend/app/crypto.py`, `agent/local_cache.py`, `agent/platform_adapters.py` | `test_server_core.py`, `test_agent_service.py` | Native x64 `LocalSystem` DPAPI check (W1) | **Implemented — Windows x64 Verification Pending** | Verified on macOS + ARM64 VM; native x64 DPAPI & ACL inheritance pending (`F-P0-05`). |
| **F5.6** | 3 roles (`parent`, `child-view`, `admin`) + query-level IDOR checks | `backend/app/services/core_auth.py`, `routers/core.py` | `test_server_core.py`, `test_v1_dashboards.py`, `test_lifecycle.py` | API/role review | **Verified (Automated)** | Query-level ownership enforced; add explicit cross-parent tests on `/devices/{id}/pairing` & `DELETE /devices/{id}` (`F-P2-14`). |
| **F5.7** | Child account non-Admin; agent config/install ACLs SYSTEM+Admin only | `packaging/install-windows.ps1`, `agent/platform_adapters.py`, `agent/setup_wizard.py` | `test_guided_onboarding.py` | `run-windows-block2.ps1 -Stage Acls` (W1) | **Partially Compliant / Defect Found (P0)** | **`/kids/` + `OGK-Agent.exe setup` installs `LocalSystem` service from user-writable folder without NTFS ACLs (`F-P0-01`)!** |
| **F5.8** | No covert/stealth mode; stop if icon cannot be shown; legal-use docs | `agent/service_runtime.py`, `agent/windows_service.py`, `docs/lifecycle-and-release.md` | `test_agent_enforcement.py`, `test_agent_service.py`, `test_legacy_safety.py` | Native x64 M7 visibility stop (W4) | **Implemented — Windows x64 Verification Pending** | Retired anti-tamper stubs verified; `setup_wizard.py` must add `sc.exe failureflag OGKAgentService 0` (`F-P0-01`). |
| **SPEC §2.2** | Dashboard framework note (Jinja2+HTMX or light React; mobile usable) | `parent-app/`, `child-app/`, `backend/app/assets/v1.css` | `browser_child_login.test.cjs` (`375–1920 px`, `0 px` overflow) | Mobile + desktop browser check | **Open Interpretation** | Vanilla ES-module HTML/JS (`AGENTS.md` #3); assessor confirmation remains open. |
| **Appendix** | 60-domain test corpus (20 edu, 10 ent, 8 social, 7 game, 5 DoH, 10 safe sim) | `agent/dns_data/{corpus.json,generate_corpus.py,categories.csv}` | `test_dns_proxy.py` | `run-windows-acceptance.ps1 -Stage DNS` (W2) | **Implemented — Windows x64 Verification Pending** | Exact counts & safe real public domains verified; live x64 DNS execution pending (`F-P0-05`). |

---

## 5. Confirmed Defects

All findings below are **Confirmed** by direct source inspection and/or live execution. Related defects have been consolidated to avoid duplication.

---

### P0 — Critical (Security, Data Loss, or Mandatory Requirement Failure)

#### `F-P0-01` — `/kids/` + `OGK-Agent.exe setup` Installs `LocalSystem` Service From a User-Writable Directory (Local Privilege Escalation & SPEC F5 Violation)
- **Severity:** `P0` · **Status:** Confirmed
- **Component & Locations:**
  - `packaging/build-windows.ps1:16`
  - `backend/app/kids_app.py:118-124`
  - `agent/setup_wizard.py:208-209, 312-328, 378-395, 509-535`
  - `agent/enroll.py:202`
- **Description:** The newly introduced 2-step LAN setup flow (`/kids/`) packages only `dist/OGK-Agent` into `OGK-Agent-Windows.zip` (omitting `install-windows.ps1` and `CaiDat_MayCon.bat`) and instructs parents to unzip it (typically into `Downloads\`) and run `OGK-Agent.exe setup` as Administrator. `setup_wizard.py` registers `OGKAgentService` (`LocalSystem`) directly pointing to `sys.executable` inside that user-writable directory, applies no NTFS ACLs to the install directory or extracted `public-trust/`, omits `sc.exe failureflag OGKAgentService 0`, passes broken quote escaping in `sc.exe failure`, and writes transient USB/`Downloads` paths into `service.json`'s `ca_file`.
- **Concrete Evidence:**
  - `kids_app.py:121`: `"Chạy OGK-Agent.exe setup bằng quyền Quản trị viên"` — never copies to `C:\Program Files\OGK-Agent`.
  - `setup_wizard.py:381-385`: `target_exe = service_exe or (Path(sys.executable) if getattr(sys, 'frozen', False) else None)` → `install_and_start_windows_service(target_exe)` runs `[exe, '--startup', 'auto', 'install']`.
  - `setup_wizard.py:324`: passes `'restart/5000/restart/15000/""/0'` in a `subprocess.run` list (`list2cmdline` escapes `""` to `\"\"`, breaking `sc.exe`), and omits `sc.exe failureflag OGKAgentService 0` (unlike `install-windows.ps1:135`).
  - `setup_wizard.py:529`: creates `target_data_dir / 'public-trust'` without calling `WindowsProtectedFiles`, and `enroll.py:202` writes `'ca_file': str(ca_resolved)` verbatim from whatever folder/USB was selected.
- **Impact:** Any unprivileged child user with write access to `Downloads\` can replace `OGK-Agent.exe` or `_internal\*.pyd` and execute arbitrary code as `NT AUTHORITY\SYSTEM`, violating SPEC F5. Unplugging a USB drive or cleaning `Downloads\` breaks `ca_file` on future restarts.
- **Recommended Remediation:**
  1. Include `install-windows.ps1` and `CaiDat_MayCon.bat` inside `OGK-Agent-Windows.zip` (or have `setup_wizard.py` refuse to install a `LocalSystem` service from outside `C:\Program Files\OGK-Agent` unless it first copies the bundle there and applies `SYSTEM`/`Administrators` Full Control + `Users` Read/Execute NTFS ACLs).
  2. Always copy `cert.pem` into `%ProgramData%\OGK-Agent\trust\ca.pem` (under `WindowsProtectedFiles` ACLs) before writing `service.json`.
  3. Fix `sc.exe failure` actions string (`restart/5000/restart/15000//0`) and run `sc.exe failureflag OGKAgentService 0` with `check=True`.
- **Complexity:** Medium (0.5 day)
- **Relevant Regression Tests:** New tests in `backend/tests/test_binding_flow.py` and `test_guided_onboarding.py` asserting refusal/relocation when `service_exe` is user-writable, `ca_file` staged inside `data_dir`, and `sc.exe` command arguments.

#### `F-P0-02` — Unprivileged Child Can Bypass SHA-256 App Blocking and Permanently Kill `OGKAgentService` via `.exe` Filename Characters
- **Severity:** `P0` · **Status:** Confirmed
- **Component & Locations:**
  - `agent/app_enforcer.py:310-335`
  - `agent/loopback.py:101-104`
  - `agent/enforcement_worker.py:67-70, 238-239, 262-265`
  - `shared/contracts/base.py:43-46`
  - `agent/windows_service.py:63-65`
- **Description:** `shared/contracts/base.py:43-46` restricts `ProcessName` to `r"[A-Za-z0-9_][A-Za-z0-9_. +()-]{0,122}\.exe"`. Windows allows many valid filename characters outside this regex (`#`, `!`, `@`, `$`, `&`, `[`, `]`, `~`, leading `.`/`-`, Vietnamese/Unicode letters, or >127-char names). When a child renames a SHA-256-blocked executable to `#game.exe` or `tròchơi.exe`, `AppEnforcer.scan()` matches by SHA-256, calls `notice(decision)` *before* `process.terminate()`, and `CompanionBridge.send()` raises an uncaught `pydantic.ValidationError` (and `blocked(name)` → `ActivityEvent` raises the same error). `AppEnforcer.scan()` only catches `(psutil.NoSuchProcess, psutil.AccessDenied, OSError)`. The unhandled `ValidationError` cancels `EnforcementWorker`, exits `AgentService.run()` (restoring unfiltered DNS), and `SvcDoRun()` catches `Exception` and returns cleanly without SCM restart.
- **Concrete Evidence:** Verified directly in `agent/app_enforcer.py:320-335`: line 327 calls `notice(decision)` before line 328 `process.terminate()`; `except` clauses at lines 330-332 omit `ValueError`/`ValidationError`. Contrast `agent/child_tray.py:776-778`, which explicitly catches `ValueError` for `ProcessName`.
- **Impact:** Complete bypass of F2.1 app blocking **plus** permanent termination of all time, schedule, app, and DNS enforcement by an unprivileged child user.
- **Recommended Remediation:**
  1. When a rule matches by enrolled SHA-256 (`rule.sha256`), use the enrolled canonical `rule.process_name` (guaranteed valid `ProcessName`) as the `BlockExplanation`/`ActivityEvent` subject when the observed basename fails `ProcessName` validation (falling back to a sanitized safe basename or `"unknown-app.exe"`).
  2. Never let a notice/event validation error prevent `process.terminate()` or crash `_app_loop()`; validate/sanitize before calling `notice()`/`blocked()`, and handle non-visibility `ValueError` safely with a diagnostic log.
- **Complexity:** Small (0.25 day)
- **Relevant Regression Tests:** Add regression in `backend/tests/test_agent_enforcement.py` renaming a SHA-256-blocked binary to `#game.exe` and `tròchơi.exe`, asserting termination succeeds, a valid notice + `blocked_app` event are emitted, and the worker keeps running.

#### `F-P0-03` — `TimeEnforcer` Overwrites Its Held `RLock` on Every Tick + Unlocked Cross-Thread Mutations in `SyncEngine`
- **Severity:** `P0` · **Status:** Confirmed
- **Component & Locations:**
  - `agent/time_enforcer.py:88, 108, 115-120, 200` (introduced in `d7b2d71`)
  - `agent/sync_engine.py:150, 357-371`
- **Description:** `TimeEnforcer.tick()` acquires `self._lock` (line 115) and calls `_tick_locked()`. At line 200 inside `_tick_locked()`, the code executes `self._lock = threading.RLock()` while still holding the original lock, replacing the lock object on every single tick! Simultaneously, `SyncEngine.cycle()` mutates `self.counter.state.used_seconds`, `period`, `warned`, and `reset_state` on the asyncio thread without acquiring `self.counter._lock`, and `SyncEngine.accept_policy()` swaps `self.counter.policy` unlocked while `_tick_locked()` reads `self.policy` across multiple lines in the worker thread.
- **Concrete Evidence:** Direct read of `agent/time_enforcer.py:114-118, 198-200`:
  ```python
  def tick(self, *, monotonic, wall_time, observation):
      with self._lock:
          ...
          return self._tick_locked(...)
  ...
  # inside _tick_locked():
  self._mono, self._observation = monotonic, observation
  self._lock = threading.RLock()
  ```
- **Impact:** Complete loss of mutual exclusion on the core screen-time state machine, risking corrupted `used_seconds`, lost midnight rollovers, or mixed old/new policy evaluation during online sync.
- **Recommended Remediation:**
  1. Remove `self._lock = threading.RLock()` from `agent/time_enforcer.py:200`.
  2. Add thread-safe methods on `TimeEnforcer` (e.g., `update_policy(policy)`, `apply_server_reconciliation(...)`) that mutate `self.policy` and `self.state` under `with self._lock:`, and call them from `SyncEngine`.
- **Complexity:** Small (0.25 day)
- **Relevant Regression Tests:** Multi-threaded stress test in `backend/tests/test_agent_enforcement.py` verifying `id(enforcer._lock)` never changes across ticks and concurrent `tick()`/`reconcile_time()`/`update_policy()` never corrupt `CounterState`.

#### `F-P0-04` — Arbitrary Website Can Hijack Browser Extension Origin, Disable Browser Blocking, and Exfiltrate Browsing History
- **Severity:** `P0` · **Status:** Confirmed
- **Component & Locations:**
  - `browser-extension/manifest.json:28-31, 36-44`
  - `browser-extension/connect.js:35-50`
  - `browser-extension/worker.js:671-716`
- **Description:** `manifest.json` injects `connect.js` into every `http://*/child/*` and `https://*/child/*` page and grants `host_permissions: ["http://*/*", "https://*/*"]`. `connect.js` checks only an attacker-controlled DOM attribute (`data-mmt-dashboard="child"`) and sends `mmt-web-connect` with `origin: location.origin`. In `worker.js:671-696`, v1 `connect()` checks only `page.protocol === "https:"`, pathname in `["/child/", "/child/index.html", "/child/v1.html"]`, and a 43-char token regex — **never** verifying `message.origin` against a parent-pinned server origin or existing `v1Status.last_origin`. Worse, on a fresh install before first v1 connect, `worker.js:698-715` still accepts legacy `http://*/child/` pages!
- **Concrete Evidence:** Verified directly in `browser-extension/worker.js:673-715`: line 674 validates only `page.protocol !== "https:" || page.origin !== message.origin`, then line 687 calls `backendRequest(tracking, "/api/v1/extension/status")` against the attacker's origin and line 691 calls `clearOwnedRulesAndLegacyRuleset()`.
- **Impact:** Any visited malicious URL at `https://attacker.tld/child/` (or `http://attacker.tld/child/` pre-v1) can silently hijack the extension, wipe all extension DNR rules, point blocked-page links to `attacker.tld`, and receive every visited hostname every 4 seconds — directly violating SPEC Prohibited #3 (no third-party telemetry) and F2 web filtering.
- **Recommended Remediation:**
  1. Remove the legacy HTTP connect branch (`worker.js:698-715`) completely (v1 is HTTPS-only).
  2. Restrict `connect()` to either (a) a parent-provisioned/pinned origin (e.g., via Chrome/Edge Managed Storage policy written by `install-windows.ps1`/`setup_wizard.py`, or explicit user-confirmed origin lock stored in `chrome.storage.local` that cannot be silently overwritten by a different origin without explicit disconnect/re-pair), **and** (b) restrict `connect()` to RFC 1918 / loopback / explicitly configured household LAN origins rather than arbitrary public internet domains.
  3. Require a user gesture or explicit origin confirmation in the extension popup on first bind.
- **Complexity:** Medium (0.5–1 day)
- **Relevant Regression Tests:** Add hijack-resistance tests in `browser-extension/tests/v1.test.cjs` verifying that a non-pinned / public-origin `https://evil.example/child/` and any `http://` page are rejected without modifying `tracking` or DNR rules.

#### `F-P0-05` — Native Windows 10/11 x64 (`AMD64`), Chrome, 1-Hour Stopwatch, and Two-Device Release Gates Remain Unverified
- **Severity:** `P0` · **Status:** Confirmed
- **Component & Locations:** `docs/windows-acceptance.md:45-290, 484-510`, `PROGRESS.md:77-87`
- **Description:** All physical Windows testing to date occurred on a single Windows 11 Home **ARM64** VM in UTM using Edge only. Every native Windows 10/11 **x64 (`AMD64`)** checklist item remains unchecked (`[ ]`): native x64 PyInstaller build, guided install/upgrade/uninstall, `LocalSystem` DPAPI/ACL isolation, Chrome + Edge Secure DNS & SafeSearch, real public `education_20` `NOERROR`+answers, 1-hour stopwatch accuracy (`≤ ±30 s/hr`), 7-day fail-open & 100-MiB queue harnesses, and the Two-Device Manual Demo.
- **Impact:** Release acceptance criteria in `SPEC.md` (Platform: Windows 10/11 x64, F1–F5) and `AGENTS.md` (#35, Milestones 3–14) cannot be honestly signed off without native x64 evidence.
- **Recommended Remediation:** Execute the complete native Windows 10/11 x64 acceptance runbook (Section 9 below) *after* landing fixes for `F-P0-01`–`F-P0-04` and P1 defects.
- **Complexity:** Large (1.0–1.5 days execution & evidence capture)
- **Relevant Regression Tests:** Recorded native `AMD64` pass logs and timestamps in `docs/windows-acceptance.md`.

---

### P1 — High (Significant Correctness, Reliability, or Integration Problems)

#### `F-P1-01` — Revoked Device Can Be Un-Revoked via a Pre-Revocation Pairing Code
- **Severity:** `P1` · **Status:** Confirmed
- **Component & Locations:** `backend/app/routers/core.py:291-303`, `backend/app/services/core.py:40-60`
- **Description:** `DELETE /api/v1/devices/{device_id}` (`revoke()`) sets `device.revoked = 1` and deletes `DeviceToken`, `ChildPIN`, and child sessions, but **never deletes `v1_pairings` rows for `device.id`**. Calling `POST /api/v1/enroll` with a still-unexpired pre-revocation re-pair code executes `device.fingerprint, device.revoked = data.fingerprint, 0` (`services/core.py:52`), silently un-revoking the device and minting fresh access/refresh tokens.
- **Concrete Evidence:** Verified directly in `backend/app/routers/core.py:294-298` (missing `db.query(m.Pairing).filter_by(device_id=device.id).delete()`, present in `repair()` at line 313) and `backend/app/services/core.py:52`.
- **Impact:** Violates F5.4 device revocation guarantees if a device is revoked within 10 minutes of issuing a pairing code.
- **Recommended Remediation:** Delete all `m.Pairing` rows for `device.id` inside `revoke()`, and in `pair()` reject enrollment if `device.revoked` was set after the pairing row was created (or record `re_pair` intent explicitly).
- **Complexity:** Small (1 hour)
- **Relevant Regression Tests:** Add test in `backend/tests/test_server_core.py` creating a re-pair code, revoking the device, and asserting `POST /api/v1/enroll` returns `401`.

#### `F-P1-02` — `lifecycle.delete_child()` Falsely Marks New Profile-Deletion Wipes as Already `applied` After Any Earlier Manual Wipe
- **Severity:** `P1` · **Status:** Confirmed
- **Component & Locations:** `backend/app/services/lifecycle.py:38-50, 104-116`
- **Description:** When deleting a child profile, `delete_child()` iterates all historical `PendingCommand` rows with `wipe_digest IS NOT NULL` for each device. If the device ever executed and acknowledged an earlier manual `wipe_local_data` command (`previous.status == 'applied'`), line 44–49 copies that old `acknowledgement` onto the brand-new `DeletionWipe` row with `completed_at = auth.now()` and `pending_count += 0`.
- **Concrete Evidence:** Verified directly in `backend/app/services/lifecycle.py:44-50`:
  ```python
  if previous.status == 'applied' and previous.acknowledgement:
      completed_ack = previous.acknowledgement
  ```
  When the device later retrieves the new wipe command and sends its receipt, `acknowledge()` line 111 rejects it with `409 Conflicting wipe receipt`.
- **Impact:** Violates F3.4 simultaneous server + agent deletion: parent portal falsely displays `"Đã xóa"` while un-wiped child data remains on the device.
- **Recommended Remediation:** Only carry forward *in-flight* (`previous.status == 'pending'`) wipe tickets into `prior_receipts`, and never pre-complete a new profile-deletion `DeletionWipe` from a pre-existing historical `applied` command.
- **Complexity:** Small (1–2 hours)
- **Relevant Regression Tests:** Add test in `backend/tests/test_lifecycle.py` executing a manual `wipe_local_data`, re-pairing/re-populating activity, deleting the child profile, and verifying `pending_wipes == 1` and new wipe ACK returns `200`.

#### `F-P1-03` — `wipe_local_data` Shutdown Race Cancels In-Flight `POST commands/wipe-ack`
- **Severity:** `P1` · **Status:** Confirmed
- **Component & Locations:** `agent/sync_engine.py:225-234, 461-470`, `agent/service_runtime.py:136-139, 277, 355, 369-371`
- **Description:** On `wipe_local_data`, `AgentService.on_command()` immediately sets `self.stopping = True` and calls `self.bridge.stop()` *before* `SyncEngine` sends `POST commands/wipe-ack`. While `POST commands/wipe-ack` is suspended on network I/O, `supervise()`/`components()` exits and `AgentService.run()` (`FIRST_COMPLETED`) cancels the task sending `wipe-ack` and closes `self.transport`. Because the service exits cleanly (`failureflag 0`), the wipe acknowledgement is never delivered until manual restart.
- **Concrete Evidence:** Verified in `agent/service_runtime.py:136-139` (`on_command` stops bridge and sets `self.stopping = True`) called inside `CommandProcessor.apply()` *before* `sync_engine.py:466` `await self.transport.request('POST', 'commands/wipe-ack', ...)`.
- **Impact:** Parent deletion tracker stays stuck at `"Đang chờ thiết bị xóa"` even when the device was online and wiped cleanly.
- **Recommended Remediation:** Send (with bounded timeout/retry) `POST commands/wipe-ack` *before* triggering `self.stopping = True` / service teardown (while still stopping enforcement immediately upon wipe).
- **Complexity:** Small (0.25 day)
- **Relevant Regression Tests:** Async race test in `backend/tests/test_lifecycle.py` / `test_agent_service.py` with a 1s delayed `commands/wipe-ack` server response asserting the receipt completes before `AgentService.run()` exits.

#### `F-P1-04` — Global SQLite `BEGIN IMMEDIATE` Write Lock Held Across Argon2id, Multi-MB ZIP Hashing, Per-Pulse `doh.txt` Disk Reads, and 17+ Read-Only GET Endpoints
- **Severity:** `P1` · **Status:** Confirmed
- **Component & Locations:**
  - `backend/app/services/core_auth.py:11, 30-60, 99-110, 139-140, 189-196`
  - `backend/app/services/children.py:137, 167`
  - `backend/app/routers/core.py:65-78, 138, 242, 259, 433` (and 17+ `GET` routes)
  - `backend/app/services/extension_policy.py:58-197`
- **Description:** `Depends(auth.transaction)` issues `BEGIN IMMEDIATE`, acquiring SQLite's single global write lock for the entire request lifecycle. That write lock is currently held during:
  1. Argon2id password/PIN hashing & verification (`64 MiB, t=3, p=2`, ~50–200 ms) on `POST /auth/login`, `POST /auth/child-login`, and `PUT /devices/{id}/child-pin`.
  2. Reading TLS certs and SHA-256 hashing `OGK-Agent-Windows.zip` (tens of MB) in `GET /server/binding-info`.
  3. Querying today's `v1_activity`, re-reading `doh.txt` from disk, and hashing the 200+ domain policy on every 4-second `POST /extension/pulse`.
  4. 17+ read-only `GET` endpoints including high-frequency `GET /agent/browser-domain`, `GET /extension/{status,policy,notices}`, `GET /children/{id}/devices`, `GET /devices/{id}/commands`, and `GET /deletions` (polled every 3s by the parent UI).
- **Impact:** Severe SQLite lock contention (`database is locked`), degraded urgent-command latency (threatening F4.2 ≤5 s SLA), and trivial unauthenticated LAN DoS via concurrent login attempts.
- **Recommended Remediation:**
  1. Perform Argon2id verification/hashing outside the write transaction (read account under snapshot → run Argon2id → short `BEGIN IMMEDIATE` to record failure/session).
  2. Switch all read-only `GET` routes (including `GET /server/binding-info`) to `read_transaction` (`BEGIN` WAL snapshot) and cache `OGK-Agent-Windows.zip` SHA-256 by `(mtime_ns, size)`.
  3. Cache `doh.txt` in `DomainFilter` and avoid rebuilding the entire extension policy snapshot on every 4s pulse when policy version and daily usage are unchanged.
- **Complexity:** Medium (0.5–1 day)
- **Relevant Regression Tests:** Concurrency test in `backend/tests/test_server_core.py` verifying `GET` endpoints and `POST /auth/login` do not block concurrent `commands.create()` / `heartbeat()`.

#### `F-P1-05` — Unbounded `v1_device_tokens` Growth Bloats Token Rotation and `v1_deletion_wipes.delivery_digests`
- **Severity:** `P1` · **Status:** Confirmed
- **Component & Locations:** `backend/app/services/core_auth.py:147-172`, `backend/app/services/retention.py:13-40`, `backend/app/services/lifecycle.py:35, 48, 91-92`
- **Description:** Every 15-minute access token refresh inserts 2 rows (`access` + `refresh`) into `v1_device_tokens` (~192 rows/day ≈ 70,080 rows/year/device). `retention.py` never prunes expired `access` tokens or long-expired `refresh` tokens. `rotate()` repeatedly `UPDATE`s all historical `access` rows in a family, and `delete_child()` serializes *every* historical digest into `v1_deletion_wipes.delivery_digests`, which `authorize_wipe()` linearly parses and runs `compare_digest` over.
- **Impact:** Progressive database bloat, slower token refreshes, and multi-MB wipe-tombstone rows after months of operation.
- **Recommended Remediation:** Prune expired `kind='access'` tokens (and expired `refresh` tokens past e.g. 30–90 days) in `retention.py`, and restrict `delivery_digests` to active/unexpired tokens plus the most recent retired family token(s).
- **Complexity:** Small (0.25 day)
- **Relevant Regression Tests:** Add token-pruning and bounded `delivery_digests` assertions in `backend/tests/test_lifecycle.py`.

#### `F-P1-06` — `core_reports.py` Uses Static `v1_households.timezone` Instead of Active `policy.timezone` / `QuotaPeriodState`
- **Severity:** `P1` · **Status:** Confirmed
- **Component & Locations:** `backend/app/services/core_reports.py:77-84, 176-182`, `backend/app/services/core.py:92-93, 134-148`
- **Description:** `v1_households.timezone` is initialized at `seed()` (`Asia/Ho_Chi_Minh`) and has no update path anywhere in the codebase. Meanwhile, `heartbeat`, `commands`, `agent_status`, and `extension_policy` all compute quota periods using `policy.timezone` and `QuotaPeriodState`. If a parent publishes a policy with a different timezone, `core_reports.py` buckets events into wrong days and derives a mismatched `today_period` UUID, missing today's `HeartbeatUsage` and `QuotaGrant`s in `today_quota`.
- **Impact:** Inconsistent remaining-time/report totals between enforcement (`heartbeat`) and parent/child dashboards whenever `policy.timezone != 'Asia/Ho_Chi_Minh'`.
- **Recommended Remediation:** Synchronize `Household.timezone` (or derive the child's active timezone and `QuotaPeriodState` consistently across all devices of that child) and have `core_reports.py` read `today_period` from `QuotaPeriodState`.
- **Complexity:** Small (0.25 day)
- **Relevant Regression Tests:** Add non-default timezone report/quota parity test in `backend/tests/test_v1_dashboards.py`.

#### `F-P1-07` — Broken Automated Test on `HEAD` (`test_legacy_safety.py`) & Parent Wording Leak in Child Tray Companion
- **Severity:** `P1` · **Status:** Confirmed (reproduced live)
- **Component & Locations:**
  - `backend/tests/test_legacy_safety.py:213, 226, 229`
  - `agent/child_tray.py:44, 51, 117`
  - `agent/design_tokens.py:174-185`
- **Description:** Running `pytest` on `HEAD` (`d927092`) fails `test_tray_companion_formatters_hide_raw_json_and_explain_blocks_in_vietnamese` on 3 assertions:
  1. `child_tray.py:117` outputs Unicode arrow `v1 → v2` while `test_legacy_safety.py:213` asserts `v1 -> v2`.
  2. `child_tray.py:44` maps `blocked_domain` to `'Chặn trang web'` while `test_legacy_safety.py:226` asserts `'Bị chặn tên miền'`.
  3. **Real child-UX defect (`child_tray.py:51`):** `_REQUEST_STATUSES = dict(_TERMS['requests']['statuses'])` uses parent administrative wording (`'Đã duyệt'`) instead of `_TERMS['requests']['childStatuses']` (`'Bố mẹ đã đồng ý'`, defined in `design-system/terminology.json`).
- **Concrete Evidence:** Live pytest failure output: `AssertionError: assert 'v1 -> v2' in '[09:00 22/12/2026] Cập nhật quy tắc sử dụng\nNgười thực hiện: Phụ huynh\nChi tiết: Chính sách v1 → v2 ...'`.
- **Impact:** Automated test suite is red on `HEAD`; child desktop companion shows parent-facing request status copy instead of child-friendly copy (NT3/DESIGN.md).
- **Recommended Remediation:** Update `agent/child_tray.py:51` to use `_TERMS['requests']['childStatuses']`, and reconcile `test_legacy_safety.py:213, 226` with canonical `design-system/terminology.json` wording (consistent with `test_companion_ui.py:156`).
- **Complexity:** Small (<1 hour)
- **Relevant Regression Tests:** `backend/tests/test_legacy_safety.py` and `backend/tests/test_companion_ui.py`.

#### `F-P1-08` — `packaging/CaiDat_MayCon.bat` Fails After UAC Elevation (CWD Reset) and Double-Launches Setup Wizard
- **Severity:** `P1` · **Status:** Confirmed
- **Component & Locations:** `packaging/CaiDat_MayCon.bat:17-22, 68, 76-91, 101`, `packaging/install-windows.ps1:223, 276-284`
- **Description:** When a parent double-clicks `CaiDat_MayCon.bat`, UAC elevation (`Start-Process -Verb RunAs`) starts the elevated `cmd.exe` with `CWD = C:\Windows\System32`. The script never runs `cd /d "%REPO_ROOT%"` and invokes `install-windows.ps1` without `-Source "%REPO_ROOT%\dist\OGK-Agent"`. Because `install-windows.ps1:223` resolves relative `$Source = 'dist\OGK-Agent'` against CWD, it immediately fails (`C:\Windows\System32\dist\OGK-Agent\OGK-Agent.exe not found`). Additionally, line 68 invokes `install-windows.ps1 -Mode Install` without `-SkipWizard` (which runs `OGK-Agent.exe setup`), and lines 76–91 immediately prompt to run `OGK-Agent.exe setup` a second time (which fails against already-written `service.json`).
- **Impact:** Primary double-click Windows parent installer fails out of the box.
- **Recommended Remediation:** Add `cd /d "%REPO_ROOT%"`, pass `-Source "%REPO_ROOT%\dist\OGK-Agent"` (and resolve relative `$Source` against `$repoRoot` in `install-windows.ps1`, matching `update-windows.ps1`), and pass `-SkipWizard` on line 68 (or remove the duplicate lines 76–91 prompt).
- **Complexity:** Small (1 hour)
- **Relevant Regression Tests:** Add script assertions in `backend/tests/test_guided_onboarding.py` and test double-click UAC elevation on native Windows x64.

#### `F-P1-09` — `setup_server.py --launch` and `KhoiDong_ChaMe.{bat,sh}` Clash with `backend/serve.py`'s Unconditional Legacy Password Prompt (Plus DHCP IP SAN Drift)
- **Severity:** `P1` · **Status:** Confirmed
- **Component & Locations:** `backend/serve.py:43-47`, `backend/scripts/setup_server.py:229-290, 356-365`, `KhoiDong_ChaMe.bat:84-105`, `KhoiDong_ChaMe.sh:97-117`
- **Description:**
  1. `backend/serve.py:43-47` unconditionally calls `getpass.getpass('Parent password (minimum ten characters): ')` whenever `MMT_PARENT_PASSWORD` is unset — even when the database is already v1-provisioned (where `MMT_PARENT_PASSWORD` is unused). Because `setup_server.py` never sets `MMT_PARENT_PASSWORD`, `setup_server.py --launch` prompts for the parent password **twice** on first run and prompts again on every subsequent start. When `MMT_TLS_CERT`/`MMT_TLS_KEY` are set manually without `MMT_PARENT_PASSWORD`, `KhoiDong_ChaMe.bat` times out after 10s waiting for port 8008, and `KhoiDong_ChaMe.sh` backgrounds `backend.serve &`, causing `SIGTTIN`/`EOFError`.
  2. On restart after a LAN DHCP IP change, `setup_server.py:264-290` reuses the old `tls/cert.pem` (whose SANs contain only the old IP) while silently writing the new IP to `VERIFICATION.txt`, causing TLS hostname verification failures on child devices.
- **Impact:** Breaks one-click/unattended household server startup and causes silent TLS SAN mismatches when the parent laptop changes LAN IP.
- **Recommended Remediation:** Only prompt for `MMT_PARENT_PASSWORD` in `backend/serve.py` when `not core_provisioned()`, and have `setup_server.py` check whether current LAN IPs are present in existing `cert.pem` SANs (printing a clear warning + `--regenerate-tls` guidance when mismatched).
- **Complexity:** Small (0.25 day)
- **Relevant Regression Tests:** Add non-interactive `setup_server.py` / `backend.serve` startup tests (with closed stdin) and DHCP IP SAN mismatch detection tests in `backend/tests/test_guided_onboarding.py`.

#### `F-P1-10` — `DNSProxy` Uncaught TCP/UDP Socket `OSError` Crashes Service & Legitimate Underscore CNAME Targets Trigger False `SERVFAIL`/Faults
- **Severity:** `P1` · **Status:** Confirmed
- **Component & Locations:** `agent/dns_proxy.py:376-392, 416-457, 690-692`, `agent/domain_filter.py:15-28`
- **Description:**
  1. `_connection()` (`dns_proxy.py:455-457`) calls `await writer.wait_closed()` in `finally:` without catching `OSError`/`ConnectionResetError` (common on Windows ProactorEventLoop when a client resets TCP). `_datagram()` (`lines 435-443`) lacks `try/except` around `to_wire()`/`sendto()`. Any uncaught exception in a spawned task sets `self.failed`, terminating `DNSProxy.run()` and shutting down the entire `OGKAgentService` (restoring unfiltered DNS). Additionally, `max_inflight=100` is shared between UDP and idle TCP connections, allowing 100 idle local TCP sockets to starve DNS for 5s waves.
  2. `DNSProxy.resolve()` (`line 379`) calls `hostname()` on every CNAME/DNAME answer RR, which rejects underscores (`_`). Legitimate CDN/cloud CNAME targets (Akamai, AWS, Microsoft) routinely contain underscores; the resulting `ValueError` triggers false `SERVFAIL` + `dns_upstream_unavailable` fault popups.
- **Impact:** Routine Windows browser/network behavior can crash the entire agent service or break legitimate websites with false fault popups.
- **Recommended Remediation:** Guard `writer.wait_closed()`, `to_wire()`, and `sendto()` against `OSError`; separate TCP/UDP inflight caps; accept valid DNS wire labels (including underscores) when inspecting CNAME/DNAME targets while preserving strict blocklist matching.
- **Complexity:** Small (0.25–0.5 day)
- **Relevant Regression Tests:** Add unit tests in `backend/tests/test_dns_proxy.py` for TCP reset during `wait_closed()`, UDP `sendto` `OSError`, and underscore-bearing CNAME chains (both allowed and pointing to a blocked target).

#### `F-P1-11` — Agent Crash & Shutdown Reliability Gaps: Missing `SvcShutdown`, `refresh_pending=True` Crash Loop, and Off-Thread Tkinter Mutation in `setup_wizard.py`
- **Severity:** `P1` · **Status:** Confirmed
- **Component & Locations:**
  - `agent/windows_service.py:27-66`
  - `agent/sync_engine.py:198-206, 489, 517, 558`
  - `agent/setup_wizard.py:655-691`
- **Description:** Three distinct Windows crash/recovery defects:
  1. **`OGKAgentService` lacks `SvcShutdown`:** `pywin32` only registers `SERVICE_ACCEPT_SHUTDOWN` when `SvcShutdown` is defined. On Windows reboot/shutdown, `AgentService.run()`'s `finally:` never runs — leaving DNS set to `127.0.0.1:53`, dropping up to 60s of unflushed activity intervals, and skipping final counter/clock persistence.
  2. **`refresh_pending=True` kills offline service permanently:** If `POST auth/refresh` fails for *any* network/server reason, `refresh_pending=True` persists across restarts and every `_request()` raises `RuntimeError`, which is **not caught** by `heartbeat_loop`/`outbox_loop`/`websocket_loop` (`except (httpx.HTTPError, OSError, ValueError)`), crashing `AgentService.run()` and disabling offline enforcement instead of degrading cleanly with a visible fault.
  3. **Off-thread Tkinter mutation in `setup_wizard.py:655-675`:** Background `threading.Thread` directly calls `.get()` on Tk variables and `code_var.set('')` (line 675) instead of marshaling via `root.after(0, ...)`, risking Windows Tcl/Tk crashes right upon enrollment success.
- **Impact:** Broken DNS after unclean reboots, permanent service crash after a transient refresh failure, and intermittent Windows setup-wizard crashes.
- **Recommended Remediation:** Implement `SvcShutdown` delegating to `SvcStop` in `OGKAgentService`; handle `refresh_pending` as a visible offline fault (`online = False` + `re_enrollment_required` notice) without terminating enforcement loops; snapshot Tk variable values on the main thread before starting `worker()` and schedule `code_var.set('')` via `root.after(0, ...)`.
- **Complexity:** Small (0.5 day)
- **Relevant Regression Tests:** Add tests in `backend/tests/test_agent_service.py` (ambiguous refresh keeps offline enforcement running + visible fault) and `backend/tests/test_guided_onboarding.py` (`SvcShutdown` presence + main-thread-only Tk marshaling).

#### `F-P1-12` — `QueuePressure` (`503`) on Child Appeal Starves Tray Heartbeats & Kills Service; Single `conflict` Receipt Head-of-Line Blocks Outbox
- **Severity:** `P1` · **Status:** Confirmed
- **Component & Locations:**
  - `agent/child_tray.py:591-608, 625-641`, `agent/loopback.py:216-227`
  - `agent/local_cache.py:223-233`, `agent/sync_engine.py:251-258, 513-519`
- **Description:**
  1. Under 100-MiB `QueuePressure`, `POST /v1/tray/appeals` returns HTTP `503`. `ChildTray.poll_network()` drains `self.outgoing` *before* sending `/v1/tray/heartbeat`, catches `httpx.HTTPError`, re-enqueues the failing appeal, and jumps straight to the error handler — retrying the 503 every 50 ms and never sending another heartbeat. After 15 seconds, both companion and `OGKAgentService` terminate with `VisibilityUnavailable`.
  2. When `/api/v1/events/batch` returns `conflict` for a single event, `LocalCache.receipt()` leaves that row in `outbox` and raises `ValueError('batch quarantined by server')`. Because `SyncEngine.upload()` loops activity batches *before* appeals, that single row permanently blocks all subsequent activity uploads and child appeals (and flips `self.online = False` every 60s) for up to 30 days.
- **Impact:** Submitting an appeal during queue pressure kills the service; a single conflicted event stalls all child appeals and online sync for 30 days.
- **Recommended Remediation:** In `ChildTray.poll_network()`, treat `503` on `/appeals` as a user-visible failure notification (do not infinitely re-queue ahead of heartbeats) and always execute heartbeat/remaining-time independently of appeal failures. In `LocalCache.receipt()`, move `conflict` / `deleted_profile` rows to a quarantine counter/state and remove them from the active retry outbox.
- **Complexity:** Small (0.25–0.5 day)
- **Relevant Regression Tests:** Add `QueuePressure` 503 heartbeat-survival test in `backend/tests/test_agent_service.py` and `conflict` non-head-of-line-blocking test in `backend/tests/test_offline_timing.py`.

#### `F-P1-13` — Companion Daily Limit Display Permanently Ignores `+15m` Grants & Child Web Hero Misrepresents Missing Telemetry as Full Daily Budget
- **Severity:** `P1` · **Status:** Confirmed
- **Component & Locations:**
  - `agent/service_runtime.py:118-126`, `agent/sync_engine.py:443-444`, `shared/contracts/commands.py:16-22`
  - `child-app/child-views.js:179-205` (compare `parent-app/parent-views.js:388-395`, `DESIGN.md:83`)
- **Description:**
  1. `AgentService._current_daily_limit_seconds()` reads `snapshot.get('effective_limit_seconds')` from cached `QuotaSnapshot`, which actually defines **`limit_seconds`**. It always returns `None` and falls back to the base weekday/weekend quota, so the Windows tray companion never reflects `+15m` grants in its daily total or progress bar.
  2. In `child-app/child-views.js:181, 196`, when `todayHasTelemetry === false`, the child home hero draws an **85%-full progress ring** and displays the full daily quota (e.g., `1g 30p`) as the primary remaining-time number instead of `"Chưa có dữ liệu"` (violating `DESIGN.md:83` and contradicting `parent-views.js:392`).
- **Impact:** Misleading screen-time feedback for children on both the desktop companion and child web portal.
- **Recommended Remediation:** Read `snapshot.get('limit_seconds')` (and include locally applied grants when offline) in `service_runtime.py:123`; update `child-views.js:181-196` to render a neutral ring and `"Chưa có dữ liệu"` in the primary slot when `!hasTodayData`.
- **Complexity:** Small (1–2 hours)
- **Relevant Regression Tests:** Add `+15m` companion `daily_limit_seconds` test in `backend/tests/test_agent_service.py` and missing-telemetry child hero assertion in `frontend-tests/v1.test.cjs`.

#### `F-P1-14` — Extension Popup Drops All Blocked Notice Timestamps / Mislabels Blocked Apps, Offline Outage Starves `work` Queue, and Appeal/Reconnect Links Drop `device_id`
- **Severity:** `P1` · **Status:** Confirmed
- **Component & Locations:**
  - `browser-extension/notices.js:56-84`
  - `browser-extension/worker.js:38-44, 224-256, 423-426, 758-788`
  - `browser-extension/blocked.js:106-114`
  - `child-app/v1.js:87-104`
- **Description:**
  1. `/api/v1/extension/notices` returns `ActivityEvent` (`ts`, `type`, `subject`), but `notices.js:65` reads `item.occurred_at || item.created_at || item.timestamp` (**never `item.ts`**) and ignores `item.type`, leaving all timestamps blank and mislabeling `blocked_app` entries as website blocks.
  2. During a LAN outage, `startV1Keepalive()` + `pulse.js` enqueue `track()` ~0.5 times/sec while each failed call blocks for 10s (5s pulse timeout + 5s `syncV1Policy` timeout) on the single serialized `work` chain (`worker.js:424`), starving `get-status`, `blocked-page`, and navigation enforcement indefinitely.
  3. `worker.js:781-788` omits `device_id` from `blocked-page` context, and `blocked.js:108` / `notices.js:81` build `/child/` links without `?device_id=`, forcing 6–11yo children to type a 36-char UUID manually (and `child-app/v1.js:101-103` leaves `?web_request=...&host=<domain>` in browser history when `device_id` is absent).
- **Impact:** Broken blocked-page → appeal workflow, degraded extension popup, and frozen extension UI/navigation checks during server downtime.
- **Recommended Remediation:** Read `item.ts` and distinguish `blocked_app` vs `blocked_domain` in `notices.js`; deduplicate/coalesce pending `track()` calls and add exponential backoff during offline outages in `worker.js` (keeping `get-status`/`blocked-page`/navigation reads decoupled from slow network timeouts); include `device_id` in `blocked-page` and reconnect URLs, and always scrub query params in `child-app/v1.js`.
- **Complexity:** Medium (0.5 day)
- **Relevant Regression Tests:** Add unit tests in `browser-extension/tests/v1.test.cjs` for notice `ts`/`blocked_app` formatting, offline timeout non-starvation, and `device_id` propagation to `blocked.html`/`notices.html`.

#### `F-P1-15` — Parent Dashboard Integration Defects: 3s Poller Destroys Open Menus, Report Date Filter Breaks Multiple Tabs, Opaque Policy 422s, and Expired-Session Logout Trap
- **Severity:** `P1` · **Status:** Confirmed
- **Component & Locations:**
  - `parent-app/script.js:466-488, 632-731, 817-836, 943-956`
  - `parent-app/parent-views.js:998-1122`
  - `parent-app/policy-editor.js:760-766, 822-871`
  - `parent-app/v1-auth.js:158-217`
  - `backend/app/assets/v1-api.js:16, 70, 77`
  - `child-app/v1.js:237-253, 273-279`
- **Description:** Four concrete UI integration defects:
  1. `setInterval(() => run(pollStatus), 3000)` unconditionally calls `renderDevicesList()` → `replaceChildren()`, **forcibly closing open `"Tùy chọn khác"` / `"Thông tin kỹ thuật"` `<details>` menus and stealing focus every ≤3 seconds**; on 401/network failure, both parent (3s) and child (15s) pollers loop forever re-flashing error toasts.
  2. `#report-start` has no `min`/`max` bounds and is not reset when `#range` changes; picking today with `7 days` or any other date with `90 days` returns HTTP `422` inside `Promise.all`, breaking **Overview, Reports, Audit, and Requests** until manually cleared.
  3. `<form id="policy" novalidate>` relies solely on `validateBeforePublish()`, which misses duplicate app groups/domains, missing `.exe` suffix, un-lowercased/invalid `school_portals`, and out-of-range limits; FastAPI's array `detail` is discarded by `v1-api.js:16` (`typeof detail === 'string'`), showing only a generic 422 message.
  4. `api.logout()` clears `this.csrf` only *after* `POST auth/logout` succeeds; on an expired 12h session (`401`), clicking **"Đăng xuất"** throws and traps the user inside the logged-in workspace. Similarly, `v1-auth.html` loads devices via cookie while `api.csrf` is `null`, so clicking `#logout` before re-authenticating fails with `403 CSRF verification failed`.
- **Impact:** Frustrating broken core flows on Devices, Reports, Policy Editor, and Session Logout/Auth Settings.
- **Recommended Remediation:** Diff/skip DOM replacement in `pollStatus()` when device/command/deletion snapshots haven't changed (or preserve open `<details>` state) and pause pollers on `401`; isolate `filteredReport` errors from `baseReport`/audit/requests and clamp `#report-start` `min`/`max`; align `validateBeforePublish()` with Pydantic constraints and format FastAPI 422 array errors cleanly in `v1-api.js`; always clear local session state and return to login in `finally` on logout (or 401), and add a session/CSRF bootstrap or hide logout until authenticated in `v1-auth.html`.
- **Complexity:** Medium (0.5–1 day)
- **Relevant Regression Tests:** Expand `frontend-tests/v1.test.cjs` and `browser_child_login.test.cjs` for open-`<details>` preservation during polling, report date clamping, 422 array formatting, policy validation, and 401 logout recovery.

#### `F-P1-16` — Offline Reboot Immediately Triggers Fail-Open & User Logoff Permanently Stops Service
- **Severity:** `P1` · **Status:** Confirmed *(partially documented trade-off with major real-world security impact)*
- **Component & Locations:**
  - `agent/trusted_clock.py:11, 31-34`
  - `agent/service_runtime.py:115-116, 279-280, 295-300`
  - `agent/windows_service.py:63-65`
- **Description:**
  1. `TrustedClock.expired()` returns `self.uncertain or self.now() >= policy.expires_at`. Disconnecting Wi-Fi/Ethernet and rebooting changes `boot_id` → `clock.uncertain = True` → `AgentService.active() = False`, **immediately suspending all quota, schedule, app, and DNS restrictions at 0 days offline** (instead of enforcing cached policy with frozen rollover for up to 7 days, as required by Decision #18 and #23). Moreover, `service_runtime.py:299` sends `source='expired_fail_open'`, displaying `"Chính sách đã hết hạn ngoại tuyến"` rather than reboot-sync status.
  2. When a user logs off or switches users, `session_check()` returns `False` → `VisibilityUnavailable` → `SvcDoRun()` exits cleanly (`failureflag 0`), leaving `OGKAgentService` stopped when the child logs back in until reboot or admin restart.
- **Impact:** Unplugging Ethernet/Wi-Fi and rebooting trivially bypasses all parental controls immediately; logging out and back in leaves the machine unprotected.
- **Recommended Remediation:**
  1. Separate `clock.uncertain` (freeze daily quota rollover & block speculative resets per Decision #23, while continuing to enforce cached policy/apps/DNS/consumed quota!) from `policy.expires_at` 7-day fail-open (or bound uncertain-boot fail-open to explicit trusted elapsed time rather than instant 0-day bypass).
  2. On Windows user logoff (`WTSGetActiveConsoleSessionId` has no active interactive session), transition `AgentService` back to pre-login standby waiting for the next logon (suspending session enforcement cleanly while no user is logged in) instead of permanently exiting `SvcDoRun()`, while keeping the 15-second stop-on-hidden-icon rule strictly enforced whenever an interactive user session *is* active.
- **Complexity:** Medium (0.5–1 day)
- **Relevant Regression Tests:** Add offline-reboot enforcement-retention test in `backend/tests/test_offline_timing.py` and logoff-then-relogon standby test in `backend/tests/test_agent_service.py`.

---

### P2 — Medium (Important Maintainability, Security Hardening, Performance, or Usability Improvements)

#### `F-P2-01` — Host Header Injection in `/kids/`, `public-trust.zip`, `SHA256SUMS.txt`, and `/api/v1/server/binding-info`
- **Severity:** `P2` · **Status:** Confirmed
- **Component & Locations:** `backend/app/services/binding.py:228-253`, `backend/app/kids_app.py:131-192`, `backend/app/routers/core.py:258-262`
- **Description:** `resolve_lan_urls()` puts any non-loopback `request_url.hostname` (from the untrusted client `Host` header) at `hosts[0]` without checking `req_host in (san_hosts or [])`. Sending `Host: evil.example:8443` injects `https://evil.example:8443` into `/kids/` HTML, `binding-info`, `_default_verification_text()` in `public-trust.zip` (when `MMT_TLS_CERT` mode is used), and alters `SHA256SUMS.txt`.
- **Recommended Remediation:** Only prefer `req_host` when it appears in `san_hosts` (when non-empty); otherwise fall back to non-loopback `san_hosts`.
- **Complexity:** Small (<1 hour)
- **Relevant Regression Tests:** Add forged `Host:` header test in `backend/tests/test_binding_flow.py`.

#### `F-P2-02` — Missing HTTP Security Headers on Web Dashboards & Unauthenticated `/api/v1/docs` Swagger UI Referencing External CDN
- **Severity:** `P2` · **Status:** Confirmed
- **Component & Locations:** `backend/app/core_app.py:5`, `backend/app/main.py:21-49`, `backend/app/middleware/cache.py:6-13`, `backend/app/kids_app.py:136`
- **Description:** No `Content-Security-Policy`, `X-Frame-Options` / `frame-ancestors 'none'`, `Referrer-Policy`, or `Strict-Transport-Security` headers are sent on `/parent/`, `/child/`, `/kids/`, or `/api/v1/*`. Additionally, `core_app.py:5` leaves FastAPI Swagger/ReDoc/OpenAPI enabled unauthenticated at `/api/v1/docs` (which references `cdn.jsdelivr.net` in an offline LAN product).
- **Recommended Remediation:** Disable `docs_url`, `redoc_url`, `openapi_url` on `core_app` in production (or gate via env flag) and add `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and strict same-origin `Content-Security-Policy` headers in middleware.
- **Complexity:** Small (0.25 day)
- **Relevant Regression Tests:** Assert security headers and `/api/v1/docs` `404` in `backend/tests/test_v1_dashboards.py` (updating `test_api_compatibility.py` only if intentionally scoped).

#### `F-P2-03` — Unthrottled `child-view` Username Oracle & Missing Audit/Security Records for Refresh Reuse and CLI Admin Resets
- **Severity:** `P2` · **Status:** Confirmed
- **Component & Locations:** `backend/app/routers/core.py:29-32`, `backend/app/services/core_auth.py:163-166`, `backend/scripts/database.py:40-50, 86-98`
- **Description:**
  1. `POST /api/v1/auth/login` checks `account.role == 'child-view'` *before* IP rate limiting and Argon2id verification, returning an instant, distinct `401 'Use device-bound child login'` oracle.
  2. `core_auth.rotate()` revokes a token family on refresh reuse without writing a `SecurityRecord`/`AuditRecord` or calling `commands.defer_notify()` to immediately close an open WSS connection.
  3. `database.py reset-password` writes zero audit records for admin accounts or childless parents; `add-account` writes zero audit records.
- **Recommended Remediation:** Move the `child-view` role rejection inside `auth.login()` after IP throttling (with unified error message); record a `SecurityRecord` + immediate WS wakeup on refresh reuse; audit CLI resets/role changes via nullable `child_id`.
- **Complexity:** Small (0.25 day)
- **Relevant Regression Tests:** Add tests in `backend/tests/test_server_core.py` and `test_database_admin.py`.

#### `F-P2-04` — Backend Protocol & Query Defects (`Z` vs `+00:00` Command Expiry Miscount, `pending` ACK Corruption, Unbounded/Unminimized `/events/batch`, UUIDv4 Request Ordering, Cross-Browser Extension Revocation)
- **Severity:** `P2` · **Status:** Confirmed
- **Component & Locations:**
  - `backend/app/routers/core.py:140, 159, 552-554, 572-579, 598-616`
  - `backend/app/services/core.py:106-131`
  - `backend/app/services/commands.py:212-231`
  - `backend/app/services/core_auth.py:199-206`
- **Description:**
  1. `GET /children/{id}/devices` compares ISO strings `doc['expires_at'] > now_iso` (`'Z'` > `'+'` / `'.'` in ASCII), miscounting expired commands as pending.
  2. `commands.acknowledge()` accepts non-terminal `status='pending'`, which can permanently lock a command (`409` on later terminal ACK) or resurrect an expired command.
  3. `/events/batch` lacks timestamp bounds (future-dated `ts` evades 90-day retention), upper bounds on `duration_sec`/`local_used_seconds`, and server-side PSL minimization (`DomainTable.registrable()`), and runs up to 1,500 N+1 queries per 500-event batch.
  4. `GET /children/{id}/requests` and `/agent/transparency/requests` order by random UUIDv4 (hiding new requests past 100), ignore `since_ts`, and execute N+1 `db.get(RequestState)` queries.
  5. `POST /auth/extension-credential` deletes *all* extension credentials for `device_id`, kicking Chrome off whenever Edge connects on the same machine.
- **Recommended Remediation:** Parse datetimes via `fromisoformat()` in `devices`; reject `ack.status == 'pending'` with `422`; enforce bounded `ts`/durations, server-side PSL check, and batched lookups in `upload()`; `JOIN` + `ORDER BY RequestState.created_at DESC` on requests; scope extension credential replacement per browser or allow multiple active credentials per device (capped e.g. at 4).
- **Complexity:** Medium (0.5 day)
- **Relevant Regression Tests:** Targeted regressions in `backend/tests/test_server_core.py`, `test_pin_extension.py`, and `test_v1_dashboards.py`.

#### `F-P2-05` — Signing-Key Rotation Breaks Appeal Approvals (`dashboard.review()`) and Is Not Cross-Checked by `binding.load_public_trust()`
- **Severity:** `P2` · **Status:** Confirmed
- **Component & Locations:** `backend/app/services/dashboard.py:100-113`, `backend/app/services/binding.py:113-145`
- **Description:** `dashboard.review()` (`allow_domain`/`allow_app`) clones the previous policy JSON without updating `data['key_id']` to `os.getenv('MMT_SIGNING_KEY_ID', 'sign-v1')`. After retiring an old signing key, approving any child appeal fails with `422 Unconfigured signing key ID`. Additionally, `binding.load_public_trust()` serves `public-trust/trust.json` without verifying that the active `MMT_SIGNING_KEY_ID` public key is present/matching.
- **Recommended Remediation:** Set `data['key_id'] = os.getenv('MMT_SIGNING_KEY_ID', 'sign-v1')` in `dashboard.review()`, and warn/fail loudly in `load_public_trust()` if `trust.json` does not include the active signing public key.
- **Complexity:** Small (1–2 hours)
- **Relevant Regression Tests:** Add post-rotation appeal-approval test in `backend/tests/test_trust_rotation.py`.

#### `F-P2-06` — Agent Enforcement & Networking Edge Cases (No-Backoff WSS Loop, Non-Fault-Tolerant Immediate ACK, Pre-Lock Re-Check, Persisted `manual_lock` on Failure, Thread Races)
- **Severity:** `P2` · **Status:** Confirmed
- **Component & Locations:** `agent/sync_engine.py:53-58, 81-89, 381-384, 471-480, 533-565`, `agent/enforcement_worker.py:72-82, 208-228, 248-265`, `agent/service_runtime.py:155-180, 301-303`, `agent/app_enforcer.py:40, 221-222, 336-337`
- **Description:**
  1. `websocket_loop` retries every 1s with zero backoff, never triggers token refresh on HTTP `401`, and sets `self.online = False` on every error (forcing full reconnect cycles and dropping 1s of active timing via `SessionObservation(False, 300)`).
  2. Immediate `POST commands/ack` in `_deliver()` has no `try/except`, aborting subsequent commands and `quota_heartbeat()` on transient failure.
  3. `EnforcementWorker.step()` does not re-check quota/schedule after the 3s `pre_lock_delay` (locking even if `+15m` or `schedule_exception` arrived mid-delay).
  4. `CommandProcessor.apply()` persists `manual_lock=True` before `on_command()` succeeds; if `manual_lock()` fails, `supervise()` retries it 0.5s later without `try/except`, crashing the service.
  5. `_time_loop`, `_app_loop`, and `run().finally: flush()` access `ExecutableHashes._cache`, `_pid_digests`, and `_foreground`/`_pending_fraction` across threads without locking.
- **Recommended Remediation:** Add exponential backoff + token refresh on WSS 401 without clobbering HTTP `self.online`; wrap immediate ACK in `try/except`; re-check lock eligibility after `pre_lock_delay`; commit `manual_lock=True` only after effect succeeds (and guard `supervise()` lock retries); add a small lock around shared `EnforcementWorker` / `AppEnforcer` mutable fields.
- **Complexity:** Medium (0.5–1 day)
- **Relevant Regression Tests:** Expand `backend/tests/test_agent_service.py` and `test_agent_enforcement.py`.

#### `F-P2-07` — Heavy Agent Resource & I/O Overhead (~5 `fsync`/sec, Event-Loop ACL Writes, Fault Storms, 28 Idle IPC req/sec, Policy Reload PSL Re-Parse)
- **Severity:** `P2` · **Status:** Confirmed
- **Component & Locations:** `agent/service_runtime.py:208-216, 288, 304`, `agent/startup_diagnostics.py:122-167, 284-305`, `agent/dns_proxy.py:190-214, 278-283`, `agent/app_enforcer.py:327-335`, `agent/child_tray.py:191-218, 602-646`
- **Description:**
  - Active usage drives ~5 `PRAGMA synchronous=FULL` AES-GCM transactions/sec (~432k fsyncs/day), with `clock.save()` (2/s) and `cache.maintain()` (1/s) running synchronously on the asyncio loop.
  - `record_runtime_event()` runs `WindowsProtectedFiles` (`SetNamedSecurityInfo`) + `os.fsync()` synchronously on the event loop on every diagnostic entry (without locking against Uvicorn's logging thread).
  - `DNSProxy.fault()` writes a `SecurityEvent` *before* checking `_recent_fault_notices` cooldown (flooding the 10% critical reserve during DNS outages); `AppEnforcer.scan()` has no per-PID cooldown on `AccessDenied`/`IdentityFault` (up to 1 security event + 1 popup/sec indefinitely on any PPL/elevated process).
  - `ChildTray.poll_network` fires ~28 loopback HTTP req/sec while idle (calling `handoff.pickup()` `unlink` and `Shell_NotifyIcon(NIM_MODIFY)` 4×/sec).
  - `_build_domain_filter()` re-parses the full ~250 KB PSL + `categories.csv` synchronously on every policy reload; `EnforcementWorker` recreation discards `ExecutableHashes._cache`.
- **Recommended Remediation:** Throttle `clock.save()`/`store.save()`/`cache.maintain()` to 5–10s (flushing immediately on lock/rollover/shutdown); apply `WindowsProtectedFiles` once on directory creation + thread-lock diagnostic writes; apply cooldown before `fault_sink` in `DNSProxy` and per-PID cooldown in `AppEnforcer`; back off idle tray polling to ~250–500 ms (or long-poll `/operations`) and run `handoff.pickup()` once on connect; share a cached `DomainTable` singleton and preserve `ExecutableHashes._cache` across policy reloads.
- **Complexity:** Medium (0.5–1 day)
- **Relevant Regression Tests:** Add fault-cooldown & reload-caching tests in `backend/tests/test_dns_proxy.py` and `test_agent_enforcement.py`.

#### `F-P2-08` — Backend Performance Bottlenecks (Per-Request PSL/`doh.txt` Parsing, Lock-Held DB Query, Per-Asset DB Queries, Missing SQLite Indexes)
- **Severity:** `P2` · **Status:** Confirmed
- **Component & Locations:** `backend/app/services/core_reports.py:99`, `backend/app/services/dashboard.py:105`, `backend/app/services/extension_policy.py:76-78, 136`, `backend/app/services/browser_timing.py:55-68`, `backend/app/security.py:19-22`, `backend/app/core_models.py`, `backend/app/routers/core.py:151, 446`
- **Description:** `core_reports.py` and `dashboard.py` instantiate a fresh `DomainTable()` (parsing ~250 KB PSL + `categories.csv`) on every request; `extension_policy.py` re-reads `doh.txt` on every pulse via `DomainFilter.__init__` and uses `.in_(delivery_ids)` instead of a SQL `JOIN`; `browser_timing.py` queries SQLite while holding global `_lock`; `security.core_provisioned()` opens a SQLite session on every static asset request; `core_models.py` lacks composite indexes on `v1_activity(child_id, ts)`, `v1_activity(device_id, ts)`, `v1_commands(device_id, status, sequence)`, and `v1_requests(child_id)`; and `GET /devices/{id}/commands` is unpaginated.
- **Recommended Remediation:** Share a cached `DomainTable` singleton across backend services; use a SQL `JOIN` in `extension_policy.py`; release `_lock` before DB calls in `browser_timing.py`; cache `core_provisioned()` (invalidated on `seed()`/`reset()`); add composite SQLite indexes and pagination on `/devices/{id}/commands`.
- **Complexity:** Medium (0.5 day)
- **Relevant Regression Tests:** Verify index creation and paginated command responses in `backend/tests/test_database_admin.py` and `test_server_core.py`.

#### `F-P2-09` — Lifecycle, Uninstall & Legacy-Fallback Completeness Gaps
- **Severity:** `P2` · **Status:** Confirmed
- **Component & Locations:** `agent/windows_service.py:71`, `agent/service_cli.py:140`, `agent/local_cache.py:234-247`, `packaging/CaiDat_MayCon.bat:13, 128-134`, `GoChan_MayCon.bat`, `backend/app/bootstrap.py:106-116`, `backend/app/middleware/auth.py:22-73`
- **Description:**
  1. `OGK-Agent.exe remove` delegates directly to `win32serviceutil.HandleCommandLine` without replaying a retained `dns_settings` rollback journal if the service crashed/wasn't cleanly stopped first, potentially leaving child networking broken after uninstall.
  2. `service_cli.py:140` never deletes plaintext `bootstrap.json` after importing it into SQLite, and `LocalCache.wipe()` leaves `bootstrap.json`, `service.json`, and `startup-diagnostics.log` on disk.
  3. `CaiDat_MayCon.bat` hardcodes `C:\Program Files\OGK-Agent\OGK-Agent.exe`, missing versioned release directories created by `install-windows.ps1 -UseVersionedRelease`.
  4. `bootstrap.py:110-116` starts legacy UDP port 8889 `lan_discovery` unconditionally (even in v1 HTTPS-only mode), broadcasting `socket.gethostname()` and hardcoded `http_port: 8008`. And starting the backend against a `create-schema` (unseeded) DB causes `core_provisioned() == False`, re-activating all 16 retired legacy routers!
- **Recommended Remediation:** Add a pre-remove DNS/DoH rollback hook in `windows_service.py`/`bundle_entry.py`; unlink `bootstrap.json` in `service_cli.py` after DPAPI cache commit and during `wipe()`; query `sc.exe qc OGKAgentService` for the installed binary path in `CaiDat_MayCon.bat`; disable `lan_discovery` and default-retire legacy routes unless an explicit opt-in legacy flag is set.
- **Complexity:** Medium (0.5 day)
- **Relevant Regression Tests:** Add uninstall rollback, `bootstrap.json` cleanup, and unseeded-DB legacy-410 tests in `backend/tests/test_lifecycle.py` and `test_api_compatibility.py`.

#### `F-P2-10` — Parent UI Workflow & Accessibility Defects (Wrong Multi-Device Approval Target, Raw UUIDs, Focus Loss, ARIA/Modal Traps, Stale Root `/`)
- **Severity:** `P2` · **Status:** Confirmed
- **Component & Locations:**
  - `parent-app/script.js:115-125, 158-175, 403-410, 534-538`
  - `parent-app/lifecycle.js:16-22`
  - `parent-app/policy-editor.js:194-205, 651-659, 749-754`
  - `parent-app/index.html:37-115`
  - `backend/app/routers/portal.py:11-67`
- **Description:**
  1. Approving `allow_domain`/`allow_app` uses `selectedDeviceId || request.device_id` (`script.js:535-536`), silently editing the wrong device's policy in multi-device households (reversed from `unlock`/`add_15m`).
  2. `parent-app/lifecycle.js:16-22` displays raw 36-char `deletion_id` and `device_id` UUIDs directly in the Privacy table.
  3. Changing a rule action in `policy-editor.js:752` calls `redraw()` → `replaceChildren()`, losing keyboard focus; editing a new app's `process_name` leaves the header stuck on `"Ứng dụng mới"`; `setDirty(true)` lags `#policy-sync-badge` by up to 3s.
  4. `#profile-modal` and mobile `#app-sidebar` lack focus trapping/restoration; `<nav class="sidebar-nav" role="tablist">` contains `<div class="sidebar-group">` wrapper elements as direct children (invalid ARIA `tablist` ownership).
  5. `GET /` (`backend/app/routers/portal.py`) still serves an off-brand dark-theme legacy page claiming port `8000` and linking to `/docs` (which returns `410`).
- **Recommended Remediation:** Prefer `request.device_id || selectedDeviceId` on approvals; format deletion rows with device names + collapsible `<details>` IDs; avoid full DOM teardown on inline edits & notify badge immediately on `setDirty`; add modal focus trap + valid ARIA roles; redirect `GET /` cleanly to `/parent/` or render a branded portal switcher matching `DESIGN.md`.
- **Complexity:** Medium (0.5 day)
- **Relevant Regression Tests:** Expand `frontend-tests/v1.test.cjs` and `backend/tests/test_v1_dashboards.py`.

#### `F-P2-11` — Design-System Drift, Unused Local Fonts, Hardcoded Colors, WCAG AA Contrast Failures & Remaining Jargon
- **Severity:** `P2` · **Status:** Confirmed
- **Component & Locations:**
  - `design-system/tokens.json:10-53, 84-86`
  - `backend/app/assets/{v1.css,fonts.css,qr-svg.js,brand/*.svg}`
  - `child-app/{child.css,index.html,v1.html,request-submit.js}`
  - `browser-extension/policy_eval.js:105, 113-132, 144, 156`
- **Description:**
  1. **Unused bundled fonts (288 KB):** `v1.css` never imports `./fonts.css`, and `tokens.json` specifies `'Inter'` (not bundled) while `assets/fonts/` bundles `Plus Jakarta Sans` and `JetBrains Mono`.
  2. **Hardcoded colors & duplicated brand SVGs:** `v1.css` has 49 non-comment lines with hardcoded hex colors; `child.css` has 3; `qr-svg.js:342-343` uses legacy `#132a3e`; `child-app/index.html:92-113` inlines SVGs duplicating `icon-clock.svg` and `icon-shield-alert.svg` (`icon-clock.svg`, `icon-shield-alert.svg`, and `icon-device.svg` in `/assets/brand/` are completely unreferenced despite `DESIGN.md:47`).
  3. **WCAG AA contrast failures (violating `DESIGN.md:63`):** `--ink-caption` `#94A3B8` on `#FFFFFF` = **2.56:1**; `--ink-secondary` `#64748B` on `#F5F7FA` = **4.43:1**; `--primary` `#3B66F5` on `#EEF2FF` = **4.26:1** (12px badges); white on `--success-hover` `#16A34A` = **3.30:1** and `--warning-hover` `#D97706` = **3.19:1**.
  4. **Jargon & inconsistent pronouns:** `policy_eval.js` exposes `"Điểm đến an toàn NT6"`, `"DNS-over-HTTPS không được hỗ trợ..."`, `"Chính sách"` (instead of canonical `"quy tắc"`), and `"OGK-Agent"`; `child-app/request-submit.js:65` addresses the child as `"bạn"` instead of `"con"`/`"em"`.
- **Recommended Remediation:** Import `./fonts.css` in `v1.css` and align `tokens.json` `font.sans` to `'Plus Jakarta Sans'`; replace hardcoded hexes & duplicated child SVGs with tokens and `/assets/brand/*.svg`; darken failing foreground/button tokens in `design-system/tokens.json` to ≥4.5:1 and re-run `design-system/generate.py`; scrub `NT6`/`DNS-over-HTTPS`/`chính sách`/`bạn` in child-facing copy.
- **Complexity:** Medium (0.5 day)
- **Relevant Regression Tests:** Extend `backend/tests/test_design_system.py` with automated WCAG AA contrast checks, zero-hardcoded-hex CSS checks, and jargon assertions on `policy_eval.js`.

#### `F-P2-12` — Dead, Legacy, and Duplicate Code/Assets Still Shipped
- **Severity:** `P2` · **Status:** Confirmed
- **Component & Locations:**
  - Static web assets (~550+ KB unused): `backend/app/assets/{chart.umd.js,dashboard.js,dashboard.css}`, `parent-app/style.css`, `child-app/style.css`, `parent-app/parent_dashboard.py`, `child-app/child_dashboard.py`, `parent-app/index.html:287` (`#transparency`), `v1-reports.js:499-601` (`loadTransparency()`).
  - Extension: ~200 lines of legacy `/web-tracking/*` protocol in `browser-extension/worker.js:453-621, 638-669, 698-715`.
  - Agent: `agent/config.json` (committed legacy HWID + `http://127.0.0.1:8008`), `agent/cloud_sync.py`, `agent/lan_discovery.py`, `agent/tray_notices.py`, `agent/counter_store.py`.
  - Backend: 16 legacy routers (`routers/{access,alerts,children,control,curfew,dashboard_ws,devices,onboarding,relay,reports,requests,resets,rules,telemetry,web_tracking}.py`) still mounted in `main.py` and 10 legacy tables created in clean DBs.
- **Impact:** Unnecessary attack surface (`F-P0-04`, `F-P2-09`), served dead scripts (`parent_dashboard.py` over `/parent/`), and maintenance drag.
- **Recommended Remediation:** Remove unused static assets (`chart.umd.js`, `dashboard.js`, legacy `style.css` once `portal.py` is updated), block `.py` files from `StaticFiles` mounts (or move retired stubs out of `parent-app/`/`child-app/`), remove legacy HTTP code from `worker.js` and `agent/config.json`. Keep legacy backend retirement aligned with `test_api_compatibility.py` policy.
- **Complexity:** Medium (0.5 day)
- **Relevant Regression Tests:** `backend/tests/test_api_compatibility.py`, `test_v1_dashboards.py`, `browser-extension/tests/v1.test.cjs`.

#### `F-P2-13` — Windows Acceptance Harness Bugs (`run-windows-acceptance.ps1`, `run-windows-block2.ps1`)
- **Severity:** `P2` · **Status:** Confirmed
- **Component & Locations:** `packaging/run-windows-acceptance.ps1:88-151, 502`, `packaging/run-windows-block2.ps1:250-258, 477-514, 558`
- **Description:**
  1. `run-windows-acceptance.ps1` defines `Invoke-PythonStdin` and `Invoke-NativeCaptured` twice verbatim (`L88-116` and `L121-149`, pasted inside the banner block).
  2. Both `run-windows-acceptance.ps1:502` and `run-windows-block2.ps1:558` unconditionally `exit 0` even when `FAIL` results occur.
  3. `run-windows-block2.ps1:250-258` hardcodes `$childPw = 'ChildTest#2026'` and overwrites the password of an existing local account named `$ChildAccount`.
  4. `run-windows-block2.ps1:477-514` (`ClockTamper`) asserts `used_after >= used_before` but never asserts that a `clock_rollback` security event was recorded (required by SPEC F1.5).
- **Recommended Remediation:** Remove the duplicate helper definitions, exit non-zero whenever `FAIL > 0`, avoid overwriting passwords of pre-existing accounts without an explicit flag, and assert `clock_rollback` recording in `ClockTamper`.
- **Complexity:** Small (0.25 day)
- **Relevant Regression Tests:** Add PowerShell AST + non-zero exit-code assertions in `backend/tests/test_agent_provisioning.py` and run on Windows x64.

#### `F-P2-14` — Widespread Documentation Drift & Automated Test Coverage Gaps
- **Severity:** `P2` · **Status:** Confirmed
- **Component & Locations:** `README.md`, `PRIVACY.md`, `PROGRESS.md`, `docs/{auth-and-trust,extension-navigation-blocking,offline-and-timing,windows-development,v1-dashboards-and-reports}.md`, `backend/SERVER_CORE.md`, `agent/SERVICE.md`, `frontend-tests/browser_child_login.test.cjs:59-73`, `backend/tests/`
- **Description:**
  - **Documentation drift:** Zero documentation mentions `/kids/`, `/api/v1/server/binding-info`, `OGK-Agent-Windows.zip`/`public-trust.zip`, `binding-wizard.js`, or `design-system/generate.py`; `README.md:62` contradicts `:49` on `MMT_TLS_CERT`/`MMT_TLS_KEY`; `docs/extension-navigation-blocking.md:79` omits `icons/`, `tokens.css`, `notices.css`, `ogk-design.js` from the copy list; `backend/SERVER_CORE.md`, `agent/SERVICE.md`, `docs/auth-and-trust.md`, and `docs/offline-and-timing.md` retain superseded Milestone 2–9 details; `PRIVACY.md` omits `/kids/`, `/server/binding-info`, UDP 8889, and documents `v1_collection_health` as `P/C` while the route requires `auth.parent`.
  - **Test gaps:** `browser_child_login.test.cjs` omits `binding-wizard.js`, `onboarding-guide.js`, and `qr-svg.js` from static ES import checks; no automated tests exercise `setup_server.py --launch`, `CaiDat_MayCon.bat`, `run_guided_enrollment(..., install_service=True)`, PowerShell AST on `install/build/acceptance` scripts, concurrent refresh-token races, or cross-parent IDOR on `POST /devices/{id}/pairing` and `DELETE /devices/{id}`.
- **Recommended Remediation:** Refresh `README.md`, `PRIVACY.md`, and `docs/*.md` once stabilization fixes land; add the missing ES-module, IDOR, concurrency, and launcher tests.
- **Complexity:** Medium (0.5 day)
- **Relevant Regression Tests:** Updated `browser_child_login.test.cjs`, `test_server_core.py`, `test_binding_flow.py`, `test_guided_onboarding.py`.

---

### P3 — Minor Cleanup or Optional Refinements

#### `F-P3-01` — Unbounded Local SQLite State Maps & In-Memory Hash Cache
- **Severity:** `P3` · **Status:** Confirmed
- **Locations:** `agent/local_cache.py:259-261`, `agent/sync_engine.py:37, 63, 81, 242-244, 350-352`, `agent/app_enforcer.py:40, 126`
- **Description:** `state['usage']` accumulates every historical date indefinitely (re-uploaded on every reconnect); `command:<uuid>` and `command_state['grants']` never prune expired days; `collection_gaps` re-POSTs `agent/collection-health` every 60s once non-empty; `ExecutableHashes._cache` has no max-size eviction.
- **Remediation:** Prune `usage` and `grants` older than 90 days, prune terminal `command:<uuid>` after acknowledgement + expiry window, send `collection-health` only when counters change, and cap `ExecutableHashes._cache` (e.g., LRU 2,048 entries). · **Complexity:** Small.

#### `F-P3-02` — Minor Agent & Backend Protocol Edge Cases
- **Severity:** `P3` · **Status:** Confirmed
- **Locations:** `agent/child_tray.py:219-222, 503-506, 725-727`, `agent/setup_wizard.py:196-201, 448`, `agent/dns_proxy.py:658-660`, `agent/sync_engine.py:65-69`, `agent/time_enforcer.py:181-185`, `agent/local_recovery.py:47`, `agent/service_runtime.py:159-160`, `agent/platform_adapters.py:69`, `agent/windows_service.py:44-45`, `agent/loopback.py:176`, `backend/app/routers/core.py:641`, `backend/app/services/{lifecycle.py:115,extension_policy.py:87,commands.py:109}`, `backend/app/settings.py:12-15`
- **Description:** Consolidated minor edge cases:
  - `child_tray.py`: `report('events')` parses `ts` without `try/except`; `received_messages.clear()` at 512 can replay an active message; `Win32Icon.close()` doesn't guard `NIM_DELETE` failure before `DestroyWindow`.
  - `setup_wizard.py`: `archive.read(info)` reads before checking `_MAX_TRUST_ENTRY_BYTES` against actual decompressed size; `prefix_var` has no GUI widget.
  - `dns_proxy.py:658`: `close()` omits clearing `_recent_fault_notices`/`_fault_notice_inflight`.
  - `sync_engine.py:65`: stale `schedule_exception` omits `notify = False` (spurious `override_granted`).
  - `time_enforcer.py:181`: dropping across multiple thresholds emits 10m/5m/1m warnings simultaneously; `local_recovery.py:47` temporarily hides same-day grants until reconnect; `manual_lock` sleeps 3s before `LockWorkStation()` (note conflict with `shared/contracts/README.md:137` "no extra grace" and <2s margin for 5s SLA).
  - `platform_adapters.py:69`: filters SYSTEM processes by localized English names instead of SIDs (`S-1-5-18`/`19`/`20`); `windows_service.py:44` calls `call_soon_threadsafe` without `is_closed()` check; `loopback.py:176` checks `Content-Length` only, not chunked streams.
  - Backend: `/commands/wipe-ack` `Bearer` check is case-sensitive; re-sending an applied wipe ACK bumps `completed_at`; subdomain `daily_limit_seconds` never expires in `extension_policy.py`; cross-device `add_15m` expires after 5 min if target device is offline even while sibling device saw it; default `CORS_ALLOWED_ORIGINS` includes `http://localhost:3000`.
- **Remediation:** Address opportunistically during stabilization (prioritize `manual_lock` delay vs. 5s SLA and `platform_adapters.py` SID check for non-English Windows). · **Complexity:** Small–Medium.

#### `F-P3-03` — Packaging & Schema Hygiene
- **Severity:** `P3` · **Status:** Confirmed
- **Locations:** `packaging/windows-agent.spec:6-18`, `agent/bundle_check.py`, `agent/child_tray.py:771`, `requirements/windows-build.txt`, `backend/app/core_models.py`
- **Description:** `agent/child_tray.py:771` lazily imports `agent.monitor`, and `agent/platform_adapters.py` lazily imports `pywintypes` — neither is explicitly listed in `windows-agent.spec` `hiddenimports` or `bundle_check.py:CORE_MODULES`; `agent/dns_data/` bundles dev files (`generate_corpus.py`, `corpus.json`, `README.md`); `windows-build.txt` was cross-compiled on macOS; `core_models.py` emits a SQLAlchemy `SAWarning` cycle between `v1_accounts` and `v1_children`.
- **Remediation:** Add `agent.monitor` and `pywintypes` to `hiddenimports`/`bundle_check.py`, exclude `generate_corpus.py` from bundle data, re-verify `windows-build.txt` on Windows, and add `use_alter=True` on one cycle FK. · **Complexity:** Small.

#### `F-P3-04` — Minor Frontend & Extension Polish
- **Severity:** `P3` · **Status:** Confirmed
- **Locations:** `child-app/child-views.js:446-453`, `parent-app/index.html:234`, `parent-app/script.js:694-699, 868-885`, `backend/app/assets/{v1.css,v1-reports.js:388-419,v1-api.js:58,98}`, `browser-extension/worker.js:432`
- **Description:** Child safety-exemptions view omits `bocongan.gov.vn`/`moet.gov.vn` and doesn't deduplicate; schedule-exception input lacks `min` and form reset; `v1.css` (3,615 lines) has duplicate selector/media blocks and legacy comments; `v1-reports.js` SVG chart visually renders missing-telemetry bars identically to confirmed `0 phút`; `v1-api.js` sends `Content-Type: application/json` on bodyless `GET`/`DELETE` and `pages()` assumes no `?` in `path`; `worker.js:432` strips `www.` on 2-label ccSLDs (`www.co.uk`).
- **Remediation:** Clean up opportunistically after P0/P1 fixes. · **Complexity:** Small.

#### `F-P3-05` — Automated Test Suite Deprecation Warnings (40 Warnings)
- **Severity:** `P3` · **Status:** Confirmed
- **Locations:** `backend/app/models.py` (38 `datetime.utcnow()` warnings), `passlib` argon2 version access (1), `starlette.testclient` (1).
- **Remediation:** Replace `datetime.utcnow` with `lambda: datetime.now(timezone.utc)` in `models.py` if legacy models remain. · **Complexity:** Small.

#### `F-P3-06` — Intentionally Deferred Optional Bonus Features
- **Severity:** `P3` · **Status:** Confirmed (by design)
- **Locations:** `SPEC.md` F1 (task rewards) & F5 (TOTP 2FA), `AGENTS.md` line 66.
- **Description:** Both are explicitly optional bonus items deferred until all mandatory Windows x64 acceptance gates pass.

---

## 6. Potential Risks Requiring Further Testing

The following risks cannot be proven or refuted statically or on macOS alone and **must** be explicitly verified on real Windows 10/11 x64 hardware/VMs:

1. **First-paint `winfo_viewable()` false negative in `BlockNoticeManager` (`agent/notice_manager.py:308-321`):** System notices call `window.update()` before `winfo_viewable()`, whereas block notices call only `update_idletasks()`. On Windows Tk, an unmapped first-paint window may return `winfo_viewable() == False`, causing `displayed=False` and crashing `DNSProxy` via `CompanionBridge.send()`.
2. **Real Windows `LocalSystem` DPAPI & NTFS ACL inheritance across upgrades:** Especially after fixing `F-P0-01` and testing `install-windows.ps1 -Mode Update` / `-UseVersionedRelease` / `-PrepareRebootOnLock` on Windows 10 and Windows 11 x64 with a non-Admin `child-test` user.
3. **PowerShell 5.1 vs. 7 execution & AST parsing of all `packaging/*.ps1` scripts:** `test_update_windows_ps1_parses_with_powershell` is skipped on macOS, and the other 4 scripts (`build-windows.ps1`, `install-windows.ps1`, `run-windows-acceptance.ps1`, `run-windows-block2.ps1`) have no pytest AST tests yet.
4. **Live Chrome + Edge Secure DNS, SafeSearch, BFCache, and multi-browser extension operation:** Including Chrome (never physically tested yet), DoH policy restoration on crash/uninstall, and simultaneous Chrome + Edge sessions after fixing `F-P2-04`.
5. **Physical 1-hour timing drift (`≤ ±30 s/hr`), sleep/hibernate, reboot, and fast user switching:** Especially after fixing `F-P0-03`, `F-P1-11`, and `F-P1-16`.
6. **Two-Device concurrent quota sharing, offline overspend reconciliation, and online+offline profile deletion/wipe:** Never physically executed yet (`F-P0-05`).
7. **Open instructor-level specification interpretations (`AGENTS.md` #3, #24, #26, #35):**
   - Native Windows lock preventing same-device browser access to `tongdai111.vn`/school sites during quota lock (NT6).
   - Final 60 seconds of quota treated as the saving grace period rather than +60 extra seconds (F1.4).
   - Vanilla ES-module HTML/JS vs. SPEC §2.2's illustrative Jinja2+HTMX/React note.
   - 50-domain blocking corpus + 20-domain educational set vs. Appendix's 60-entry breakdown (both now satisfied via `corpus.json`).

---

## 7. Prioritized Remediation Roadmap

The smallest, highest-value ordered plan to reach release readiness without unnecessary refactoring:

### Wave 1 — Security & Stability Blockers (~1.0 day)
1. **`F-P0-03`:** Remove `self._lock = threading.RLock()` in `agent/time_enforcer.py:200` and wrap `SyncEngine` policy/counter updates under `TimeEnforcer._lock`.
2. **`F-P0-02`:** Sanitize/canonicalize non-allowlisted `.exe` names before `BlockExplanation`/`ActivityEvent` in `agent/app_enforcer.py` and prevent `ValidationError` from escaping `_app_loop()` or skipping `process.terminate()`.
3. **`F-P0-01` + `F-P1-08`:** Fix `/kids/` + `OGK-Agent-Windows.zip` + `setup_wizard.py` + `CaiDat_MayCon.bat` so `OGKAgentService` (`LocalSystem`) is *only* installed from an ACL-protected `C:\Program Files\OGK-Agent` directory, `ca_file` is copied into `%ProgramData%\OGK-Agent`, `sc.exe failure` + `failureflag 0` succeed, Tk mutations stay on the main thread (`F-P1-11`), and UAC CWD + double-wizard launch are fixed.
4. **`F-P0-04`:** Pin/lock household origin in `browser-extension/worker.js` + remove legacy `http://` connect path so external websites cannot hijack the extension.
5. **`F-P1-01`, `F-P1-02`, `F-P1-03`:** Delete `m.Pairing` on `revoke()`; never pre-complete a new `DeletionWipe` from an old manual wipe; complete `POST commands/wipe-ack` before tearing down `AgentService`.

### Wave 2 — Core Reliability, Concurrency & UX Integrity (~1.0 day)
6. **`F-P1-04` + `F-P1-05` + `F-P1-06`:** Move Argon2id & ZIP hashing out of SQLite `BEGIN IMMEDIATE`, switch read-only `GET` endpoints to `read_transaction`, prune expired `v1_device_tokens`, and align `core_reports.py` timezone with `QuotaPeriodState`.
7. **`F-P1-07` + `F-P1-09`:** Fix `agent/child_tray.py:51` (`childStatuses`) and broken `test_legacy_safety.py` assertions; stop `backend/serve.py` prompting for legacy `MMT_PARENT_PASSWORD` when v1 is provisioned + warn on DHCP SAN drift.
8. **`F-P1-10` + `F-P1-11` + `F-P1-12` + `F-P1-16`:** Harden `DNSProxy` TCP/UDP `OSError` and underscore CNAMEs; add `SvcShutdown` and graceful `refresh_pending` offline fault; fix tray `503` heartbeat starvation and outbox `conflict` quarantine; preserve cached enforcement on offline reboot and standby cleanly across user logoff.
9. **`F-P1-13` + `F-P1-14` + `F-P1-15`:** Fix companion `limit_seconds` + child hero missing-telemetry display; fix extension `notices.js` `item.ts`/`blocked_app`, offline queue starvation, and `device_id` propagation; fix parent 3s poller `<details>` collapse, report date clamping, 422 array formatting/validation, and expired-session `logout()`.

### Wave 3 — Hardening, Hygiene & Docs (~0.5 day)
10. Close `F-P2-01` (Host header validation), `F-P2-02` (disable `/api/v1/docs` + add security headers), `F-P2-03` (username oracle + audit gaps), `F-P2-04` (`Z` vs `+00:00`, `pending` ACK, `/events/batch` bounds/PSL, request ordering, multi-browser extension tokens), `F-P2-05` (signing-key rotation in `dashboard.review()`), `F-P2-09` (uninstall DNS rollback + `bootstrap.json` cleanup + disable legacy UDP 8889), `F-P2-10` (multi-device approval target + root `/`), `F-P2-11` (fonts/contrast/jargon), `F-P2-13` (acceptance script exit codes + `clock_rollback` assertion), and `F-P2-14` (doc sync + missing tests).

### Wave 4 — Native Windows 10/11 x64 Release Acceptance (`F-P0-05`, ~1.0–1.5 days)
11. Execute full Windows 10/11 x64 build, guided install/update/uninstall, automated harnesses, Chrome + Edge verification, 1-hour stopwatch, and Two-Device Demo; record all signed-off evidence in `docs/windows-acceptance.md`.

---

## 8. Release-Blocking Issues

The following items **must** be resolved and verified before tagging a release:

- [ ] **`F-P0-01`**: Eliminate `LocalSystem` installation from user-writable folders in `/kids/` + `setup_wizard.py`; fix `sc.exe failure` + `failureflag 0` + `ca_file` staging.
- [ ] **`F-P0-02`**: Fix `AppEnforcer` `ValidationError` bypass/crash on renamed executables with special/Unicode characters.
- [ ] **`F-P0-03`**: Fix `TimeEnforcer` overwriting `self._lock` on every tick and unsynchronized `SyncEngine` counter mutations.
- [ ] **`F-P0-04`**: Prevent arbitrary websites from hijacking the browser extension origin and exfiltrating browsing history.
- [ ] **`F-P1-01`**: Prevent pre-revocation pairing codes from un-revoking revoked devices.
- [ ] **`F-P1-02` & `F-P1-03`**: Fix child deletion wipe pre-completion bug and agent `wipe-ack` shutdown cancellation race.
- [ ] **`F-P1-04`**: Stop holding SQLite `BEGIN IMMEDIATE` across Argon2id, ZIP hashing, and read-only `GET` endpoints.
- [ ] **`F-P1-07`**: Restore green `pytest` on `HEAD` and use child-friendly request status labels in `child_tray.py`.
- [ ] **`F-P1-08` & `F-P1-09`**: Fix `CaiDat_MayCon.bat` UAC CWD/double-wizard bugs and `backend/serve.py` unconditional legacy password prompt.
- [ ] **`F-P1-10`, `F-P1-11`, `F-P1-12`, `F-P1-16`**: Fix `DNSProxy` crashes/underscore CNAMEs, `SvcShutdown`, `refresh_pending` crash loop, Tk thread safety, `503`/outbox starvation, and offline-reboot/logoff behavior.
- [ ] **`F-P1-13`, `F-P1-14`, `F-P1-15`**: Fix companion `+15m` limit display, child missing-telemetry hero, extension popup timestamps/offline queue/appeal `device_id`, and parent dashboard polling/report-422/logout defects.
- [ ] **`F-P0-05`**: Execute and record native Windows 10/11 x64 (`AMD64`), Chrome + Edge, 1-hour stopwatch, and Two-Device Demo acceptance evidence.

---

## 9. Remaining Manual Verification Tasks (Native Windows 10/11 x64)

Execute **after** Waves 1–3 pass 100% of Python (`430+`) and Node (`32+`) tests:

1. **W1 — Native `AMD64` Build, Guided Install, Upgrade, DPAPI & ACLs:**
   - Build on native Windows 10/11 x64 (`AMD64`) via `packaging/build-windows.ps1`; verify `design-system/generate.py --check`, `OGK-Agent.exe self-check`, and `OGK-Agent-Windows.zip` contents.
   - Run clean install via both `packaging/CaiDat_MayCon.bat` (non-elevated double-click → UAC) and `/kids/` download flow; verify binary is installed under `C:\Program Files\OGK-Agent` with `SYSTEM`/`Administrators` Full Control and `Users` Read/Execute only.
   - Run `run-windows-acceptance.ps1 -Stage Preflight,Service,Tests` and `run-windows-block2.ps1 -Stage Acls` under both Administrator and non-Admin `child-test` accounts (`LocalSystem` DPAPI rejects interactive user; `child-test` denied writes to `Program Files\OGK-Agent` and `ProgramData\OGK-Agent`).
   - Run `install-windows.ps1 -Mode Update` (plus `-UseVersionedRelease`) while service is running and verify zero data/config loss.
2. **W2 — DNS, SafeSearch, Real Public Education & Chrome + Edge Extension:**
   - Run `run-windows-acceptance.ps1 -Stage DNS`: verify `blocked_50` ≥48/50 `REFUSED`, real `education_20` 20/20 `NOERROR`+answers, `tongdai111.vn` `NOERROR`+answers, all 6 Appendix groups pass, and SafeSearch `CNAME`/`A`/`AAAA` pass.
   - Verify Google & Bing SafeSearch via both `nslookup` AND live **Chrome** + **Edge** browsing; verify Secure DNS policy management and clean restoration after stop, crash, and uninstall.
   - Load `browser-extension/` in both **Chrome** and **Edge** simultaneously on the same child device; verify blocked-page `blocked.html` → `/child/` appeal prefill, popup notice timestamps, cached-page/BFCache blocking, and logout/expiry timing continuity.
   - Verify live packet/log capture shows zero third-party telemetry.
3. **W3 — Physical 1-Hour Timing, Quotas, Schedule, Warnings & Clock Tamper:**
   - Measure 1-hour continuous + idle (>5 min) + lock-screen session against a physical stopwatch (`drift ≤ ±30 s/hr`).
   - Verify 3-minute daily quota lock (at 180 s), 10/5/1-min warnings + warning re-arm after `+15m` grant, and companion daily limit progress bar reflecting `+15m`.
   - Verify 7×48 schedule boundary locks within `≤ 5 s` with readable pre-lock explanation; verify urgent `lock_now`/`unlock`/`add_15m` within `≤ 5 s` and policy updates within `≤ 60 s`.
   - Run `-3h` clock tamper test (`run-windows-block2.ps1 -Stage ClockTamper`) and confirm both quota preservation **and** recorded `clock_rollback` security event.
   - Verify sleep/resume, offline reboot (cached policy remains enforced without speculative reset), and child logoff → re-logon continuity.
4. **W4 — App Identity, Visibility Stop & Offline Harnesses:**
   - Verify renamed executable (`notepad.exe` → `game.exe`, `#game.exe`, `tròchơi.exe`) blocked by enrolled SHA-256 with visible explanation (reason + author) and zero service crash; verify multi-rename app budget & shared app-group budgets.
   - Verify genuine Win32 tray icon (visible & overflow), Explorer restart recovery, and `≤ 15 s` visibility-failure stop without SCM restart (`failureflag 0`).
   - Execute physical 7-day fail-open + local parent recovery harness and 100-MiB queue pressure harness (including submitting a child appeal under pressure).
5. **W5 — Two-Device Manual Demo, Simultaneous Deletion Wipe & Clean Uninstall:**
   - Run two native Windows 10/11 x64 child devices bound to one child profile on the LAN HTTPS server.
   - Demonstrate shared online quota (2 device-seconds/second), offline concurrent usage + exact once-only reconciliation on reconnect, and consistent parent/child reports + audit logs.
   - Trigger `"Xóa toàn bộ dữ liệu của con tôi"` with Device 1 online and Device 2 offline; verify immediate server erasure, online Device 1 wipe + ACK, pending wipe status for Device 2, offline Device 2 reconnect wipe + ACK, and non-resurrection of late uploads.
   - Perform clean uninstall (`OGK-Agent.exe stop` + `remove` + `CaiDat_MayCon.bat` option 4, including after a simulated unclean stop) and confirm zero leftover service, restored DNS/DoH settings, clean `Program Files`/`ProgramData`, and successful clean reinstall.
