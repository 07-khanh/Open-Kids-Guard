if (typeof globalThis.MMTPolicyEval === "undefined" && typeof importScripts === "function") {
    importScripts("policy_eval.js");
}
if (typeof globalThis.OGKDesign === "undefined" && typeof importScripts === "function") {
    importScripts("ogk-design.js");
}

const ALARM = "mmt-web-usage";
const HOST_CAPTURE = "^https?://([a-z0-9.-]+)(?::[0-9]+)?(?:[/?#].*)?$";
const MAX_SAMPLE_MS = 35_000;
const V1_KEEPALIVE_MS = 4_000;
const V1_KEEPALIVE_MIN_GAP_MS = 2_000;
const V1_SESSION_KEY = "v1Session";
const DEFAULT_V1_TOKEN_TTL_MS = 12 * 3600 * 1000;
let work = Promise.resolve();
let localWork = Promise.resolve();
let adultRules;
let v1KeepaliveTimer = null;
let lastV1PulseAt = 0;
let trackInFlight = false;
let trackPendingOpts = null;
let offlineFailures = 0;
let offlineRetryAfter = 0;
const recentBlockedNavReports = new Map();
const BLOCKED_NAV_REPORT_COOLDOWN_MS = 10_000;

function detectedBrowser() {
    if (typeof navigator !== "undefined") {
        if (typeof navigator.userAgent === "string" && navigator.userAgent.includes("Edg/")) {
            return "msedge.exe";
        }
        const brands = navigator.userAgentData?.brands;
        if (Array.isArray(brands) && brands.some(item => /edge/i.test(item?.brand || ""))) {
            return "msedge.exe";
        }
    }
    return "chrome.exe";
}

function stopV1Keepalive() {
    if (v1KeepaliveTimer != null && typeof clearInterval === "function") {
        clearInterval(v1KeepaliveTimer);
    }
    v1KeepaliveTimer = null;
}

function startV1Keepalive() {
    if (v1KeepaliveTimer != null || typeof setInterval !== "function") return;
    v1KeepaliveTimer = setInterval(() => {
        if (Date.now() - lastV1PulseAt < V1_KEEPALIVE_MIN_GAP_MS) return;
        scheduleTrack();
    }, V1_KEEPALIVE_MS);
}

function scheduleTrack(options = {}) {
    if (trackInFlight) {
        trackPendingOpts = {
            flush: Boolean(trackPendingOpts?.flush || options.flush),
            refresh: Boolean(trackPendingOpts?.refresh || options.refresh),
        };
        return work;
    }
    return enqueue(async () => {
        trackInFlight = true;
        let currentOpts = options;
        try {
            while (true) {
                await localWork;
                await track(currentOpts);
                if (!trackPendingOpts) break;
                currentOpts = trackPendingOpts;
                trackPendingOpts = null;
            }
        } finally {
            trackInFlight = false;
        }
    });
}

async function protectedWindowFocused() {
    try {
        const activity = await chrome.idle.queryState(60);
        if (activity === "locked") return false;
        const win = await chrome.windows.getLastFocused();
        return Boolean(win?.focused);
    } catch {
        return false;
    }
}

function policyEval() {
    return globalThis.MMTPolicyEval || null;
}

function isOwnedDynamicRuleId(id) {
    return (id >= 100 && id < 4000) || id === 10001 || (id >= 10000 && id <= 19999);
}

async function setBadge(state) {
    const action = chrome.action;
    if (!action) return;
    const badges = globalThis.OGKDesign?.extensionBadges || {};
    const fallback = {
        connected: { text: "ON", color: "#15803D", title: "OpenGuard Kids: Bảo vệ trình duyệt đang hoạt động" },
        offline_cached: { text: "OFFL", color: "#B45309", title: "OpenGuard Kids: Ngoại tuyến — đang dùng quy tắc đã lưu" },
        awaiting_policy: { text: "WAIT", color: "#3B66F5", title: "OpenGuard Kids: Đã kết nối — đang chờ phụ huynh áp dụng quy tắc" },
        expired: { text: "EXP", color: "#B45309", title: "OpenGuard Kids: Quy tắc ngoại tuyến đã hết hạn — tạm ngưng chặn" },
        disconnected: { text: "OFF", color: "#B45309", title: "OpenGuard Kids: Chưa kết nối — mở Góc của con để kết nối lại" },
    };
    const config = badges[state] || fallback[state] || badges.disconnected || fallback.disconnected;
    try {
        await action.setBadgeText?.({ text: config.text });
        await action.setBadgeBackgroundColor?.({ color: config.color });
        await action.setTitle?.({ title: config.title });
    } catch {
        // Ignore badge errors in headless/test contexts.
    }
}

async function persistV1Status(status) {
    await chrome.storage.local.set({ protocol: "v1", v1Status: status });
    await setBadge(status.state);
}

async function clearOwnedRulesAndLegacyRuleset() {
    const previous = await chrome.declarativeNetRequest.getDynamicRules();
    const removeRuleIds = previous.filter(rule => isOwnedDynamicRuleId(rule.id)).map(rule => rule.id);
    await chrome.declarativeNetRequest.updateDynamicRules({ removeRuleIds, addRules: [] });
    await chrome.storage.session.remove("installedV1Rules");
}

async function persistV1Session(tracking) {
    // Persist ONLY the narrowly scoped 12-hour extension credential + cached policy
    // in extension-private storage so browser/OS restarts resume cleanly without
    // ever storing agent refresh tokens, device secrets, or PINs.
    const snapshot = {
        protocol: "v1",
        origin: tracking.origin,
        token: tracking.token,
        device_id: tracking.device_id || null,
        token_expires_at: tracking.token_expires_at || (Date.now() + DEFAULT_V1_TOKEN_TTL_MS),
        policy: tracking.policy || null,
        policyHash: tracking.policyHash || null,
        lastSyncAt: tracking.lastSyncAt || null,
    };
    await chrome.storage.local.set({ [V1_SESSION_KEY]: snapshot });
    await chrome.storage.session.set({ tracking });
}

async function clearPersistedV1Session() {
    await chrome.storage.session.remove("tracking");
    if (chrome.storage.local.remove) {
        await chrome.storage.local.remove(V1_SESSION_KEY);
    } else {
        await chrome.storage.local.set({ [V1_SESSION_KEY]: null });
    }
}

