/**
 * Deterministic v1 navigation policy evaluator and MV3 declarativeNetRequest rule
 * builder. Mirrors agent/domain_filter.py precedence exactly:
 *   1. Immutable NT6 emergency/school exemptions + trusted server host (allow)
 *   2. Known DoH endpoints (block)
 *   3. Most-specific explicit domain_rule (allow | block | ask | expired)
 *   4. Most-specific classified category entry (allow | block | ask | expired)
 *   5. Unclassified default (normally allow)
 *
 * Hostname-only: never reads URL paths, query strings, fragments, or page DOM.
 */
(function initMMTPolicyEval(root) {
    const HOST_CAPTURE = "^https?://([a-z0-9.-]+)(?::[0-9]+)?(?:[/?#].*)?$";
    const V1_RULE_MIN = 10000;
    const V1_RULE_MAX = 19999;
    const CHUNK_SIZE = 350;

    const EXEMPT_PRIORITY = 1000;
    const DOH_PRIORITY = 900;
    const DOMAIN_RULE_BASE = 500;
    const CATEGORY_RULE_BASE = 100;
    const UNCLASSIFIED_PRIORITY = 50;

    const ACTION_REASONS = {
        block: "Bị chặn theo nhóm tuổi/quy tắc",
        ask: "Cần phụ huynh cho phép",
        expired: "Đã hết thời gian cho nhóm/trang này hôm nay",
        allow: "Được phép",
    };

    function isIpLiteral(value) {
        if (!value) return false;
        if (value.includes(":") || value.startsWith("[")) return true;
        return /^(?:\d{1,3}\.){3}\d{1,3}$/.test(value);
    }

    function normalizeHostname(value) {
        if (typeof value !== "string") return "";
        const trimmed = value.trim().replace(/\.$/, "").toLowerCase();
        if (!trimmed || trimmed.length > 253 || isIpLiteral(trimmed)) return "";
        const labels = trimmed.split(".");
        for (const label of labels) {
            if (!label || label.length > 63) return "";
            if (!/^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/.test(label)) return "";
        }
        return trimmed;
    }

    function parseHttpUrl(value) {
        if (typeof value !== "string") return null;
        try {
            const parsed = new URL(value);
            if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
            return parsed;
        } catch {
            return null;
        }
    }

    function urlHostname(value) {
        const parsed = parseHttpUrl(value);
        return parsed ? normalizeHostname(parsed.hostname) : "";
    }

    function matchesDomain(name, suffix) {
        return name === suffix || name.endsWith("." + suffix);
    }

    function domainSuffixes(name) {
        const labels = name.split(".");
        const result = [];
        for (let i = 0; i < labels.length; i += 1) {
            result.push(labels.slice(i).join("."));
        }
        return result;
    }

    function isPolicyExpired(snapshot, nowMs = Date.now()) {
        if (!snapshot || !snapshot.expires_at) return false;
        const expiryMs = Date.parse(snapshot.expires_at);
        if (!Number.isFinite(expiryMs)) return true;
        return nowMs >= expiryMs;
    }

    function actionToKind(action) {
        if (action === "block") return "blocked";
        if (action === "ask" || action === "expired") return action;
        return "";
    }

    function indexEntries(entries) {
        const map = new Map();
        for (const entry of Array.isArray(entries) ? entries : []) {
            const domain = normalizeHostname(entry?.domain);
            if (domain) map.set(domain, entry);
        }
        return map;
    }

    function evaluateNavigationDecision(hostOrUrl, snapshot, options = {}) {
        const nowMs = options.nowMs ?? Date.now();
        const serverOrigin = options.serverOrigin || null;

        if (!snapshot || snapshot.policy_version == null) {
            return { blocked: false, exempt: false, expired: false, kind: "", reason: "Chưa có quy tắc", author: "Phụ huynh" };
        }
        if (isPolicyExpired(snapshot, nowMs)) {
            return {
                blocked: false,
                exempt: false,
                expired: true,
                kind: "",
                reason: "Quy tắc đã hết hạn — tạm ngưng chặn trang đã lưu đệm",
                author: "OpenGuard Kids",
            };
        }

        const parsed = parseHttpUrl(hostOrUrl);
        if (parsed && serverOrigin) {
            try {
                if (parsed.origin === new URL(serverOrigin).origin) {
                    return { blocked: false, exempt: true, expired: false, kind: "", reason: "Trang quản lý cục bộ", author: "OpenGuard Kids" };
                }
            } catch {
                // Ignore malformed serverOrigin.
            }
        }

        const rawHost = parsed ? parsed.hostname.replace(/\.$/, "").toLowerCase() : String(hostOrUrl || "").trim().replace(/\.$/, "").toLowerCase();
        const serverHost = typeof snapshot.server_host === "string" ? snapshot.server_host.trim().replace(/\.$/, "").toLowerCase() : "";
        if (serverHost && rawHost === serverHost) {
            return { blocked: false, exempt: true, expired: false, kind: "", reason: "Trang quản lý cục bộ", author: "OpenGuard Kids" };
        }

        const host = parsed ? normalizeHostname(parsed.hostname) : normalizeHostname(hostOrUrl);
        if (!host) {
            return { blocked: false, exempt: false, expired: false, kind: "", reason: "", author: "" };
        }

        const exemptDomains = (Array.isArray(snapshot.exempt_domains) ? snapshot.exempt_domains : [])
            .map(normalizeHostname)
            .filter(Boolean);
        if (exemptDomains.some(safe => matchesDomain(host, safe))) {
            return { blocked: false, exempt: true, expired: false, kind: "", reason: "Trang an toàn được ưu tiên", author: "Phụ huynh" };
        }

        const dohDomains = (Array.isArray(snapshot.doh_domains) ? snapshot.doh_domains : [])
            .map(normalizeHostname)
            .filter(Boolean);
        if (dohDomains.some(endpoint => matchesDomain(host, endpoint))) {
            return {
                blocked: true,
                exempt: false,
                expired: false,
                kind: "blocked",
                reason: "Chế độ vượt bộ lọc tên miền không được hỗ trợ khi bảo vệ mạng đang bật",
                author: "Cài đặt an toàn",
            };
        }

        const suffixes = domainSuffixes(host);
        const domainRuleMap = indexEntries(snapshot.domain_rules);
        for (const suffix of suffixes) {
            const rule = domainRuleMap.get(suffix);
            if (!rule) continue;
            if (rule.include_subdomains === false && suffix !== host) continue;
            if (rule.action === "allow") {
                return { blocked: false, exempt: false, expired: false, kind: "", reason: rule.reason || ACTION_REASONS.allow, author: rule.author || "Phụ huynh" };
            }
            const kind = actionToKind(rule.action);
            if (kind) {
                return {
                    blocked: true,
                    exempt: false,
                    expired: false,
                    kind,
                    reason: rule.reason || ACTION_REASONS[rule.action] || ACTION_REASONS.block,
                    author: rule.author || "Phụ huynh",
                };
            }
        }

        const categoryMap = indexEntries(snapshot.category_entries);
        for (const suffix of suffixes) {
            const entry = categoryMap.get(suffix);
            if (!entry) continue;
            if (entry.action === "allow") {
                return { blocked: false, exempt: false, expired: false, kind: "", reason: entry.reason || ACTION_REASONS.allow, author: entry.author || "Phụ huynh" };
            }
            const kind = actionToKind(entry.action);
            if (kind) {
                return {
                    blocked: true,
                    exempt: false,
                    expired: false,
                    kind,
                    reason: entry.reason || ACTION_REASONS[entry.action] || ACTION_REASONS.block,
                    author: entry.author || "Phụ huynh",
                };
            }
        }

        const unclassifiedKind = actionToKind(snapshot.unclassified_action || "allow");
        if (unclassifiedKind) {
            return {
                blocked: true,
                exempt: false,
                expired: false,
                kind: unclassifiedKind,
                reason: ACTION_REASONS[snapshot.unclassified_action] || ACTION_REASONS.block,
                author: "Phụ huynh",
            };
        }

        return { blocked: false, exempt: false, expired: false, kind: "", reason: ACTION_REASONS.allow, author: "Phụ huynh" };
    }

    function buildBlockedUrl(blockedPageBaseUrl, kind, host, policyVersion) {
        const safeKind = ["blocked", "ask", "expired", "adult", "daily", "curfew"].includes(kind) ? kind : "blocked";
        const params = new URLSearchParams({ kind: safeKind, host });
        if (policyVersion != null) params.set("v", String(policyVersion));
        return blockedPageBaseUrl + "?" + params.toString();
    }

    function chunked(values) {
        const sorted = [...new Set(values)].sort();
        const groups = [];
        for (let i = 0; i < sorted.length; i += CHUNK_SIZE) {
            groups.push(sorted.slice(i, i + CHUNK_SIZE));
        }
        return groups;
    }

    function groupByActionAndDepth(entries) {
        const grouped = new Map();
        for (const entry of Array.isArray(entries) ? entries : []) {
            const domain = normalizeHostname(entry?.domain);
            const action = entry?.action;
            if (!domain || !["allow", "block", "ask", "expired"].includes(action)) continue;
            const depth = Math.min(domain.split(".").length, 100);
            const bucketKey = action + ":" + depth;
            if (!grouped.has(bucketKey)) grouped.set(bucketKey, { action, depth, domains: [] });
            grouped.get(bucketKey).domains.push(domain);
        }
        return [...grouped.values()].sort((a, b) => a.depth - b.depth || a.action.localeCompare(b.action));
    }

    function buildV1DnrRules(snapshot, blockedPageBaseUrl, options = {}) {
        const nowMs = options.nowMs ?? Date.now();
        if (!snapshot || snapshot.policy_version == null || isPolicyExpired(snapshot, nowMs)) {
            return [];
        }

        const rules = [];
        let nextId = V1_RULE_MIN;
        const versionSuffix = "&v=" + encodeURIComponent(String(snapshot.policy_version));

        const allowRule = (priority, requestDomains) => ({
            id: nextId++,
            priority,
            condition: { requestDomains, resourceTypes: ["main_frame"] },
            action: { type: "allow" },
        });

        const redirectRule = (priority, kind, condition) => ({
            id: nextId++,
            priority,
            condition: { ...condition, regexFilter: HOST_CAPTURE, resourceTypes: ["main_frame"] },
            action: {
                type: "redirect",
                redirect: {
                    regexSubstitution: blockedPageBaseUrl + "?kind=" + encodeURIComponent(kind) + "&host=\\1" + versionSuffix,
                },
            },
        });

        // 1. Immutable NT6 emergency/school exemptions + domain server host.
        const exemptSet = new Set(
            (Array.isArray(snapshot.exempt_domains) ? snapshot.exempt_domains : [])
                .map(normalizeHostname)
                .filter(Boolean)
        );
        const serverDomain = normalizeHostname(snapshot.server_host || "");
        if (serverDomain) exemptSet.add(serverDomain);
        if (options.serverOrigin) {
            const originDomain = urlHostname(options.serverOrigin);
            if (originDomain) exemptSet.add(originDomain);
        }
        for (const chunk of chunked([...exemptSet])) {
            rules.push(allowRule(EXEMPT_PRIORITY, chunk));
        }

        // 2. Known DoH endpoints.
        const dohList = (Array.isArray(snapshot.doh_domains) ? snapshot.doh_domains : [])
            .map(normalizeHostname)
            .filter(Boolean);
        for (const chunk of chunked(dohList)) {
            rules.push(redirectRule(DOH_PRIORITY, "blocked", { requestDomains: chunk }));
        }

        // 3. Explicit domain_rules ordered by label specificity (500 + depth).
        const subdomainDomainRules = [];
        const exactOnlyDomainRules = [];
        for (const entry of Array.isArray(snapshot.domain_rules) ? snapshot.domain_rules : []) {
            if (entry?.include_subdomains === false) exactOnlyDomainRules.push(entry);
            else subdomainDomainRules.push(entry);
        }
        for (const group of groupByActionAndDepth(subdomainDomainRules)) {
            const priority = DOMAIN_RULE_BASE + group.depth;
            for (const chunk of chunked(group.domains)) {
                if (group.action === "allow") {
                    rules.push(allowRule(priority, chunk));
                } else {
                    rules.push(redirectRule(priority, actionToKind(group.action), { requestDomains: chunk }));
                }
            }
        }
        for (const group of groupByActionAndDepth(exactOnlyDomainRules)) {
            const priority = DOMAIN_RULE_BASE + group.depth;
            for (const domain of [...new Set(group.domains)].sort()) {
                const escaped = domain.replaceAll(".", "\\.");
                const exactRegex = "^https?://(" + escaped + "\\.?)(?::[0-9]+)?(?:[/?#].*)?$";
                if (group.action === "allow") {
                    rules.push({
                        id: nextId++,
                        priority,
                        condition: { regexFilter: exactRegex, resourceTypes: ["main_frame"] },
                        action: { type: "allow" },
                    });
                } else {
                    rules.push({
                        id: nextId++,
                        priority,
                        condition: { regexFilter: exactRegex, resourceTypes: ["main_frame"] },
                        action: {
                            type: "redirect",
                            redirect: {
                                regexSubstitution: blockedPageBaseUrl + "?kind=" + encodeURIComponent(actionToKind(group.action)) + "&host=\\1" + versionSuffix,
                            },
                        },
                    });
                }
            }
        }

        // 4. Bundled classification directory entries (100 + depth).
        for (const group of groupByActionAndDepth(snapshot.category_entries)) {
            const priority = CATEGORY_RULE_BASE + group.depth;
            for (const chunk of chunked(group.domains)) {
                if (group.action === "allow") {
                    rules.push(allowRule(priority, chunk));
                } else {
                    rules.push(redirectRule(priority, actionToKind(group.action), { requestDomains: chunk }));
                }
            }
        }

        // 5. Optional unclassified catch-all (only when unclassified default is non-allow).
        const unclassifiedKind = actionToKind(snapshot.unclassified_action || "allow");
        if (unclassifiedKind) {
            const rawServerHost = typeof snapshot.server_host === "string" ? snapshot.server_host.trim().toLowerCase() : "";
            const exclusions = rawServerHost && !rawServerHost.includes(":") && !rawServerHost.startsWith("[")
                ? { excludedRequestDomains: [rawServerHost] }
                : {};
            rules.push(redirectRule(UNCLASSIFIED_PRIORITY, unclassifiedKind, exclusions));
        }

        return rules;
    }

    const exported = {
        HOST_CAPTURE,
        V1_RULE_MIN,
        V1_RULE_MAX,
        EXEMPT_PRIORITY,
        DOH_PRIORITY,
        DOMAIN_RULE_BASE,
        CATEGORY_RULE_BASE,
        UNCLASSIFIED_PRIORITY,
        normalizeHostname,
        urlHostname,
        matchesDomain,
        domainSuffixes,
        isPolicyExpired,
        evaluateNavigationDecision,
        buildBlockedUrl,
        buildV1DnrRules,
    };

    if (typeof module !== "undefined" && module.exports) {
        module.exports = exported;
    }
    if (root) {
        root.MMTPolicyEval = exported;
    }
})(typeof globalThis !== "undefined" ? globalThis : self);
