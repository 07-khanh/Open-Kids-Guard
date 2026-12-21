# Project Progress

> **Audit Date:** 2026-12-21 · **Audited Commit:** `112dcc3` (`main`)  
> **Authoritative Baseline:** [SPEC.md](./SPEC.md) (University Assignment Specification) and [AGENTS.md](./AGENTS.md) (Approved Engineering Decisions).  
> **Audit Policy:** Evidence-based inspection of actual production execution paths. No production code, tests, live databases, or existing docs were modified during this audit.

---

## 1. Executive Summary

### Current Implementation Status
Open Kids Guard (OGK) has a strong architectural and security foundation: the v1 FastAPI/SQLite backend (`backend/app/routers/core.py`, `services/`), pinned TLS 1.2+ transport (`agent/secure_transport.py`), Ed25519 signed policies (`shared/contracts/policy.py`), AES-GCM/DPAPI encrypted local cache (`agent/local_cache.py`), `LocalSystem` Windows service + user-session Win32 tray companion (`agent/windows_service.py`, `agent/child_tray.py`, `agent/loopback.py`), loopback UDP/TCP DNS proxy (`agent/dns_proxy.py`), Chrome/Edge navigation-blocking extension (`browser-extension/`), and 100%-inventoried `PRIVACY.md` (110/110 `v1_*` columns documented) are implemented and backed by **391/392 passing Python tests on macOS** (`392/392` on Windows ARM64 VM) and **24/24 passing Node tests**.

### Major Findings
Tracing actual production paths uncovered **2 P0 (Critical)**, **7 P1 (High)**, **7 P2 (Medium)**, and **3 P3 (Low)** issues—including **all 12 targeted hypotheses (A–L)** confirmed (with H qualified by execution). **Step 1 (`P0-1` + `P1-4`) is now fixed and verified**; remaining open issues are **1 P0**, **6 P1**, **7 P2**, and **3 P3**:
1. **Resolved in Step 1 (`P0-1`, `P1-4`):** Foreground `app_stop`/`domain_query` intervals now coalesce to 60 s checkpoints (60× storage reduction: 60 events/hr vs. 3,600) with zero lost seconds or sub-second fractional carry on rapid switching/idle/midnight; zero-duration DNS `domain_query` events coalesce on a 60 s per-domain cooldown (never suppressing `blocked_domain`); `GET /agent/transparency/{kind}` now uses WAL read-only transactions with bounded `since_ts` (48 h events window) and idle-skip 5-min refresh.
2. **Native Windows 10/11 x64 Acceptance Unexecuted (`P0-2`):** All live Windows runs so far occurred on **Windows 11 Home ARM64 in UTM** (Edge only, single device). Native `AMD64`, Chrome, 1-hour stopwatch accuracy (`≤ ±30 s/hr`), 7-day fail-open, 100-MiB queue, clean uninstall/reinstall, and Two-Device Demo remain unverified.
3. **Six Remaining P1 Functional/Compliance Defects (`P1-1`–`P1-3`, `P1-5`–`P1-7`):** Worst-case policy propagation latency > 60 s (`~61–64 s`), quota warnings never re-arming after `+15m` grants, per-app daily budget bypass via renaming across multiple filenames, DNS acceptance script passing on `NXDOMAIN`/`SERVFAIL` with 100% synthetic `.example` corpora, incomplete audit logging (`create_child`, `create_pairing`, `data_deleted`), and missing F3 `locked` events on manual parent locks.

### Submission Readiness
**NOT YET SUBMISSION-READY.** Codebase is roughly **80–85% functionally complete**, with strong cryptography, privacy minimization, and transparency invariants, but requires **~3–5 focused engineering days** to resolve `P0-1`, `P1-1`–`P1-7`, and key `P2` items, plus **1–2 days** of physical **native Windows 10/11 x64 (`AMD64`) + Two-Device** acceptance testing and final report/defense preparation.

---

## 2. Requirement Coverage Matrix

Status legend: `Fully implemented and verified` · `Implemented but insufficiently verified` · `Partially implemented` · `Incorrectly implemented` · `Missing` · `Not applicable`.