async function ensureV1Alarm() {
    try {
        const existing = chrome.alarms.get ? await chrome.alarms.get(ALARM) : null;
        if (!existing) {
            await chrome.alarms.create(ALARM, { periodInMinutes: 0.5 });
        }
    } catch {
        // Ignore alarm creation errors in stripped test harnesses.
    }
}

async function loadActiveV1Tracking() {
    const { tracking: sessionTracking } = await chrome.storage.session.get("tracking");
    if (sessionTracking?.protocol === "v1") {
        return sessionTracking;
    }
    const stored = await chrome.storage.local.get(["protocol", V1_SESSION_KEY]);
    if (stored.protocol !== "v1") return null;
    const saved = stored[V1_SESSION_KEY];
    if (!saved || saved.protocol !== "v1" || typeof saved.origin !== "string" ||
        !/^[A-Za-z0-9_-]{43}$/.test(saved.token || "")) {
        return null;
    }
    let parsed;
    try {
        parsed = new URL(saved.origin);
    } catch {
        await clearPersistedV1Session();
        return null;
    }
    if (parsed.protocol !== "https:") {
        await clearPersistedV1Session();
        return null;
    }
    const managedOrigin = await getManagedTrustedOrigin();
    const trustedOrigin = managedOrigin || await resolveTrustedV1Origin();
    if (trustedOrigin && trustedOrigin !== saved.origin) {
        await clearPersistedV1Session();
        return null;
    }
    if (typeof saved.token_expires_at === "number" && Date.now() >= saved.token_expires_at) {
        await disconnectV1("revoked_or_expired_token", saved.origin);
        return null;
    }
    const restored = {
        origin: saved.origin,
        token: saved.token,
        protocol: "v1",
        device_id: saved.device_id || null,
        token_expires_at: typeof saved.token_expires_at === "number"
            ? saved.token_expires_at
            : (Date.now() + DEFAULT_V1_TOKEN_TTL_MS),
        policy: saved.policy || null,
        policyHash: saved.policyHash || null,
        lastSyncAt: saved.lastSyncAt || null,
        offline: false,
    };
    await chrome.storage.session.set({ tracking: restored });
    await ensureV1Alarm();
    const evaluator = policyEval();
    if (restored.policy && restored.policy.policy_version != null && evaluator?.isPolicyExpired(restored.policy, Date.now())) {
        // Keep the still-valid extension credential so the worker can automatically
        // re-sync when the server returns, while clearing DNR rules immediately so
        // expired policies are never enforced or misreported as active protection.
        await handleV1PolicyExpired(restored);
    }
    return restored;
}

async function disconnectV1(reason, lastOrigin = null) {
    stopV1Keepalive();
    const stored = await chrome.storage.local.get("v1Status");
    const origin = lastOrigin || stored?.v1Status?.last_origin || null;
    const lastDeviceId = stored?.v1Status?.device_id || stored?.v1Status?.last_device_id || null;
    await clearPersistedV1Session();
    await clearOwnedRulesAndLegacyRuleset();
    await persistV1Status({
        state: "disconnected",
        reason,
        device_id: null,
        last_device_id: lastDeviceId,
        policy_version: null,
        expires_at: null,
        last_sync_at: null,
        last_origin: origin,
        cached_page_protection: false,
    });
}

async function installV1Rules(snapshot, origin) {
    const evaluator = policyEval();
    if (!evaluator) return clearOwnedRulesAndLegacyRuleset();
    const blockedBase = chrome.runtime.getURL("blocked.html");
    const rules = evaluator.buildV1DnrRules(snapshot, blockedBase, { nowMs: Date.now(), serverOrigin: origin });
    const desired = JSON.stringify(rules);
    const { installedV1Rules } = await chrome.storage.session.get("installedV1Rules");
    if (desired === installedV1Rules) return;
    const previous = await chrome.declarativeNetRequest.getDynamicRules();
    const removeRuleIds = previous.filter(rule => isOwnedDynamicRuleId(rule.id)).map(rule => rule.id);
    await chrome.declarativeNetRequest.updateDynamicRules({ removeRuleIds, addRules: rules });
    await chrome.storage.session.set({ installedV1Rules: desired });
}

function activeV1Enforcement(tracking) {
    const evaluator = policyEval();
    if (!evaluator || !tracking?.policy || tracking.policy.policy_version == null) return false;
    return !evaluator.isPolicyExpired(tracking.policy, Date.now());
}

async function enforceV1UrlOnTab(tabId, url, tracking) {
    const evaluator = policyEval();
    if (!evaluator || !tracking?.policy || !url || tabId == null) return false;
    const blockedBase = chrome.runtime.getURL("blocked.html");
    if (url.startsWith(blockedBase)) return false;
    if (evaluator.isPolicyExpired(tracking.policy, Date.now())) {
        await handleV1PolicyExpired(tracking);
        return false;
    }
    const decision = evaluator.evaluateNavigationDecision(url, tracking.policy, {
        nowMs: Date.now(),
        serverOrigin: tracking.origin,
    });
    if (!decision.blocked) return false;
    const host = evaluator.urlHostname(url);
    if (!host) return false;
    const targetUrl = evaluator.buildBlockedUrl(blockedBase, decision.kind, host, tracking.policy.policy_version);
    try {
        await chrome.tabs.update(tabId, { url: targetUrl });
        return true;
    } catch {
        return false;
    }
}

async function sweepAllOpenTabsV1(tracking) {
    if (!activeV1Enforcement(tracking)) return 0;
    let tabs = [];
    try {
        tabs = await chrome.tabs.query({ url: ["http://*/*", "https://*/*"] });
    } catch {
        return 0;
    }
    let redirected = 0;
    for (const tab of Array.isArray(tabs) ? tabs : []) {
        if (tab?.id != null && tab.url && await enforceV1UrlOnTab(tab.id, tab.url, tracking)) {
            redirected += 1;
        }
    }
    return redirected;
}

async function handleV1PolicyExpired(tracking) {
    stopV1Keepalive();
    await clearOwnedRulesAndLegacyRuleset();
    await persistV1Status({
        state: "expired",
        reason: "policy_expired",
        device_id: tracking.policy?.device_id || tracking.device_id || null,
        policy_version: tracking.policy?.policy_version ?? null,
        expires_at: tracking.policy?.expires_at || null,
        last_sync_at: tracking.lastSyncAt || null,
        last_origin: tracking.origin || null,
        cached_page_protection: false,
    });
}

