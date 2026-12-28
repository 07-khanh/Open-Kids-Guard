# Browser-Extension Navigation Blocking Alongside the Independent DNS Agent

Status: **Implementation and automated backend/extension/parity regressions complete; live Windows Edge/Chrome acceptance pending execution.**

## 1. Purpose and Separation of Responsibilities

Confirmed Edge testing (2026-12-01) established that `OGKAgentService`'s local DNS proxy blocks clean-state / fresh DNS lookups for blocked domains, while normal Edge can still render previously visited pages from `(disk cache)` with `0 B` transferred without issuing a DNS query. Memory cache, Back/Forward Cache (BFCache), and already-open tabs exhibit the same DNS-layer limitation.

This feature adds complementary Manifest V3 (MV3) navigation blocking in [browser-extension/](../browser-extension/) alongside the independent Windows DNS agent:

- **Independent DNS enforcer (`OGKAgentService`):** Continues enforcing all fresh DNS lookups on `127.0.0.1:53` and `::1:53`, DoH endpoint refusal, SafeSearch CNAME mapping, authoritative F3 `blocked_domain` logging, overall timing/quotas/schedules, and seven-day fail-open expiry completely independently of the browser extension.
- **Complementary MV3 navigation blocker (`browser-extension/`):** Intercepts cached pages (disk cache, memory cache), Back/Forward (BFCache) transitions, and already-open tabs in declared Chrome/Edge profiles when connected via device-bound child PIN, using hostname-only checks and zero page-content inspection or TLS interception.

## 2. Credentials, Permissions, and Privacy Boundaries

- **Persisted 12-hour scoped extension session (`MT-08`):** The extension's opaque 12-hour bearer token (strictly scoped to `timing-pulse`, `status`, and `notice-display`) and last synced policy snapshot are persisted in extension-private `chrome.storage.local` (`v1Session`) alongside `chrome.storage.session` so browser restarts, MV3 Service Worker wakes, and Windows reboots automatically restore protection and resume synchronization without requiring manual PIN re-entry while the credential remains valid. Agent refresh tokens, device credentials, PINs, signing keys, and `127.0.0.1:8765` tray IPC tokens are **never** exposed to or persisted by the browser extension, and `/child/` still uses zero `window.localStorage`.
- **Origin-bound restoration & immediate revocation:** On startup or worker wake, `v1Session` is restored only if its origin matches the pinned `trustedOrigin` (or `managedOrigin`) and `token_expires_at` has not elapsed, and is immediately re-validated against `GET /api/v1/extension/policy`. HTTP `401` (expired >12h or revoked via PIN reset, device removal, or child deletion) immediately clears `v1Session`, removes all owned DNR rules, and reports `disconnected` (`revoked_or_expired_token`).
- **Minimal permissions:** [manifest.json](../browser-extension/manifest.json) declares only `alarms`, `declarativeNetRequest`, `idle`, `scripting` (strictly scoped to re-injecting `connect.js` into already-open HTTPS `/child/` tabs after disable/re-enable or reload), `storage`, `tabs`, and `webNavigation` (plus existing `http://*/*` and `https://*/*` host permissions). `pulse.js` remains timing-only; the legacy `declarative_net_request` `"adult"` static ruleset has been removed from `manifest.json` and `adult-rules.json` retains only reserved `.example` synthetic fixtures. If bridge re-injection is unavailable or stale, `/child/` detects it before minting a token and shows an explicit reload instruction rather than reporting success.
- **Origin pinning & offline resilience (`F-P0-04`, `F-P1-14`):** First v1 enrollment accepts only HTTPS household/LAN origins (or an explicit `chrome.storage.managed.serverOrigin`), verifies `/api/v1/extension/status` before modifying DNR rules, and pins `trustedOrigin` in `chrome.storage.local` so rogue public sites cannot hijack the extension. Fast local operations (`get-status`, `blocked-page`, navigation enforcement, bridge reattach) run on a dedicated `localWork` queue independent of slow network `track()` fetches, and appeal/reconnect links propagate `?device_id=` to `/child/` (where `child-app/v1.js` scrubs query parameters via `history.replaceState`).
- **Hostname-only evaluation:** Only normalized top-level navigation hostnames (`url.hostname`) are inspected. URL paths, query strings, fragments, DOM content, and page titles are never read or passed to `blocked.html` (`?kind=<kind>&host=<host>&v=<policy_version>`).

## 3. Authenticated Policy Delivery and Parity with `DomainFilter`