| Req ID | Priority | Status | Evidence (Static / Executed) | Remaining Work |
| --- | --- | --- | --- | --- |
| **NT1** Visible operation & startup notice | Mandatory | Implemented but insufficiently verified | Verified by execution (pytest + ARM64 VM): Win32 tray icon, startup notice, 15 s visibility stop (`7.6 s` measured), SCM `failureflag 0`. `agent/anti_tamper/windows_service.py` still holds an unretired auto-restart script (`P2-5`). | Retire/remove `agent/anti_tamper/{windows,systemd}_service.py`; verify on native Windows x64. |
| **NT2** Data minimization & prohibited items | Mandatory | Fully implemented and verified | Verified by execution & static inspection: closed 7-field F3 schema (`shared/contracts/events.py:26-45`), PSL minimization, no content inspection/keylogging/screenshots/third-party telemetry, 110/110 `v1_*` columns in `PRIVACY.md`. | Verify live packet/log capture on native x64 shows zero third-party telemetry. |
| **NT3** Child voice (requests & appeals) | Mandatory | Implemented but insufficiently verified | Verified by execution (pytest + Node + ARM64 VM): tray & `/child/` appeal/more-time forms, durable offline queue, atomic parent review & encrypted feedback. | Verify live Chrome/Edge + native x64. |
| **NT4** Explainable enforcement | Mandatory | Implemented but insufficiently verified | Verified by execution (pytest + ARM64 VM): app/DNS/lock notices with reason + rule author, 3 s pre-lock pause (`1f1c17c`), extension `blocked.html` + companion fallback. | Verify native x64 + Chrome; address `P2-4` SafeSearch `AAAA` false fault. |
| **NT5** Two-way reporting & audit transparency | Mandatory | Partially implemented | Shared `/reports`, `/audit`, `/requests` rendered identically (`v1-reports.js`). Bounded 48 h transparency sync & read-only WAL endpoint fixed (`P0-1`). **Remaining:** missing audit events (`P1-6`), raw JSON in child tray audit view (`P2-7`). | Fix `P1-6`, and verify live parent/child parity on native x64. |
| **NT6** Emergency access & permanent exemptions | Mandatory | Implemented but insufficiently verified | `PERMANENT_SAFE` (`tongdai111.vn`, `moet.gov.vn`, `bocongan.gov.vn`) + parent `school_portals` enforced before all blocks (`domain_filter.py:90,115-116`, `app_enforcer.py:174`); native Windows lock preserves OS emergency calls. | Confirm instructor stance on in-lock website access (`AGENTS.md` #26); verify `tongdai111.vn` with valid `NOERROR`+answers (`P1-5`) on native x64. |
| **F1.1** Weekday & weekend daily quotas | Mandatory | Implemented but insufficiently verified | Verified by execution (pytest + ARM64 VM `v49` 660 s lock). Multi-device quota uses per-device policy row (`P2-6`). | Verify 3-min quota lock on native x64 & two-device consistency (`P2-6`). |
| **F1.2** Weekly 7×48 schedule (≤5 s lock) | Mandatory | Implemented but insufficiently verified | Verified by execution (pytest 7-day tests + ARM64 VM 3 s popup + native lock). | Stopwatch ≤5 s boundary verification on native x64. |
| **F1.3** Active-only timing (idle >5 m / locked excluded, ≤±30 s/hr) | Mandatory | Implemented but insufficiently verified | Verified in unit tests (`test_agent_enforcement.py`): idle cutoff, coalesced intervals, and rapid-switch fractional attribution (`P1-4` fixed). | Execute physical 1-hour stopwatch test on native x64 (`P0-2`). |
| **F1.4** 10/5/1-min warnings & 60 s grace | Mandatory | Incorrectly implemented | Works on first countdown; **reproduced defect (`P1-2`):** warnings never re-arm after `+15m` grants/quota increases and 10m/5m are capped by base `quota`. | Fix `P1-2` + regression tests; confirm instructor interpretation of final-60 s grace (`AGENTS.md` #24). |
| **F1.5** Clock rollback protection (-3 h) | Mandatory | Implemented but insufficiently verified | Verified by execution (pytest + ARM64 VM `-3h` check: `used_before=2711s == used_after=2711s`, `clock_rollback` emitted). | Execute on native x64 including reboot + ambiguous rollover recovery. |
| **F1.6** App-group budgets | Recommended | Partially implemented | Website categories have shared `CategoryRule` budgets, and individual apps have `AppRule.daily_limit_seconds`, but **no shared desktop app-group budget** exists (`P2-1`), and per-app budgets are bypassable via multi-rename (`P1-3`). | Fix `P1-3`; add desktop app-group budget schema & counter (`P2-1`). |
| **F1.7** Task reward mechanism | Optional | Missing | Intentionally deferred (`AGENTS.md` line 66). | Optional post-acceptance bonus (`P3-2`). |
| **F2.1** App identity & SHA-256 matching | Mandatory | Partially implemented | Block/allow SHA-256 + rename + cache invalidation verified (pytest + ARM64 VM C3); **per-app budget timing uses basename only** (`P1-3`). | Fix `P1-3`; verify standard-user termination & unreadable-binary fault on native x64. |
| **F2.2** App block explanation & safe termination | Mandatory | Implemented but insufficiently verified | `notice()` precedes `terminate()` (`app_enforcer.py:215-217`), PID-scoped, session-scoped (`WindowsProcesses`). | Verify on native x64 under standard child account (`P0-2`). |
| **F2.3** Local DNS proxy `127.0.0.1:53` & subdomain filtering | Mandatory | Implemented but insufficiently verified | UDP/TCP IPv4+IPv6, CNAME/DNAME checking, TTL cache, Winsock `SIO_UDP_CONNRESET`, in-place filter reload verified (pytest + ARM64 VM). Acceptance script flawed (`P1-5`). | Fix `P1-5`; verify port conflict, Chrome/Edge Secure DNS, and crash/uninstall rollback on native x64. |
| **F2.4** 6-category classification (≥200 entries) & age 6–11 defaults | Mandatory | Implemented but insufficiently verified | `categories.csv` has **421** entries across all 6 categories (182 real + 239 `.example`), age 6–11 defaults (`defaults_6_11()`). Corpus uses 0 real education/social/games domains (`P1-5`); docs say 422 (`P3-1`). | Add real safe public domains to acceptance corpus (`P1-5`); fix doc count (`P3-1`). |
| **F2.5** SafeSearch DNS enforcement | Mandatory | Implemented but insufficiently verified | Google (`forcesafesearch.google.com`) & Bing (`strict.bing.com`) verified via `dnspython` on ARM64 VM; **not verified in browsers** (`P0-2`); potential `AAAA` false `SERVFAIL` (`P2-4`). | Fix `P2-4`; verify via `nslookup` AND Edge/Chrome browsers on native x64. |
| **F3.1** Exact 7-field F3 event schema & completeness | Mandatory | Partially implemented | Schema closed & enforced (`shared/contracts/events.py`). Coalesced 60 s intervals, DNS query coalescing, and switch attribution fixed (`P0-1`, `P1-4`). **Remaining:** manual lock emits no `locked` event (`P1-7`). | Fix `P1-7`. |
| **F3.2** Parent daily/weekly charts, top 10 apps/domains, blocks, requests | Mandatory | Implemented but insufficiently verified | Backend (`core_reports.py`) + shared `<meter>` bar charts & tables (`v1-reports.js`) verified in pytest/Node/ARM64 Edge. | Verify Chrome + mobile layout + live attribution accuracy after `P0-1`/`P1-4`. |
| **F3.3** Child `'Hôm nay em đã dùng gì'` friendly view | Mandatory | Implemented but insufficiently verified | `/child/` shows Vietnamese/English summary cards with SVG icons + shared reports; tray companion shows plain Tk text with raw JSON audit (`P2-7`). | Improve tray audit formatting & child sign-in UX (`P2-7`); verify native x64. |
| **F3.4** 90-day auto-retention & simultaneous server+agent deletion | Mandatory | Partially implemented | Startup+hourly `retention.worker()` + CLI + atomic `delete_child()` + offline pending-wipe receipts + 60× storage reduction & bounded sync (`P0-1` fixed: 30-day offline volume `< 10 MiB`). **Remaining:** deletion writes no `data_deleted` audit (`P1-6`). | Fix `P1-6`; verify online+offline two-device wipe on native x64 (`P0-2`). |
| **F3.5** Accurate `PRIVACY.md` field table | Mandatory | Fully implemented and verified | Verified by script: 110/110 `v1_*` SQL columns + all JSON/wire/local fields documented with purpose, retention, protection, and role access. | Re-verify after any schema edits (e.g., `P1-6`, `P2-1`). |
| **F4.1** `1 parent : n children : m devices` & enrollment | Mandatory | Implemented but insufficiently verified | Schema + API + 8-char 10-min pairing + Decree 13 consent verified in pytest + ARM64 VM. | Verify multi-child/two-device on native x64 (`P0-2`). |
| **F4.2** Policy ≤60 s & urgent commands ≤5 s | Mandatory | Incorrectly implemented | Urgent WSS commands verified (`646–3038 ms` on ARM64 VM). **Defect (`P1-1`):** policy propagation relies solely on 60 s heartbeat -> **worst-case ~61–64 s > 60 s SLA**. | Fix `P1-1` (WSS wake-up or ≤45 s poll); measure stopwatch on native x64. |
| **F4.3** Versioned, integrity-verified policies | Mandatory | Fully implemented and verified | Ed25519 canonical signing, monotonic version, rollback/tamper rejection, key overlap rotation verified in pytest (`test_trust_rotation.py`, `test_server_core.py`). | Re-verify live rotation on native x64. |
| **F4.4** Complete audit log (who, when, IP, before/after) | Mandatory | Partially implemented | Policy, enrollment, revocation, PIN reset, commands, request reviews audited. **Missing (`P1-6`):** `create_child`, `create_pairing`, `delete_child` (`data_deleted`). | Fix `P1-6` + regression tests. |
| **F4.5** Offline operation & idempotent reconciliation | Mandatory | Implemented but insufficiently verified | Cached policy, local counter, idempotent batch upload, 7-day fail-open, and 30-day coalesced queue sizing (`<10 MiB` vs. 100 MiB cap, `P0-1` fixed) verified in pytest. | Execute physical native x64 & two-device offline tests (`P0-2`). |
| **F5.1** Parent & PIN auth (Argon2id, ≥10 chars, 5-fail/15 m lock, IP limit) | Mandatory | Fully implemented and verified | Verified by execution (`test_server_core.py`, `test_pin_extension.py`): Argon2id (`64 MiB`, `t=3`, `p=2`), persistent SQLite lockout & IP throttling (`20/15m`). Optional TOTP deferred (`P3-2`). | None for mandatory; verify live browser lockout UX if desired. |
| **F5.2** Sessions & CSRF (12 h, HttpOnly/Secure/SameSite=Lax) | Mandatory | Fully implemented and verified | Verified by execution (`core_auth.py:62-96`, `routers/core.py:33,45,127-129`, `test_v1_dashboards.py`). | Verify across Chrome + Edge on native x64. |
| **F5.3** TLS 1.2+ & certificate/SPKI pinning | Mandatory | Fully implemented and verified | Verified by execution (`test_trust_rotation.py`, `test_agent_provisioning.py`, `backend/serve.py`): TLS 1.1 rejected, SPKI pin checked pre-credentials on HTTPS & WSS. | Verify CA trust + rotation on native x64. |
| **F5.4** Device identity (15 m access, 30 d rotating refresh, revocation) | Mandatory | Fully implemented and verified | Verified by execution (`core_auth.py:139-165`, `test_server_core.py`): hashed tokens, reuse detection revokes family, device revocation invalidates access/PIN/extension. | Verify token rotation across reconnect on native x64. |
| **F5.5** Encrypted sensitive storage (AES-GCM, DPAPI/env keys) | Mandatory | Implemented but insufficiently verified | Server AES-GCM + env keys & local `LocalCache` AES-GCM + SYSTEM DPAPI verified in pytest + ARM64 VM (`LocalSystem DPAPI Isolation PASS`). | Verify DPAPI isolation & ACL inheritance on native Windows x64 (`P0-2`). |
| **F5.6** RBAC (`parent`, `child-view`, `admin`) & query-level IDOR protection | Mandatory | Fully implemented and verified | Verified by execution (`core_auth.py:107-126`, `test_server_core.py`, `test_v1_dashboards.py`): query-scoped ownership checks; `admin` denied child activity (`403`). | Keep verified if new endpoints are added. |
| **F5.7** Local privilege separation & ACLs | Mandatory | Implemented but insufficiently verified | `LocalSystem` service + unprivileged user companion over authenticated `127.0.0.1:8765` IPC; ARM64 VM `child-test` ACL denial PASS. | Verify on native Windows x64 (`P0-2`). |
| **F5.8** Anti-abuse / no stealth mode | Mandatory | Implemented but insufficiently verified | No hidden mode; stop-on-no-visible-icon verified (`7.6 s` on ARM64 VM). Legacy unretired `agent/anti_tamper/windows_service.py` script must be retired (`P2-5`). | Clean up `P2-5`; verify on native x64. |

---

## 3. Confirmed Issues

### P0 — Critical

#### `P0-1` — **[RESOLVED in Step 1]** Unbounded 1-Second Activity Emission & Full-History 60-Second Transparency Sync Breaks 90-Day & 30-Day/100-MiB Scalability
- **Status:** **Resolved & Verified (2026-12-21)** — Coalesced foreground `app_stop`/`domain_query` intervals to 60 s checkpoints (`agent/enforcement_worker.py`), added 60 s per-domain zero-duration `domain_query` coalescing without suppressing `blocked_domain` (`agent/dns_proxy.py`), switched `GET /agent/transparency/{kind}` to WAL read-only transactions with `since_ts` & `limit` (`backend/app/routers/core.py`, `core_auth.py`), and bounded `SyncEngine.sync_outbox_and_views()` to a 48 h events window + 5-min idle refresh (`agent/sync_engine.py`). Covered by new regression tests in `test_agent_enforcement.py`, `test_dns_proxy.py`, and `test_agent_service.py` (30-day offline queue `< 10 MiB`).

#### `P0-2` — Native Windows 10/11 x64 (`AMD64`), Chrome, 1-Hour Accuracy, and Two-Device Release Gates Remain Unverified
- **Related Requirement:** `SPEC.md` Platform (Windows 10/11 x64), F1–F5 acceptance criteria, `AGENTS.md` Milestones 3–14 & #35.
- **Severity:** **P0 — Critical**
- **Location:** `docs/windows-acceptance.md:45-290, 484-510`.
- **Root Cause:** Physical testing to date ran on a single **Windows 11 Home ARM64 Build 26300** VM in UTM with Edge only.
- **Expected Behavior:** Recorded pass evidence on **native Windows 10/11 x64 (`AMD64`)** for bundle build, guided install/upgrade, DPAPI/ACL isolation, Chrome + Edge browser filtering/SafeSearch, physical 1-hour stopwatch accuracy (`≤ ±30 s/hr`), 7-day fail-open & 100-MiB queue harnesses, clean uninstall/reinstall, and the **Two-Device Manual Demo**.
- **Actual Behavior:** All native `AMD64` checklist boxes in `docs/windows-acceptance.md` remain `[ ]`.
- **Recommended Correction:** Execute `packaging/build-windows.ps1`, `install-windows.ps1`, `run-windows-acceptance.ps1 -Stage All`, `run-windows-block2.ps1 -Stage All`, Chrome checks, 1-hour stopwatch test, and Two-Device Demo on native Windows 10/11 x64 hardware/VM after fixing `P0-1` and `P1-1`–`P1-7`.
- **Required Regression Tests:** Recorded native `AMD64` evidence logs & timestamps in `docs/windows-acceptance.md`.
- **Dependencies & Risk:** Depends on completing `P0-1` and `P1-1`–`P1-7` first so acceptance runs against the fixed build. Requires access to native x64 Windows machine(s).
- **Estimated Effort:** 1.0–1.5 days (execution & evidence capture).

---

### P1 — High

#### `P1-1` — Policy Propagation Worst-Case Latency Exceeds Mandatory 60-Second Deadline
- **Related Requirement:** F4 (*"Thay đổi chính sách trên dashboard có hiệu lực trên máy trẻ trong vòng 60 giây"*), `AGENTS.md` Milestone 8.
- **Severity:** **P1 — High**
- **Location:** `agent/sync_engine.py:363-365, 446-460` (`SyncEngine.cycle`, `heartbeat_loop`), `backend/app/routers/core.py:261-265, 382-410` (`policy_update`, `command_socket`).
- **Root Cause:** Policy updates are discovered **only** on `heartbeat_loop()`'s fixed 60-second timer (`timeout=max(0, 60 - elapsed)`). When a policy is published immediately after a heartbeat (`t = 0.01 s`), the agent waits `~59.99 s`, then performs `POST /heartbeat` + `GET /policy` + Ed25519 verify + `PRAGMA synchronous=FULL` SQLite write + `EnforcementWorker` restart + next 1 s tick = **`~60.7–64 s` (> 60 s SLA)** even with zero packet loss (and longer if an access token refreshes mid-cycle).
- **Expected Behavior:** Connected devices receive and apply a newly published policy **strictly within ≤60 s in the worst case** (ideally ≤5 s when WebSocket is connected, and ≤45 s via polling fallback).
- **Actual Behavior:** Worst-case propagation exceeds 60 s by design; observed single non-worst-case ARM64 VM measurement was already `51.7 s` (`docs/windows-acceptance.md:467`).
- **Supporting Evidence:** Static trace of `agent/sync_engine.py:456` (`timeout=max(0, 60 - ...)`) + `backend/app/routers/core.py:261-265` (no WSS wake-up signal).
- **Recommended Correction:** Keep the 60 s heartbeat cadence contract (`HeartbeatResponse.heartbeat_interval_sec = 60`), AND either (a) push a lightweight policy-version notification over `/api/v1/commands` WSS (or a dedicated WSS event type handled in `websocket_loop` by calling `self.wakeup.set()`, triggering immediate `GET /policy`), or (b) run a lightweight version check / reduce effective wake-up margin so worst-case connected sync is `<5 s` (WSS) and fallback polling stays safely `<50 s`. Preserve frozen `Command` schema backward compatibility!
- **Required Regression Tests:** Unit + integration test measuring policy publish immediately after a heartbeat -> applied on `DNSProxy` and `EnforcementWorker` in `<5 s` (WSS connected) and `<55 s` (WSS disconnected).
- **Dependencies & Risk:** Low risk if WSS push uses an explicit non-command envelope or `policy_version` check while preserving `Command` message parsing.
- **Estimated Effort:** 0.5 day.

#### `P1-2` — 10/5/1-Minute Quota Warnings Never Re-Arm After `+15m` Grants or Quota Increases (and Base-Quota Cap Blocks Warnings)
- **Related Requirement:** F1 (*"Cảnh báo trước 10, 5 và 1 phút; có khoảng ân hạn 60 giây"*), `AGENTS.md` #24/#25.
- **Severity:** **P1 — High**
- **Location:** `agent/time_enforcer.py:165-170` (`TimeEnforcer._tick_locked`).
- **Root Cause:**
  1. `self.state.warned` is only cleared on midnight rollover (`lines 154, 162`) and quota reset (`sync_engine.py:350`). When `+15m` (`add_15m`) or a higher policy quota raises `remaining` back above `600`/`300`/`60` s, previously fired thresholds stay in `self.state.warned` and **never fire again**.
  2. Line 169 checks `0 < remaining <= t <= quota` against **base** `quota` (excluding grants). If base quota is `180 s` (3 min) and parent grants `+15m` (`+900 s`), `remaining` becomes `956 s`, yet `600 <= 180` and `300 <= 180` evaluate `False`, permanently suppressing 10-min and 5-min warnings.
- **Expected Behavior:** Whenever `remaining` rises strictly above threshold `t` (due to `+15m` grant or policy quota increase), `t` is removed from `self.state.warned`; thresholds compare against `effective_quota = max(quota, remaining)` (or authoritative snapshot `limit_seconds`).
- **Actual Behavior (Verified by Execution):** Isolated reproduction with 180 s base quota -> 1-min warning fired at 120 s (`warned={60}`) -> `+900 s` grant (`remaining=956 s`) -> ticking from `956 s` down to `0 s` produced **`warnings = []`** (zero 10m, 5m, or 1m warnings) before locking at `0 s`.
- **Recommended Correction:** In `TimeEnforcer._tick_locked`:
  1. Discard any threshold `t` from `self.state.warned` where `remaining > t` (re-arming thresholds when budget rises above them).
  2. Track `effective_quota` (e.g., `max(quota, int(self.state.used_seconds + remaining))` or expose snapshot `limit_seconds`) so `t <= effective_quota` allows 10m/5m warnings after grants.
- **Required Regression Tests:** Unit tests for (a) 3-min quota -> 1m warning -> `+15m` grant -> all 10m, 5m, 1m warnings fire cleanly before final lock; (b) policy quota increase re-arms thresholds; (c) steady countdown without grant still fires each warning exactly once.
- **Dependencies & Risk:** Very low risk; self-contained in `agent/time_enforcer.py`.
- **Estimated Effort:** 0.25 day.

#### `P1-3` — Per-App Daily Budget Bypass via Multi-Filename Renaming (Timing vs. Enforcement Identity Mismatch)
- **Related Requirement:** F1/F2 (*"đối chiếu tên tiến trình kèm mã băm SHA-256 của tệp thực thi"*, `AGENTS.md` #27).
- **Severity:** **P1 — High**
- **Location:** `agent/app_enforcer.py:139-189` (`AppTiming`, `AppEnforcer.decision`), `agent/enforcement_worker.py:87-111` (`EnforcementWorker.step`).
- **Root Cause:** `EnforcementWorker.step()` calls `self.app_timing.add(day, name, delta)` keyed **only by executable basename (`name.casefold()`)** without resolving the foreground binary's SHA-256. `AppEnforcer.decision(name, digest)` sums only `{name.casefold(), rule.process_name.casefold()}`—ignoring usage accumulated under any *other* alias of the same enrolled `sha256`.
- **Expected Behavior:** All active foreground time of an enrolled binary (matched by SHA-256 OR enrolled `process_name`) accumulates against the same canonical rule/hash budget regardless of how many filenames it is copied or renamed to.
- **Actual Behavior (Verified by Execution):** Enrolled rule `game.exe` (`sha256=H`, `daily_limit_seconds=600`): running `a.exe` (hash `H`) for `480 s` + `b.exe` (hash `H`) for `480 s` = **`960 s` total (> 600 s limit)**, yet `AppEnforcer.decision('b.exe', H)` returned **`None` (allowed / bypassed)**.
- **Recommended Correction:** Key `AppTiming` by canonical rule identity (enrolled `sha256` when foreground process matches an enrolled rule's hash or name, resolved via `ExecutableHashes` on foreground change or from `scan_apps`'s verified PID->hash map), while retaining basename fallback for non-enrolled apps. Preserve `PRIVACY.md` minimization (never store full file paths).
- **Required Regression Tests:** Unit test accumulating `400 s` on `a.exe` (hash `H`) + `250 s` on `b.exe` (same hash `H`) -> blocked at `600 s` total; also `400 s` on `a.exe` + `250 s` on original `game.exe` -> blocked at `600 s`.
- **Dependencies & Risk:** Low-medium risk; ensure foreground PID executable path lookup (`WindowsSession.foreground_exe` / `psutil`) stays off the asyncio event loop and handles `AccessDenied` safely.
- **Estimated Effort:** 0.5 day.

#### `P1-4` — **[RESOLVED in Step 1]** Frequent Foreground App/Tab Switching Discards Fractional Time and Drops Full Transition Ticks
- **Status:** **Resolved & Verified (2026-12-21)** — `EnforcementWorker.step()` & `flush()` (`agent/enforcement_worker.py`) now attribute every active delta without skipping transition ticks, preserve bounded per-target fractional carry across switches (`_pending_fraction` with IEEE-754 rounding guard), attribute pre-idle clipped deltas before flushing, and flush cleanly on lock, midnight rollover, and shutdown. Verified by `test_foreground_coalescing_1_hour_volume_and_rapid_switch_fractional_attribution` (20 s rapid 1 s alternating -> `10 s + 10 s = 20 s`; 12 s rapid 0.6 s alternating -> `6 s + 6 s = 12 s`).

#### `P1-5` — DNS Acceptance Harness Passes on `NXDOMAIN`/`SERVFAIL`/Empty Answers and Relies Solely on Synthetic `.example` Corpora
- **Related Requirement:** F2 (*"Chặn ≥95% trong bộ 50 tên miền kiểm thử; 0 dương tính giả trên 20 tên miền giáo dục"*, Appendix 60-entry corpus), NT6 (`tongdai111.vn`).
- **Severity:** **P1 — High**
- **Location:** `packaging/run-windows-acceptance.ps1:288-336`, `agent/dns_data/corpus.json:1-126`, `agent/dns_data/generate_corpus.py:45-46`.
- **Root Cause:**
  1. `corpus.json` uses **100% synthetic `.example` names** for `education` (20/20), `blocked_50` (50/50), `child_entertainment` (10/10), `social_media` (8/8), and `games` (7/7)—even though `categories.csv` already contains **182 real safe public domains** (98 education, 26 entertainment, 25 social, 33 games).
  2. `run-windows-acceptance.ps1:330` marks `DNS Set2 education_20 (0 FP)` as **PASS** whenever `REFUSED == 0 && errors == 0`—so **`NXDOMAIN` (which every `.example` domain returns from real upstream DNS!) and even `SERVFAIL` pass**!
  3. Line 334 marks `NT6 Hotline (tongdai111.vn)` as **PASS** whenever `rcode != 'REFUSED'`—so `SERVFAIL`/`NXDOMAIN`/empty `NOERROR` would falsely pass!
  4. `set3_appendix` groups are queried into JSON (lines 309–312) but never asserted for expected outcomes.
- **Expected Behavior:**
  - `education_20` uses 20 real, safe public educational domains (e.g., `moet.gov.vn`, `wikipedia.org`, `khanacademy.org`, etc. from `categories.csv`) and requires **`rcode == NOERROR` with ≥1 answer RR** (zero `REFUSED`, zero `SERVFAIL`, zero `NXDOMAIN`).
  - `nt6_tongdai111` requires **`rcode == NOERROR` with ≥1 answer RR** (and optionally verifies `non_exempt_111vn` is NOT exempted when blocked).
  - `blocked_50` and Appendix groups retain safe real public domains for social/games/entertainment/DoH and neutral `.example` placeholders strictly for `simulated_blocked_10` / `age_inappropriate` (honoring SPEC's prohibition against real adult domains), with explicit pass/fail reporting for all 6 Appendix groups.
- **Actual Behavior:** On live Windows runs, `education_20` returns 20× `NXDOMAIN` from upstream and prints `[PASS] DNS Set2 education_20 (0 FP) -- REFUSED=0/20; errors=0`.
- **Recommended Correction:** Update `agent/dns_data/corpus.json` (and `generate_corpus.py`) to populate `education` (20), `child_entertainment` (10), `social_media` (8), `games` (7), and the social/games portion of `blocked_50` from safe real public entries already in `categories.csv` while keeping `simulated_blocked_10` / `age_inappropriate` 100% `.example`. Tighten `run-windows-acceptance.ps1` assertions to require `NOERROR` + non-empty answers for allowed/NT6 domains and `REFUSED` for blocked/DoH domains, and evaluate all 6 Appendix groups explicitly.
- **Required Regression Tests:** Update `test_dns_proxy.py` corpus tests + add PowerShell harness logic checks (and re-run `-Stage DNS` live on Windows).
- **Dependencies & Risk:** Low risk; live `education_20` `NOERROR` check requires working internet/LAN upstream DNS during acceptance (document clearly).
- **Estimated Effort:** 0.5 day.

#### `P1-6` — Incomplete Audit Logging (`create_child`, `create_pairing`, `delete_child` / `data_deleted`) and Non-Nullable `v1_audit.child_id`
- **Related Requirement:** F4 (*"Nhật ký kiểm toán mọi thay đổi: ai, lúc nào, từ địa chỉ IP nào, giá trị cũ và mới"*), NT5.
- **Severity:** **P1 — High**
- **Location:**
  - `backend/app/routers/core.py:181-186` (`create_child` — no `audit()` call)
  - `backend/app/routers/core.py:212-214` (`pairing` — no `audit()` call)
  - `backend/app/routers/core.py:189-192` & `backend/app/services/lifecycle.py:13-68` (`delete_child` — deletes all `AuditRecord` rows for `child_id` and records no `data_deleted` audit entry)
  - `backend/app/core_models.py:107` (`AuditRecord.child_id = Column(String, ForeignKey('v1_children.id'), nullable=False)` — conflicts with `shared/contracts/events.py:109` `child_id: UUID | None = None` and `action="data_deleted"`).
- **Root Cause:** `create_child` and `pairing` omit `service.audit(...)`. `AuditRecord.child_id` was created `nullable=False` with a FK to `v1_children.id`, making it impossible to persist a parent-scoped `data_deleted` audit record after deleting the child row.
- **Expected Behavior:** Child creation, pairing-code generation (metadata only—never the plaintext code!), and profile deletion (minimal parent-scoped `data_deleted` record with `child_id=None`, opaque `after=AuditSnapshot(child_id=...)` or deletion count—zero child names/activity retained) are all audited with actor, timestamp, source IP, and allowlisted before/after snapshots.
- **Actual Behavior:** None of those three state-changing endpoints write audit entries.
- **Recommended Correction:**
  1. Add explicit allowlisted audit actions (e.g., `child_created`, `pairing_created` or reuse existing contract actions carefully after updating `shared/contracts/events.py` & `PRIVACY.md`) in `create_child` and `pairing` (passing `request` for `source_ip`).
  2. Make `v1_audit.child_id` nullable (dropping FK constraint on new clean schema or adding parent-scoped audit query) so `delete_child` emits a minimal `data_deleted` audit record with zero personal data retained (preserving Decree 13 erasure compliance).
- **Required Regression Tests:** API tests verifying `v1_audit` rows with actor, `ts`, `source_ip`, and allowlisted `before`/`after` for `create_child`, `pairing`, and `delete_child`, while confirming zero child name/activity leaks post-deletion.
- **Dependencies & Risk:** Updating `v1_audit.child_id` nullability affects clean schema creation (`AGENTS.md` #4: clean DB, no Alembic); keep existing DBs readable and document `PRIVACY.md` update.
- **Estimated Effort:** 0.5 day.

#### `P1-7` — Manual Parent Locks (`lock_now` / `supervise` Re-Lock) Omit Mandatory F3 `locked` Activity Event
- **Related Requirement:** F3 (`type='locked'` in exact event schema), NT5.
- **Severity:** **P1 — High**
- **Location:** `agent/service_runtime.py:118-134, 251-253` (`AgentService.on_command`, `manual_lock`, `supervise`).
- **Root Cause:** `EnforcementWorker.step()` emits `self.event("locked")` after locking for quota/schedule (`enforcement_worker.py:138`), whereas `AgentService.manual_lock()` calls `self.bridge.lock()` directly without enqueueing an `ActivityEvent(type='locked', subject='mmt-agent.exe', duration_sec=0, policy_id=...)`.
- **Expected Behavior:** Every enforced lock—quota, schedule, and parent-initiated manual lock—records a canonical F3 `locked` event consistently.
- **Actual Behavior:** Remote `lock_now` commands and `supervise()` manual-lock re-locks leave zero `locked` events in `v1_activity`.
- **Recommended Correction:** Emit `ActivityEvent(ts=self.clock.now(), device_id=..., child_id=..., type='locked', subject='mmt-agent.exe', duration_sec=0, policy_id=self.engine.policy.policy_id)` via `self.collect('activity', ...)` immediately after `await asyncio.to_thread(self.bridge.lock)` succeeds in `manual_lock()`.
- **Required Regression Tests:** Service test verifying `lock_now` command application enqueues a canonical 7-field `ActivityEvent(type='locked')` (and does NOT emit one if `unlock` cancels the lock during `pre_lock_delay`).
- **Dependencies & Risk:** Minimal risk; self-contained in `agent/service_runtime.py`.
- **Estimated Effort:** 0.25 day.

---

### P2 — Medium

#### `P2-1` — Shared Desktop Application-Group Budgets (F1 Recommended) Not Implemented
- **Related Requirement:** F1 Recommended (*"Ngân sách theo nhóm ứng dụng (ví dụ: học tập không giới hạn, trò chơi 45 phút) — Hai bộ đếm độc lập hoạt động đúng"*).
- **Severity:** **P2 — Medium**
- **Location:** `shared/contracts/policy.py:44-49` (`AppRule`), `agent/app_enforcer.py:163-190`, `parent-app/policy-editor.js:43-62`.
- **Root Cause:** `AppRule` only supports per-executable `daily_limit_seconds`. There is no app-group identifier (`group: Literal['study', 'games', ...]`) or shared cross-executable group budget (`app_group_rules`), so two game `.exe` binaries cannot share a single 45-minute pool.
- **Expected Behavior:** Parents can assign enrolled apps to named groups (e.g., `study` unlimited, `games` 45 min) with independent group counters enforced across all binaries in that group (without bypassing overall daily quota).
- **Actual Behavior:** Only website categories (`CategoryRule`) and individual `.exe` rules (`AppRule`) have budgets.
- **Recommended Correction:** Add optional `group` on `AppRule` (backward-compatible default `None`) and optional `app_group_rules` on `Policy` (or reuse `DomainCategory` enum cleanly), track group totals in `AppTiming`, expose in `policy-editor.js`, and document in `PRIVACY.md`.
- **Required Regression Tests:** Unit + API + dashboard tests showing two distinct enrolled game binaries sharing one 45-min group budget while a `study` group binary stays unlimited (still bounded by overall daily quota).
- **Dependencies & Risk:** Depends on `P1-3` (hash-keyed `AppTiming`). Coordinate canonical `policy_signing_bytes` schema compatibility carefully (`AGENTS.md` #12).
- **Estimated Effort:** 0.75–1.0 day.

#### `P2-2` — `browser_child_login.test.cjs` Latent Async DOM-Readiness & Navigation Race Conditions
- **Related Requirement:** Automated test reliability (`frontend-tests/browser_child_login.test.cjs`).
- **Severity:** **P2 — Medium**
- **Location:** `frontend-tests/browser_child_login.test.cjs:299-306, 366-367, 377, 392, 417-419, 437`.
- **Root Cause:** `waitFor()` invokes `evalJs()` without catching transient `TypeError` when `document.querySelector(...)` is still `null` right after `Page.navigate`; line 418 polls `document.readyState === "complete"` right after a second `Page.navigate`, which can immediately match the *previous* page's `readyState`; lines 419/437 rely on fixed `300 ms` sleeps.
- **Expected Behavior:** Deterministic CDP navigation waiting (`Page.loadEventFired` / frame navigation promise) and null-safe predicate polling (`document.querySelector(...)?.disabled === false`).
- **Actual Behavior:** Passed **5/5 consecutive runs** on macOS Chrome (1.3–1.7 s/run), but remains vulnerable to intermittent failures under VM I/O or CPU contention.
- **Recommended Correction:** Guard all `querySelector(...)` calls with optional chaining (`?.`), wait explicitly for `Page.loadEventFired` after `Page.navigate`, and replace arbitrary `300 ms` sleeps with event/predicate waits where possible.
- **Required Regression Tests:** 10 consecutive passes on macOS and Windows.
- **Dependencies & Risk:** Test-only change; zero production risk.
- **Estimated Effort:** 0.25 day.

#### `P2-3` — WebSocket `/api/v1/commands` Acquires SQLite Write Lock (`BEGIN IMMEDIATE`) 4×/Second per Connected Device
- **Related Requirement:** F4/System performance & SQLite concurrency.
- **Severity:** **P2 — Medium**
- **Location:** `backend/app/routers/core.py:382-410` (`command_socket`).
- **Root Cause:** `read_pending()` runs `BEGIN IMMEDIATE` every `0.25 s` per connected device even when zero commands exist or expire, contending with heartbeats, policy publishes, and event batches on SQLite's single writer lock.
- **Expected Behavior:** Idle WebSocket polling uses read-only snapshot (`BEGIN`) and upgrades to `BEGIN IMMEDIATE` only when expiring overdue rows—or uses an in-process `asyncio.Event` notifier per device woken by `commands.create()` (with periodic 5 s fallback).
- **Actual Behavior:** Constant 4 writes/sec/device against SQLite.
- **Recommended Correction:** Use an in-process wakeup `asyncio.Event` per `device_id` (triggered on command creation / policy publish for `P1-1`) with a 2–5 s read-only fallback poll, upgrading to `BEGIN IMMEDIATE` only when an overdue command actually requires status transition.
- **Required Regression Tests:** Concurrent WSS + heartbeat + command stress test confirming <1 s delivery and zero `database is locked` errors.
- **Dependencies & Risk:** Synergizes cleanly with `P1-1`! Low risk.
- **Estimated Effort:** 0.5 day (jointly with `P1-1`).

#### `P2-4` — SafeSearch `AAAA` Lookup Returns `SERVFAIL` + Fault Popup If Target Has Only `A` Records
- **Related Requirement:** F2 (SafeSearch DNS & browser verification), NT4.
- **Severity:** **P2 — Medium**
- **Location:** `agent/dns_proxy.py:312-318` (`DNSProxy.resolve`).
- **Root Cause:** For `AAAA` queries on SafeSearch domains (e.g., `www.bing.com` -> `strict.bing.com`), line 315 raises `ValueError("SafeSearch mapping unavailable")` if `safe.answer` contains no `AAAA` RR even when upstream returned `NOERROR` (NODATA—valid DNS response for an IPv4-only SafeSearch endpoint!). That converts a normal NODATA reply into `SERVFAIL` plus a `safesearch_unavailable` fault/tray warning on dual-stack Windows hosts.
- **Expected Behavior:** If upstream returns `NOERROR` with `AAAA` records, return `CNAME + AAAA`; if upstream returns `NOERROR` with 0 `AAAA` records (valid NODATA) while `A` exists, return `NOERROR` with `CNAME` (and SOA if present) without triggering `SERVFAIL` or a false fault. Keep `SERVFAIL` + fault on actual upstream failure (`SERVFAIL`/`NXDOMAIN`/timeout or missing `A`).
- **Actual Behavior:** Static inspection confirms `not any(rr.rdtype == question.rdtype for rr in safe.answer)` raises unconditionally for `AAAA` NODATA.
- **Recommended Correction:** Distinguish `A` (must resolve ≥1 address) from `AAAA` NODATA (`safe.rcode() == NOERROR` with empty answer -> return valid `NOERROR` + CNAME without raising).
- **Required Regression Tests:** Unit test for `www.bing.com` `AAAA` against an IPv4-only upstream returning `NOERROR` (0 AAAA) asserting `NOERROR` + `strict.bing.com` CNAME and 0 faults, while still failing closed on `SERVFAIL`/timeout or missing `A`.
- **Dependencies & Risk:** Low risk; directly improves Windows Edge/Chrome SafeSearch browser acceptance.
- **Estimated Effort:** 0.25 day.

#### `P2-5` — Legacy, Duplicate, and Unretired Anti-Tamper Artifacts Remain in Repository
- **Related Requirement:** NT1/F5 (prohibition on malware-style anti-tamper), maintainability (`AGENTS.md` #3/#33).
- **Severity:** **P2 — Medium**
- **Location:**
  - `agent/anti_tamper/windows_service.py` & `agent/anti_tamper/systemd_service.py` (still generate `"Chống Tắt"` auto-restart scripts pointing to legacy `agent_main.py` with `restart/1000/restart/2000/restart/5000`, contradicting stop-on-no-visible-icon; excluded from PyInstaller spec but present as runnable modules in-repo)
  - `backend/app/main.py:16-43`, `backend/app/bootstrap.py:8-116`, `backend/app/middleware/auth.py:22-74` (16 legacy routers, legacy `auto_migrate_db()`, import-time UDP `lan_discovery` thread, and legacy Basic-Auth paths remain active whenever DB is unseeded)
  - Duplicates/unused files: `child-app/v1.html` (diverged copy of `child-app/index.html`), `packaging/update-windows.ps1` (overlaps `install-windows.ps1 -Mode Update`), legacy `agent/{cloud_sync,monitor,hwid,config.json}`, unused `style.css` files.
- **Root Cause:** Incremental migration preserved legacy routers/compatibility tests (`test_api_compatibility.py`, `test_routers.py`, `test_enrollment.py`) while building v1 alongside them; `agent/anti_tamper/{windows,systemd}_service.py` were missed during Milestone 3 retirement.
- **Expected Behavior:** Retire `agent/anti_tamper/{windows,systemd}_service.py` (like `supervisor.py` in Milestone 3) so no malware-style anti-tamper script generator remains runnable; deduplicate `child-app/v1.html` and document clearly which legacy backend routers are kept solely for `test_api_compatibility.py` (and hard-disabled with `410 Gone` once v1 is provisioned).
- **Actual Behavior:** Examiner inspecting `agent/anti_tamper/` immediately sees an unretired `"Chống Tắt"` script generator.
- **Recommended Correction:** Retire `agent/anti_tamper/{windows,systemd}_service.py` synchronously (raising `RuntimeError` like `supervisor.py`) with regression assertions in `test_legacy_safety.py`; keep `backend/app/main.py` compatibility routers intact unless explicitly authorized to drop `test_api_compatibility.py` (`AGENTS.md` Backend Module Layout).
- **Required Regression Tests:** Extend `test_legacy_safety.py` to assert `agent.anti_tamper.windows_service` and `systemd_service` cannot generate/install auto-restart anti-tamper services.
- **Dependencies & Risk:** Low risk; preserves `test_api_compatibility.py`.
- **Estimated Effort:** 0.25 day.

#### `P2-6` — Multi-Device Per-Child Daily Quota Uses Per-Device Policy Row Instead of Consistent Child Quota
- **Related Requirement:** F1/F4 (`1 child : m devices`, `AGENTS.md` #20 shared online quota).
- **Severity:** **P2 — Medium**
- **Location:** `backend/app/services/core.py:175-201` (`heartbeat`).
- **Root Cause:** `heartbeat()` reads `policy.daily_quotas` from `latest_policy(db, device.id)`. If a child has two devices and the parent updates `weekday_seconds` on Device A without republishing Device B, Device A and Device B compute different `limit_seconds` and `remaining_seconds` for the same shared child day.
- **Expected Behavior:** Shared child daily quota is consistent across all active devices of the same child (or parent UI explicitly propagates/warns when updating daily quotas across sibling devices).
- **Actual Behavior:** Each device evaluates its own `v1_policies` row's `daily_quotas`.
- **Recommended Correction:** Either derive shared child `limit_seconds` consistently from the child's latest quota across active devices (or propagate quota edits / show explicit per-device vs. child-shared sync in parent UI) and document the rule in `shared/contracts/README.md`.
- **Required Regression Tests:** Two-device heartbeat test confirming consistent `limit_seconds` and `remaining_seconds` across both devices.
- **Dependencies & Risk:** Low-medium risk; verify existing multi-device tests in `test_agent_service.py` remain green.
- **Estimated Effort:** 0.25–0.5 day.

#### `P2-7` — End-User Household UX/UI & Zero-CLI Polish Gaps
- **Related Requirement:** F3 (child-friendly UI), NT5 (readable audit log), `AGENTS.md` Pre-Release Usability Deliverable.
- **Severity:** **P2 — Medium**
- **Location:** `parent-app/index.html`, `child-app/index.html`, `backend/app/assets/v1.css`, `agent/child_tray.py:81-155`, `packaging/install-windows.ps1`.
- **Root Cause:** Functional v1 UI still exposes developer artifacts: (1) `/child/` requires typing a 36-char UUID `Device ID` instead of a prefilled link/bookmark from parent or tray; (2) `agent/child_tray.py:149-150` displays raw `json.dumps(row['before'])`/`after` in the child's Audit window using unstyled classic Tk; (3) `/parent/` places destructive `Delete child` near the top with identical button styling, omits today's effective quota (`Base + Grants` vs. `Used`), and stacks all controls in one long scroll; (4) no double-clickable `CaiDat_MayCon.bat` wrapper for `install-windows.ps1`.
- **Recommended Correction:** Address in a dedicated UX/UI pass after `P0-1`/`P1` correctness fixes (or in parallel on frontend/tray), keeping all existing DOM IDs/contracts tested by `frontend-tests/v1.test.cjs` & `browser_child_login.test.cjs` intact.
- **Estimated Effort:** 1.0–1.5 days.

---

### P3 — Low

- **`P3-1` — Minor Dataset Count Doc Discrepancy:** `AGENTS.md` (Milestone 12) and `agent/dns_data/README.md` state `422` entries in `categories.csv`; actual CSV contains **421 data rows** (+ 1 header line = 422 lines). Still exceeds SPEC's ≥200 requirement. Effort: 0.1 day.
- **`P3-2` — Deferred Optional Bonus Features:** F1 optional task-based reward mechanism and F5 optional TOTP 2FA are intentionally deferred (`AGENTS.md` line 66) until mandatory acceptance closes. Effort: 1–2 days if desired post-acceptance.
- **`P3-3` — Deprecation Warnings in Automated Test Suite:** 40 warnings in pytest (`38` from legacy `datetime.datetime.utcnow()` defaults in `backend/app/models.py`, `1` `passlib` argon2 version access, `1` `starlette.testclient`). Effort: 0.25 day.

---

## 4. Investigation Results (Targeted Hypotheses A–L)

| ID | Hypothesis | Verdict | Method & Evidence |
| --- | --- | --- | --- |
| **A** | App budget accounting inconsistent across renamed executables | **Confirmed (`P1-3`)** | **Verified by execution + static inspection:** `AppTiming` (`app_enforcer.py:139-160`) keys by basename only; `AppEnforcer.decision` (`:185-186`) sums only `{name, rule.process_name}`. Isolated repro: `480 s` on `a.exe` + `480 s` on `b.exe` (same enrolled SHA-256, `600 s` limit) -> `decision('b.exe', H) = None` (**bypassed**). |
| **B** | 10/5/1-min warnings fail to reset after `+15m` / quota increase | **Confirmed (`P1-2`)** | **Verified by execution + static inspection:** `time_enforcer.py:169-170` never removes thresholds from `state.warned` when `remaining` rises, AND caps `t <= quota` against base `quota`. Isolated repro: 180 s quota -> 1m warning -> `+900 s` grant -> ticking `956 s -> 0 s` emitted `warnings = []`. |
| **C** | DNS acceptance test passes on `NXDOMAIN`/`SERVFAIL` & synthetic-only corpus | **Confirmed (`P1-5`)** | **Verified by static inspection:** `corpus.json` has 20/20 `.example` education & 50/50 `.example` blocked domains; `run-windows-acceptance.ps1:330,334` checks only `REFUSED == 0` / `!= 'REFUSED'`, so `NXDOMAIN`/`SERVFAIL`/empty answers pass; `set3_appendix` has zero pass/fail assertions. |
| **D** | Inconsistent `locked` activity records across lock types | **Confirmed (`P1-7`)** | **Verified by static inspection:** `enforcement_worker.py:138` emits `event("locked")` for quota & schedule locks, while `service_runtime.py:121-134,251-253` (`manual_lock` / `supervise`) calls `bridge.lock()` with **zero** `locked` `ActivityEvent`. |
| **E** | Policy propagation latency can exceed 60 s worst case | **Confirmed (`P1-1`)** | **Verified by static inspection:** `sync_engine.py:456` sleeps `60 s` between heartbeats; no WSS push on `PUT /devices/{id}/policy`. Policy published at `t = 0.01 s` post-heartbeat waits `59.99 s` + 2 HTTPS RTTs + SQLite fsync + worker restart = **`~60.7–64 s` > 60 s**. |
| **F** | Incomplete audit log on state-changing operations | **Confirmed (`P1-6`)** | **Verified by static inspection:** `create_child` (`routers/core.py:181`), `pairing` (`:212`), and `delete_child` (`lifecycle.py:52`) write zero audit records; `core_models.py:107` declares `v1_audit.child_id` `nullable=False` with FK, conflicting with `AuditLog.child_id: UUID | None` (`events.py:109`). |
| **G** | Frequent app switching drops fractional/attributed time | **Confirmed (`P1-4`)** | **Verified by execution + static inspection:** `enforcement_worker.py:90-94` zeros `_fraction` and skips attribution on every `target != _foreground`. Isolated repro: alternating `a.exe`/`b.exe` every 1 s for 20 s -> `overall=20.0 s`, `attributed=0 s` (**100% lost**). |
| **H** | `browser_child_login.test.cjs` async DOM-readiness instability | **Confirmed — Qualified (`P2-2`)** | **Verified by execution (5/5 PASS on macOS Chrome) + static inspection:** Passed 5 consecutive runs locally, but `browser_child_login.test.cjs:299-306,367,417-419` contains real unguarded `querySelector(...).disabled` throws and stale-page `readyState === 'complete'` races under slow I/O. |
| **I** | Activity storage & sync efficiency fails 90-day / 100-MiB scale | **Confirmed (`P0-1`)** | **Verified empirically on lab DB + static inspection:** `.venv/local-data/backend.db` holds **`38,093` rows / `23.83 MB`** after ~7.3 active hrs (`1.007 s/row` on `app_stop`, `~3.25 MB/hr`); 90-day single-child DB reaches ~585 MB; offline 90 MiB queue fills in ~21 active hrs; `outbox_loop` re-fetches all 90-day rows (`381+` GETs) every 60 s. |
| **J** | App-group budgets lack shared desktop app-group counters | **Confirmed (`P2-1`)** | **Verified by static inspection:** `shared/contracts/policy.py:44-49` `AppRule` has no `group` field and `Policy` has no `app_group_rules`; only website `CategoryRule` and single-app `AppRule.daily_limit_seconds` exist. |
| **K** | Legacy & duplicate implementations overlap active paths | **Confirmed (`P2-5`)** | **Verified by static inspection:** 16 legacy routers + `auto_migrate_db` + UDP `lan_discovery` still loaded by `main.py`/`bootstrap.py` (gated to `410` only when v1 seeded); `agent/anti_tamper/{windows,systemd}_service.py` remain unretired; duplicate `child-app/v1.html` and `packaging/update-windows.ps1` exist. |
| **L** | Windows acceptance lacks native x64 (`AMD64`) verification | **Confirmed (`P0-2`)** | **Verified by static inspection of `docs/windows-acceptance.md`:** All live runs occurred on Windows 11 Home **ARM64** in UTM (Edge only, single device). Native `AMD64`, Chrome, 1-hr stopwatch, 7-day/100-MiB harnesses, uninstall/reinstall, and Two-Device Demo remain `[ ]`. |

**Additional Issues Discovered Independently:** `P0-1` (60-second full-history `agent/transparency/events` re-download amplification), `P1-2` (base-`quota` cap suppressing 10m/5m warnings after grants), `P2-3` (WSS 4×/sec `BEGIN IMMEDIATE` SQLite lock contention), `P2-4` (SafeSearch `AAAA` NODATA false `SERVFAIL`/fault), `P2-5` (unretired `agent/anti_tamper/windows_service.py` auto-restart script generator), `P2-6` (two-device quota divergence across per-device policies), `P2-7` (household UX/UI & zero-CLI gaps), `P3-1` (421 vs 422 doc count).

---

## 5. Prioritized Implementation Plan

| Step | Issue IDs | Scope | Dependencies | Est. Effort | Required Regression Tests |
| --- | --- | --- | --- | --- | --- |
| **1 (DONE)** | `P0-1`, `P1-4` | **Done (2026-12-21):** Coalesced foreground `app_stop`/`domain_query` intervals (60 s checkpoint + flush on switch/idle/lock/midnight/stop), fixed switch-tick & fractional carry loss, added 60 s DNS `domain_query` coalescing, and switched transparency sync to WAL read-only bounded 48 h events + 5-min idle skip. | None | Done | Verified: `395/396` Python tests pass on macOS (1 Windows-only skipped), `23/24` Node pass in sandbox, `pip check` clean. |
| **2** | `P1-2`, `P1-7` | Re-arm 10/5/1-min warnings when `remaining` rises above thresholds and compare against effective quota; emit canonical F3 `locked` event in `AgentService.manual_lock()`. | None | 0.5 day | Grant-after-warning re-arm test (`180 s + 900 s` -> 10m/5m/1m all fire), `manual_lock` `locked` event test (and no event on cancelled lock). |
| **3** | `P1-1`, `P2-3` | Replace 4×/sec `BEGIN IMMEDIATE` WSS polling with event-driven device wakeup + read-only fallback; push lightweight policy-update wake-up over WSS so policy propagation completes in `<5 s` connected and `<50 s` fallback (strictly ≤60 s worst case). | None | 0.75 day | Post-heartbeat worst-case policy sync test (`<5 s` WSS / `<55 s` fallback), concurrent WSS + heartbeat lock-free stress test. |
| **4** | `P1-3`, `P2-1` | Key `AppTiming` by canonical enrolled SHA-256 identity (closing multi-rename budget bypass) and add optional shared desktop application-group budgets (`AppRule.group` + `app_group_rules` + policy editor UI). | Step 1 (`P1-4`) | 1.0 day | Multi-rename (`a.exe` + `b.exe`) budget enforcement test; shared 2-binary game-group 45-min budget + unlimited study-group test. |
| **5** | `P1-5`, `P2-4` | Populate `corpus.json` with real safe public domains from `categories.csv` (keeping `.example` strictly for `age_inappropriate`/`simulated_blocked_10`), enforce `NOERROR`+answers in `run-windows-acceptance.ps1` + Appendix group assertions, and fix SafeSearch `AAAA` NODATA handling. | None | 0.75 day | `test_dns_proxy.py` `AAAA` NODATA test, updated corpus count/safety tests, PowerShell AST + live `-Stage DNS` run. |
| **6** | `P1-6`, `P2-6` | Audit `create_child`, `create_pairing`, and `delete_child` (`data_deleted` with nullable `v1_audit.child_id` and zero retained PII); align two-device shared child quota consistency; update `PRIVACY.md` if schema changes. | None | 0.75 day | Audit completeness & post-deletion zero-PII tests; two-device divergent-policy quota test. |
| **7** | `P2-2`, `P2-5`, `P3-1` | Harden `browser_child_login.test.cjs` DOM/navigation waits; retire `agent/anti_tamper/{windows,systemd}_service.py`; deduplicate `child-app/v1.html`; fix `categories.csv` doc count (421). | None | 0.5 day | 10× consecutive `browser_child_login.test.cjs` passes, `test_legacy_safety.py` anti-tamper retirement assertions. |
| **8** | `P2-7` | Household UX/UI upgrade (parent tabbed layout, effective-quota-with-grants display, risk-colored buttons, click-drag schedule, prefilled child `/child/?device_id=...` link, modern themed `child_tray.py` with human-readable audit log, double-click `CaiDat_MayCon.bat`). | Steps 1–7 | 1.0–1.5 days | All `frontend-tests/*.test.cjs`, `browser-extension/tests/*.test.cjs`, and live mobile/desktop visual checks. |
| **9** | `P0-2` | Execute full **native Windows 10/11 x64 (`AMD64`)** build, install, automated harnesses, Chrome+Edge, 1-hour stopwatch, 7-day/100-MiB, uninstall/reinstall, and **Two-Device Manual Demo**; record all evidence in `docs/windows-acceptance.md` and assemble final course report. | Steps 1–8 | 1.5 days | Signed-off native `AMD64` evidence tables + Two-Device Demo transcript. |

---

## 6. Automated Test Baseline (Executed 2026-12-21)

**Host Environment:** macOS (Darwin), CPython `3.13.7` (`.venv`), `pytest 9.2.0`, Node.js (macOS Chrome available outside sandbox).

| Test Suite | Command | Passed | Failed | Skipped | Notes / Limitations |
| --- | --- | ---: | ---: | ---: | --- |
| Dependency check | `.venv/bin/python -m pip check` | 1 | 0 | 0 | `No broken requirements found.` |
| Python full suite (sandboxed) | `.venv/bin/python -m pytest -v` | 384 | 7* | 1 | *All 7 failures are sandbox loopback socket blocks (`ConnectError` / `EPERM`). 1 skipped: `test_update_windows_ps1_parses_with_powershell` (`pwsh`/`powershell` not installed on macOS). 40 warnings (`P3-3`). |
| Python loopback/TLS subset (unsandboxed) | `.venv/bin/python -m pytest <7 loopback/TLS tests> -v` | 7 | 0 | 0 | **Combined macOS Python total: 391 passed, 0 failed, 1 skipped** (392 collected). |
| Node frontend + extension (sandboxed) | `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs` | 23 | 0 | 1 | 1 skipped in sandbox: `browser_child_login.test.cjs` Chrome launch blocked by sandbox. |
| Node real-browser test × 5 (unsandboxed) | `node --test frontend-tests/browser_child_login.test.cjs` (5 runs) | 10/10 | 0 | 0 | **Combined macOS Node total: 24/24 passed, 0 skipped.** Passed 5/5 runs (1.3–1.7 s), but static races confirmed (`P2-2`). |
| Isolated defect repros (A, B, G) | Read-only in-memory Python diagnostic | 3 repros | — | — | Confirmed Defects `P1-3` (960 s bypassed 600 s limit), `P1-2` (0 warnings after `+15m`), `P1-4` (20 s alternating -> 0 s attributed). |

**Weak / Misleading Tests Identified:**
- `packaging/run-windows-acceptance.ps1:330,334`: Passes on `NXDOMAIN`/`SERVFAIL`/empty answers (`P1-5`).
- `backend/tests/test_dns_proxy.py:120-130`: Mocked `Resolver` returns synthetic `192.0.2.42` for `.example` names; validates filter lookup, not live public DNS resolution.
- `backend/tests/test_agent_enforcement.py:351-405`: Only tests rename *after* budget exhaustion, missing multi-rename accumulation (`P1-3`).
- `backend/tests/test_agent_enforcement.py:77-97`: Tests single countdown only, never warning re-arm after `+15m` (`P1-2`).
- `backend/tests/test_agent_service.py`: Tests `manual_lock` calling `bridge.lock()`, never checks for F3 `locked` event (`P1-7`).

---

## 7. Remaining Windows Acceptance Tests

All items below require **native Windows 10/11 x64 (`AMD64`)** (existing Windows 11 **ARM64-in-UTM** passes are compatibility observations only and do not close x64 release sign-off):

| Gate | Required Environment | Verification Procedure | Expected Result | Current Status |
| --- | --- | --- | --- | --- |
| **W1** Native x64 Build, Guided Install & ACL/DPAPI | Native Windows 10/11 x64 (`AMD64`), Admin + standard `child-test` account | Run `build-windows.ps1`, `install-windows.ps1`, `OGK-Agent.exe setup`, `run-windows-acceptance.ps1 -Stage Preflight,Service,Tests`, `run-windows-block2.ps1 -Stage Acls`. | `Arch=AMD64`, `self-check` PASS, `LocalSystem` DPAPI rejects interactive user, `child-test` denied `ProgramData` & `Program Files` write, `pytest` & `Node` 0 failed. | **Pending on x64** (observed on ARM64 VM) |
| **W2** DNS, Real Public Education, SafeSearch & Chrome/Edge | Native x64 + **both Chrome and Edge** | Run updated `run-windows-acceptance.ps1 -Stage DNS`, browse Google/Bing SafeSearch in Chrome & Edge, test cached-page blocking (C1), DoH policy restore, port conflict, crash/uninstall DNS restore. | `blocked_50` ≥48/50 `REFUSED`; real `education_20` 20/20 `NOERROR`+answers; all 6 Appendix groups pass; SafeSearch enforced in `nslookup` AND browsers; clean DNS/DoH restore. | **Pending on x64** (Edge C1 & synthetic DNS observed on ARM64 VM; Chrome & real-domain `NOERROR` unverified) |
| **W3** 1-Hour Timing, Quota/Schedule & Clock Tamper | Native x64 + physical stopwatch | Measure 1-hour active use (including >5 m idle & lock screen), 3-min quota lock + `+15m` warning re-arm, schedule boundary lock, `-3h` clock tamper, sleep & reboot pre-login wait. | 1-hr drift `≤ ±30 s/hr`; 3-min locks at 180 s with 10/5/1 m warnings re-arming after `+15m`; schedule ≤5 s with readable 3 s popup; `-3h` no quota gain; zero `WTSQueryUserToken 1008` on reboot. | **Pending on x64** (3-min/schedule/reboot/`-3h` observed on ARM64 VM; 1-hr stopwatch & post-grant warning re-arm unverified) |
| **W4** App Identity, Visibility Stop & Offline Harnesses | Native x64, standard child user | Run `run-windows-block2.ps1 -Stage AppBlock,Visibility`, plus multi-rename budget test, unreadable binary fault, 7-day elapsed-time fail-open harness, and 100-MiB queue pressure harness. | Renamed/multi-renamed apps blocked & budgeted accurately; visibility stop ≤15 s & SCM does not restart; 7-day fail-open + local recovery + 100-MiB degraded collection verified. | **Pending on x64** (C3 & M7 observed on ARM64 VM; 7-day & 100-MiB physical harnesses unverified) |
| **W5** Two-Device Demo, Deletion Wipe & Clean Uninstall | **Two** Windows 10/11 x64 devices + LAN HTTPS server | Demonstrate shared online quota (2 device-sec/sec), offline concurrent use + reconnect reconciliation, online+offline child deletion/pending wipe/receipt, `OGK-Agent.exe stop` + `remove` + full cleanup + reinstall. | Exact reconciliation without double-counting, immediate server erasure + durable offline wipe ack, zero leftover service/DNS/files on uninstall. | **Pending** (not yet run) |

---

## 8. Completed Work (Pre-Audit Verified Baseline)

- **Core Protocol & Security (Milestones 1–6, 8–14 code & unit tests):** Canonical Pydantic contracts, Ed25519 signed policies, TLS 1.2+ SPKI pinning + overlap rotation, Argon2id parent/child-PIN auth with persistent lockouts/IP limits, 12 h CSRF-protected sessions, rotating revocable device tokens, AES-GCM/DPAPI encrypted storage, 90-day retention & atomic erasure, 110/110-column `PRIVACY.md`.
- **Phase 1 & 2 Hardening (`30d82a3`, `2a2aa9c`):** `COMMAND_TIME_SKEW_TOLERANCE = 5 s`, failed/expired grant revocation, in-place `DNSProxy.replace_filter()`, guided `setup_server.py`, `OGK-Agent.exe setup` wizard, lock-safe `install-windows.ps1`, dashboard onboarding/usability.
- **Step 1 (`P0-1` + `P1-4`, 2026-12-21):** Coalesced foreground `app_stop`/`domain_query` intervals to 60 s checkpoints (`agent/enforcement_worker.py`) with bounded per-target fractional carry and exact switch/idle/lock/midnight attribution; added 60 s per-domain DNS `domain_query` coalescing (`agent/dns_proxy.py`, preserving all `blocked_domain` events); switched `GET /agent/transparency/{kind}` to WAL read-only (`read_agent`/`read_transaction`) with `since_ts` & `limit` (`backend/app/routers/core.py`, `core_auth.py`); bounded `SyncEngine.sync_outbox_and_views()` to 48 h events + 5-min idle refresh (`agent/sync_engine.py`). Verified: **395 passed, 0 failed, 1 skipped** on macOS (`388` sandboxed + `7` loopback/TLS), `23/24` Node sandboxed, `pip check` clean.

---

## 9. Known Limitations

1. **DNS-Only / DoH Bypass Scope (`AGENTS.md` #29–#30):** The agent enforces DNS filtering at `127.0.0.1:53` plus Chrome/Edge Secure DNS policies and DoH endpoint blocking, with zero TLS MITM interception. Arbitrary third-party VPNs or unlisted custom DoH/DoT clients cannot be comprehensively blocked without breaking the non-MITM privacy model.
2. **NT6 In-Lock Browser Access (`AGENTS.md` #26):** Native Windows `LockWorkStation()` preserves OS emergency functions but prevents ordinary same-device browser access to `tongdai111.vn`/school portals while locked. Confirm with the instructor whether a separate emergency device suffices or if an approved restricted browser path is required.
3. **Offline Multi-Device Quota Overspending (`AGENTS.md` #20):** Online quota is shared across a child's devices; during network outages each device enforces locally and may overspend until reconnect reconciliation (explicitly approved override).
4. **Vanilla HTML/JS vs. SPEC Framework Examples (`AGENTS.md` #3):** Dashboards use modular vanilla ES-module HTML/JS instead of Jinja2+HTMX or React; confirm with the instructor that SPEC §2.2's framework note is illustrative rather than mandatory.
5. **Windows ARM64-in-UTM vs. Native x64:** ARM64 VM results provide strong compatibility evidence but cannot replace final native Windows 10/11 x64 (`AMD64`) release acceptance.