async function emitV1Pulse(tracking, { checkSync = true, refresh = false } = {}) {
    const page = await activePage();
    if (page) {
        await enforceV1UrlOnTab(page.id, page.url, tracking);
    }
    const active = activeV1Enforcement(tracking);
    if (active) {
        startV1Keepalive();
    } else {
        stopV1Keepalive();
    }
    const focused = await protectedWindowFocused();
    const enforcing = focused && active;
    let pulseDomain = page?.host || null;
    if (pulseDomain && page?.url && tracking?.origin) {
        try {
            if (new URL(page.url).origin === tracking.origin) {
                pulseDomain = null;
            }
        } catch {
            // Keep validated hostname if origin parsing fails.
        }
    }
    const pulseBody = {
        domain: pulseDomain,
        browser: detectedBrowser(),
        navigation_enforcing: enforcing,
    };
    if (enforcing) {
        pulseBody.policy_version = tracking.policy.policy_version;
    }
    if (!refresh && offlineRetryAfter > Date.now()) {
        return false;
    }
    try {
        let response = await backendRequest(tracking, "/api/v1/extension/pulse", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify(pulseBody),
        });
        if (response.status === 422 && pulseBody.domain !== null) {
            pulseBody.domain = null;
            response = await backendRequest(tracking, "/api/v1/extension/pulse", {
                method: "POST", headers: { "Content-Type": "application/json" },
                body: JSON.stringify(pulseBody),
            });
        }
        if (response.ok) {
            lastV1PulseAt = Date.now();
            offlineFailures = 0;
            offlineRetryAfter = 0;
        }
        if (response.status === 401) {
            await disconnectV1("revoked_or_expired_token", tracking.origin);
            return false;
        }
        if (checkSync && response.ok) {
            const headerHash = response.headers?.get?.("x-mmt-policy-hash") || null;
            const headerVersion = response.headers?.get?.("x-mmt-policy-version") || null;
            const versionChanged = headerVersion != null && Number(headerVersion) !== tracking.policy?.policy_version;
            const hashChanged = headerHash != null && headerHash !== tracking.policyHash;
            const policyExpired = Boolean(
                tracking.policy && tracking.policy.policy_version != null &&
                policyEval()?.isPolicyExpired(tracking.policy, Date.now())
            );
            if (refresh || tracking.offline || !tracking.policy || policyExpired || versionChanged || hashChanged) {
                await syncV1Policy(tracking, { sweepTabs: true, emitPulse: true });
            }
        }
        return response.ok;
    } catch {
        offlineFailures = Math.min(offlineFailures + 1, 4);
        const backoffMs = Math.min(30_000, 5_000 * Math.pow(2, offlineFailures - 1));
        offlineRetryAfter = Date.now() + backoffMs;
        if (tracking.policy && tracking.policy.policy_version != null && policyEval()?.isPolicyExpired(tracking.policy, Date.now())) {
            await handleV1PolicyExpired(tracking);
        }
        if (checkSync && !tracking.offline) {
            await syncV1Policy(tracking, { sweepTabs: false, emitPulse: false });
        }
        return false;
    }
}

async function syncV1Policy(tracking, { sweepTabs = true, emitPulse = true } = {}) {
    const evaluator = policyEval();
    try {
        const response = await backendRequest(tracking, "/api/v1/extension/policy");
        if (response.status === 401) {
            await disconnectV1("revoked_or_expired_token", tracking.origin);
            return false;
        }
        if (!response.ok) {
            if (tracking.policy && tracking.policy.policy_version != null && evaluator?.isPolicyExpired(tracking.policy, Date.now())) {
                await handleV1PolicyExpired(tracking);
            }
            return false;
        }
        const snapshot = await response.json();
        tracking.policy = snapshot;
        tracking.policyHash = snapshot.policy_hash || response.headers?.get?.("x-mmt-policy-hash") || null;
        tracking.device_id = snapshot.device_id || tracking.device_id || null;
        tracking.lastSyncAt = Date.now();
        tracking.offline = false;
        await persistV1Session(tracking);

        if (snapshot.policy_version == null) {
            stopV1Keepalive();
            await clearOwnedRulesAndLegacyRuleset();
            await persistV1Status({
                state: "awaiting_policy",
                reason: "awaiting_policy",
                device_id: tracking.device_id,
                policy_version: null,
                expires_at: null,
                last_sync_at: tracking.lastSyncAt,
                last_origin: tracking.origin,
                cached_page_protection: false,
            });
            if (emitPulse) await emitV1Pulse(tracking, { checkSync: false });
            return true;
        }

        if (evaluator && evaluator.isPolicyExpired(snapshot, Date.now())) {
            await handleV1PolicyExpired(tracking);
            if (emitPulse) await emitV1Pulse(tracking, { checkSync: false });
            return true;
        }

        await installV1Rules(snapshot, tracking.origin);
        startV1Keepalive();
        await persistV1Status({
            state: "connected",
            reason: "active",
            device_id: tracking.device_id,
            policy_version: snapshot.policy_version,
            expires_at: snapshot.expires_at || null,
            last_sync_at: tracking.lastSyncAt,
            last_origin: tracking.origin,
            cached_page_protection: true,
        });
        if (sweepTabs) await sweepAllOpenTabsV1(tracking);
        if (emitPulse) await emitV1Pulse(tracking, { checkSync: false });
        return true;
    } catch {
        tracking.offline = true;
        await chrome.storage.session.set({ tracking });
        if (tracking.policy && tracking.policy.policy_version != null) {
            if (evaluator && evaluator.isPolicyExpired(tracking.policy, Date.now())) {
                await handleV1PolicyExpired(tracking);
            } else {
                await installV1Rules(tracking.policy, tracking.origin);
                await persistV1Status({
                    state: "offline_cached",
                    reason: "network_outage",
                    device_id: tracking.device_id || tracking.policy.device_id || null,
                    policy_version: tracking.policy.policy_version,
                    expires_at: tracking.policy.expires_at || null,
                    last_sync_at: tracking.lastSyncAt || null,
                    last_origin: tracking.origin,
                    cached_page_protection: true,
                });
            }
        }
        return false;
    }
}

async function useAgentEnforcement(reason = "not_connected") {
    stopV1Keepalive();
    // When disconnected in v1 (e.g. full browser restart clearing session token),
    // never leave stale browser rules behind or claim cached-page protection is active.
    // The visible SYSTEM agent continues independent DNS enforcement.
    const stored = await chrome.storage.local.get("v1Status");
    const lastOrigin = stored?.v1Status?.last_origin || null;
    const lastDeviceId = stored?.v1Status?.device_id || stored?.v1Status?.last_device_id || null;
    await clearOwnedRulesAndLegacyRuleset();
    await persistV1Status({
        state: "disconnected",
        reason,
        device_id: null,
        last_device_id: lastDeviceId,
        policy_version: null,
        expires_at: null,
        last_sync_at: null,
        last_origin: lastOrigin,
        cached_page_protection: false,
    });
}