- **Single source of truth ([extension_policy.py](../backend/app/services/extension_policy.py)):** `GET /api/v1/extension/policy` (authenticated by `Depends(auth.extension)`) builds a canonical, device-scoped navigation policy snapshot directly from the exact same `Policy`, `PERMANENT_SAFE`, `policy.nt6_allowlist.school_portals`, bundled `DomainTable` (`categories.csv` + `public_suffix_list.dat`), `doh.txt`, and household-day domain/category usage counters used by [agent/domain_filter.py](../agent/domain_filter.py).
- **Fast change detection:** `POST /api/v1/extension/pulse` (preserving `204 No Content`) and `GET /api/v1/extension/status` emit `X-MMT-Policy-Version` and `X-MMT-Policy-Hash` response headers so the extension refreshes immediately when either the policy version changes or a daily domain/category budget is exhausted.
- **Deterministic precedence ([policy_eval.js](../browser-extension/policy_eval.js)):**
  1. **Priority `1000` (`allow`):** Immutable NT6 safety exemptions (`tongdai111.vn`, `moet.gov.vn`, `bocongan.gov.vn`, provisioned `school_portals`, `emergency_domains`) and the trusted LAN server host. Always override conflicting block rules. (*Factual correction:* Hotline 111's website is `tongdai111.vn`; mistaken `111.vn` and its observed redirect destination `vietsi.net` are deliberately **not** exempted.)
  2. **Priority `900` (`redirect`):** Known DoH endpoints (`doh.txt`).
  3. **Priority `500 + labelCount`:** Explicit `domain_rules` (`allow` or `redirect` to `blocked.html`), so a more-specific subdomain allow (e.g. `ok.example.com`) beats a broader parent block (`example.com`). Exact dot-delimited label matching only; never substrings.
  4. **Priority `100 + labelCount`:** Active bundled category entries (`block`, `ask`, `expired`, plus any more-specific allowed category subdomain overriding a blocked ancestor).
  5. **Priority `50`:** Unclassified default (normally `allow`; catch-all only if explicitly non-allow).
- **Two-layer MV3 enforcement ([worker.js](../browser-extension/worker.js)):**
  - **Layer A (`declarativeNetRequest` `main_frame` dynamic rules, IDs `10000..19999`):** Blocks fresh and disk-cached top-level navigations before rendering.
  - **Layer B (`webNavigation.onCommitted`, `webNavigation.onHistoryStateUpdated`, `tabs.onUpdated`, `tabs.onActivated`, and all-tab sweep on policy update):** Intercepts memory-cache restores, Back/Forward (BFCache) transitions (`frameId === 0`), and already-open active or background tabs across all windows.

## 4. Explicit Protection Status and Lifecycle Semantics

The extension popup ([notices.html](../browser-extension/notices.html) / [notices.js](../browser-extension/notices.js)) and toolbar badge explicitly report the active state without overstating protection:

| State | Badge | Cached-page protection | Meaning and user guidance |
| --- | --- | --- | --- |
| `connected` | `ON` | Active | Connected to server with valid non-expired policy `vN`; DNR + active tab/BFCache protection matches agent DNS rules. |
| `offline_cached` | `OFFL` | Active (session-only) | Network outage during an active browser session; enforcing last synced policy `vN` until `expires_at` or browser close. Explicitly warns that server policy updates and revocations cannot apply while offline. |
| `awaiting_policy` | `WAIT` | Inactive | Device connected, waiting for parent to publish policy version 1. |
| `expired` | `EXP` | Inactive (fail-open) | Policy `expires_at` reached (>7 days); extension removes all DNR rules and stops redirecting, consistent with Decision 18. |
| `disconnected` | `OFF` | Inactive | Not connected, full browser restart (`browser_restarted`), or token revoked/expired (`revoked_or_expired_token`). Explicitly states cached-page protection is **not** active, DNS enforcement by `OGK-Agent` continues independently, and provides a link/steps to reconnect via `/child/` using the child PIN. |

### Exact Lifecycle Policies

1. **Full browser restart / Windows reboot (`MT-08`):** On next startup (`onStartup` / worker wake), `worker.js` rehydrates the persisted 12-hour `v1Session` if `origin` matches `trustedOrigin` and `token_expires_at` has not elapsed, re-installs cached DNR rules, and immediately re-validates via `GET /api/v1/extension/policy`. When the server is reachable and the token is valid, protection resumes automatically as `connected` (`ON`). When the server is temporarily unreachable at startup and the cached policy + 12-hour token are still valid, protection resumes honestly as `offline_cached` (`OFFL`) and auto-syncs once connectivity returns. If the 12-hour token has expired or been revoked (`401`), `v1Session` and all owned DNR rules are wiped and the popup transitions to `disconnected` (`revoked_or_expired_token`) with a direct link to `/child/` for PIN reconnection.
2. **Policy expiry (`expires_at`):** Checked on sync, on alarm ticks, and before every navigation redirect. Once `Date.now() >= Date.parse(expires_at)`, the extension clears all owned DNR rules, stops redirecting tabs, and reports `expired` (fail-open).
3. **Child dashboard logout (`POST /api/v1/auth/logout`):** Deletes the browser's dashboard session cookie (`mmt_session`) while leaving the separate 12-hour scoped extension credential active for the remainder of its session/TTL (matching Decision 10: dashboard logout must not stop enforcement). Neither dashboard logout nor extension disconnection stops `OGKAgentService` DNS or time enforcement.
4. **Token revocation (PIN reset, device removal, re-pairing, child deletion):** The server immediately invalidates the hashed extension credential. On the next online extension call (`/pulse`, `/policy`, `/status`, `/notices`), HTTP `401` immediately clears `chrome.storage.session`, wipes all owned DNR rules, and switches status to `disconnected` (`revoked_or_expired_token`).
5. **Network outage (offline):** While the household server is unreachable, the server **cannot** push immediate revocation or new policies to the browser extension. During the current browser session, the extension continues enforcing its last synced policy snapshot until connectivity resumes (receiving new policy or `401`), `expires_at` passes (fail-open), or the browser closes (clearing `chrome.storage.session`).

## 5. Avoiding Duplicate Companion and Extension Notices

- When the extension is actively enforcing a non-expired policy **and** its protected `chrome.exe`/`msedge.exe` window has OS focus (`protectedWindowFocused() === true`), `POST /api/v1/extension/pulse` includes `navigation_enforcing: true` and `policy_version`. Pulses fire immediately after `connect()` / `syncV1Policy()`, on `tabs.onCreated` / `tabs.onActivated` / `windows.onFocusChanged` / `webNavigation.onCommitted`, every 4s from visible `blocked.html` / `pulse.js`, and via an auto-restarting 4s in-worker keepalive while active (so MV3 service-worker suspension on `edge://newtab` cannot leave the 10-second backend pulse expired). Hostname extraction rejects IP literals and omits the household server origin itself (`domain: null`) so pulses from `https://<LAN-IP>:8008/child/` never fail `Domain` validation with HTTP `422`. Unfocused or locked windows (including an unprotected Edge InPrivate window while normal Edge sits in the background) emit `navigation_enforcing: false` so fallback companion notices are never suppressed.
- The backend relays that ephemeral 10-second in-memory status to the agent via `X-MMT-Extension-Enforcing: 1` and `X-MMT-Extension-Policy-Version` headers on `GET /api/v1/agent/browser-domain` (leaving the JSON body unchanged). `SecureTransport.request_with_headers()` returns per-response headers directly so concurrent `heartbeat`/`outbox` requests cannot overwrite them.
- When `DNSProxy._notify_block()` handles a blocked query while `chrome.exe`/`msedge.exe` is in the foreground, `SyncEngine.check_extension_handles_notice()` reuses cached status only within `0.25s` and otherwise performs one coalesced, bounded (`0.4s`) on-demand `GET /api/v1/agent/browser-domain` check. This prevents false companion popups during speculative omnibox autocomplete immediately after connection, focus return, or New Tab activation, while **never** relying on a stale 5-second cache that could suppress fallback notices after switching to an unprotected InPrivate window. DNS still refuses the query, emits the authoritative F3 `blocked_domain` record, and verifies companion visibility (`tray.visible()`).
- Whenever the extension is unavailable, disconnected, expired, out-of-date, offline/unconfirmed, in an unprotected InPrivate window, or another browser/app is in the foreground, companion popups resume immediately.

> **Live acceptance status:** Preliminary Edge C1 checks (disk cache, open tabs, BFCache, omnibox dedup vs. InPrivate fallback, `tongdai111.vn`/school exemptions, stale-session/CSRF inline feedback, bridge reattach, and browser-restart `OFF` state) were observed passing on Windows 11 **ARM64** in UTM ([docs/windows-acceptance.md](./windows-acceptance.md)). Full **native Windows 10/11 `AMD64`** acceptance across **both Chrome and Edge** remains **pending (`F-P0-05`)**.

## 6. Remaining Limitations (Documented Honestly)

- **When the extension is unavailable** (disabled, uninstalled, crashed, not enabled in Edge InPrivate / Chrome Incognito, or after a full browser restart before reconnecting on `/child/`): `OGKAgentService` continues enforcing fresh DNS lookups independently, but pages already stored in browser disk/memory cache or BFCache may remain viewable until evicted or reloaded over the network.
- **No offline push revocation:** Revoking a PIN/device or updating a rule cannot take effect in the extension until network contact with the household server resumes.
- **Declared browsers only:** Navigation-level cache blocking applies only where the extension is installed and connected in Chrome/Edge; other browsers and non-browser apps rely on the agent's independent DNS proxy.
- **No TLS interception or content inspection:** By design (Decisions 30 and 33), filtering remains domain/category-based only.

## 7. Windows Extension Installation, Connection, and Live Acceptance Steps

> **Acceptance status:** **Pending** live execution on Windows Chrome/Edge (automated backend/Node/parity tests pass on macOS; native Windows 10/11 x64 acceptance remains separately required).

### Installation and Connection (Edge / Chrome on Windows)
1. Ensure `OGKAgentService` is running, the backend HTTPS server is reachable, and the lab CA certificate is trusted by Windows/Edge.
2. Copy or update the repository's `browser-extension\` folder on the Windows test machine (contains `manifest.json`, `worker.js`, `policy_eval.js`, `blocked.html`, `blocked.js`, `blocked.css`, `connect.js`, `notices.html`, `notices.js`, `notices.css`, `tokens.css`, `ogk-design.js`, `pulse.js`, `adult-rules.json`, and `icons/`).
3. Open `edge://extensions` (or `chrome://extensions`), enable **Developer mode**, click **Load unpacked**, and select `...\MMT-Project\browser-extension`.
4. Confirm the extension loads cleanly with no errors and shows badge `OFF`; click the toolbar icon and verify it honestly reports **Chưa kết nối · Chặn trang đã lưu đệm KHÔNG HOẠT ĐỘNG** while noting DNS enforcement remains independent.
5. Navigate to `https://<server-ip>:8008/child/`, sign in with the device ID and child PIN, and confirm the extension connects: badge changes to `ON`, popup shows `connected`, device ID, active `policy_version`, and `expires_at`.

### Live Browser Acceptance Checklist (Pending Execution)
- [ ] **Disk cache:** With `example.com` allowed, load `https://example.com` in normal Edge and confirm in DevTools Network that revisiting serves `(disk cache)` (`0 B`). Publish a new policy blocking `example.com` in `/parent/`. Open a new tab and navigate to `https://example.com` → verify immediate redirect to `blocked.html` (no cached render, no URL path/query in `blocked.html`, no duplicate companion popup).
- [ ] **Memory cache:** Navigate away and back to a blocked domain within the same session → verify immediate redirect to `blocked.html`.
- [ ] **Back / Forward (BFCache):** While allowed, navigate `allowed1` → `example.com` → `allowed2`. Publish block for `example.com`. Click browser **Back** (and test **Forward**) → verify `webNavigation.onCommitted` immediately redirects to `blocked.html` and clicking **Quay lại** does not loop back into `example.com`.
- [ ] **Existing open tabs:** Leave `https://example.com` open in both an active tab and a background tab. Publish block for `example.com` → verify both tabs automatically redirect to `blocked.html` upon policy refresh without manual reload.
- [ ] **Live policy updates & NT6 emergency exemptions:**
  - Unblock `example.com` in `/parent/` → verify navigating to `https://example.com` succeeds again after sync.
  - Add an explicit block rule for `tongdai111.vn` (and configured school portal) → verify `tongdai111.vn` remains accessible across fresh loads, cached loads, Back/Forward, and open tabs. Confirm that `111.vn` and `vietsi.net` are **not** exempted if explicitly blocked.
- [ ] **Full browser restart:** Close all Edge windows completely and reopen Edge → verify badge shows `OFF`, popup clearly states cached-page protection is **not** active and explains how to reconnect on `/child/`, and DNS still blocks clean-state lookups independently.
- [ ] **Extension unavailable fallback:** Disable the extension in `edge://extensions` → verify clean-state/uncached requests to blocked `example.com` are still refused by `OGKAgentService` DNS with a single companion notice (no crash, no silent failure).
