# OpenGuard Kids (OGK) — Final Remediation Handoff

**Updated:** 2026-12-28  
**Purpose:** Transfer the remaining post-manual-test remediation to a teammate and their coding agent without relying on the previous agent's conversation history.

## 0. Handoff baseline, status and context recovery

- Repository: OpenGuard Kids / MMT-Project.
- Source branch: `feature/setup-onboarding`.
- Handoff source baseline: `0cf5999dfbf74de87ecade4bfecc72a7a3ac021b` (pushed to `origin/feature/setup-onboarding`).
- Original developer's remote: `https://github.com/07-khanh/Open-Kids-Guard.git`.
- Upstream: `git@github.com:huynhyesen/MMT-Project.git`.
- Latest manually tested artifact source: `2dc6706`. This differs from the handoff source baseline: commit `0cf5999` records verification evidence in documentation.
- Latest development milestone: Phase 8B.2 of the onboarding overhaul.
- The previous developer reports the working tree was clean and the branch pushed before preparing this handoff. Verify the current state rather than assuming it remains unchanged.
- This is a feature-frozen student project in the final remediation and submission-preparation stage. The explicitly listed mandatory UX fixes, including UX-07, are in scope; unrelated feature additions are not.
- The backlog below was originally prepared after the manual acceptance session but was **not sent to the previous coding agent for implementation**. No fix in this new backlog is claimed complete solely by its inclusion here. Check the current code and Git history for any subsequent independent fixes.

### 0.1 Verification status and distinction between evidence sources

The recorded Phase 8B.2 build and non-destructive verification at `2dc6706` reported PASS for staged SHA-256 checks, HTTPS and real download checks, Parent PIN success and LAN links, headless Edge initial connection and stale-origin recovery, website blocking, and a targeted TLS-reset stability check (50 HTTPS requests and 30 abrupt resets, with no reported errors or lingering CLOSE_WAIT sockets).

The baseline documentation still marked interactive desktop acceptance NOT TESTED when it was written. The **subsequent** user-reported interactive manual session on two Windows ARM64 UTM VMs observed both successful flows (Section 7) and the defects/usability findings in Sections 3–6. These newer observations supplement the older documentation; they do not constitute a complete PASS of interactive acceptance.

- **MT-09:** **VERIFIED PASS on Windows ARM64** (`4c90f36`, all 14 criteria passed in live interactive testing on `WIN-PVDT5LE5C5D` + zero Event Log errors + 5 clean `session_changed` transitions; native Windows `AMD64` re-verification remains required under `F-P0-05`).
- **Phase 2 (`MT-02`, `MT-08`, `MT-03`, `MT-01`):** **`MT-02` & `MT-08` VERIFIED PASS on Windows ARM64** (all 6 interactive Edge/reboot/offline/reconnect checks passed on `WIN-PVDT5LE5C5D` + automated PASS on macOS & Windows ARM64); **`MT-01` & `MT-03`** automated PASS (`4e502ad`, `668b431`, `9f2d5c5`, `47f9554`, `b2ba217`) with interactive install/uninstall acceptance deferred to Phase 5; native Windows `AMD64` (`F-P0-05`) remains OPEN.
- **Phase 3 (`MT-04`, `MT-05`, `MT-06`, `UX-04`, reporting part of `UX-08`):** **VERIFIED PASS on Windows ARM64** (`705efee`, `8e8f880`, `fe4b3d9`; all 6 interactive two-VM checks passed on `1ca3caf` + additive `v1_activity_metadata` migration + macOS `517 passed` & Windows ARM64 `238 passed` Python / `42/42` Node); native Windows `AMD64` (`F-P0-05`) and Phase 5 final install/uninstall checks (`MT-01`, `MT-03`) remain OPEN.
- **Phase 4A (`UX-07`, `UX-08`, `UX-01`–`UX-03`, `UX-12`, `UX-05`, `UX-06`, `UX-09`, `UX-10`, `UX-11`):** **DEPLOYED & AUTOMATED INTEGRATION PASS on Windows ARM64 two-VM environment** (`fa02745`, `0c4422e`, `09de827`, `702af90`, `81bf1b4`, `49cb0a4`, plus live-integration fix `458d047`).
  - **Deployed artifacts (ARM64 smoke build, NOT native AMD64):** Server `OGK-Server-Setup-arm64.exe` (`efa506f051b3...`, from `f9e5849`) on `WIN-OGK-SERVER` (`192.168.64.3`); Agent `OGK-Agent-Setup-arm64.exe` (`e0f9df0048c6...`, from `458d047`) & `OGK-Agent-Windows.zip` (`c630f2394113...`) upgraded in-place on `WIN-PVDT5LE5C5D` (`192.168.64.2`) and staged in Parent `packages\`. Pre-upgrade quiescent backups preserved under `C:\Temp\ogk-p4a-backup-20261228\`.
  - **Additive migration & data preservation:** `v1_device_app_inventory` and `v1_request_contexts` created cleanly on existing `ogk.db`; pre/post counts 100% preserved (`v1_accounts: 2`, `v1_children: 1`, `v1_devices: 1`, `v1_policies: 18`, `v1_activity: 2662 → 2666`, `v1_activity_metadata: 53`, `v1_requests: 2`, `v1_audit: 25`, `v1_child_pins: 1`).
  - **Live defect caught & fixed (`458d047`):** Windows 11 PE metadata (`Microsoft\MicrosoftStartFeedProvider`) contained a single backslash that bypassed `_PATH_LIKE_RE` and caused `HTTP 422` on `POST /api/v1/agent/app-inventory`, while `consume_if_changed()` cleared `_dirty` before confirming `204`. Fixed single-backslash/generic-OS sanitization, added Defender/servicing/Package-Cache exclusions, added `App Paths` discovery, and switched upload to `peek_if_changed()` + `mark_uploaded()` only after `204`. Post-fix live 2-VM verified `POST /api/v1/agent/app-inventory` → `204 No Content`, `v1_device_app_inventory` populated (`8` real Windows apps, `0` path leaks, `0` protected system leaks, `0` invalid hashes).
  - **Automated test totals:** macOS `523 passed, 1 skipped [Windows-only], 0 failed` Python + `45/45` Node + `design-system --check` + `pip check`; Windows ARM64 `239/239` Phase 4A/MT-09/Phase 2–3 Python suite (`+ 54/54` re-run at `458d047`) + `45/45` Node; live 2-VM `UX-10`/`UX-11` HTTPS `/kids/` & `HEAD /kids/agent-setup-{arm64,x64}.exe` PASS; `OGKAgentService` `Running` (`Automatic`), DNS proxy bound on `127.0.0.1:53` & `[::1]:53`, `0` OGK Event Log errors, `0` Parent `:8008` `CLOSE_WAIT` sockets.
  - **Pending:** User interactive verification of Phase 4A workstreams on the upgraded ARM64 VMs, remaining Phase 4B non-Parent surfaces (Child Web, Windows wizards/tray, Browser Extension — paused awaiting user review of Parent Dashboard), Phase 5 final install/uninstall (`MT-01`, `MT-03`), and native Windows `AMD64` (`F-P0-05`).
- **Phase 4B (Parent Web Dashboard UI/UX Refinement):** **IMPLEMENTED, VISUALLY VERIFIED & DEPLOYED to Windows ARM64 Server VM (`WIN-OGK-SERVER`, `192.168.64.3`)** (`9f94feb`, `bf611c2`, `44b2b1d`, `2afa697`, `73eecb2`, `13776dd`).
- **Phase 4B.1 (Parent Web Dashboard Final UI/UX Polish + Functional Corrections):** **MANUALLY ACCEPTED BY USER (2026-12-29)** — deployed on Windows ARM64 Server VM (`WIN-OGK-SERVER`, `192.168.64.3`) (`13c8daa`, `b67aa83`, `e667d80`, `6ee0e00`, `e02f1eb`, `00cca2d`).
  - **Pre-deploy backups preserved:** Pre-Phase-4B logs/DB/assets preserved under `C:\Temp\ogk-p4b-diag-20261228\` (both VMs); pre-Phase-4B.1 web assets at `C:\Temp\ogk-p4b1-backup-20261229\`; pre-restart `OGK-Server.exe`, `secrets.json`, and quiescent `ogk.db*` backed up at `C:\Temp\ogk-p4b1-server-backup-20261229\` on `WIN-OGK-SERVER`.
  - **Live non-destructive Server & Web deployment (`e02f1eb`):** Rebuilt `OGK-Server` ARM64 bundle (`OGK-Server.exe` SHA-256 `DFE82D3847FB...`) from `e02f1eb` and updated `C:\Users\khanh\AppData\Local\Programs\OGK-Server\` in-place while preserving 100% of `C:\Users\khanh\AppData\Local\OGK-Server\` (`ogk.db`, `secrets.json`, `tls\`, `public-trust\`, `packages\`). Restarted `OGK-Server.exe` cleanly in interactive session (`PID 2520` / `PID 9340`); Child Agent (`192.168.64.2`) and Browser Extension immediately resumed `200 OK` / `204 No Content` sync. All 8 remote SHA-256 hashes (`OGK-Server.exe` + 7 web assets) matched `e02f1eb` byte-for-byte, and `curl -k` verified live HTTPS `200 OK` on `/parent/` (`3da0175d...`), `/assets/v1.css` (`6df26c31...`), and `/assets/ogk-terminology.js` (`30128ee0...`).
  - **Final functional & UX corrections (`e02f1eb`):**
    1. **Website block reporting semantics (`backend/app/services/core_reports.py`, `parent-app/parent-views.js`, `backend/app/assets/v1-reports.js`):** Primary website block metrics (`blocked_domains`, `blocked_domains_top`, `blocked_attempts`, daily block chart, daily detail table) now count **confirmed browser-observed blocked navigations** (`source == 'browser_navigation'`) ONLY; DNS-level/unattributed `blocked_domain` records are preserved strictly in technical DNS fields (`blocked_dns_requests_total`, `raw_blocked_dns_requests_total`, `blocked_dns_top`) inside the collapsed `Chi tiết kỹ thuật · Chặn DNS & trình duyệt` disclosure. Added `has_browser_telemetry` so missing browser integration data is never misrepresented as confirmed zero. Removed `"Gộp trình duyệt & DNS"` and the long DNS caveat paragraph.
    2. **Request-aware Child Request response workflow (`backend/app/core_schemas.py`, `backend/app/routers/core.py`, `backend/app/services/dashboard.py`, `parent-app/parent-views.js`, `parent-app/script.js`):** Replaced the generic 6-action dropdown and permanent blue `"Khi xác nhận..."` box with contextual per-request controls: read-only domain + `Cho phép trang web` / `Từ chối` for website appeals (automatic target binding); verified app identity + `Cho phép ứng dụng` / `Từ chối` for app appeals (version disambiguation selector when multiple verified hashes exist); `Tặng thêm 15 phút` for time requests; `Mở khóa máy` for unlock requests; explicit non-guessing target confirmation + `Chỉ gửi lời nhắn` for legacy unstructured requests; optional parent reply (`feedback` optional except for `reply`-only). Backend strictly enforces valid `(request_kind, action, target, device_id, child_id)` combinations and rejects manipulated targets or unrelated actions with `422` (`404` on cross-child devices).
    3. **App rule inline disclosure chevron (`parent-app/policy-editor.js`, `backend/app/assets/v1.css`):** Moved the `▾`/`▴` technical-details toggle into the `ỨNG DỤNG` column adjacent to the app name (`.rules-identity-head` / `.btn-chevron-inline`), leaving `THAO TÁC` dedicated to `Xóa`.
    4. **Standardized system-app terminology (`design-system/terminology.json`, regenerated 17 assets):** Added centralized `OGK_TERMS.systemApps` (`Ứng dụng hệ thống & nền`, `Hiện ứng dụng hệ thống & nền (N)`, `Ẩn ứng dụng hệ thống & nền`) reused consistently across Activity Reports and `#add-app-modal`.
    5. **Exact redundant copy removals (`parent-app/parent-views.js`, `parent-app/index.html`):** Removed `"Tỷ trọng tính trên tổng..."`, `"Gạch ngang mờ: ngày chưa có dữ liệu"`, device names from total-duration & total-blocks KPIs, `"Tỷ trọng trên..."`, `"Áp dụng cho tên miền chính và tên miền con; quy tắc cụ thể hơn được ưu tiên."`, and the `"Phạm vi phân loại của từng nhóm nội dung"` accordion.
  - **Automated & interactive verification (`e02f1eb`):** `design-system/generate.py --check` (`17/17`), `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs` **48 passed, 0 failed, 1 skipped** (headless Chrome blocked in sandbox), targeted backend suite (`test_v1_dashboards.py`, `test_design_system.py`, `test_pin_extension.py`, `test_trust_rotation.py` including new website-block semantics & request-aware review tests) **43 passed, 0 failed** (3 deselected: 2 pre-existing midnight wall-clock fixture tests + 1 sandbox loopback socket test). Interactive browser verification on `http://localhost:18008/parent/` (`p4b1f_01`..`p4b1f_11`, `0` console errors, `0` overflow at `1440×900` & `390×844`) verified all copy removals, browser-only website blocks, inline app chevron, standardized toggle, end-to-end optional-reply `wikipedia.org` approval, Add App modal scroll, and weekly schedule hover contrast (and caught/fixed mobile `.inbox-response-row > input` vertical flex-basis height).
  - **Known unresolved functional regression (preserved honestly, NOT masked by UI):** Intermittent Agent offline behavior / inconsistent online-offline state between Parent Dashboard and native Child Tray observed during Phase 4A remains **OPEN**. Phase 4A interactive verification, `MT-01`, `MT-03`, and `F-P0-05` (`AMD64`) remain **OPEN**.