function isLoopbackHostname(rawHost) {
    if (typeof rawHost !== "string" || !rawHost) return false;
    const host = rawHost.replace(/^\[|\]$/g, "").toLowerCase().replace(/\.$/, "");
    if (host === "localhost" || host === "::1" || host === "0:0:0:0:0:0:0:1") return true;
    const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(host);
    if (!m) return false;
    const octets = m.slice(1).map(Number);
    return octets.every(n => n >= 0 && n <= 255) && octets[0] === 127;
}

function isPrivateLanHostname(rawHost) {
    if (typeof rawHost !== "string" || !rawHost) return false;
    const host = rawHost.replace(/^\[|\]$/g, "").toLowerCase().replace(/\.$/, "");
    if (isLoopbackHostname(host)) return true;
    const ipv4 = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(host);
    if (ipv4) {
        const [a, b, c, d] = ipv4.slice(1).map(Number);
        if ([a, b, c, d].some(n => n < 0 || n > 255)) return false;
        if (a === 10) return true;
        if (a === 172 && b >= 16 && b <= 31) return true;
        if (a === 192 && b === 168) return true;
        if (a === 169 && b === 254) return true;
        return false;
    }
    if (host.includes(":")) {
        return /^(fc|fd)[0-9a-f]{2}:/.test(host) || /^fe[89ab][0-9a-f]:/.test(host);
    }
    if (!host.includes(".")) {
        return /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(host);
    }
    return /\.(local|lan|home|home\.arpa|internal|localdomain|localhost|example)$/.test(host);
}

function isAllowedHouseholdOrigin(parsedUrl) {
    return Boolean(parsedUrl && parsedUrl.protocol === "https:" && isPrivateLanHostname(parsedUrl.hostname));
}

async function getManagedTrustedOrigin() {
    try {
        if (!chrome.storage?.managed?.get) return null;
        const managed = await chrome.storage.managed.get("serverOrigin");
        if (typeof managed?.serverOrigin !== "string" || !managed.serverOrigin) return null;
        const parsed = new URL(managed.serverOrigin);
        if (parsed.protocol !== "https:") return null;
        return parsed.origin;
    } catch {
        return null;
    }
}

async function resolveTrustedV1Origin() {
    const managed = await getManagedTrustedOrigin();
    if (managed) return managed;
    const stored = await chrome.storage.local.get(["trustedOrigin", "v1Status"]);
    if (typeof stored?.trustedOrigin === "string" && stored.trustedOrigin) return stored.trustedOrigin;
    if (typeof stored?.v1Status?.last_origin === "string" && stored.v1Status.last_origin) {
        return stored.v1Status.last_origin;
    }
    const { tracking } = await chrome.storage.session.get("tracking");
    if (tracking?.protocol === "v1" && typeof tracking.origin === "string" && tracking.origin) {
        return tracking.origin;
    }
    return null;
}

function isChildDashboardUrl(value) {
    try {
        const parsed = new URL(value);
        if (parsed.protocol !== "https:") return false;
        return ["/child/", "/child/index.html", "/child/v1.html"].includes(parsed.pathname);
    } catch {
        return false;
    }
}

async function reattachChildBridgeTab(tab) {
    if (!chrome.scripting?.executeScript || !tab || tab.id == null || !isChildDashboardUrl(tab.url)) {
        return false;
    }
    const parsed = new URL(tab.url);
    const trustedOrigin = await resolveTrustedV1Origin();
    if (trustedOrigin) {
        if (parsed.origin !== trustedOrigin) return false;
    } else if (!isAllowedHouseholdOrigin(parsed)) {
        return false;
    }
    try {
        await chrome.scripting.executeScript({
            target: { tabId: tab.id },
            files: ["connect.js"],
        });
        return true;
    } catch {
        return false;
    }
}

async function reattachOpenChildBridges() {
    if (!chrome.scripting?.executeScript || !chrome.tabs?.query) return 0;
    let tabs = [];
    try {
        tabs = await chrome.tabs.query({ url: ["https://*/child/*"] });
    } catch {
        return 0;
    }
    let attached = 0;
    for (const tab of Array.isArray(tabs) ? tabs : []) {
        if (await reattachChildBridgeTab(tab)) attached += 1;
    }
    return attached;
}

async function restoreAndSyncV1(tracking, { sweepTabs = true } = {}) {
    if (!tracking) return false;
    await ensureV1Alarm();
    const evaluator = policyEval();
    if (tracking.policy && tracking.policy.policy_version != null) {
        if (evaluator && evaluator.isPolicyExpired(tracking.policy, Date.now())) {
            await handleV1PolicyExpired(tracking);
        } else {
            await installV1Rules(tracking.policy, tracking.origin);
        }
    }
    return syncV1Policy(tracking, { sweepTabs, emitPulse: true });
}

async function reconcileV1OnWorkerWake() {
    const stored = await chrome.storage.local.get(["protocol", "v1Status", "everConnected"]);
    if (stored.protocol === "v1") {
        const tracking = await loadActiveV1Tracking();
        if (tracking?.protocol === "v1") {
            await restoreAndSyncV1(tracking, { sweepTabs: true });
        } else {
            const latest = await chrome.storage.local.get(["v1Status", "everConnected"]);
            const prevState = latest.v1Status?.state;
            const prevReason = latest.v1Status?.reason;
            if (prevState === "disconnected" && prevReason === "revoked_or_expired_token") {
                await useAgentEnforcement("revoked_or_expired_token");
            } else if (prevState === "expired") {
                stopV1Keepalive();
                await clearOwnedRulesAndLegacyRuleset();
                await persistV1Status({
                    ...latest.v1Status,
                    state: "expired",
                    reason: prevReason || "policy_expired",
                    cached_page_protection: false,
                });
            } else {
                const wasActive = prevState === "connected" || prevState === "offline_cached" || prevState === "awaiting_policy";
                const hadPriorSession = wasActive || Boolean(latest.everConnected && prevReason === "browser_restarted");
                const nextReason = wasActive
                    ? "browser_restarted"
                    : (prevState === "disconnected" && prevReason ? prevReason : (hadPriorSession ? "browser_restarted" : "not_connected"));
                await useAgentEnforcement(nextReason);
            }
        }
    }
    await reattachOpenChildBridges();
}

async function startup(source = "startup") {
    const stored = await chrome.storage.local.get(["protocol", "v1Status", "everConnected"]);
    if (stored.protocol === "v1") {
        await reattachOpenChildBridges();
        const tracking = await loadActiveV1Tracking();
        if (tracking?.protocol === "v1") {
            return restoreAndSyncV1(tracking, { sweepTabs: true });
        }
        const latest = await chrome.storage.local.get(["v1Status", "everConnected"]);
        const prevState = latest.v1Status?.state;
        const prevReason = latest.v1Status?.reason;
        if (prevState === "disconnected" && prevReason === "revoked_or_expired_token") {
            return useAgentEnforcement("revoked_or_expired_token");
        }
        if (prevState === "expired") {
            stopV1Keepalive();
            await clearOwnedRulesAndLegacyRuleset();
            return persistV1Status({
                ...latest.v1Status,
                state: "expired",
                reason: prevReason || "policy_expired",
                cached_page_protection: false,
            });
        }
        const wasActive = prevState === "connected" || prevState === "offline_cached" || prevState === "awaiting_policy";
        if (source === "startup" && (wasActive || latest.everConnected)) {
            if (prevState === "disconnected" && prevReason && prevReason !== "browser_restarted") {
                return useAgentEnforcement(prevReason);
            }
            return useAgentEnforcement("browser_restarted");
        }
        return useAgentEnforcement(prevState === "disconnected" && prevReason ? prevReason : "not_connected");
    }
    return installPolicy({}, null);
}

function enqueue(task) {
    work = work.then(task).catch(error => console.warn("MMT web policy", error));
    return work;
}

function enqueueLocal(task) {
    localWork = localWork.then(task).catch(error => console.warn("MMT web local", error));
    return localWork;
}

function hostname(value) {
    try {
        const url = new URL(value);
        if (!["http:", "https:"].includes(url.protocol)) return "";
        const host = url.hostname.toLowerCase().replace(/\.$/, "").replace(/^www\.(?=[^.]+\.)/, "");
        if (!host || host.length > 253) return "";
        if (host.includes(":") || host.startsWith("[") || /^(?:\d{1,3}\.){3}\d{1,3}$/.test(host)) return "";
        const labels = host.split(".");
        if (labels.length < 2) return "";
        for (const label of labels) {
            if (!label || label.length > 63) return "";
            if (!/^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/.test(label)) return "";
        }
        return host;
    } catch {
        return "";
    }
}

function domains(values) {
    return [...new Set(Array.isArray(values) ? values : [])].filter(
        value => typeof value === "string" && hostname("https://" + value) === value
    ).sort();
}

async function packagedAdultRules() {
    adultRules ??= await (await fetch(chrome.runtime.getURL("adult-rules.json"))).json();
    return adultRules;
}

function redirectRule(id, priority, kind, condition) {
    return {
        id, priority, condition: { ...condition, resourceTypes: ["main_frame"] },
        action: {
            type: "redirect",
            redirect: { regexSubstitution: chrome.runtime.getURL("blocked.html") + "?kind=" + kind + "&host=\\1" }
        }
    };
}

async function browserRules(policy, origin) {
    const result = [];
    for (const [index, rule] of (await packagedAdultRules()).entries()) {
        const { requestDomains, regexFilter } = rule.condition;
        // The first group contains just the domain, and the rest of the URL is discarded.
        const capture = regexFilter
            ? "^https?://(" + regexFilter.slice("^https?://".length, -"[:/]".length) + ")(?::[0-9]+)?(?:[/?#].*)?$"
            : HOST_CAPTURE;
        result.push(redirectRule(100 + index, 5, "adult", requestDomains
            ? { regexFilter: capture, requestDomains }
            : { regexFilter: capture }));
    }
    const adult = domains(policy.adult);
    for (let start = 0; start < adult.length; start += 350) {
        result.push(redirectRule(200 + start / 350, 5, "adult", {
            regexFilter: HOST_CAPTURE, requestDomains: adult.slice(start, start + 350)
        }));
    }

    if (!origin) return result;
    const serverHost = new URL(origin).hostname;
    const exclusions = serverHost.startsWith("[") ? {} : { excludedRequestDomains: [serverHost] };
    const blocked = domains(policy.blocked);
    if (blocked.length) result.push(redirectRule(1000, 4, "blocked", {
        regexFilter: HOST_CAPTURE, requestDomains: blocked, ...exclusions
    }));
    if (["curfew", "daily"].includes(policy.restriction)) {
        result.push(redirectRule(1001, 3, policy.restriction, { regexFilter: HOST_CAPTURE, ...exclusions }));
    }
    for (const [kind, id] of [["ask", 2000], ["expired", 3000]]) {
        const hosts = domains(policy[kind]);
        for (let start = 0; start < hosts.length; start += 5) {
            const alternatives = hosts.slice(start, start + 5).map(host => host.replaceAll(".", "\\."));
            const regexFilter = "^https?://((?:www\\.)?(?:" + alternatives.join("|") +
                ")\\.?)(?::[0-9]+)?(?:[/?#].*)?$";
            result.push(redirectRule(id + start / 5, 2, kind, { regexFilter, ...exclusions }));
        }
    }
    return result;
}

async function installPolicy(policy, origin) {
    const rules = await browserRules(policy, origin);
    const desired = JSON.stringify(rules);
    const { installedRules } = await chrome.storage.session.get("installedRules");
    if (desired === installedRules) return;
    const previous = await chrome.declarativeNetRequest.getDynamicRules();
    const owned = previous.filter(rule => rule.id >= 100 && rule.id < 4000 || rule.id === 10001);
    // On browser restart retain the last downloaded restrictions until a fresh PIN session connects.
    const removeRuleIds = owned.filter(rule => origin || (rule.id < 200)).map(rule => rule.id);
    await chrome.declarativeNetRequest.updateDynamicRules({ removeRuleIds, addRules: rules });
    await chrome.storage.session.set({ installedRules: desired });
}

async function activePage() {
    const activity = await chrome.idle.queryState(60);
    if (activity === "locked") return null;
    const window = await chrome.windows.getLastFocused();
    if (!window.focused) return null;
    const [tab] = await chrome.tabs.query({ active: true, windowId: window.id });
    const host = hostname(tab?.url);
    if (!host) return null;
    return {
        id: tab.id, host, url: tab.url,
        used: activity !== "idle" || (tab.audible && !tab.mutedInfo?.muted)
    };
}