- **Phase 4B.2 (Child Web "Góc của con" UI Consistency & Final Polish):** **MANUALLY ACCEPTED BY USER (2026-12-29)** — deployed on Windows ARM64 Server VM (`WIN-OGK-SERVER`, `192.168.64.3`) (`9f6d345`, `55506f7`).
  - **Pre-deploy backup preserved:** Prior 8 static frontend files backed up at `C:\Temp\ogk-p4b2-static-backup-20261229\` on `WIN-OGK-SERVER`.
  - **Live non-destructive static deployment (`9f6d345`):** No backend Python changes required (`OGK-Server.exe` kept running continuously with zero downtime; 100% of `ogk.db`, accounts, profiles, pairing, config, certs, and active policies preserved untouched). Updated 8 static assets (`child-app/{index.html,v1.html,child.css,child-views.js,v1.js,request-submit.js}`, `backend/app/assets/v1-reports.js`, `parent-app/parent-views.js`) in `C:\Users\khanh\AppData\Local\Programs\OGK-Server\_internal\`. Verified all 8 live HTTPS endpoints on `https://192.168.64.3:8008` return `200 OK` with byte-for-byte matching SHA-256 hashes (`3a1953db...`, `fad427f5...`, `ab0d3e24...`, `2a34fd05...`, `fde891c9...`, `5ca93493...`, `b2051eed...`).
  - **Implemented refinements (`9f6d345`):**
    1. **Child Login (`child-app/index.html`, `v1.html`, `child.css`):** Heading `"Đăng nhập"`, honest prefilled device pill `"Đã điền mã thiết bị"` with `"Đổi thiết bị"` separated outside the pill, concise `"Quên mã PIN? Nhờ bố mẹ đặt lại nhé."`, preserving PIN auth/validation/Tray `?device_id=` launch.
    2. **Home Hero, Extension Card, Schedule & Quick Actions (`child-views.js`, `v1.js`, `child.css`):** Unified human Vietnamese durations (`6 giờ 21 phút`, `6 giờ 40 phút`, `20 phút`), removed redundant `"Mức đã dùng"` card (2 equal tiles: `Đã dùng hôm nay`, `Giới hạn hôm nay`), simplified badges (`Máy tính hoạt động`, `Trong giờ được phép`), simplified extension card (`Tiện ích trình duyệt` + truthful status badge + compact connected row; Agent-independence note moved into help drawer), synchronized 24h schedule colors with distinct vertical current-time pin (`.child-now-pin`), removed quick-action subtitles, renamed `"Yêu cầu gần đây"` with newest-first sorting.
    3. **Usage Reports & Shared Helpers (`backend/app/assets/v1-reports.js`, `parent-app/parent-views.js`, `child-views.js`):** Extracted `isSystemOrInternalApp`, `normalizeReportAppLabel`, and `buildAppDisambiguationInfo` into shared `v1-reports.js` (reused identically by Parent & Child with zero Parent regression). Child Usage renamed to `"Lịch sử sử dụng"` / `"Thời gian sử dụng"`, hides redundant weekly aggregation on 7-day range (keeps on 28-day range with missing-telemetry honesty), separates `"Ứng dụng hệ thống & nền (N)"` into collapsed disclosure, shows `(dữ liệu cũ)` & friendly names (`Windows Terminal`, `PuTTY`), uses blue app bars & yellow website bars (`"Thời gian trên trang web"`), moves website privacy note into collapsed `"Quyền riêng tư của con"` disclosure.
    4. **Structured Request Composer (`child-app/index.html`, `v1.js`, `request-submit.js`):** Sentence-case segmented control (`Xin thêm giờ`, `Báo chặn nhầm`), `"Lời nhắn của con"`, request-specific placeholders and target fields (`Trang web` domain normalizer + blocked/ask domain quick-picks; `Ứng dụng` blocked-app friendly dropdown binding exact `process_name` without `.exe`/hash entry), structured `target_type` submission compatible with Parent Dashboard's request-aware approval workflow.
    5. **Rules & Child-Friendly Audit History (`child-views.js`, `v1-reports.js`):** Removed `"Giới hạn giúp em cân bằng..."`, synchronized `"Ứng dụng & Trang web"` and canonical `OGK_TERMS.categories` (`Giải trí`, `Chưa phân loại`, `Không phù hợp lứa tuổi`), added per-app/per-domain limit display, and reused `describeAuditEntry` with non-repetitive child-friendly formatting (`Thay đổi giới hạn ngày thường` → `3 giờ 20 phút → 6 giờ 40 phút`, `Chặn ứng dụng PuTTY` → `Được phép → Đang chặn`, no version numbers, no `"2 quy tắc → 2 quy tắc"`, no duplicated `"Đã từ chối (Từ chối yêu cầu)"`).
  - **Verification (`9f6d345`):** `design-system/generate.py --check` (`17/17`), `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs` **49 passed, 0 failed, 1 skipped** (headless Chrome blocked in sandbox), targeted backend suite (`test_v1_dashboards.py`, `test_design_system.py`, `test_pin_extension.py`, `test_trust_rotation.py`) **43 passed, 0 failed** (excluding pre-existing midnight wall-clock fixture tests at `01:58 UTC+7` and sandbox loopback test). Interactive browser verification at `http://localhost:18008` (`p4b2_01`..`p4b2_11`, `0` console errors, `0` page errors) verified direct + Tray-prefilled login, all 4 Child Web tabs, 7d/28d usage toggle, end-to-end structured `example.org` appeal submission reflected in Parent Dashboard's request-aware inbox, and **`0px` horizontal overflow across all 24 tab × viewport combinations (`1920`, `1440`, `1280`, `1024`, `768`, `390`)**.
  - **Remaining open gates (outside Web UI acceptance):** Intermittent Agent offline/online state mismatch, Phase 4A interactive acceptance, remaining non-Web surfaces (if scheduled), `MT-01`, `MT-03`, and `F-P0-05` (`AMD64`) remain **OPEN**.
- **Phase 4B.4 (Browser Extension UI Consistency & Polish):** **MANUALLY ACCEPTED BY USER (2026-12-29)** — deployed on Windows ARM64 two-VM environment (`42c4007`, `385c7d9`).
  - **Pre-deploy backups preserved:** Prior Extension folders backed up at `C:\Temp\ogk-p4b4-ext-backup-20261229\` (`Phase2` & `Phase3`) on `WIN-PVDT5LE5C5D` (`192.168.64.2`); pre-stop & quiescent `ogk.db*`, `secrets.json`, and prior `OGK-Server.exe` backed up at `C:\Temp\ogk-p4b4-server-backup-20261229\` on `WIN-OGK-SERVER` (`192.168.64.3`).
  - **Live non-destructive deployment (`42c4007`):**
    - Deployed verified Extension files (`notices.html`, `notices.css`, `notices.js`, `blocked.html`, `blocked.js`, `tokens.css`, `ogk-design.js`, `worker.js`) to both active unpacked Edge directories on `WIN-PVDT5LE5C5D` (`C:\OGK-UX-Review\OGK-Browser-Extension-Phase3` for `OGKChild` and `Phase2` for `khanh`), matching `42c4007` SHA-256 byte-for-byte.
    - Rebuilt `OGK-Server` ARM64 bundle (`OGK-Server.exe` SHA-256 `0C495BB160681E885E77763037C12A2BF2132CD8161FDACF0AE1FCA4F498D168`) including user-approved minimal additive `GET /api/v1/extension/notices?source=browser_navigation` endpoint + `delivery_id`/`source` metadata, swapped `C:\Users\khanh\AppData\Local\Programs\OGK-Server\` in-place while preserving 100% of `C:\Users\khanh\AppData\Local\OGK-Server\` (`ogk.db`, `secrets.json`, `tls\`, `public-trust\`), restarted in interactive `SessionId 1` (`PID 5692` / `8268`), and verified live HTTPS `200 OK` hashes and immediate Child Agent/Extension reconnect.
  - **Implemented refinements (`42c4007`):**
    1. **Minimal additive backend filter (`backend/app/routers/core.py`):** `GET /api/v1/extension/notices` left-joins `v1_activity_metadata`, returns `delivery_id` and `source`, and supports `?source=browser_navigation` so browser block history never mixes DNS background bursts or desktop `blocked_app` rows (preserving default backward compatibility).
    2. **Compact popup status & accurate state mapping (`browser-extension/notices.{html,css,js}`):** Replaced verbose card (`v21`, permanent offline expiry, Agent-independence paragraph) with compact icon + title + subtitle card mapped truthfully to the real `worker.js` state machine (`Đang bảo vệ` / `Đã đồng bộ quy tắc`, `Đang đồng bộ`, `Bảo vệ ngoại tuyến` with expiry, `Chưa kết nối`, `Cần kiểm tra`). Offline expiry shown only when offline or expiring within 24h.
    3. **Compact safety strip & bottom Child Web action:** Replaced paragraph with 2-row compact strip (`Trang học tập & an toàn · Luôn mở`, `Hỗ trợ trẻ em · 111`) and unified `"Mở Góc của con"` footer button using existing pinned trusted origin + `?device_id=` (zero hardcoded IPs, preserving `"Đổi địa chỉ máy chủ đã lưu"` recovery when disconnected/expired).
    4. **Browser-only block history with event-ID dedup & domain grouping:** Renamed `"Trang web bị chặn gần đây"`, replaced heavy individual cards with one clean divided list container, removed repeated `"Trang web bị chặn"` per row, deduplicated strictly by reliable `delivery_id`/`id`, and grouped distinct repeated events per domain with `×N` badge preserving all original timestamps.
    5. **Blocked-page voice consistency (`browser-extension/blocked.{html,js}`):** Harmonized `"Con"` pronoun and human Vietnamese duration formatting (`X giờ Y phút`) while preserving `"Báo chặn nhầm"` / `"Gửi yêu cầu xin phép"` / `"Quay lại"` flows.
  - **Verification (`42c4007`):** `design-system/generate.py --check` (`17/17`), `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs` **50 passed, 0 failed, 1 skipped** (headless Chrome blocked in sandbox), `pytest -q backend/tests/test_pin_extension.py backend/tests/test_design_system.py` **16 passed, 0 failed**. Interactive browser verification (`http://localhost:18009`, `p4b4_01`–`p4b4_07`) verified `0` console/page errors and `0px` horizontal overflow across `connected`, `long_history`, `offline`, `disconnected` (+ reset-origin), `expired`, `syncing`, and `blocked.html`.
  - **Remaining open gates (outside accepted Extension UI):** Intermittent Agent offline/online state mismatch, Phase 4A interactive acceptance, `MT-01`, `MT-03`, and `F-P0-05` (`AMD64`) remain **OPEN**.
- **Phase 5A Step 1 (Agent Core Stabilization & Sync — `P5-P0-02`, `P5-P1-01`, `P5-P2-01`, `P5-P2-04`):** **IMPLEMENTED, AUTOMATED PASS (macOS & Windows ARM64), & DEPLOYED NON-DESTRUCTIVELY to Windows ARM64 Child VM (`WIN-PVDT5LE5C5D`, `192.168.64.2`)** (2026-12-29; UI/Feature Freeze preserved).
  - **Implemented fixes (`agent/app_inventory.py`, `agent/app_enforcer.py`, `agent/local_cache.py`, `agent/sync_engine.py`, `agent/secure_transport.py`, `agent/service_runtime.py`):**
    1. **`P5-P0-02` (`AppInventoryCollector` & `ExecutableHashes` thread safety):** Added `threading.RLock` protecting shared `_installed`/`_running`/`_version` maps (never held during disk/registry/PE/SHA-256 I/O) and `ExecutableHashes._cache`, returned immutable deep copies from `snapshot()`, capped `observed_names` to backend contract `MAX_OBSERVED_NAMES = 16`, and guarded `mark_uploaded(sig)` against losing concurrent updates arriving during upload.
    2. **`P5-P1-01` (Child Tray OFFLINE vs Parent Dashboard ONLINE):** Confirmed three root causes — (a) `SyncEngine.outbox_loop()` clobbered `self.online = False` without waking `heartbeat_loop()`, restoring `self.online`, or logging diagnostics; (b) whole-batch HTTP 422/409 responses on `security/batch`, `events/batch`, `agent/appeals`, `agent/app-inventory` lacked per-item isolation/quarantine; (c) live `WIN-PVDT5LE5C5D` logs (`19:52:43Z`, `20:07:28Z`) confirmed `httpcore.AsyncConnectionPool` defaulted to `keepalive_expiry=None` against Uvicorn's `timeout_keep_alive=15`, causing periodic `RemoteProtocolError: Server disconnected without sending a response.` on heartbeat. Fixed by making `heartbeat_loop()`/`_quota_heartbeat()` the sole owner of `self.online`, separating post-heartbeat `policy_sync_failed` from server reachability, having `outbox_loop()` wake `heartbeat_loop()` (throttled) on network/5xx errors without clobbering `self.online`, implementing per-endpoint 422/409 isolation + encrypted `LocalCache.quarantine()` (preserving payload, idempotency, 30-day retention, and wipe), and setting `keepalive_expiry=5.0` in `SecureTransport`.
    3. **`P5-P2-01` (Local `add_15m` grant consistency):** Recorded `issued_at`/`pending_snapshot` on applied grants and `server_time`/`synced_grant_ids` on persisted `quota` snapshots; added `SyncEngine._unreflected_local_grants()` and shared `SyncEngine.daily_limit_seconds()` (delegated by `AgentService._current_daily_limit_seconds()`) so missing/stale snapshots and immediate post-grant disconnects honor `+900s` consistently across Enforcement and Child Tray without double-counting or leaking across quota period rollovers.
    4. **`P5-P2-04` (Bounded `AccessDenied`/`OSError` fault cooldown):** Added per-process cooldown (`fault_cooldown_seconds=60.0`, `max_fault_entries=256`) and generic fault-notice coalescing in `AppEnforcer.scan()` so the first fault fires immediately, 1 Hz storms are suppressed, persistent faults re-emit every 60s, and app blocking is untouched.
  - **Verification:**
    - New regression suite (`backend/tests/test_phase5a_step1_agent_core.py`): **15/15 passed** on both macOS and Windows ARM64 (including 4-thread concurrency stress test).
    - Full macOS Python suite (`541` collected): **539 passed** (`530` sandboxed + `9` loopback/TLS unsandboxed), **1 pre-existing failed** (`P5-P1-07`: `test_reports_household_zone_and_dst_interval_split`, deferred to Step 2), **1 skipped** (macOS `pwsh`); `pip check` & `design-system/generate.py --check` (`17/17`) PASS.
    - Windows ARM64 (`WIN-PVDT5LE5C5D`, CPython `3.13.17`): **170/170 passed** (`test_phase5a_step1_agent_core.py`, `test_agent_enforcement.py`, `test_offline_timing.py`, `test_phase5_windows_fixes.py`, `test_lifecycle.py`, `test_agent_service.py`).
    - Non-destructive live ARM64 upgrade: backed up `C:\ProgramData\OGK-Agent` to `C:\Temp\ogk-p5a1-backup-20261229\`, built `OGK-Agent.exe` (`07F883EA2B24...`), `OGK-Agent-Windows.zip` (`6739e6ccf63a...`), `OGK-Agent-Setup-arm64.exe` (`b3879118a1be...`) (`self-check --no-tk` PASS), upgraded in-place via `install-windows.ps1 -Mode Update -SkipWizard -SkipTkCheck` preserving 100% of `C:\ProgramData\OGK-Agent`; verified `OGKAgentService` `Running` (`PID 13772`), `--companion` in `SessionId 1` (`PID 7080`), DNS bound on `127.0.0.1:53` & `[::1]:53`, live `Established` TLS/WSS to `192.168.64.3:8008`, `0` `RemoteProtocolError` / `0` `heartbeat_failed`.
  - **Remaining open gates:** Interactive user acceptance of Child Tray online/offline stability on Windows ARM64, Phase 5A Steps 2–4, and native Windows 10/11 `AMD64` release gate (`F-P0-05`) remain **OPEN**.
- **Phase 5A Step 2 (Backend, Policy Parity, Child Requests & Activity Reporting — `P5-P1-03`, `P5-P1-04`, `P5-P1-07`, `P5-P2-07`):** **IMPLEMENTED & AUTOMATED PASS (macOS & Windows ARM64)** (2026-12-29; UI/Feature Freeze preserved; `MMT-Report` untouched).
  - **Implemented fixes (`backend/app/services/extension_policy.py`, `backend/app/routers/core.py`, `backend/app/services/dashboard.py`, `backend/app/services/core_reports.py`, `parent-app/parent-views.js`, `child-app/v1.js`, `backend/tests/test_v1_dashboards.py`):**
    1. **`P5-P1-03` (DNS vs Browser Extension parity):** Updated `build_extension_policy()` to emit every `table.categories` entry whose effective action differs from `unclassified_action` (plus ancestor overrides), ensuring `EDUCATION = allow` domains are not blocked by Extension when `UNCLASSIFIED` is `block`/`ask`, matching `DomainFilter.decision()` across apex/subdomains, explicit domain rules, and NT6 exemptions.
    2. **`P5-P1-04` (Context-accurate child request workflow):** Preserved structured `target_type`/`domain`/`process_name`/`block_kind` on `POST /api/v1/requests`; separated per-site/category daily limit (`block_kind='expired'` -> `request_kind='site_limit'`) and weekly curfew (`block_kind='curfew'` -> `request_kind='schedule'`) honestly to `reply`/`deny` (never falsely issuing `add_15m`, `unlock`, or permanent `allow_domain`), guarded legacy pre-`RequestState` double-review (`409`), aligned Parent Inbox (`parent-views.js`) and Child Web (`child-app/v1.js`) wording/actions + closed app-target badge.
    3. **`P5-P1-07` (Deterministic timezone/DST report tests):** Confirmed root cause in wall-clock-dependent test fixtures (`test_reports_household_zone_and_dst_interval_split` mutated `Household.timezone` after publishing in `Asia/Ho_Chi_Minh` without freezing time; `test_report_intervals_...` sent future events during `00:00–01:58 UTC+7`). Froze deterministic timestamps and published timezone-consistent policies while keeping all assertions strict, plus added cross-date, DST 23h/25h, and westward rollover regression tests.
    4. **`P5-P2-07` (Activity reporting accuracy):** Partitioned `ranked_apps()` to preserve Top 10 real user apps alongside Top 10 system/background apps so OS shell processes never evict user apps; scoped `has_browser_telemetry` (per-day and range-level) to recorded browser events (`domain_seconds > 0`, `blocked_web_navigations > 0`) or active, non-expired `ExtensionCredential.last_pulse` falling inside that specific date window (never using today's connection status to claim historical completeness), with `parent-views.js` rendering `'—'` on days lacking browser telemetry.
  - **Verification:**
    - New regression tests: **13/13 Python** (`backend/tests/test_phase5a_step2_backend_reports.py`) + **1 Extension JS** (`browser-extension/tests/v1.test.cjs`) + **1 Frontend JS** (`frontend-tests/v1.test.cjs`).
    - Full macOS Python suite (`554` collected): **553 passed, 0 failed, 1 skipped** (`544` sandboxed + `9` loopback/TLS unsandboxed; `1` macOS `pwsh` skip); `pip check` & `design-system/generate.py --check` (`17/17`) PASS.
    - Full macOS Node suite (`53` collected): **53 passed, 0 failed, 0 skipped** (`51` unit + `2` real Chrome).
    - Windows ARM64 (`WIN-PVDT5LE5C5D`, CPython `3.13.17`, Node + real Edge): **129/129 Python** (`step2`, `test_v1_dashboards`, `step1`, `test_pin_extension`, `test_dns_proxy`) & **53/53 Node** (including `real browser [Edge]`) PASSED; Step 1 Agent observed `3+ hours` continuous uptime (`20:26:41Z`–`23:31Z`) with `0` `RemoteProtocolError` / `0` `heartbeat_failed`.
  - **Remaining open gates:** Live `OGK-Server` deployment/manual verification of Step 2 fixes on Windows ARM64, Phase 5A Steps 3–4 (incl. `P5-P2-08`), and native Windows 10/11 `AMD64` release gate (`F-P0-05`) remain **OPEN**.
- **Phase 5A Step 3 (Web, Browser Extension & API Cache-Control — `P5-P1-08`, `P5-P2-02`, `P5-P2-06`, `P5-P2-08`):** **IMPLEMENTED, AUTOMATED PASS (macOS & Windows ARM64), & DEPLOYED NON-DESTRUCTIVELY to Windows ARM64 two-VM environment (`WIN-OGK-SERVER` & `WIN-PVDT5LE5C5D`)** (2026-12-29; UI/Feature Freeze preserved; `MMT-Report` untouched).
  - **Implemented fixes (`parent-app/policy-editor.js`, `parent-app/script.js`, `parent-app/parent-views.js`, `child-app/v1.js`, `child-app/child-views.js`, `browser-extension/worker.js`, `backend/app/middleware/cache.py`, `backend/app/core_app.py`):**
    1. **`P5-P1-08` (`ProcessName` validation parity):** Exported `PROCESS_NAME_RE = /^[A-Za-z0-9_][A-Za-z0-9_. +()-]{0,122}\.exe$/i` in `parent-app/policy-editor.js` (matching `shared/contracts/base.py:44` and `child-app/request-submit.js:20`) and reused it across `PolicyEditor.validateBeforePublish()` and `parent-app/script.js` `allow_app` review so legitimate Windows executables with spaces/`+`/`()` work identically in manual entry and inventory selection while paths/invalid names remain rejected.
    2. **`P5-P2-02` (Browser Extension expired-policy lifecycle):** Updated `loadActiveV1Tracking()`, `emitV1Pulse()`, `syncV1Policy()`, `reconcileV1OnWorkerWake()`, `startup()`, and `getExtensionStatus()` in `browser-extension/worker.js` so an expired cached policy clears DNR rules immediately (`cached_page_protection: false`, `navigation_enforcing: false`) and reports honest `state: "expired"` (`reason: "policy_expired"`) while preserving a still-valid 12h credential in `v1Session` for automatic recovery when the server returns; expired (`token_expires_at <= now`) or revoked (`401`) credentials still wipe `v1Session` + DNR immediately (`revoked_or_expired_token`). Also fixed `browser-extension/tests/v1.test.cjs` `adult-rules.json` fetch mock to eliminate the spurious `TypeError: (intermediate value).entries is not a function` stderr warning.
    3. **`P5-P2-06` (Parent Web & Child Web state management):** Added monotonic `policyGeneration`/`commandsGeneration`/`deviceAppsGeneration` race guards and `resetDeviceScopedState()` / `resetParentSessionWorkspace()` in `parent-app/script.js` so `latestDeviceApps`, policy, and commands clear cleanly across child switch, device switch, logout, and `401` session expiry; re-rendered Requests Inbox when async `loadDeviceApps()` completes (preserving active drafts); kept policy navigation tabs (`[role="tab"]`, `[data-subtab]`, `[data-schedule-mode]`) enabled when `!device.value`; fixed `validateBeforePublish()` error routing (`app_group` → `screen-time`, `category` → `apps-web`/`categories`); sorted Parent Overview pending requests newest-first (`parent-views.js:699`); isolated Requests Inbox `deviceApps` fallback to `row.device_id === selectedDeviceId`; cleared Child Web `latestBlockedDomains`/`latestBlockedApps` on logout/reauth (`child-app/v1.js`); and distinguished missing browser telemetry from zero web usage in Parent & Child views.
    4. **`P5-P2-08` (`Cache-Control: no-store` on `/api/v1/*`):** Added `Cache-Control: no-store` (`Pragma: no-cache`) for `/api/v1/*` in `backend/app/middleware/cache.py` and `backend/app/core_app.py`, preserving static asset headers and Agent/Extension intentional offline storage.
  - **Verification:**
    - New regression tests: **13/13 Python** (`backend/tests/test_phase5a_step3_web_cache.py`), **1 Extension JS** (`browser-extension/tests/v1.test.cjs`, 0 stderr errors), **1 Frontend JS** (`frontend-tests/v1.test.cjs`).
    - Full macOS Python suite (`567` collected): **566 passed, 0 failed, 1 skipped** (`557` sandboxed + `9` loopback/TLS/DNS unsandboxed; `1` macOS `pwsh` skip); `pip check` & `design-system/generate.py --check` (`17/17`) PASS.
    - Full macOS Node suite (`55` collected): **55 passed, 0 failed, 0 skipped** (`53` unit + `2` real Chrome, 0 stderr errors).
    - Windows ARM64 (`WIN-PVDT5LE5C5D`, CPython `3.13.17`, Node + real Edge): **142/142 Python** (`step3`, `step2`, `step1`, `test_v1_dashboards`, `test_pin_extension`, `test_dns_proxy`) & **55/55 Node** (`real browser [Edge]` PASS).
  - **Non-destructive Windows ARM64 deployment & live integration (Steps 2 + 3 combined):**
    - Pre-deploy backups preserved at `C:\Temp\ogk-p5a3-backup-20261229\` on both VMs (incl. quiescent `ogk.db*` & `secrets.json` on `WIN-OGK-SERVER` and `Phase2`/`Phase3` Extension dirs on `WIN-PVDT5LE5C5D`).
    - **`WIN-OGK-SERVER` (`192.168.64.3`):** Deployed rebuilt `OGK-Server.exe` (`9453416181D714392E5BBBE3810A91B543F8DEFF1F64C562DC705555F4CC6EC5`, `--self-check --no-tk` PASS) + updated Parent/Child Web assets in `C:\Users\khanh\AppData\Local\Programs\OGK-Server\` preserving `packages\`, `unins000.*`, and 100% of `C:\Users\khanh\AppData\Local\OGK-Server\` (`v1_accounts: 2`, `v1_children: 1`, `v1_devices: 1`, `v1_policies: 21`, `v1_activity: 3253`, `v1_requests: 4`, `v1_audit: 31`, `v1_child_pins: 1`); restarted in interactive `SessionId 1` (`PID 8428` / `12432`); verified live HTTPS `200 OK` byte-for-byte SHA-256 on all 6 web assets and live `Cache-Control: no-store` on `/api/v1/*`; `SERVER_8008_ESTABLISHED=4`, `CLOSE_WAIT=0`.
    - **`WIN-PVDT5LE5C5D` (`192.168.64.2`):** Kept Step 1 `OGK-Agent.exe` (`07F883EA2B24...`, `3h42m` uptime with `0` `RemoteProtocolError` before planned Server swap) running untouched; observed clean automatic Agent heartbeat (`200 OK`), WSS (`/api/v1/commands`), and Extension (`/api/v1/extension/pulse` `204` + `/api/v1/extension/policy` `200`) reconnection immediately after Server restart; deployed updated `worker.js` (`541E3C8F8D02...`) to `OGK-Browser-Extension-Phase2` & `Phase3`; verified local DNS proxy `127.0.0.1:53` resolving NT6 `tongdai111.vn`.
  - **Known limitations & open gates:** `has_browser_telemetry` relies on recorded browser events or active `ExtensionCredential.last_pulse` (cannot prove historical zero-activity days after credential rotation/expiry without expanding telemetry); native `agent/child_tray.py:566` still reverses `requests` (deferred to next Agent rebuild in Step 4 so Step 1 Agent stayed untouched); interactive desktop reload/manual verification of Edge Extension & Web UI flows, Phase 5A Step 4 (Installation/Packaging/Lifecycle), and native Windows 10/11 `AMD64` release gate (`F-P0-05`) remain **OPEN**.
- **Phase 5A Step 3.1 (Final UX Corrections & Locale-Independent Vietnamese Date/Time Handling — UI Freeze Re-Locked):** **IMPLEMENTED, AUTOMATED + REAL BROWSER (`Chrome` & `Edge en-US`) PASS, & DEPLOYED NON-DESTRUCTIVELY (zero downtime) to `WIN-OGK-SERVER`** (2026-12-29; `MMT-Report` untouched).
  - **Root causes fixed:** (a) Native `<input type="date">` / `<input type="datetime-local">` rendered `mm/dd/yyyy` + `AM/PM` on Windows/Edge `en-US` and `formatViDateTime()` / `new Date(...)` used browser-local timezone instead of household timezone; (b) `422: Report range must be within the last ninety household days` was caused by `reportStartBounds()` UTC date fallback, `<input type="date">` firing `change` mid-entry/out-of-range (`start + (days-1) > today`, especially when picking dates alongside `"7/28/90 ngày gần nhất"`), silent fallback to `baseReport`, and global `#status` error toasts never clearing on tab switch.
  - **Implemented changes (`backend/app/assets/vi-datetime.js`, `backend/app/assets/v1-reports.js`, `backend/app/assets/v1.css`, `parent-app/index.html`, `parent-app/script.js`, `parent-app/parent-views.js`):**
    1. **Offline Vietnamese Date & 24h Time Picker (`vi-datetime.js`):** Locale-independent `dd/mm/yyyy` and 24-hour `HH:mm` parsing/formatting, household IANA timezone conversion (`zonedDateTimeToIso`, `getTodayInTimeZone`, `formatDateTimeInTimeZone`), exact 90-day report & 7-day exception validators, and offline calendar + 24h time popovers with bounds clamping and keyboard Escape/Enter support.
    2. **Overview Quick Controls (`Cho phép ngoài lịch`):** Promoted to 4th uniform tile (`Khóa ngay`, `Mở khóa`, `Thêm 15 phút`, `Cho phép ngoài lịch`; 4-col desktop / 2×2 tablet / 1-col mobile), removed inline drawer/text button, added small modal (`Thời điểm kết thúc`, `dd/mm/yyyy` + 24h `HH:mm`, verified short note `Giới hạn thời gian mỗi ngày vẫn áp dụng.`, future & ≤7-day validation, double-click guard), updated `schedule` request inbox hint, and displayed applied active exception expiry in Overview device KPI.
    3. **Reports Time Filter:** Unified `#range` (`7 ngày gần nhất`, `28 ngày gần nhất`, `90 ngày gần nhất`, `Tùy chỉnh`); `Tùy chỉnh` shows `Từ ngày` (`dd/mm/yyyy` picker), `Khoảng thời gian` (`7 ngày` / `28 ngày`), and `Áp dụng` button; zero API calls while typing incomplete dates; inline Vietnamese error near filter (never raw 422, never silent `baseReport` fallback, never leaks across tabs).
    4. **Unified `Chi tiết kỹ thuật` disclosures:** Normalized `.rule-details > summary`, `.tech-details summary`, and `.audit-tech-details summary` to `--ink-muted` default, `--ink` hover/expanded, focus ring, and matching chevron color without altering navigation links.
    5. **Expandable Audit Rows:** Converted `renderAuditHistory()` to native expandable `<details class="audit-row-details">` rows with subtle right chevron (only when expandable), removed repeated `"Chi tiết kỹ thuật"` summary line, preserved expanded state across background polls per child/filter context, and removed `"Con cũng có thể xem lịch sử này trong Góc của con."` (Privacy tab preserved).
  - **Verification & live deployment:**
    - Full macOS Python suite (`568` collected): **567 passed, 0 failed, 1 skipped** (`558` sandboxed + `9` loopback/TLS/DNS unsandboxed); `pip check` & `design-system/generate.py --check` (`17/17`) PASS.
    - Full Node suite: **56 passed, 0 failed, 0 skipped** on BOTH macOS (Chrome) and Windows 11 ARM64 (`WIN-PVDT5LE5C5D`, Edge); real-browser `--lang=en-US` E2E verification PASSED on BOTH macOS Chrome and Windows 11 `msedge.exe` (`0` console errors, `0px` overflow at `1440×900` & `390×844`, `rgb(71, 85, 105)` muted disclosure color).
    - Deployed 6 static Web assets (`index.html`, `script.js`, `parent-views.js`, `v1.css`, `v1-reports.js`, `vi-datetime.js`) to `WIN-OGK-SERVER` (`C:\Users\khanh\AppData\Local\Programs\OGK-Server\_internal\`) with pre-deploy backup at `C:\Temp\ogk-p5a31-static-backup-20261229\` and **zero downtime** (`OGK-Server.exe` `PID 8428`/`12432`, DB, Agent, Extension 100% untouched); verified all 6 live HTTPS `200 OK` SHA-256 hashes on `https://192.168.64.3:8008`.
  - **UI Freeze restored.** Next milestone: Phase 5A Step 4 (Installation, Packaging & Lifecycle) and native Windows `AMD64` (`F-P0-05`).
- **Phase 5A Step 4 (Installation, Packaging & Lifecycle Stabilization — `P5-P1-02`, `P5-P1-05`, `P5-P2-05`, `P5-P1-06`, Native Child Tray Request Ordering):** **IMPLEMENTED, AUTOMATED + CLEAN-VENV ARM64 RC BUILD PASS, & PUSHED to `origin/feature/setup-onboarding`** (2026-12-29; UI/Feature Freeze preserved; `MMT-Report` untouched; live demo VMs preserved untouched).
  - **Implemented fixes (`agent/dns_settings.py`, `agent/service_cli.py`, `agent/maintenance_gui.py`, `agent/setup_wizard.py`, `agent/child_tray.py`, `backend/server_entry.py`, `backend/scripts/server_preflight.py`, `requirements/backend.{in,txt}`, `packaging/{windows-server.spec,build-server-windows.ps1,update-windows.ps1,install-windows.ps1,installer-agent.iss,CaiDat_MayCon.bat}`, `KhoiDong_ChaMe.bat`):**
    1. **`P5-P1-02` (DNS/DoH restoration on uninstall):** Added `JsonFileDnsJournal` (atomic `tmp` + `fsync` + `os.replace`) and `MirroredDnsJournal` mirroring LocalSystem SQLite `dns_settings` to non-secret `%ProgramData%\OGK-Agent\dns-settings-journal.json` (wired in `agent/service_cli.py` for both active service and wipe-tombstone restore). Upgraded `agent/maintenance_gui.py` to restore exact pre-agent DHCP/static IPv4/IPv6 + Chrome/Edge DoH across `InterfaceIndex` shifts, fall back safely to loopback (`127.0.0.1`/`::1`) reset when `service.json` exists without a journal (never touching unrelated host adapters for isolated/unconfigured `data_dir`), preserve journal/data on restore failure (`exit 2`), and show explicit error dialogs instead of silent success.
    2. **`P5-P1-05` (Windows clean build & dependencies):** Pinned `pywin32==311; sys_platform == "win32"` in `requirements/backend.{in,txt}` (for `server_tray.py`); removed unused `'dns'` (`dnspython`) from `packaging/windows-server.spec`; updated `packaging/build-server-windows.ps1` to wait for GUI `OGK-Server.exe --self-check --no-tk` via `Start-Process -Wait -PassThru` and reject any `*.db`/`secrets.json`/`*.pem`/`*.log` inside `dist\OGK-Server`; isolated `MMT_DB_PATH` in `backend/server_entry.py` `--self-check` into a self-cleaning `TemporaryDirectory` so self-check never writes `_internal\backend\app.db`, and extended self-check to verify `vi-datetime.js` & `browser-extension/worker.js`.
    3. **`P5-P2-05` (Installation, Upgrade & Uninstallation lifecycle):** Added `resolve_active_agent_exe()` (strictly confined inside `protected_root`) across `setup_wizard.py`, `maintenance_gui.py`, and `CaiDat_MayCon.bat`; updated `install_and_start_windows_service()` to handle existing `OGKAgentService` and `ERROR_SERVICE_EXISTS` (`1073`) cleanly via `stop` + `--startup auto update`; updated `update-windows.ps1` `robocopy /MIR` with `/XF 'unins*.exe' 'unins*.dat' 'active-release.txt' /XD 'scripts' 'releases'` and `active-release.txt` pointer refresh; added `Sync-StartMenuShortcuts` to `install-windows.ps1`; added non-zero exit-code warnings in `CaiDat_MayCon.bat` & `installer-agent.iss`; updated `KhoiDong_ChaMe.bat` to Python 3.13; and fixed Windows TCP port-conflict detection (`connect_ex` + `SO_EXCLUSIVEADDRUSE`) in `server_preflight.py`.
    4. **Native Child Tray ordering (`agent/child_tray.py`):** Replaced `reversed(rows)` with `_format_request_transparency_rows()` sorting newest-first consistently with Parent Web & Child Web.
    5. **`P5-P1-06` & Phase 5B M1–M6 readiness:** Synced `README.md`, `PRIVACY.md` (exact `chrome.storage.local[v1Session]` storage, `v1_activity_metadata`, `v1_request_contexts`, `v1_device_app_inventory`, `quarantine`, `dns-settings-journal.json`), `docs/lifecycle-and-release.md`, and `docs/windows-amd64-handoff.md` (complete Phase 5B native Windows 10/11 x64 M1–M6 checklist).
  - **Verification & Clean-Venv ARM64 RC Artifacts (`WIN-PVDT5LE5C5D:C:\Temp\ogk-p5a4-rc-artifacts\`, explicitly `arm64` smoke RC — NOT native `AMD64`):**
    - Built in **two separate, brand-new Python 3.13.17 venvs** (`venv-agent` & `venv-server`); all 6 `packaging/*.ps1` PowerShell AST checks `0` errors; `FORBIDDEN_FILES_IN_DIST=0`; `OGK-Agent.exe self-check --no-tk` exit `0`; `OGK-Server.exe --self-check --no-tk` exit `0` (`frozen: true`, `modules_loaded: 24`, `argon2: ok`, `psl: ok`); bundled `vi-datetime.js` (`c2e3c74c...`) & `worker.js` (`541e3c8f...`) SHA-256 matched byte-for-byte in both bundles; `OGK-Server\packages\` includes `OGK-Agent-Setup-arm64.exe` & `OGK-Agent-Windows.zip`.
    - RC Artifacts (on `WIN-PVDT5LE5C5D`, `C:\Temp\ogk-p5a4-rc-artifacts\`):
      - `OGK-Agent.exe` (`arm64`, `8,992,961` B, SHA-256 `86a1b77906088e6575a19bb4d8f98882dea5ed4a412c416b0a72c187ebc73f62`)
      - `OGK-Agent-Windows.zip` (`arm64`, `27,541,709` B, SHA-256 `7d258a94667f6d9a640169a8384941601dfea2226c2059a496020e5217816fd9`)
      - `OGK-Agent-Setup-arm64.exe` (`arm64`, `23,533,691` B, SHA-256 `49eb919bc07881233e299ef38774a7245810da5790253d98fa50779608942966`)
      - `OGK-Server.exe` (`arm64`, `12,050,323` B, SHA-256 `f67de0caa7da9c88a4a87a13e6089f1f11fb3f3364d491774493d33729a31ffe`)
      - `OGK-Server-Windows-arm64.zip` (`arm64`, `81,278,748` B, SHA-256 `573a7999d605261a94b3187401f0046b04c08466f0821327b36d150f48b5da38`)
      - `OGK-Server-Setup-arm64.exe` (`arm64`, `76,952,635` B, SHA-256 `15a8e05234747d7053307dabf174fadd07ca251469a24505978ed8df938c6d3f`)
      - `OGK-Browser-Extension.zip` (arch-independent MV3, `37,919` B, SHA-256 `a4b725ad5bdb33262daa24a390ac056c0675fcef77a4a6a48fa7104cbbd5fbac`)
    - Automated tests: macOS Python **577 passed, 0 failed, 1 skipped** (`568` sandboxed + `9` loopback/TLS/DNS unsandboxed; `10/10` new `test_phase5a_step4_lifecycle.py`), macOS Node + Chrome **56/56 passed**, `pip check` & `design-system --check` (`17/17`) PASS; Windows 11 ARM64 Python **170/170 passed** (Step 1–4 + packaging + onboarding + DNS + lifecycle), Windows Node + real Edge **56/56 passed**; live demo `WIN-OGK-SERVER` (`PID 8428`/`12432`, HTTPS `200`) and `OGKAgentService` (`PID 4332`, `Ethernet` `{127.0.0.1}`/`{::1}`) preserved intact.
  - **Open Gate:** Native Windows 10/11 `AMD64` clean build + M1–M6 acceptance (`F-P0-05`, Phase 5B) remains **OPEN**. Ready for Phase 5B GO!
- **F-P0-05:** Native Windows 10/11 AMD64 release gate remains OPEN. ARM64 UTM and headless browser verification cannot close it.
- The earlier Inno Setup `READYLABEL1` build failure was fixed in `2dc6706` by using `WizardForm.ReadyLabel.Caption`; do not treat it as a newly open manual-test defect without fresh evidence.
- The earlier `test_v1_dashboards.py::test_reports_household_zone_and_dst_interval_split` failure was reported outside Phase 8B.1 scope. Check its status during appropriate regression verification; do not misclassify it as a newly confirmed manual-test failure or assume it is still failing.
- The findings intentionally retain their original identifiers. MT-07 is not present in the provided report; do not invent it.

### 0.2 Minimal context recovery

Read repository instructions before editing:

1. `AGENTS.md` — applicable agent instructions.
2. `SPEC.md` — required system behavior and submission scope.
3. `PROGRESS.md` — project status and unresolved gates.
4. `docs/onboarding-overhaul.md` — prioritize the latest Phase 8B.2 evidence, native AMD64 gate (Section 8), and interactive verification checklist.

Read other documentation on demand, as relevant to the current issue:

- `agent/SERVICE.md`, `agent/ENFORCEMENT.md`, `agent/DNS.md`
- `docs/offline-and-timing.md`, `docs/v1-dashboards-and-reports.md`, `docs/extension-navigation-blocking.md`
- `docs/auth-and-trust.md`, `docs/lifecycle-and-release.md`
- `docs/windows-acceptance.md`, `docs/windows-amd64-handoff.md`, `docs/windows-development.md`
- `DESIGN.md`, `PRIVACY.md`, `AUDIT.md`, `README.md`, and applicable shared contracts.

Do not conduct another comprehensive audit, read every historical document upfront, or generate a second roadmap. Recover the minimum context required for the current phase, use targeted searches and tests, and keep reports concise. Treat older commit references in historical documents as historical, not as the handoff baseline. Check the actual code and evidence when documentation is stale.

### 0.3 Git and team workflow

- Fetch the shared branch, confirm the handoff baseline is in its ancestry, and check the working tree before creating a dedicated branch (suggested: `fix/post-manual-acceptance`).
- If the remote contains newer commits, inspect the differences and coordinate with the team; do not reset or overwrite them.
- Keep each logically related fix separately committed. Do not force-push, merge into main, or overwrite teammate changes without coordination.
- Update this handoff and the existing relevant documentation with actual results and commit IDs. Reuse existing progress and acceptance records instead of generating redundant reports.
- Begin with **Phase 1 only**. Continue to later phases only after the preceding phase's required verification and the teammate/developer's approval. If the necessary Windows environment or evidence is unavailable, report the blocker and provide specific manual verification steps rather than claiming a PASS.

## Post-manual acceptance remediation report

The previous developer completed an extensive manual acceptance testing session on two Windows ARM64 UTM virtual machines using the verified build from commit `2dc6706`. Most core functionality worked in that session. The report revealed one critical release blocker, several reliability and reporting issues, and multiple UX problems.

The following sections preserve the original remediation instructions, observed symptoms, acceptance criteria, exclusions and phase order. Investigate these findings and remediate them without introducing regressions or weakening the existing security architecture.

## 1. Working principles

Before changing code:

- Inspect the current branch, working tree, recent commits, relevant architecture, existing tests, and remediation documentation using the targeted context-recovery approach in Section 0.
- Verify that the tested artifacts correspond to the reported source revision.
- Integrate these findings into the existing remediation tracker or onboarding documentation. Do not create unnecessary duplicate Markdown documents.
- Treat the following findings as observed behavior, not as confirmed root causes.
- Reproduce issues and trace their actual execution paths before implementing fixes.
- Do not perform broad refactoring unrelated to the findings.
- Preserve existing security guarantees, privacy boundaries, cryptographic verification, policy semantics, and user-facing visual identity.
- Add regression tests for every functional fix.
- Make small, independently verifiable commits.
- Do not reset, reinstall, unpair, or delete existing VM data before collecting relevant diagnostic evidence.
- Do not mark an issue as resolved solely because unit tests pass.

For UX changes:

- Design for ordinary parents and children, not developers or system administrators.
- Keep technical complexity behind the interface whenever possible.
- Preserve the existing design system, terminology, colors, and component consistency across Parent Web, Child Web, Windows dialogs, Tray Companion, and Browser Extension.
- Avoid unnecessary changes to existing layouts.
- Distinguish required controls from advanced technical controls.
- Do not merely add documentation for a workflow that should be simplified through implementation.

## 2. Test environment

Parent VM:

- Hostname: `WIN-OGK-SERVER`
- IPv4: `192.168.64.3`
- Windows ARM64
- OGK Server port: `8008`

Child VM:

- Hostname: `WIN-PVDT5LE5C5D`
- IPv4: `192.168.64.2`
- Windows ARM64
- Existing administrator account: `khanh` (verify)
- Newly created standard account: `OGKChild`

Tested artifact revision: `2dc6706`. These are the original developer's test VMs, not guaranteed to be available to a teammate. If unavailable, use equivalent isolated Windows test environments and accounts, record the actual environment, and coordinate any remaining required verification. Do not treat the listed hostnames, IPs, or port as universal defaults.

The previous cleanup preserved backups under `C:\Temp\ogk-clean-backup-20261228\`.

## 3. P0 — MT-09: Agent Service stops when switching Windows accounts

### Observed behavior

This is the highest-priority release blocker.

The Agent worked normally during extensive testing under the original administrator account.

A separate Standard User account, `OGKChild`, was subsequently created to simulate the intended real-world deployment.

After switching to this account, the Agent appeared absent.

PowerShell confirmed:

```
Name      : OGKAgentService
State     : Stopped
StartMode : Auto
StartName : LocalSystem
ExitCode  : 0
```

Switching back to the administrator account did not restore the service.

The service was manually restarted under the administrator account. After switching to the Standard User account again, the service was stopped.

The Windows System event log query returned event 7045, confirming that the service had been installed as an automatically starting LocalSystem service. This does not establish the cause of the subsequent stop.

### Expected behavior

The Agent Service must remain active independently of interactive Windows user sessions.

Installing OGK under an administrator account must protect the intended standard user account without requiring another Agent installation or administrator privileges for the child.

### Investigation requirements

Inspect and instrument, where necessary:

- Windows Service entry point and lifecycle.
- Service shutdown and stop paths.
- Windows session change notifications.
- Fast User Switching.
- Logon, logoff, disconnect, reconnect, lock, and unlock handling.
- Active console session selection.
- Tray Companion creation and termination.
- Child process supervision.
- IPC lifecycle and session-specific IPC resources.
- Exceptions triggered by user profile changes.
- Resources that incorrectly depend on the installer account's environment or profile.
- Service recovery configuration.
- Potential duplicate-process or single-instance locking conflicts.
- Policy enforcement and usage accounting across user sessions.

Determine whether the service is intentionally stopping, silently exiting, crashing, or being stopped by another component.

Collect evidence from Windows Event Logs, OGK logs, service state, process state, and before/after session transitions.

### Required fix

- Decouple the Windows Service lifecycle from Tray Companion lifecycle.
- Ensure interactive-session changes cannot terminate the core service.
- Ensure the appropriate child-facing companion starts in the intended interactive session.
- Do not grant elevated privileges to the child-facing companion.
- Maintain existing filesystem ACLs, IPC authorization, and protected machine-level state.
- Ensure enforcement remains active during session transitions.
- Ensure usage accounting does not reset or double-count due to multiple sessions.
- Configure appropriate recovery for unexpected service failures, while also fixing the underlying cause.
- Preserve legitimate authorized uninstall and maintenance flows.
- Keep all monitoring transparent and within the existing privacy model.

Do NOT resolve this by making the child an administrator, installing a separate service for every user, disabling security checks, or merely adding a restart loop that hides the underlying defect.

### Native Windows acceptance criteria

Verify using the actual administrator and `OGKChild` accounts:

1. Service starts after installation or authorized start.
2. Service remains running when switching from Administrator to Standard User.
3. Service remains running when switching back.
4. Service survives repeated account switches.
5. Service survives normal logoff and login.
6. Service survives Windows reboot.
7. Companion appears in the intended child session.
8. Website blocking remains operational.
9. Application blocking remains operational.
10. Time enforcement and scheduled restrictions remain operational.
11. Usage and policy state remain intact.
12. Telemetry continues to synchronize.
13. Standard User cannot stop, uninstall, or modify the protected Agent without authorization.
14. Authorized administrator maintenance still works.

Record the evidence for each result.

#### Phase 1 Remediation & Verification Status (MT-09 — 2026-12-28, Commit `4c90f36`)

- **Status:** **VERIFIED PASS on Windows ARM64 (`WIN-PVDT5LE5C5D`)** — all 14 acceptance criteria passed in live interactive Administrator (`khanh`) + Standard User (`OGKChild`) verification, confirmed by post-test Windows Event Logs (`0` Application/SCM errors since `15:45`) and `C:\ProgramData\OGK-Agent\startup-diagnostics.log` (`5` clean `session_changed` transitions + full reboot recovery with `0` `WinError 10048` / `SystemExit: 3`). **Native Windows 10/11 `AMD64` verification (`F-P0-05`) remains OPEN.**
- **Confirmed Root Cause (Forensic Evidence from `WIN-PVDT5LE5C5D`):**
  - Application Event Log (`Event ID 255` at `11:40:17 AM` and `11:48:49 AM`) and `C:\ProgramData\OGK-Agent\startup-diagnostics.log` (`PID 3272` at `04:40:16Z`, `PID 13712` at `04:48:49Z`) proved both stops failed with `OSError: [WinError 10048] error while attempting to bind on address ('127.0.0.1', 8765)` → Uvicorn `SystemExit: 3` → `OGKAgentService.SvcDoRun()` exited cleanly (`State: Stopped, ExitCode: 0`).
  - In `agent/service_runtime.py`, `AgentService.run()` placed `server.serve()` inside `tasks` and in `finally:` set `server.should_exit = True` followed immediately by `task.cancel()`. Because `uvicorn.Server._serve()` has no `try/finally` around `await self.main_loop()`, cancelling `server_task` skipped `server.shutdown()`, leaking the `127.0.0.1:8765` listening socket open inside `OGKAgentService`. When `agent/service_cli.py` caught `SessionChanged` and started the next `AgentService` for `OGKChild` (Session 2), Uvicorn failed to rebind `127.0.0.1:8765` and called `sys.exit(3)`.
- **Implemented Fix (`4c90f36`: `agent/service_runtime.py`, `agent/service_platform.py`, `agent/service_cli.py`):**
  - Separated `server_task` from `worker_tasks`, set `timeout_graceful_shutdown=2` and `install_signal_handlers = lambda: None`, and added `AgentService._shutdown_ipc_server()` to gracefully shut down Uvicorn (`should_exit = True`, bounded wait, defensive `srv.close()` + `wait_closed()`) so `127.0.0.1:8765` is always unbound before returning.
  - Checked `session_check()` during `wait_companion_visible` and when runtime errors occur so session-switch teardown races are classified as `SessionChanged` while same-session visibility loss still stops the service per NT1 (`FAILURE_ACTIONS_ON_NONCRASH_FAILURES: FALSE` preserved).
  - Added `session_shell_ready(session_id)` (`explorer.exe` present in target Windows session) in `wait_active_session` and mid-launch `SessionChanged` recovery around `launch_companion()`.
- **Automated & Build Verification:**
  - macOS full `pytest`: **509 passed, 0 failed, 1 skipped** (macOS `pwsh` skip), including 4 new MT-09 tests (`test_mt09_*` in `backend/tests/test_agent_service.py`).
  - Design system & Node unit tests: `generate.py --check` (`17/17`), `pip check` clean, `node --test` unit suites **38/38 passed**.
  - Windows ARM64 Child VM (`WIN-PVDT5LE5C5D`, Python `3.13.17` real Winsock): **5/5 targeted MT-09 & visibility tests PASSED**.
  - ARM64 smoke build (`OGK-Agent.exe` SHA-256 `4e6f54424c7dd332d3a3afa1ed5a94b7e90f740f6cb16d9c54c2c55daaca9742`, `OGK-Agent-Setup-arm64.exe` SHA-256 `7a9f0f5cdeb2f341275855706a9d0d022a9861861cde5b4b9d671fcab712e182`), upgraded in-place via `install-windows.ps1 -Mode Update -SkipWizard` preserving `C:\ProgramData\OGK-Agent`.
- **14-Criterion MT-09 Acceptance Matrix (`WIN-PVDT5LE5C5D`, ARM64 — Native `AMD64` Pending `F-P0-05`):**

| # | Criterion | ARM64 Result | Evidence |
|---|---|---|---|
| 1 | Service starts after installation/authorized start | **PASS** | In-place upgrade + `Start-Service OGKAgentService` → `Running`, `LocalSystem`, `Auto`, `failureflag=FALSE`; post-reboot `PID 3316` `Running`. |
| 2 | Service remains running switching Admin → Standard User | **PASS** | Manual switch `khanh` → `OGKChild` + `startup-diagnostics.log` clean `session_changed` (`09:05:30Z`, `09:06:22Z`, `09:13:24Z`, `09:17:21Z`), `0` Event Log errors. |
| 3 | Service remains running switching back | **PASS** | Manual switch `OGKChild` → `khanh` confirmed running with `--companion` (`PID 1484` `SessionId=2` `WIN-PVDT5LE5C5D\khanh`). |
| 4 | Survives repeated account switches | **PASS** | Repeated `khanh` ↔ `OGKChild` switches completed with `0` `WinError 10048`, `0` Application/SCM Event Log errors. |
| 5 | Survives normal logoff and login | **PASS** | Manual sign-out and sign-in verified; clean `session_changed` → `dns_proxy_started` logged. |
| 6 | Survives Windows reboot | **PASS** | Full Windows reboot (`09:15:50Z`) followed by direct `OGKChild` login (`09:16:38Z` `dns_proxy_started`); `OGKAgentService` `Running` (`PID 3316`). |
| 7 | Companion appears in intended child session | **PASS** | Verified in `OGKChild` desktop tray (`PID 1252`, `SessionId=2`, Owner `WIN-PVDT5LE5C5D\OGKChild`, `session.json` picked up & deleted). |
| 8 | Website blocking remains operational | **PASS** | Verified manually in `OGKChild` before and after reboot; `Ethernet` DNS `{127.0.0.1}` active (`dns_proxy_started` + `policy_version=15,16`). |
| 9 | Application blocking remains operational | **PASS** | Verified manually in `OGKChild` before and after reboot. |
| 10 | Time enforcement & scheduled restrictions operational | **PASS** | Verified manually in `OGKChild` before and after reboot. |
| 11 | Usage and policy state remain intact | **PASS** | Usage accounting preserved across all session transitions and reboot (no reset or double-counting). |
| 12 | Telemetry continues to synchronize | **PASS** | Parent Dashboard (`192.168.64.3:8008/parent/`) synchronization confirmed across transitions and post-reboot. |
| 13 | Standard User cannot stop, uninstall, or modify Agent | **PASS** | `OGKCHILD_IN_ADMINISTRATORS=False`; `OGKChild` denied service stop and `C:\ProgramData\OGK-Agent` access; `C:\Program Files\OGK-Agent` `Users:(OI)(CI)(RX)` only. |
| 14 | Authorized administrator maintenance still works | **PASS** | Administrator Maintenance GUI verified working under `khanh`. |

## 4. P1 — Reliability and functional backlog

The following issues must be tracked, but should not be implemented until MT-09 is resolved and verified and Phase 2 is approved.

### MT-08: Extension does not automatically reconnect

Observed after restarting Windows and previously after browser restarts.

The Extension requires manual reconnection from the child portal.

Expected:

- Restore valid persisted connection state after browser or Windows restart.
- Handle MV3 Service Worker restarts correctly.
- Automatically resume synchronization when the server becomes reachable.
- Preserve valid offline policy enforcement.
- Require user intervention only when authorization is genuinely expired, revoked, or invalid.
- Clearly distinguish online protection, offline cached protection, synchronization, and disconnected states.

Do not weaken token expiration, revocation, TLS validation, or origin restrictions.

### MT-02: Extension context invalidated

The browser extension error page reported:

```
Uncaught Error: Extension context invalidated
```

The stack trace pointed to `pulse.js`, approximately line 4:

```
chrome.runtime.sendMessage({ type: "pulse" }).catch(() => {});
```

Investigate synchronous exceptions as well as Promise rejections.

Ensure stale content scripts stop their timers when the Extension context becomes invalid. Preserve the privacy-minimal timing-only behavior.

Test extension reload, update, disable/enable, browser restart, stale tabs, and worker lifecycle transitions.

### MT-03: Uninstall lifecycle failure

During cleanup, `install-windows.ps1 -Mode Uninstall` invoked headless maintenance uninstall, which removed `OGKAgentService`.

The script then called `Stop-AgentServiceAndProcesses`, whose `WaitForStatus` failed because the service no longer existed.

The script exited with code 1.

Make the uninstall lifecycle idempotent and robust to an already stopped or already removed service.

Preserve authorized uninstall requirements and existing cleanup guarantees.

### MT-01: Intermittent Agent installer download failure

Edge occasionally reported:

```
Couldn't download — Network issue
```

The same ARM64 installer subsequently downloaded successfully, and its SHA-256 matched the verified artifact.

Investigate server download handling, connection interruption, response headers, content length, streaming, and any relevant timeout behavior.

Distinguish network download failures from Microsoft SmartScreen reputation warnings.

Do not bypass SmartScreen, disable browser security, or bypass certificate verification as a permanent solution.

#### Phase 2 Remediation & Verification Status (`MT-02`, `MT-08`, `MT-03`, `MT-01` — 2026-12-28)

- **Status:**
  - **`MT-02` & `MT-08`:** **VERIFIED PASS on Windows ARM64 (`WIN-PVDT5LE5C5D`)** within the tested interactive Edge/reboot/offline/reconnect scenarios, plus automated PASS on macOS & Windows ARM64.
  - **`MT-01` & `MT-03`:** **Implemented & automated PASS** on macOS & Windows ARM64; interactive acceptance (rebuilt `OGK-Server.exe` LAN download and live `-Mode Uninstall` run) remains **PENDING** until Phase 5 final integrated installation/uninstallation verification.
  - **Native Windows 10/11 `AMD64` (`F-P0-05`):** Remains **OPEN**.
- **Commits on `feature/setup-onboarding`:**
  - `4e502ad` (`MT-02`): `browser-extension/pulse.js`, `browser-extension/tests/v1.test.cjs`
  - `668b431` (`MT-08`): `browser-extension/worker.js`, `browser-extension/connect.js`, `child-app/extension-connect.js`, `docs/extension-navigation-blocking.md`, `browser-extension/tests/v1.test.cjs`
  - `9f2d5c5` (`MT-03`): `packaging/install-windows.ps1`, `backend/tests/test_phase4_packaging.py`
  - `47f9554` (`MT-01`): `backend/app/kids_app.py`, `backend/app/services/binding.py`, `backend/tests/test_phase4_packaging.py`
  - `b2ba217` (Phase 2 follow-up): `packaging/install-windows.ps1` (unwrap PS 5.1 `MethodInvocationException` around `WaitForStatus`), `backend/serve.py` (preserve `timeout_keep_alive=15` invariant), `backend/tests/test_phase4_packaging.py`
- **Root Causes & Implemented Fixes:**
  - **`MT-02` (`pulse.js` context invalidation):** In MV3 content scripts, `chrome.runtime.sendMessage({ type: "pulse" })` throws a synchronous `Error: Extension context invalidated` after extension reload/disable/update before returning a Promise, and `pulse.js` never cleared its `setInterval`. Guarded `sendMessage` with synchronous `try/catch` + async `.catch()`, checked `("id" in runtime && !runtime.id)`, and called `clearInterval(timerId)` on invalidation while preserving the `document.hidden`-only privacy invariant (`test_extension_pulse_remains_visibility_only`).
  - **`MT-08` (Extension auto-reconnect across browser/Windows restarts):** `worker.js` previously stored v1 credentials solely in ephemeral `chrome.storage.session`, forcing manual reconnection from `/child/` after every Edge close or Windows reboot. With user approval, `child-app/extension-connect.js` and `browser-extension/connect.js` pass `expires_in` to `worker.js`, which persists only the narrowly scoped 12-hour `v1Session` (`{ protocol, origin, token, device_id, token_expires_at, policy, policyHash, lastSyncAt }`) in extension-private `chrome.storage.local` (never storing agent refresh tokens, device credentials, PINs, or `127.0.0.1:8765` IPC tokens; `/child/` uses zero `window.localStorage`). On cold `onStartup` / MV3 worker wake, `loadActiveV1Tracking()` + `restoreAndSyncV1()` validate `origin === trustedOrigin`/`managedOrigin`, `policy.expires_at` (7-day fail-open), and `token_expires_at`, restore `offline_cached` (`OFFL`) + cached DNR rules if the server is temporarily unreachable, auto-upgrade to `connected` (`ON`) once reachable, and wipe `v1Session` + DNR rules immediately on HTTP `401` or `reset-trusted-origin`.
  - **Intentional Security Boundary vs. Remaining Limitation (`MT-08` 12-Hour Token Expiry):** The persisted extension token has an intentional **12-hour lifetime** (server-issued via `/api/v1/auth/extension-credential`, scoped only to extension policy sync and telemetry, with no silent refresh token stored in the browser). Within the 12-hour window, browser restarts, MV3 worker suspensions, Windows reboots, and temporary server outages reconnect automatically. Once the 12-hour token expires (or is revoked via HTTP `401`), the extension intentionally clears `v1Session`, drops to `disconnected` (`revoked_or_expired_token`), and requires re-authentication from `/child/` — this is an **intentional security boundary** to bound credential exposure in a standard-user browser profile (while machine-level Agent DNS/app/time enforcement continues uninterrupted). A separate long-lived unattended renewal path is not implemented because storing long-lived refresh credentials in a child-accessible browser profile would weaken the security model; re-connecting once every 12+ hours remains a known ergonomic trade-off.
  - **`MT-03` (Uninstall idempotency):** After headless maintenance uninstall deleted `OGKAgentService`, `Stop-AgentServiceAndProcesses` in `packaging/install-windows.ps1` called `$svc.WaitForStatus(...)` on the deleted service and threw `MethodInvocationException` wrapping `InvalidOperationException` under Windows PowerShell 5.1, exiting with code 1. Updated `Stop-AgentServiceAndProcesses` to handle already-stopped, missing, or delete-pending services cleanly (inspecting both `$_.Exception` and `$_.Exception.InnerException`) and accepted `sc.exe delete` exit codes `0, 1060, 1072`.
  - **`MT-01` (Intermittent `/kids/` installer downloads):** Live probe against `WIN-OGK-SERVER` (`192.168.64.3:8008`) found `HEAD /kids/agent-setup.exe` returned `405 Method Not Allowed` and binary download routes hashed the 25–29 MB artifacts synchronously on disk (`compute_hash=True`), causing a 6× TTFB spike (`25 ms` → `157 ms`) under concurrent load (though 10/10 sequential & 4/4 concurrent downloads completed with matching SHA-256 `2b30233d2a4f13a8...`). Enabled `methods=['GET', 'HEAD']` with `stat_result` on `/kids/` download routes (preserving `Cache-Control: no-store` and `206 Partial Content` range resumption), added `threading.Lock()` around `_HASH_CACHE`, and passed `compute_hash=False` on binary download endpoints.
- **Verification Results (`b2ba217`):**
  - **macOS full suite:** `pytest` **510 passed, 0 failed, 1 skipped** (macOS `pwsh` skip; 501 sandboxed + 9 loopback socket tests); `node --test` **40/40 passed**; `design-system/generate.py --check` **17/17 PASS**; `pip check` clean.
  - **Windows ARM64 Child VM (`WIN-PVDT5LE5C5D` / `ogk-utm`) automated checks:** PowerShell 5.1 AST parse of `packaging/install-windows.ps1` (`PS51_AST_ERRORS=0`), live PS 5.1 deleted-service `WaitForStatus` catch test **PASS**, `pytest` (`test_phase4_packaging.py`, `test_binding_flow.py`, `test_legacy_safety.py`) **59 passed, 0 failed**, `node --test` **40/40 passed, 0 failed**.
  - **Windows ARM64 Child VM interactive manual verification (staged `C:\OGK-UX-Review\OGK-Browser-Extension-Phase2\`, ZIP SHA-256 `85ab0da8ac369b1aa65cdf6e79029f41af5c6b67829fc003f294a8d9c878df0f`):** **6/6 PASS**:
    1. `MT-02`: Extension reload in Edge produces no new `Extension context invalidated` errors.
    2. `MT-08`: Automatic reconnection (`ON`) after full Edge browser restart.
    3. `MT-08`: Automatic reconnection (`ON`) after full Windows reboot.
    4. `MT-08`: Cached policy enforcement (`OFFL`) continues while OGK Server is offline.
    5. `MT-08`: Automatic reconnection (`ON`) when OGK Server becomes available again.
    6. Regression check: Website blocking remains functional.
  - **Pending Phase 5 / Release Verification:** Live `-Mode Uninstall` run during integrated clean-install/uninstall testing (`MT-03`); rebuilt `OGK-Server.exe` deployment with `MT-01` fix (`47f9554`); native Windows `AMD64` acceptance (`F-P0-05`).

## 5. P1 — Reporting and notification correctness

### MT-04: Inflated website block counts

Observed counts included:

- 304 website blocks after a small number of manual attempts.
- Later, 349 blocks for `example.com`.
- 40 blocks for `wikipedia.org`.

Investigate whether the report aggregates raw DNS queries, retries, A/AAAA lookups, speculative connections, extension navigation blocks, or duplicate telemetry events.

Requirements:

- Distinguish DNS-level blocked requests from confirmed browser navigation blocks.
- Do not represent raw DNS queries as intentional visits by the child.
- Avoid accidental double-counting across Agent and Extension.
- Preserve accurate technical counters where useful.
- Use documented aggregation and deduplication semantics.
- Clearly label metrics in the parent UI.
- Do not introduce browsing-history collection, page-content inspection, keystroke monitoring, or other invasive tracking.

### MT-05: Premature block notifications during browser autocomplete

A native OGK block popup appeared while Edge was suggesting `example.com` in the address bar, before Enter was pressed.

This is consistent with speculative DNS resolution, although the exact execution path needs verification.

Do not disable DNS protection.

Instead:

- Separate network-level enforcement from intrusive user-facing notifications.
- Avoid disruptive popups triggered solely by DNS prefetch or retry traffic where intentional navigation cannot be established.
- Prefer browser block pages for confirmed browser navigation when the Extension is available.
- Use appropriately aggregated, non-intrusive fallback notifications for DNS-only protection.
- Avoid duplicate native popups and browser block pages for the same action.
- Preserve protection when the browser Extension is disabled.

Do not attempt to infer user intent through invasive browser monitoring.

### MT-06: Delayed application block reporting

PuTTY and its renamed copy were successfully blocked, but the parent report initially showed only Notepad.

Several minutes later, the report displayed:

- `test-app.exe`: 4 blocks.
- `putty.exe`: 3 blocks.
- `Notepad.exe`: 1 block.

This is delayed synchronization, not confirmed event loss.

Investigate batching intervals, upload scheduling, report refresh behavior, server caching, and UI freshness.

Aim for reasonable bounded reporting latency, preferably within 10–30 seconds while online if compatible with the existing architecture.

Preserve offline queues, retry behavior, bounded resource usage, and deduplication.

Expose meaningful last synchronization information where appropriate.

#### Phase 3 Remediation & Verification Status (`MT-04`, `MT-05`, `MT-06`, `UX-04`, reporting `UX-08` — 2026-12-28)

- **Status:** **VERIFIED PASS on Windows ARM64 (`WIN-OGK-SERVER` + `WIN-PVDT5LE5C5D` deployed from `1ca3caf`)** — all 6 interactive two-VM checks (`MT-04`, `MT-05`, `MT-06`, `UX-04`, `UX-08` reporting identity, and `MT-09` regression spot-check) passed alongside full macOS & Windows ARM64 automated verification. **Native Windows 10/11 `AMD64` (`F-P0-05`) and Phase 5 final integrated install/uninstall checks (`MT-01`, `MT-03`) remain OPEN.**
- **Commits on `feature/setup-onboarding`:**
  - `705efee` (`MT-04`, `MT-05`): `shared/contracts/events.py`, `backend/app/core_models.py`, `backend/app/core_schemas.py`, `backend/app/routers/core.py`, `backend/app/services/core.py`, `backend/app/services/core_reports.py`, `backend/app/services/browser_timing.py`, `backend/app/services/lifecycle.py`, `backend/app/services/retention.py`, `browser-extension/worker.js`, `agent/dns_proxy.py`, `agent/service_runtime.py`, `agent/local_cache.py`, `parent-app/parent-views.js` + regression tests
  - `8e8f880` (`MT-06`, `UX-04`): `agent/sync_engine.py`, `agent/service_runtime.py`, `agent/notice_manager.py`, `agent/child_tray.py`, `parent-app/script.js` + regression tests
  - `fe4b3d9` (`UX-08` reporting identity): `agent/app_enforcer.py`, `agent/enforcement_worker.py`, `agent/service_runtime.py`, `backend/app/services/core_reports.py`, `backend/app/assets/v1-reports.js`, `parent-app/parent-views.js` + regression tests
- **Confirmed Root Causes & Implemented Fixes:**
  - **`MT-04` (Inflated website block counts):** `DNSProxy.emit('blocked_domain')` had zero per-domain burst coalescing (every `A`/`AAAA`/`HTTPS`/`SVCB`/Windows-DNS-retry packet inserted a separate `v1_activity` row), while the v1 browser extension never reported confirmed browser navigation blocks, so `core_reports.py` summed raw DNS noise as "Trang web bị chặn". Fixed across all layers while keeping the closed 7-field F3 `ActivityEvent` contract unchanged: (1) added additive `v1_activity_metadata` table (`source`, `app_sha256`, deleted in `lifecycle.py` and `retention.py`) and closed optional envelope fields `block_source` + `app_sha256` on `DeliveredEvent`; (2) added domain-only `POST /api/v1/extension/blocked-navigation` (15s server dedup, 10s non-blocking client dedup in `worker.js`); (3) added 30s per-`(registrable_domain, policy_id)` DNS `blocked_domain` burst coalescing in `DNSProxy` (while always returning `REFUSED` on every query); (4) updated `core_reports.py` to separate confirmed browser navigation blocks (`blocked_web_navigations`, `blocked_navigations_top`) from 30s-coalesced DNS episodes (`blocked_dns_requests`, `blocked_dns_top`) while preserving `raw_blocked_dns_requests` technical counts and cross-layer deduplicating DNS episodes within ±30s of a confirmed browser navigation block; (5) updated `parent-app/parent-views.js` with clear Vietnamese labels distinguishing browser navigations from DNS-level requests.
  - **`MT-05` (Premature native popups during browser address-bar autocomplete):** Two root causes: (1) `browser_timing.py` expired `navigation_enforcing` after 10 seconds while MV3 `chrome.alarms` wakes every 30 seconds, so when Edge suspended the MV3 worker on `edge://newtab` (where `pulse.js` does not run), `extension_notice_active()` returned `False` and speculative omnibox DNS queries popped up the floating Tk notice; (2) metadata-only prefetch RR types (`HTTPS`/`SVCB`) triggered native popups in DNS-only fallback mode with a short 5s cooldown. Fixed by: (1) separating strict 10s `DOMAIN_TTL_SECONDS` from 45s `ENFORCING_TTL_SECONDS` in `browser_timing.py` (still cleared immediately on `navigation_enforcing=False`, expiry, or revocation) and refreshing on `webNavigation.onBeforeNavigate`; (2) refusing `HTTPS`/`SVCB`/`TXT`/`SRV`/`CAA` silently without spawning a floating popup (still verifying `tray.visible()` per NT1); (3) raising production `DNSProxy` fallback `notice_cooldown_seconds` from `5s` to `30s`.
  - **`MT-06` (Delayed application block reporting):** `SyncEngine.outbox_loop()` slept an unconditional 60s between upload passes with no wakeup event on critical events, compounding with a 15s Parent Dashboard background report poll. Fixed by reducing `outbox_interval_seconds` to `15.0s`, adding thread-safe `SyncEngine.notify_outbox()` with a `2.0s` burst debounce (triggered on `blocked_app`, `blocked_domain`, `locked`, `quota_warning`, `override_granted`, `security`, `appeal`, and reconnect, with bounded exponential backoff up to 60s while offline), reducing Parent Dashboard background report refresh to `10s`, and exposing `last_synced_at` in `core_reports.py` / `parent-views.js` (targeting ~3–15s online latency).
  - **`UX-04` (UTC timestamps in native notification history):** `BlockNoticeManager._record_history()` formatted `self.now_utc().strftime('%H:%M:%S')` directly in UTC without converting to the household/local timezone, and `ChildTray` never passed `self.timezone` into `BlockNoticeManager`. Fixed by storing canonical UTC `ts_utc` on history rows, converting display `ts` to the household `ZoneInfo` (defaulting to OS local timezone when unset), wiring `timezone_name=self.timezone` and `self.notices.set_timezone(...)` in `ChildTray` on `/v1/tray/context` updates, and re-rendering open history immediately.
  - **`UX-08` (Reporting identity preparation for renamed apps):** `AppEnforcer.scan()` already verified each binary's SHA-256 (`ExecutableHashes.digest()`), but discarded it before emitting `blocked_app` / `app_stop`. Fixed by attaching verified `app_sha256` in the `DeliveredEvent` envelope (`app_activity_sink` in `EnforcementWorker` / `AgentService` → `v1_activity_metadata.app_sha256`), grouping verified-hash `blocked_app` and `app_stop` rows by `sha256` in `core_reports.py` (resolving canonical `subject` from enrolled policy `AppRule.process_name`, preserving `observed_subjects` aliases, never merging unrelated hashes or unhashed legacy rows), and displaying recognizable app names + observed filename aliases in `parent-app/parent-views.js` (coordinated for Phase 4 `UX-07`).
- **Automated Verification (`fe4b3d9`, macOS):**
  - `pytest` full suite: **517 passed, 0 failed, 1 skipped** (macOS `pwsh` skip; `508` sandboxed + `9` loopback socket tests), including new targeted tests for `MT-04`, `MT-05`, `MT-06`, `UX-04`, and `UX-08`.
  - `node --test` (`frontend-tests/v1.test.cjs`, `browser-extension/tests/v1.test.cjs`, `browser-extension/tests/worker.test.cjs`): **42/42 passed, 0 failed**.
  - `design-system/generate.py --check`: **17/17 PASS**; `pip check`: clean.
- **Note on Previously Noted Timezone Test:** `backend/tests/test_v1_dashboards.py::test_reports_household_zone_and_dst_interval_split` passed within the full 517-test suite (`0` failures).
- **Intermediate Two-VM Integration Build & Deployment (`1ca3caf`, 2026-12-28 — Windows ARM64):**
  - **Built & Verified Artifacts (from `git archive 1ca3caf` on `WIN-PVDT5LE5C5D`, offline self-checks PASS):**
    - `OGK-Server.exe` (`14,720,290` B, SHA-256 `708b42eaf4304fd34e5e8def08e555e90815051ec6475140de4237319ec6ad9a`)
    - `OGK-Server-Setup-arm64.exe` (`83,555,236` B, SHA-256 `23d0f2439cfbfe1beef1d0d31800e21f4b6fcc4f529c029cfac4e1d9baf02818`)
    - `OGK-Agent.exe` (`10,765,341` B, SHA-256 `d0c17880d7fb8f4d1759f1928220a05d9a18d7a34a91b5ca75809085016c471d`)
    - `OGK-Agent-Setup-arm64.exe` (`25,292,075` B, SHA-256 `0cc3390a4d2ca714b28756d6b33ac0f2890aa34c5bef095420c643666b0f7527`)
    - `OGK-Browser-Extension-Phase3.zip` (`34,066` B, SHA-256 `1b6f293b4b0daf81357436c1f2b844d10e5f350b8729ba996ea3d5b1966fe0da`), unpacked at `C:\OGK-UX-Review\OGK-Browser-Extension-Phase3\`
  - **Non-Destructive In-Place Deployment & Additive Schema Migration:**
    - Backups preserved at `WIN-OGK-SERVER:C:\Temp\ogk-phase3-backup-quiescent\` and `WIN-PVDT5LE5C5D:C:\Temp\ogk-agent-p3-backup\`.
    - Upgraded `WIN-OGK-SERVER` (`192.168.64.3`) in-place via `OGK-Server-Setup-arm64.exe /VERYSILENT /NORESTART` (`INSTALLER_EXIT=0`, installed SHA-256 verified) and restarted in Session 1. `--create-schema` created `v1_activity_metadata` (`34 → 35` tables, columns `delivery_id, source, app_sha256`) while preserving 100% of existing data (`v1_households=1`, `v1_accounts=2`, `v1_children=1`, `v1_devices=1`, `v1_policies=17`, `v1_activity=2469 → 2489+`, `v1_heartbeat_usage=1`, `v1_child_pins=1`, `v1_requests=2`). Existing `1,162` historical raw `blocked_domain` rows remained preserved intact and coalesce to `22` 30-second DNS episodes (`wikipedia.org: 10`, `reddit.com: 6`, `example.com: 4`, `facebook.com: 2`).
    - All Parent HTTPS checks returned `200 OK`: `GET /parent/`, `GET /child/`, `GET /kids/`, `HEAD /kids/agent-setup.exe`, `HEAD /kids/extension.zip`, `HEAD /kids/agent-windows.zip`.
    - Upgraded `WIN-PVDT5LE5C5D` (`192.168.64.2`) in-place via `install-windows.ps1 -Mode Update -SkipWizard` (installed SHA-256 verified, `OGKAgentService` `Running`, `--companion` in Session 1, `Ethernet` DNS `127.0.0.1`, `0` Application Event Log errors, `last_seen` updated automatically with zero re-pairing).
  - **Live 2-VM & Windows ARM64 Automated Verification:**
    - **Live DNS burst + urgent sync probe (`reddit.com`):** 5 rapid queries (`A`, `AAAA`, `HTTPS`, `A`, `AAAA`) all returned `REFUSED`; **exactly 1** `blocked_domain` row (`v1_activity_metadata.source='dns_filter'`) arrived on `WIN-OGK-SERVER` in `~12.1 s` (within 10–30s target). Port `8008` socket check: `Listen=1, Established=2, TimeWait=3, CLOSE_WAIT=0`; `server-runtime.log` confirmed bounded traffic (`4s` pulse, `10s` tray health `HEAD`, `60s` heartbeat, `events/batch` only when events exist).
    - **Windows ARM64 `pytest` (`C:\OGK-P3-Build`):** **`238/238`** passed (`test_v1_dashboards`, `test_lifecycle`, `test_contracts`, `test_pin_extension`, `test_agent_enforcement`, `test_dns_proxy`, and `test_agent_service` `mt05`/`mt06`/`mt09`; 1 transient Defender AV `%TEMP%` `os.replace` flake on `test_foreground_coalescing_1_hour_volume_and_rapid_switch_fractional_attribution` passed cleanly in `3.88s` on immediate re-run).
    - **Windows ARM64 `node --test`:** **`42/42`** passed, `0` failed.
    - **Isolated multi-device, retention & erasure check:** Confirmed simultaneous blocks on 2 distinct devices are NOT merged, independent blocks `>30s` apart are NOT merged, 90-day `retention.cleanup()` prunes `v1_activity_metadata` alongside `v1_activity`, and `DELETE /api/v1/children/{id}` erases `v1_activity_metadata` cleanly under `PRAGMA foreign_keys=ON`.
- **Interactive Two-VM Manual Verification (`1ca3caf`, Windows ARM64 — 6/6 PASS):**
  1. `MT-04`: Browser navigation blocks (`wikipedia.org`, `reddit.com`) reported accurately and separated from 30-second DNS episodes without double-counting; historical rows preserved honestly.
  2. `MT-05`: Zero premature native popups during Edge address-bar autocomplete while extension is active (including after New Tab idle >15s).
  3. `MT-06`: Application block reporting arrived in Parent Dashboard within the 10–30 second online target with `Đồng bộ gần nhất`.
  4. `UX-04`: Native notification history displayed local Vietnamese time (`UTC+7`), not UTC.
  5. `UX-08` (reporting identity): `putty.exe` and renamed `test-app.exe` (matching SHA-256) merged cleanly into one `PuTTY` entry preserving observed executable names.
  6. `MT-09` regression spot-check: Administrator (`khanh`) ↔ Standard User (`OGKChild`) switching kept `OGKAgentService` `Running` and tray visible.
- **Remaining Limitations & Open Release Gates:**
  - In DNS-only fallback mode (when the browser extension is disabled/absent), an `A`/`AAAA` prefetch query from an unprotected browser can still trigger a DNS-only fallback notice (rate-limited to 30s and non-focus-stealing) because DNS alone cannot distinguish speculative `A`/`AAAA` lookups from intentional navigation without weakening DNS-only transparency.
  - Final integrated clean-install/uninstall acceptance (`MT-01`, `MT-03`) remains **PENDING** until Phase 5.
  - Native Windows `AMD64` acceptance (`F-P0-05`) remains **OPEN**.

## 6. P2 — Mandatory UX improvements

### UX-01 and UX-02: Notification presentation

Remove visible aggregation suffixes such as `×2`, `×5`, and similar counters from child-facing notifications.

Preserve necessary internal aggregation and anti-spam behavior.

Do not show historical blocked websites in unrelated notifications, especially time-limit and schedule notifications.

Use event-specific notification layouts and titles.

The notification should focus only on the current event and the actions relevant to the child.

### UX-03 and UX-12: Clear, child-friendly wording

Replace generic technical titles such as “Thông báo từ OGK-Agent” with event-specific wording.

Prefer friendly application names over raw executable filenames where reliable.

Avoid redundant descriptions of the parent as the rule source.

Distinguish explicit website denial, category-based restrictions, exhausted app time, exhausted total time, and schedule restrictions.

Do not invent a reason that differs from the actual policy decision.

Provide direct access to the appropriate request flow where supported.

### UX-04: Timezone consistency

Native notification history appeared to display UTC timestamps while the browser and Windows desktop displayed local Vietnamese time.

Verify serialization and presentation.

Keep canonical timestamps internally where appropriate, but consistently convert human-facing timestamps to the intended local timezone.

Test date boundaries and timezone conversion.

### UX-05: False-positive website request flow

When a child opens the request flow from a blocked website, the blocked domain should be carried into the request as a structured field.

The parent should not have to manually extract the domain from the child's free-text explanation.

Validate and normalize domains server-side.

Clearly show what domain and subdomains will be allowed before confirmation.

Do not require the parent to re-enter information that OGK already knows.

### UX-06: Overlapping domain rules

The parent had these two rules:

- `wikipedia.org`: Block.
- `www.wikipedia.org`: Allow.

The `www` domain was accessible. After removing the explicit allow rule, all tested domains were blocked correctly.

This is not a confirmed domain matching defect.

Explain rule precedence and overlapping rules in the UI.

Show a contextual warning when parent-domain and subdomain rules conflict.

Preserve intentional exceptions and existing policy priority semantics.

Ensure DNS Agent and Extension decisions remain consistent.

### UX-07: Eliminate mandatory manual executable filename and SHA-256 entry

**This is a mandatory product usability requirement, not an optional enhancement.**

The current application rule creation workflow requires parents to manually enter a Windows executable filename and calculate a SHA-256 hash.

This is unsuitable for the intended non-technical users.

The parent should not need to understand executable filenames, process names, application installation paths, hashing algorithms, or PowerShell.

Do not address this problem by merely adding instructions explaining how to calculate SHA-256.

Redesign the normal application rule creation workflow so that the Agent performs technical application identification automatically.

#### Expected parent workflow

1. Select the child's device.
2. Open application management.
3. Search or browse the applications detected on that device.
4. Select an application using its friendly display name and icon where available.
5. Choose Allow or Block.
6. Optionally configure an individual daily time limit or application group.
7. Save and apply.

No manual executable filename or SHA-256 entry should be required during this normal workflow.

#### Application discovery and inventory

- Inspect and reuse existing application inventory, process observation, application usage metadata, and executable identification mechanisms before adding new infrastructure.
- Support discovering applications on the child's computer, including newly installed or newly detected applications.
- Obtain the executable filename and calculate SHA-256 automatically on the Agent side.
- Perform hashing efficiently, with appropriate bounded caching and invalidation when files change.
- Present friendly application names, icons, and relevant identification information where reliably available.
- Avoid exposing unnecessary private file paths or unrelated filesystem contents.
- Avoid collecting sensitive process arguments, document names, window titles, or other information outside the existing privacy model.
- Do not upload executable files merely to identify applications.
- Scope discovered applications to the correct paired device.
- Clearly distinguish applications that are available, newly detected, unavailable, or changed.

#### Parent interface

- Provide a searchable list of detected applications.
- Reuse the existing OGK design system.
- Make rule creation understandable without requiring technical knowledge.
- Display useful loading, empty, offline, and synchronization states.
- Allow parents to request an application inventory refresh where appropriate.
- Avoid duplicate entries for identical application identities.
- Integrate detected application selection into the existing application management workflow rather than creating unnecessary separate interfaces.
- Keep executable filename and SHA-256 details within an optional advanced section.
- Manual rule creation can remain available for technical users, but it must not be the default or mandatory workflow.

#### Security and policy semantics

Automatic identification must preserve, not replace, existing security guarantees.

- Maintain SHA-256-based identification and enforcement when an executable is renamed.
- Do not fall back to unverified filename-only identification simply to simplify the interface.
- Ensure application identity metadata originates from the authorized paired Agent and follows existing authentication and integrity requirements.
- Validate application rule creation on the server.
- Prevent cross-device and cross-profile identity confusion.
- Handle application updates, changed hashes, legitimate versions, and replaced executables explicitly.
- Document the intended policy behavior when an application changes identity.
- Do not silently broaden allow rules or weaken an existing block when an application is updated.
- Preserve the intended child-versus-administrator privilege boundary.
- Keep protected system and essential components safe from inappropriate rule creation under the existing policy model.

#### Acceptance criteria

Using a fresh parent account and a paired child device:

1. Install or launch PuTTY on the child computer.
2. OGK detects the application and presents it in the parent's application management interface.
3. The parent selects PuTTY and creates a block rule without entering any executable filename or SHA-256 hash.
4. The Agent automatically supplies the required application identity.
5. PuTTY is successfully blocked.
6. A renamed copy with the same SHA-256 remains blocked.
7. The parent can allow PuTTY again without manual technical input.
8. The parent can configure an individual time limit for PuTTY using the same simple workflow.
9. Offline, stale inventory, changed application identity, and synchronization states are handled clearly.
10. Existing manually created rules remain compatible.
11. Existing security and privacy requirements remain satisfied.

A non-technical parent must be able to manage application rules end-to-end without opening PowerShell, Command Prompt, Task Manager, or File Explorer.

### UX-08: Application identity in reports

The original `putty.exe` and renamed copy `test-app.exe` had the same SHA-256 and were correctly blocked.

However, they appeared as separate applications in the aggregate report.

Where reliable identity information exists:

- Group matching binaries by application identity or SHA-256.
- Use a recognizable application display name in the aggregate report.
- Preserve actual observed executable names in appropriate diagnostic details.
- Maintain accurate total block counts.

Avoid incorrectly merging unrelated applications or assuming that different legitimate versions always have identical hashes.

Coordinate the implementation with UX-07 so that application discovery, rule creation, enforcement, and reporting use compatible identity semantics.

### UX-09: Scheduled restriction warnings

Changing the schedule to exclude the current time locked the child session immediately.

Enforcement worked correctly, and opening the schedule restored access.

Improve advance warnings for scheduled restrictions.

Consider a short, clearly communicated save-work grace period for ordinary schedule changes, subject to the intended policy semantics.

Preserve explicit immediate-lock behavior.

Do not introduce repeatable grace-period bypasses or weaken enforcement.

### UX-10: Onboarding friction

Review the HTTPS trust setup and Extension installation experience.

- Make certificate verification instructions understandable and concise.
- Preserve explicit certificate fingerprint verification and trusted certificate installation.
- Clarify why the initial browser privacy warning appears and how the intended secure onboarding flow resolves it.
- Avoid unnecessary console windows behind graphical setup guides.
- Reduce repetitive instructions across the installer, `/kids/`, and child portal while keeping security-critical steps clear.
- Ensure instructions are understandable to ordinary parents.
- Prefer the already bundled browser extension directory when appropriate to avoid unnecessary downloads and extraction steps.

Do not remove security-critical verification steps merely to reduce friction.

### UX-11: Architecture-specific installer selection

The Windows download page described the ARM64 installer as recommended for most Windows computers.

Correct architecture labeling and provide appropriate installer selection.

Do not label an ARM64 artifact as a universal Windows installer.

Verify native x64 independently before claiming x64 release readiness.

## 7. Previously successful manual tests — preserve these behaviors

The following flows worked during manual testing on Windows ARM64:

- Server installation and setup wizard.
- LAN access.
- HTTPS certificate verification and trust setup.
- Agent installer download with matching SHA-256.
- Agent installation and device pairing.
- Child PIN creation and login.
- Extension installation and initial connection.
- Explicit website blocking and unblocking.
- False-positive requests and parental approval.
- Daily screen-time enforcement.
- One-minute warning and automatic Windows session locking.
- Continued enforcement after login.
- Additional-time requests and approval.
- Schedule enforcement and restoration.
- Application blocking and unblocking.
- SHA-256-based enforcement after executable renaming.
- Per-application time limits.
- Offline enforcement when the Server is unavailable.
- Core protection when the browser Extension is disabled.
- Most reboot-persistence checks.

Do not regress these flows.

These observations do not replace automated regression coverage, native x64 verification, or full release acceptance testing.

## 8. Findings that must NOT be misclassified as confirmed OGK defects

### HTTP 400 for example.com

The same HTTP 400 and HTTPS issue occurred on both the child and parent VMs.

`www.example.com` remained accessible.

No sufficient evidence establishes OGK as the cause.

Do not modify the DNS filtering implementation solely to address this observation.

### Wikipedia subdomain exception

The `www.wikipedia.org` accessibility issue was caused by an existing explicit Allow rule overlapping with the parent-domain Block rule.

After removing the Allow rule, the domain was blocked.

Do not change working subdomain precedence semantics without a documented reason.

### SmartScreen warnings

The installer was successfully downloaded and verified against its expected SHA-256 despite SmartScreen warnings.

Treat signing and reputation as distribution concerns, not as evidence of a broken installer.

### Missing Extension in a new Windows user profile

Browser extensions are generally installed per browser profile.

The absence of an Extension in a newly created Windows account is not itself evidence of a failure in machine-level Agent protection.

The separate Agent Service stopping issue remains critical.

### Delayed PuTTY report

The events eventually appeared.

Investigate synchronization delay rather than assuming permanently lost telemetry.

## 9. Execution plan

### Phase 1 — Critical Windows Service remediation

- MT-09.
- Verify on the actual Administrator and Standard User accounts.
- Verify protection and privilege boundaries.

### Phase 2 — Runtime and installer reliability

- MT-08.
- MT-02.
- MT-03.
- MT-01.

### Phase 3 — Reporting and notification correctness

- MT-04.
- MT-05.
- MT-06.
- UX-04.
- The reporting portion of UX-08.

Coordinate application identity changes with Phase 4 before making incompatible schema or identity changes.

### Phase 4 — Mandatory usability improvements

Divided into two sequential subphases:

- **Phase 4A — Functional UX improvements (IMPLEMENTED & macOS AUTOMATED PASS; interactive Windows ARM64 + AMD64 acceptance pending):**
  - **Workstream 1 (`fa02745` — `UX-07`, `UX-08`):** Path-free Agent app discovery (`agent/app_inventory.py`), additive `v1_device_app_inventory` table (`lifecycle.py` erasure), `POST /api/v1/agent/app-inventory`, `GET /api/v1/devices/{id}/apps`, `POST /api/v1/devices/{id}/apps/refresh`, Parent UI searchable discovered-app picker with 1-click SHA-256 rule creation & hash-change/duplicate-name/offline handling, and `UX-08` `display_name` coordination in SHA-256 grouped reports.
  - **Workstream 2 (`0c4422e`, `49cb0a4` — `UX-01`, `UX-02`, `UX-03`, `UX-12`):** Event-specific child-friendly Vietnamese notification titles/copy (`classify_notice`), removal of visible `(×N)` suffixes, isolation of recent blocked-domain history to domain-block notices only, preserved NT1 rule author line, and direct action buttons (`Báo chặn nhầm`, `Xin thêm giờ`, `Mở Góc của con`).
  - **Workstream 3 (`09de827` — `UX-05`, `UX-06`):** Additive `v1_request_contexts` table (`lifecycle.py` & `retention.py` erasure) unifying Child Web and tray appeals with validated `domain`/`block_kind`, Child Web structured domain chip (no manual domain re-typing), Parent Inbox auto-prefill for `allow_domain` + scope preview, and live `detectDomainRuleConflicts()` warnings for overlapping parent/subdomain overrides, redundancies, and duplicates.
  - **Workstream 4 (`702af90` — `UX-09`):** 5-minute + 1-minute advance curfew warnings before blocked schedule slots and a one-time, non-repeatable, monotonic-clock 60-second save-work grace period on live schedule tightening for active unlocked sessions (preserving immediate `lock_now` and immediate startup/out-of-schedule locks).
  - **Workstream 5 (`81bf1b4` — `UX-10`, `UX-11`):** Accurate `x64` vs. `ARM64` installer detection, dual-architecture `/kids/agent-setup-{arch}.exe` download support (never labeling ARM64 as recommended for most Windows PCs), clear self-signed LAN HTTPS warning explanation on `/kids/`, bundled `C:\Program Files\OGK-Agent\extension` folder prioritized ahead of ZIP extraction on `/kids/` and `/child/`, and `CREATE_NO_WINDOW` hygiene for Windows setup subprocess calls.
- **Phase 4B — Parent Dashboard UI/UX refinement (IMPLEMENTED & DEPLOYED to `WIN-OGK-SERVER` at `73eecb2`; awaiting user review before Child Dashboard / Companion / Extension / Installers / Cleanup):**
  - **Workstream 1 (`9f94feb`):** Standardized canonical Vietnamese terminology (`Yêu cầu của con`, `Hồ sơ của con`) and refined design tokens (`design-system/tokens.json`, `design-system/terminology.json`, regenerated all `17` assets), tightened `232px` sidebar, scope-aware topbar badge, non-blank empty-device `<select>`, clean Login page without redundant feature blurb, fixed `.schedule-view-btn` hover contrast, and established consistent button/table/toolbar/empty-state primitives.
  - **Workstream 2 (`bf611c2`):** Rebuilt Application & Website page — restored compact `Quy tắc ứng dụng` table as primary content, moved discovered-app inventory into a dedicated searchable `+ Thêm ứng dụng` modal (`#add-app-modal`) with noise filtering (`IEDIAGCMD.EXE`, `IEXPLORE.EXE`, `TabTip.exe`, `wab.exe`, `wabmig.exe`, `StoreDesktopExtension.exe`, VM guest daemons in both `agent/app_inventory.py` and Parent UI while preserving legitimate Microsoft user apps and optional background-item toggle), made `Quy tắc trang web` primary with compact table + live conflict warnings + calmer `Trang học tập & an toàn` and `SafeSearch` secondary cards, and aligned `Nhóm nội dung` table without redundant status badges.
  - **Workstream 3 (`44b2b1d`):** Flattened Overview KPI layout (removed nested outer card & redundant zero-state/quick-action copy, excluded OGK/system internals from default Overview Top 5), replaced Report filter block with compact single-row toolbar + toggleable custom start date + right-aligned sync timestamp, suppressed redundant weekly chart for 7-day windows, fixed full-width SVG bar chart scaling/contrast and missing-vs-zero markers, consolidated App & Website rankings with honest legacy-unhashed vs SHA-256 disambiguation and collapsible `Ứng dụng hệ thống & nền`, and tucked raw DNS counts & browser/DNS breakdown into progressive `Chi tiết kỹ thuật` disclosures.
  - **Workstream 4 (`2afa697`):** Refined Screen Time (self-descriptive weekday/weekend labels, natural Vietnamese timezone `Giờ Việt Nam (UTC+7)`, compact group-limit table), Child Requests (`Yêu cầu của con` flat inbox with distinct child message vs parent reply), Devices (compact cards, `Liên kết đăng nhập cho con`, `Khác ▾` overflow menu, collapsible IP in pairing history), Audit timeline (removed header version clutter), and Privacy (retention summary strip, accurate Phase 4A app-inventory collection disclosure, clear Danger Zone).
  - **Workstream 5 (`73eecb2`):** Visual/responsive verification across `1920`–`390px` viewports, micro-polish fixes (mobile closed-sidebar shadow, inbox reply input flex, audit phrasing), and concise UI/UX principles documented in `DESIGN.md`.
- **Phase 4B.1 — Parent Dashboard Final UI/UX Polish (IMPLEMENTED & DEPLOYED to `WIN-OGK-SERVER` at `13c8daa`; awaiting user review before freezing Parent Dashboard and moving to remaining surfaces):**
  - **Files changed (`13c8daa`):** `backend/app/assets/v1-reports.js`, `backend/app/assets/v1.css`, `parent-app/index.html`, `parent-app/script.js`, `parent-app/parent-views.js`, `parent-app/policy-editor.js`, `parent-app/lifecycle.js`, `DESIGN.md`, `frontend-tests/v1.test.cjs`.
  - **Implemented refinements by page:**
    - **Global topbar, terminology & formatting:** Removed duplicate `#device-conn-badge` next to page titles when `#device-select` already shows device online/offline status (keeping `Tổng hợp N thiết bị` exclusively for multi-device aggregate Reports); standardized `"Ứng dụng & Trang web"` / `"Trang web"`, `"3 giờ 10 phút"` (via shared `formatMinutesCompact`/`formatDurationHuman` with `< 1 phút` honesty for 1–29s), `"Windows Terminal"` (`WindowsTerminal.exe`), `"Giới hạn (phút/ngày)"`, and finalized the 7 UX principles in `DESIGN.md` Section 6.
    - **Overview (`Tổng quan`):** Removed `"Gỡ khóa thủ công"` subtitle under `Mở khóa` so all 3 Quick Actions align evenly (with contextual explanation moved into `#exception-drawer` and accessible `title`); synced remaining-time KPI text color (`data-level="warn|high"`) with progress-bar warning states; removed redundant `"Máy tính của b · b"` duplication and raw hex/verification badges from Top 5 Apps.
    - **Activity Reports (`Báo cáo hoạt động`):** Compact toolbar hides `"Chọn ngày bắt đầu"` while custom date input is expanded, adds `dd/mm/yyyy – dd/mm/yyyy` range summary, omits repeated online/offline status from report device filter; moderately reduced SVG chart heights (`172px` Usage, `162px` Blocked); rounded daily detail durations to match chart/KPIs; replaced full-width `"Chi tiết kỹ thuật"` rows with compact right-aligned chevron `<details class="rank-inline-disclosure">` toggles; normalized `"PuTTY suite"` → `"PuTTY"` visually; sized share bars honestly to actual `%` share with explicit denominator notes; renamed Website heading to `"Thời gian trên trang web"` and removed decorative rank numbers on Content Categories while sorting descending.
    - **Screen Time (`Thời gian sử dụng`):** Constrained weekday/weekend numeric inputs while keeping all 4 preset chips on one line; simplified timezone display to `"Giờ Việt Nam (UTC+7)"`, shortened hint to `"Nhấn hoặc kéo để chọn giờ · 30 phút/ô"`, renamed schedule grid total column from `"Tổng"` to `"Giờ mở"`, compacted `"Chỉnh theo khung giờ"` start/end selects (`106px`) and normal-case `"+ Thêm khung giờ"` button.
    - **Applications & Websites (`Ứng dụng & Trang web`):** Added WCAG AA semantic Allow/Block/Ask dropdown colors with text labels; replaced verbose App `"Chi tiết"` button with compact bordered chevron button (`.btn-icon-compact`); calmed `Trang học tập & an toàn` card (subtle green left accent + neutral background); compacted `SafeSearch` into compact provider rows + ONE grouped `Chi tiết kỹ thuật` disclosure and honest sync badge (`Đang áp dụng` / `Chờ đồng bộ` / `Chưa áp dụng`); removed obvious Content Category descriptions beneath each row and tucked scope details into a collapsible `Phạm vi phân loại của từng nhóm nội dung` disclosure.
    - **Child Requests (`Yêu cầu của con`):** Tightened card padding, set child messages to normal weight (`400`), softened parent reply border, widened action `<select>` so `"Đồng ý: Cho phép trang web"` fits on one line.
    - **Devices (`Thiết bị`):** Replaced stretched status rows with a compact 2×2 `.device-status-grid` and renamed `"Thực thi"` → `"Chế độ sử dụng"`.
    - **Audit History (`Nhật ký thay đổi quy tắc`):** Rewrote `describeAuditEntry()` to diff stored `before.policy` / `after.policy` into concrete rule-level headlines (`Chặn ứng dụng PuTTY`, `Cho phép trang web wikipedia.org`, `Đổi giới hạn ngày thường: 120 → 200 phút`, `Cập nhật lịch sử dụng (Thứ 2)`) while keeping internal versions/IPs/JSON in `Chi tiết kỹ thuật` and preserving an honest generic fallback when historical entries lack before/after policy payloads.
    - **Privacy & Data (`Quyền riêng tư & Dữ liệu`):** Condensed bullets into scannable keyword-led items preserving 100% of privacy, Phase 4A inventory, retention, and offline-deletion disclosures; shortened deletion-history empty state.
    - **Dialogs & PIN Modal (`#pin-modal`):** Consolidated device name, connection state, and PIN state into a single context block (removing duplicate device name and nested status parentheses), removed repeated `"6–12 chữ số"` copy, renamed cancel button to `"Hủy"`, and right-aligned modal actions (`.modal-actions-end`).
  - **Key design decisions, findings & deferrals:**
    1. **Application identity grouping (`4.2.C`):** Historical pre-Phase-3 `app_stop` rows lack `app_sha256`. Merging unhashed historical rows with SHA-256 verified rows solely by filename is unsafe and was intentionally deferred; uncertain/distinct identities remain separate with calm inline `(dữ liệu cũ)` / `(bản #N)` labels and full verification/hash IDs inside per-row chevron disclosures.
    2. **OGK Agent / system-process accounting finding (`4.2.D`):** Verified in `backend/app/services/core_reports.py` that `overall_seconds` is sourced strictly from `v1_heartbeat_usage` (unlocked Windows session timer, independent of active window) while `top_apps` comes from `app_stop` foreground intervals. Foreground `OGK-Agent.exe` time does **not** double-count `overall_seconds`, though displaying it in primary parent Top Apps is confusing; UI separates OGK/system processes into collapsible `Ứng dụng hệ thống & nền (N)` without mutating historical DB records or accounting semantics.
    3. **Application-specific icons (Priority 3 optional):** Skipped building a new icon extraction/sync subsystem to avoid release risk; kept clean consistent glyph badges.
  - **Visual verification screenshots (isolated fixture at `http://localhost:18008/parent/`):** 21 full-sweep screenshots (`p4b1_01`..`p4b1_17`), 5 micro-polish spot-checks (`p4b1_fix_01`..`05`), 11 manual-acceptance-correction screenshots (`p4b1c_01`..`p4b1c_09`), and 11 final-correction screenshots (`p4b1f_01_reports_usage.png` .. `p4b1f_11_screentime_hover.png`) stored under `/Users/khanhnguyen/.gemini/antigravity/brain/9595d9a0-af90-4654-8326-dedbc2253753/browser_sandbox/screenshots/`.
  - **Deferred remaining Phase 4B observations (awaiting user review of Parent Dashboard before proceeding):**
    1. **Extension bundled folder path consistency:** Frozen PyInstaller places the bundled extension at `C:\Program Files\OGK-Agent\_internal\extension`, whereas `/kids/` and `/child/` text cites `C:\Program Files\OGK-Agent\extension`.
    2. **Child Web copy condensation:** Condense repeated sentences in `#child-ext-desc`.
    3. **Windows desktop dialog DPI & spacing consistency:** Normalize wrap lengths, card padding, and button widths across `setup_wizard.py`, `server_wizard.py`, `server_tray.py`, `extension_guide.py`, and `child_tray.py` at 100%–150% Windows DPI scaling.
    4. **Agent rebuild for `agent/app_inventory.py` noise filter:** Included in repo at `bf611c2`; Parent UI already filters existing stored VM inventories immediately, while native Agent binary rebuild awaits Phase 4B/Phase 5 approval.

### Phase 5 — Full regression and release verification

- Run the full automated regression suite.
- Run complete native Windows integration tests.
- Rebuild and verify release artifacts.
- Verify a clean installation on both Parent and Child VMs.
- Verify installation under an administrator account followed by ordinary use under a Standard User account.
- Verify uninstall and reinstall workflows.
- Verify offline enforcement, reconnect behavior, and reboot persistence.
- Perform native Windows x64 verification separately.
- Record remaining limitations honestly.
- Produce an evidence-based GO/NO-GO assessment against the SPEC and mandatory native AMD64 matrix in the existing release documentation.

#### Deferred repository hygiene backlog (from Phase 0 audit)

Do not execute until Phases 1–4 functional/UX remediation is verified. Preserve Category D compatibility/safety guards (`parent-app/style.css`, `dashboard.css`, `Tailwind-LICENSE`, `child-app/v1.html`, `agent/anti_tamper/*`, `kiosk_lock.py`, `tray_companion.py`, `agent/lan_discovery.py`, `fonts.css` + `fonts/`, `qr-svg.js`, `update-windows.ps1`, `CaiDat_MayCon.bat`, `KhoiDong_ChaMe.*`, compatibility `requirements.txt`, and `.venv/local-data/`):

- [ ] **Category B documentation sync:** Update `DESIGN.md` (`13` → `17` generated assets), `README.md`, `PROGRESS.md`, `AUDIT.md`, `docs/onboarding-overhaul.md` (Section 4 table & `## 8` / `## 7` ordering), consolidate `docs/windows-amd64-handoff.md` with `docs/onboarding-overhaul.md` Section 8, and refresh `docs/evidence/onboarding-screenshots/`.
- [ ] **Category C low-risk dead asset/stub cleanup (verify + full regression):** Remove unused root `style.css`, `child-app/style.css`, `child-app/script.js`, `backend/app/assets/dashboard.js`, `agent/cloud_sync.py`, and retired `parent-app/parent_dashboard.py` / `child-app/child_dashboard.py` (prevents bundling `.py` stubs under static mounts `/parent/` and `/child/`).
- [ ] **macOS pytest stray-directory fix:** Prevent `backend/tests/test_phase2_edge_cases.py` (`test_checkpoint_directory_invokes_windows_protected_files`) from mutating `os.name = 'nt'` across POSIX `Path` operations.
- [ ] **Explicitly retained under feature freeze (`F-P2-12`):** Keep gated legacy backend routers/models/compatibility fixtures intact unless explicitly authorized.

Do not claim release readiness while a critical issue or required native verification gate remains open.

## 10. Immediate instructions

**Start with Phase 1 ONLY.**

First reproduce MT-09 and provide a concise evidence-based diagnosis.

Then implement the smallest complete fix, add regression tests, and validate the behavior on the actual Windows ARM64 Child VM using both Administrator and Standard User accounts, or an equivalent isolated Windows test environment if the original VM is unavailable. If interactive verification cannot be performed, provide precise manual steps and keep MT-09 unresolved pending evidence.

Preserve the entire backlog above for subsequent phases.

Do not proceed to Phase 2 until Phase 1 has been verified and the teammate/developer has approved continuation.

At the end of Phase 1, report:

- Confirmed root cause with code references.
- Reproduction evidence before the fix.
- Files changed and rationale.
- Security implications.
- Automated tests added and results.
- Native VM test results with actual evidence.
- Remaining limitations.
- Commit ID.
- Manual steps required from me, if any.
- Explicit PASS/FAIL status for MT-09.

If the issue cannot be reproduced or verified, report it as unresolved rather than claiming success.

Prioritize correctness and security over cosmetic improvements.

For later phases, request approval before expanding scope beyond the findings documented here. Do not omit mandatory usability requirements simply because the underlying technical functionality already works.