function backendRequest(tracking, path, options = {}) {
    return fetch(tracking.origin + path, {
        credentials: "omit", redirect: "error", signal: AbortSignal.timeout(5000), ...options,
        headers: { ...options.headers, Authorization: "Bearer " + tracking.token }
    });
}

function accessKind(host, policy) {
    if ((policy.blocked || []).some(domain => host === domain || host.endsWith("." + domain))) return "blocked";
    if (policy.restriction) return policy.restriction;
    if (policy.ask?.includes(host)) return "ask";
    if (policy.expired?.includes(host)) return "expired";
    return "";
}

async function enforceActivePage(page, tracking) {
    if (!page || new URL(page.url).origin === tracking.origin) return;
    const kind = accessKind(page.host, tracking.policy);
    if (!kind) return;
    const tab = await chrome.tabs.get(page.id).catch(() => null);
    if (tab && hostname(tab.url) === page.host) {
        await chrome.tabs.update(tab.id, {
            url: chrome.runtime.getURL("blocked.html") + "?kind=" + kind + "&host=" + encodeURIComponent(page.host)
        });
    }
}

async function refreshPolicy(tracking) {
    try {
        const response = await backendRequest(tracking, "/web-tracking/policy");
        if (response.ok) {
            tracking.policy = await response.json();
            await installPolicy(tracking.policy, tracking.origin);
        }
    } catch (error) {
        console.warn("MMT policy refresh", error);
    }
}

async function sendPendingUsage(tracking) {
    for (const [host, ms] of Object.entries(tracking.pending)) {
        const duration_seconds = Math.min(120, Math.floor(ms / 1000));
        if (!duration_seconds) continue;
        try {
            const response = await backendRequest(tracking, "/web-tracking/usage", {
                method: "POST", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ host, duration_seconds })
            });
            if (response.status === 401) {
                await chrome.storage.session.remove("tracking");
                return false;
            }
            if (response.ok) {
                const result = await response.json();
                tracking.pending[host] = ms - duration_seconds * 1000;
                if (tracking.pending[host] === 0) delete tracking.pending[host];
                if (result.remaining_seconds === 0 || result.daily_remaining === 0) {
                    delete tracking.pending[host];
                    if (result.remaining_seconds === 0) {
                        tracking.policy.expired = [...new Set([...(tracking.policy.expired || []), host])];
                        tracking.policy.expired_usage ??= {};
                        tracking.policy.expired_usage[host] = result.used_seconds;
                    }
                    if (result.daily_remaining === 0) {
                        tracking.policy.restriction = "daily";
                        tracking.policy.daily_used_seconds = result.daily_used_seconds;
                    }
                    await installPolicy(tracking.policy, tracking.origin);
                    await refreshPolicy(tracking);
                } else {
                    if (Number.isFinite(result.remaining_seconds)) {
                        tracking.policy.remaining ??= {};
                        tracking.policy.remaining[host] = result.remaining_seconds;
                    }
                    if (Number.isFinite(result.daily_remaining)) tracking.policy.daily_remaining = result.daily_remaining;
                }
            } else if (response.status === 403 || response.status === 422) {
                delete tracking.pending[host];
                await refreshPolicy(tracking);
            }
        } catch {
            // Try again on the next event.
        }
    }
    return true;
}

async function enforceV1NavigationEvent(tabId, url) {
    const tracking = await loadActiveV1Tracking();
    if (tracking?.protocol !== "v1") return;
    await enforceV1UrlOnTab(tabId, url, tracking);
}

async function track({ flush = false, refresh = false } = {}) {
    const v1Tracking = await loadActiveV1Tracking();
    if (v1Tracking?.protocol === "v1") {
        // Only a hostname; SYSTEM measures all duration from foreground/idle
        // observations. Never submit a URL, page content or claimed seconds.
        await emitV1Pulse(v1Tracking, { checkSync: true, refresh });
        return;
    }
    const { tracking } = await chrome.storage.session.get("tracking");
    if (!tracking || tracking.protocol === "v1") return;
    const now = Date.now();
    if (tracking.active) {
        const elapsed = Math.min(MAX_SAMPLE_MS, Math.max(0, now - tracking.since));
        tracking.pending[tracking.active] = (tracking.pending[tracking.active] || 0) + elapsed;
    }
    tracking.since = now;
    const page = await activePage();
    if (refresh || page && tracking.observedHost !== page.host) await refreshPolicy(tracking);
    const policy = tracking.policy;
    const pendingTotal = Object.values(tracking.pending).reduce((total, ms) => total + ms, 0);
    const nowAtLimit = Object.entries(tracking.pending).some(([host, ms]) =>
        ms >= (policy.remaining?.[host] ?? Infinity) * 1000
    ) || pendingTotal >= (policy.daily_remaining ?? Infinity) * 1000;
    if ((flush || pendingTotal >= 30_000 || nowAtLimit) && !await sendPendingUsage(tracking)) return;
    const host = page?.host || "";
    const eligible = page?.used && new URL(page.url).origin !== tracking.origin && !accessKind(host, tracking.policy);
    tracking.active = eligible && (tracking.policy.track_unrestricted || tracking.policy.targets?.includes(host)) ? host : "";
    tracking.observedHost = host;
    await chrome.storage.session.set({ tracking });
    await enforceActivePage(page, tracking);
}

async function reportV1BlockedNavigation(tracking, host, kind) {
    if (!tracking || tracking.protocol !== "v1" || !host) return;
    const now = Date.now();
    const key = `${tracking.origin}|${host}|${kind || "blocked"}`;
    const prev = recentBlockedNavReports.get(key);
    if (prev != null && now - prev < BLOCKED_NAV_REPORT_COOLDOWN_MS) return;
    recentBlockedNavReports.set(key, now);
    if (recentBlockedNavReports.size > 128) {
        const oldest = recentBlockedNavReports.keys().next().value;
        if (oldest !== undefined) recentBlockedNavReports.delete(oldest);
    }
    try {
        const response = await backendRequest(tracking, "/api/v1/extension/blocked-navigation", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ domain: host, kind: kind || "blocked" }),
        });
        if (response.status === 401) {
            await disconnectV1("revoked_or_expired_token", tracking.origin);
        }
    } catch {
        // Offline/network errors never block local blocked.html rendering.
    }
}

async function reportBlockedAdultHost(tracking, host) {
    try {
        await backendRequest(tracking, "/web-tracking/alert", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ host })
        });
    } catch (error) {
        console.warn("MMT alert delivery", error);
    }
}

async function connect(message, sender) {
    let page;
    try {
        page = new URL(sender.url);
    } catch {
        return { connected: false, reason: "invalid_origin" };
    }
    if (message.protocol === "v1") {
        if (page.protocol !== "https:" || page.origin !== message.origin ||
            !["/child/", "/child/index.html", "/child/v1.html"].includes(page.pathname)) {
            return { connected: false, reason: "invalid_origin" };
        }
        if (!/^[A-Za-z0-9_-]{43}$/.test(message.token)) {
            return { connected: false, reason: "invalid_token" };
        }
        const trustedOrigin = await resolveTrustedV1Origin();
        if (trustedOrigin) {
            if (trustedOrigin !== message.origin) {
                return { connected: false, reason: "origin_mismatch", trusted_origin: trustedOrigin };
            }
        } else if (!isAllowedHouseholdOrigin(page)) {
            return { connected: false, reason: "invalid_origin" };
        }
        const ttlMs = typeof message.expires_in === "number" && message.expires_in > 0 && message.expires_in <= 86400
            ? message.expires_in * 1000
            : DEFAULT_V1_TOKEN_TTL_MS;
        const tracking = {
            origin: message.origin,
            token: message.token,
            protocol: "v1",
            policy: null,
            policyHash: null,
            device_id: null,
            token_expires_at: Date.now() + ttlMs,
            lastSyncAt: null,
            offline: false,
        };
        let response;
        try {
            response = await backendRequest(tracking, "/api/v1/extension/status");
        } catch {
            return { connected: false, reason: "network_or_tls_error" };
        }
        if (response.status === 401 || response.status === 403) {
            return { connected: false, reason: "auth_rejected" };
        }
        if (!response.ok) {
            return { connected: false, reason: "server_error", status: response.status };
        }
        const statusData = await response.json().catch(() => null);
        if (!statusData || typeof statusData.device_id !== "string" || !statusData.device_id) {
            return { connected: false, reason: "server_error" };
        }
        tracking.device_id = statusData.device_id;
        offlineFailures = 0;
        offlineRetryAfter = 0;
        await clearOwnedRulesAndLegacyRuleset();
        await chrome.storage.local.set({ protocol: "v1", trustedOrigin: message.origin, everConnected: true });
        await persistV1Session(tracking);
        await chrome.alarms.create(ALARM, { periodInMinutes: 0.5 });
        await syncV1Policy(tracking, { sweepTabs: true });
        return { connected: true, reason: "connected" };
    }
    if ((await chrome.storage.local.get("protocol")).protocol === "v1") return { connected: false, reason: "invalid_origin" };
    if (await resolveTrustedV1Origin()) return { connected: false, reason: "origin_mismatch" };
    if (!isLoopbackHostname(page.hostname)) return { connected: false, reason: "invalid_origin" };
    if (page.origin !== message.origin || !["/child/", "/child/index.html"].includes(page.pathname)) return { connected: false, reason: "invalid_origin" };
    if (!/^[0-9a-f-]{36}\.[0-9]{1,12}\.[0-9a-f]{64}$/.test(message.token)) return { connected: false, reason: "invalid_token" };
    const { tracking: old } = await chrome.storage.session.get("tracking");
    if (old && old.origin !== message.origin) return { connected: false, reason: "origin_mismatch", trusted_origin: old.origin };
    const sameProfile = old?.token.split(".")[0] === message.token.split(".")[0];
    const tracking = sameProfile
        ? { ...old, token: message.token }
        : { origin: message.origin, token: message.token, since: Date.now(), pending: {} };
    let policyResponse;
    try {
        policyResponse = await backendRequest(tracking, "/web-tracking/policy");
    } catch {
        return { connected: false, reason: "network_or_tls_error" };
    }
    if (!policyResponse.ok) return { connected: false, reason: policyResponse.status === 401 ? "auth_rejected" : "server_error" };
    tracking.policy = await policyResponse.json();
    if (!Array.isArray(tracking.policy.targets)) return { connected: false, reason: "server_error" };
    await installPolicy(tracking.policy, tracking.origin);
    await chrome.storage.session.set({ tracking });
    if (!(await chrome.alarms.get(ALARM))) await chrome.alarms.create(ALARM, { periodInMinutes: 0.5 });
    await track();
    return { connected: true, reason: "connected" };
}

async function resetTrustedOrigin(sender) {
    const popupUrl = chrome.runtime.getURL("notices.html");
    if (!sender?.url || (!sender.url.startsWith(popupUrl) && sender.url !== popupUrl)) {
        return { reset: false };
    }
    if (await getManagedTrustedOrigin()) {
        return { reset: false, reason: "managed_origin" };
    }
    stopV1Keepalive();
    await clearPersistedV1Session();
    await clearOwnedRulesAndLegacyRuleset();
    await chrome.storage.local.set({ trustedOrigin: null, everConnected: false });
    await persistV1Status({
        state: "disconnected",
        reason: "not_connected",
        device_id: null,
        last_device_id: null,
        policy_version: null,
        expires_at: null,
        last_sync_at: null,
        last_origin: null,
        cached_page_protection: false,
    });
    await reattachOpenChildBridges();
    return { reset: true };
}

async function getExtensionStatus() {
    const stored = await chrome.storage.local.get(["protocol", "v1Status", "trustedOrigin"]);
    const managedOrigin = await getManagedTrustedOrigin();
    const trustedOrigin = await resolveTrustedV1Origin();
    const tracking = await loadActiveV1Tracking();
    if (tracking?.protocol === "v1") {
        const evaluator = policyEval();
        if (tracking.policy && tracking.policy.policy_version != null && evaluator?.isPolicyExpired(tracking.policy, Date.now())) {
            await handleV1PolicyExpired(tracking);
        }
        const latest = await chrome.storage.local.get("v1Status");
        const base = latest.v1Status || {
            state: "connected",
            reason: "active",
            device_id: tracking.device_id || null,
            policy_version: tracking.policy?.policy_version ?? null,
            expires_at: tracking.policy?.expires_at || null,
            last_sync_at: tracking.lastSyncAt || null,
            last_origin: tracking.origin || null,
            cached_page_protection: activeV1Enforcement(tracking),
        };
        return { ...base, trusted_origin: trustedOrigin, managed_origin: Boolean(managedOrigin) };
    }
    if (stored.protocol === "v1" && stored.v1Status) {
        return {
            ...stored.v1Status,
            state: stored.v1Status.state === "expired" ? "expired" : "disconnected",
            last_origin: stored.v1Status.last_origin || managedOrigin || null,
            trusted_origin: trustedOrigin,
            managed_origin: Boolean(managedOrigin),
            cached_page_protection: false,
        };
    }
    return {
        state: "disconnected",
        reason: "not_connected",
        device_id: null,
        policy_version: null,
        expires_at: null,
        last_sync_at: null,
        last_origin: stored?.v1Status?.last_origin || managedOrigin || null,
        trusted_origin: trustedOrigin,
        managed_origin: Boolean(managedOrigin),
        cached_page_protection: false,
    };
}

chrome.runtime.onMessage.addListener((message, sender, respond) => {
    if (message.type === "ping") {
        respond({ alive: true });
        return;
    }
    if (message.type === "pulse" && sender.tab?.active) {
        scheduleTrack();
        return;
    }
    if (message.type === "connect" && sender.url) {
        enqueue(() => connect(message, sender)).then(result => {
            if (result && typeof result === "object") {
                respond({
                    connected: result.connected === true,
                    reason: result.reason || (result.connected ? "connected" : "rejected"),
                    ...(result.trusted_origin ? { trusted_origin: result.trusted_origin } : {}),
                });
            } else {
                respond({ connected: result === true, reason: result === true ? "connected" : "rejected" });
            }
        });
        return true;
    }
    if (message.type === "reset-trusted-origin") {
        enqueue(() => resetTrustedOrigin(sender)).then(result => respond(result || { reset: false }));
        return true;
    }
    if (message.type === "get-status") {
        // Decoupled from network track() queue so offline timeouts never freeze popup status.
        enqueueLocal(() => getExtensionStatus()).then(respond);
        return true;
    }
    if (message.type === "blocked-page" && sender.url?.startsWith(chrome.runtime.getURL("blocked.html") + "?")) {
        // Decoupled from network track() queue so blocked-page context resolves immediately offline.
        enqueueLocal(async () => {
            const v1Tracking = await loadActiveV1Tracking();
            const tracking = v1Tracking || (await chrome.storage.session.get("tracking")).tracking;
            const evaluator = policyEval();
            if (tracking?.protocol === "v1") {
                const rawHost = evaluator ? evaluator.normalizeHostname(message.host || "") : hostname("https://" + message.host);
                const decision = evaluator && rawHost && tracking.policy
                    ? evaluator.evaluateNavigationDecision(rawHost, tracking.policy, {
                        nowMs: Date.now(), serverOrigin: tracking.origin,
                    })
                    : null;
                if (rawHost && decision?.blocked !== false) {
                    // Non-blocking confirmed main-frame navigation block report (domain-only).
                    enqueue(() => reportV1BlockedNavigation(tracking, rawHost, message.kind));
                }
                return {
                    protocol: "v1",
                    origin: tracking.origin,
                    device_id: tracking.device_id || tracking.policy?.device_id || null,
                    policy_version: tracking.policy?.policy_version ?? null,
                    reason: decision?.reason || null,
                    author: decision?.author || "Phụ huynh",
                    still_blocked: decision ? decision.blocked : true,
                };
            }
            const host = hostname("https://" + message.host);
            if (tracking && message.kind === "adult" && host) await reportBlockedAdultHost(tracking, host);
            if (!tracking) return null;
            return {
                origin: tracking.origin,
                used_seconds: message.kind === "daily"
                    ? tracking.policy.daily_used_seconds : tracking.policy.expired_usage?.[host]
            };
        }).then(respond);
        return true;
    }
});

chrome.runtime.onInstalled.addListener(() => enqueue(() => startup("installed")));
chrome.runtime.onStartup.addListener(() => enqueue(() => startup("startup")));
chrome.tabs.onActivated.addListener(activeInfo => {
    enqueueLocal(async () => {
        const tab = activeInfo?.tabId != null && chrome.tabs.get
            ? await chrome.tabs.get(activeInfo.tabId).catch(() => null)
            : null;
        if (tab?.url && isChildDashboardUrl(tab.url)) {
            await reattachChildBridgeTab(tab);
        }
        const tracking = await loadActiveV1Tracking();
        if (tracking?.protocol === "v1" && tab?.url) {
            await enforceV1UrlOnTab(tab.id, tab.url, tracking);
        }
    });
    scheduleTrack({ flush: true });
});
chrome.tabs.onUpdated.addListener((tabId, changes, tab) => {
    const candidateUrl = changes.url || (changes.status === "loading" || changes.status === "complete" ? tab?.url : null);
    if (candidateUrl) {
        enqueueLocal(() => enforceV1NavigationEvent(tabId, candidateUrl));
    }
    if (changes.url || changes.audible !== undefined) scheduleTrack({ flush: true });
});
if (chrome.tabs.onCreated) {
    chrome.tabs.onCreated.addListener(() => scheduleTrack({ flush: true }));
}
chrome.tabs.onRemoved.addListener(() => scheduleTrack({ flush: true }));
chrome.windows.onFocusChanged.addListener(() => scheduleTrack({ flush: true }));
chrome.idle.onStateChanged.addListener(() => scheduleTrack({ flush: true }));
chrome.idle.setDetectionInterval(60);
chrome.alarms.onAlarm.addListener(alarm => {
    if (alarm.name === ALARM) scheduleTrack({ flush: true, refresh: true });
});

if (chrome.webNavigation?.onBeforeNavigate) {
    chrome.webNavigation.onBeforeNavigate.addListener(details => {
        if (details && details.frameId === 0) {
            scheduleTrack();
        }
    });
}
if (chrome.webNavigation?.onCommitted) {
    chrome.webNavigation.onCommitted.addListener(details => {
        if (details && details.frameId === 0 && details.tabId != null && details.url) {
            enqueueLocal(() => enforceV1NavigationEvent(details.tabId, details.url));
            scheduleTrack();
        }
    });
}
if (chrome.webNavigation?.onHistoryStateUpdated) {
    chrome.webNavigation.onHistoryStateUpdated.addListener(details => {
        if (details && details.frameId === 0 && details.tabId != null && details.url) {
            enqueueLocal(() => enforceV1NavigationEvent(details.tabId, details.url));
        }
    });
}

// Reconcile v1 state and re-inject connect.js into already-open HTTPS /child/ tabs
// when the service worker wakes after disable/re-enable (where onInstalled/onStartup do not fire).
enqueue(() => reconcileV1OnWorkerWake());
