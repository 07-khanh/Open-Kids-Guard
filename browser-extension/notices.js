(async () => {
    const design = globalThis.OGKDesign || {};
    const childPortal = design.terminology?.brand?.childPortal || "Góc của con";

    const statusCard = document.querySelector("#status-card");
    const statusIcon = document.querySelector("#status-icon");
    const badge = document.querySelector("#badge");
    const status = document.querySelector("#status");
    const detail = document.querySelector("#detail");
    const safetyStrip = document.querySelector("#safety-strip");
    const reconnect = document.querySelector("#reconnect");
    const popupFooter = document.querySelector("#popup-footer");
    const resetOriginBtn = document.querySelector("#reset-origin");
    const noticesSection = document.querySelector("#notices-section");
    const noticesEl = document.querySelector("#notices");

    const EXPIRING_SOON_MS = 24 * 3600 * 1000;

    function createSvgIcon(kind) {
        if (typeof document.createElementNS !== "function") return null;
        const ns = "http://www.w3.org/2000/svg";
        const svg = document.createElementNS(ns, "svg");
        svg.setAttribute("viewBox", "0 0 24 24");
        svg.setAttribute("width", kind === "blocked" ? "15" : "18");
        svg.setAttribute("height", kind === "blocked" ? "15" : "18");
        svg.setAttribute("fill", "none");
        svg.setAttribute("stroke", "currentColor");
        svg.setAttribute("stroke-width", "2");
        svg.setAttribute("stroke-linecap", "round");
        svg.setAttribute("stroke-linejoin", "round");
        svg.setAttribute("aria-hidden", "true");

        const add = (tag, attrs) => {
            const el = document.createElementNS(ns, tag);
            for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
            svg.appendChild(el);
        };

        if (kind === "protected") {
            add("path", { d: "M12 3l7 4v5c0 5-3.5 8-7 9-3.5-1-7-4-7-9V7l7-4z" });
            add("path", { d: "M9 12l2 2 4-4" });
        } else if (kind === "syncing") {
            add("polyline", { points: "23 4 23 10 17 10" });
            add("polyline", { points: "1 20 1 14 7 14" });
            add("path", { d: "M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15" });
        } else if (kind === "offline") {
            add("path", { d: "M12 3l7 4v5c0 5-3.5 8-7 9-3.5-1-7-4-7-9V7l7-4z" });
            add("line", { x1: "12", y1: "9", x2: "12", y2: "13" });
            add("line", { x1: "12", y1: "16.5", x2: "12.01", y2: "16.5" });
        } else if (kind === "warning") {
            add("path", { d: "M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" });
            add("line", { x1: "12", y1: "9", x2: "12", y2: "13" });
            add("line", { x1: "12", y1: "17", x2: "12.01", y2: "17" });
        } else if (kind === "blocked") {
            add("circle", { cx: "12", cy: "12", r: "9" });
            add("line", { x1: "5.64", y1: "5.64", x2: "18.36", y2: "18.36" });
        } else {
            add("path", { d: "M12 3l7 4v5c0 5-3.5 8-7 9-3.5-1-7-4-7-9V7l7-4z" });
            add("line", { x1: "9", y1: "12", x2: "15", y2: "12" });
        }
        return svg;
    }

    function setProtectionStatus({ title, subtitle = "", note = "", tone = "neutral", icon = "neutral" }) {
        if (statusCard) statusCard.setAttribute?.("data-tone", tone);
        if (statusIcon) {
            const svg = createSvgIcon(icon);
            if (svg) statusIcon.replaceChildren(svg);
        }
        badge.textContent = title;
        status.textContent = subtitle;
        status.hidden = !subtitle;
        detail.textContent = note;
        detail.hidden = !note;
    }

    function parseTimestampMs(value) {
        if (value == null || value === "") return 0;
        if (typeof value === "number") return value > 1e12 ? value : value * 1000;
        const parsed = Date.parse(value);
        return Number.isNaN(parsed) ? 0 : parsed;
    }

    function formatShortTime(value) {
        if (!value) return "";
        try {
            const ms = parseTimestampMs(value);
            if (!ms) return "";
            const d = new Date(ms);
            const dd = String(d.getDate()).padStart(2, "0");
            const mm = String(d.getMonth() + 1).padStart(2, "0");
            const hh = String(d.getHours()).padStart(2, "0");
            const min = String(d.getMinutes()).padStart(2, "0");
            return `${dd}/${mm}, ${hh}:${min}`;
        } catch {
            return "";
        }
    }

    function normalizeBrowserBlockHistory(items) {
        const raw = Array.isArray(items) ? items : (Array.isArray(items?.notices) ? items.notices : []);
        const seenIds = new Set();
        const filtered = [];

        for (const item of raw) {
            if (!item || typeof item !== "object") continue;
            // Only present browser-observed website blocks; never mix DNS background bursts or desktop apps.
            if (item.type && item.type !== "blocked_domain") continue;
            if (item.source && item.source !== "browser_navigation") continue;
            const domain = String(item.domain || item.subject || item.host || "").trim().toLowerCase();
            if (!domain) continue;

            // Deduplicate ONLY when a reliable event identifier confirms an actual duplicate.
            const eventId = item.delivery_id || item.id || null;
            if (eventId) {
                if (seenIds.has(eventId)) continue;
                seenIds.add(eventId);
            }

            const rawTs = item.ts || item.occurred_at || item.created_at || item.timestamp || null;
            filtered.push({
                id: eventId,
                domain,
                ts: rawTs,
                tsMs: parseTimestampMs(rawTs),
            });
        }

        // Preserve newest-first ordering across distinct events.
        filtered.sort((a, b) => b.tsMs - a.tsMs);

        // Group repeated distinct events for the same domain in the presentation layer
        // while preserving every original event timestamp and count.
        const groups = new Map();
        for (const ev of filtered) {
            let entry = groups.get(ev.domain);
            if (!entry) {
                entry = {
                    domain: ev.domain,
                    latestTs: ev.ts,
                    latestMs: ev.tsMs,
                    count: 0,
                    timestamps: [],
                };
                groups.set(ev.domain, entry);
            }
            entry.count += 1;
            const formatted = formatShortTime(ev.ts);
            if (formatted) entry.timestamps.push(formatted);
        }

        return [...groups.values()].sort((a, b) => b.latestMs - a.latestMs);
    }

    function renderEmptyNotices(message) {
        noticesEl.replaceChildren();
        const empty = document.createElement("div");
        empty.className = "popup-notice-empty";
        empty.textContent = message;
        noticesEl.append(empty);
        noticesSection.hidden = false;
    }

    function renderNotices(items) {
        noticesEl.replaceChildren();
        const grouped = normalizeBrowserBlockHistory(items);
        if (!grouped.length) {
            renderEmptyNotices("Chưa có trang web nào bị chặn gần đây.");
            return;
        }
        grouped.slice(0, 15).forEach(entry => {
            const row = document.createElement("div");
            row.className = "popup-notice-row";

            const iconWrap = document.createElement("span");
            iconWrap.className = "popup-notice-icon";
            const svg = createSvgIcon("blocked");
            if (svg) iconWrap.append(svg);

            const domainWrap = document.createElement("div");
            domainWrap.className = "popup-notice-domain-wrap";
            const host = document.createElement("span");
            host.className = "popup-notice-host";
            host.textContent = entry.domain;
            host.title = entry.domain;
            domainWrap.append(host);

            if (entry.count > 1) {
                const countPill = document.createElement("span");
                countPill.className = "popup-notice-count";
                countPill.textContent = `×${entry.count}`;
                const allTimes = entry.timestamps.slice(0, 5).join(" · ");
                countPill.title = allTimes ? `${entry.count} lượt chặn (${allTimes})` : `${entry.count} lượt chặn`;
                domainWrap.append(countPill);
            }

            const timeEl = document.createElement("span");
            timeEl.className = "popup-notice-time";
            timeEl.textContent = formatShortTime(entry.latestTs);

            row.append(iconWrap, domainWrap, timeEl);
            noticesEl.append(row);
        });
        noticesSection.hidden = false;
    }

    function configurePortalLink(origin, deviceId, { primary = true, showHost = false } = {}) {
        if (!origin) {
            reconnect.hidden = true;
            if (popupFooter) popupFooter.hidden = true;
            return false;
        }
        try {
            const url = new URL("/child/", origin);
            if (deviceId) url.searchParams.set("device_id", deviceId);
            reconnect.href = url.href;
            reconnect.textContent = showHost ? `Mở ${childPortal} (${url.host})` : `Mở ${childPortal}`;
            reconnect.className = primary
                ? "ogk-btn ogk-btn-primary popup-portal-btn"
                : "ogk-btn popup-portal-btn";
            reconnect.hidden = false;
            if (popupFooter) popupFooter.hidden = false;
            return true;
        } catch {
            reconnect.hidden = true;
            if (popupFooter) popupFooter.hidden = true;
            return false;
        }
    }

    async function renderPopup() {
        const info = await chrome.runtime.sendMessage({ type: "get-status" }).catch(() => null);
        const { tracking } = await chrome.storage.session.get("tracking").catch(() => ({ tracking: null }));
        const state = info?.state || "disconnected";
        const pinnedOrigin = info?.trusted_origin || info?.last_origin || tracking?.origin || null;
        const targetDeviceId = info?.device_id || info?.last_device_id || tracking?.device_id || "";

        if (resetOriginBtn) resetOriginBtn.hidden = true;
        if (safetyStrip) safetyStrip.hidden = true;
        noticesSection.hidden = true;

        const needsReconnect = state === "disconnected" || state === "expired";
        configurePortalLink(pinnedOrigin, targetDeviceId, {
            primary: needsReconnect,
            showHost: Boolean(needsReconnect && pinnedOrigin && info?.reason === "browser_restarted"),
        });

        if (resetOriginBtn && pinnedOrigin && !info?.managed_origin && needsReconnect) {
            resetOriginBtn.hidden = false;
            resetOriginBtn.onclick = async () => {
                resetOriginBtn.disabled = true;
                try {
                    const res = await chrome.runtime.sendMessage({ type: "reset-trusted-origin" }).catch(() => null);
                    if (res?.reset) {
                        await renderPopup();
                    }
                } finally {
                    resetOriginBtn.disabled = false;
                }
            };
        }

        if (!info) {
            setProtectionStatus({
                title: "Cần kiểm tra",
                subtitle: "Không đọc được trạng thái tiện ích",
                note: "Hãy tải lại tiện ích hoặc mở lại trình duyệt.",
                tone: "danger",
                icon: "warning",
            });
            return;
        }

        if (state === "disconnected") {
            if (info.reason === "revoked_or_expired_token" || info.reason === "auth_rejected") {
                setProtectionStatus({
                    title: "Cần kiểm tra",
                    subtitle: "Phiên tiện ích đã hết hạn hoặc bị thu hồi",
                    note: `Mở ${childPortal}, đăng nhập bằng mã PIN rồi nhấn "Tiện ích".`,
                    tone: "danger",
                    icon: "warning",
                });
            } else if (info.reason === "browser_restarted") {
                setProtectionStatus({
                    title: "Chưa kết nối",
                    subtitle: `Mở ${childPortal} để kết nối lại`,
                    note: pinnedOrigin ? `Đang gắn với máy chủ ${new URL(pinnedOrigin).host}.` : "",
                    tone: "neutral",
                    icon: "neutral",
                });
            } else {
                setProtectionStatus({
                    title: "Chưa kết nối",
                    subtitle: `Chưa kết nối với ${childPortal}`,
                    note: pinnedOrigin
                        ? `Mở ${childPortal} (${new URL(pinnedOrigin).host}), đăng nhập mã PIN rồi nhấn "Tiện ích".`
                        : `Mở ${childPortal} bằng địa chỉ HTTPS của máy chủ gia đình, đăng nhập mã PIN rồi nhấn "Tiện ích".`,
                    tone: "neutral",
                    icon: "neutral",
                });
            }
            return;
        }

        if (state === "expired") {
            if (safetyStrip) safetyStrip.hidden = false;
            setProtectionStatus({
                title: "Cần kiểm tra",
                subtitle: "Quy tắc ngoại tuyến đã hết hạn",
                note: `Kết nối lại mạng gia đình và mở ${childPortal} để đồng bộ quy tắc mới nhất.`,
                tone: "warning",
                icon: "warning",
            });
            return;
        }

        if (state === "offline_cached") {
            if (safetyStrip) safetyStrip.hidden = false;
            const expiresLabel = formatShortTime(info.expires_at);
            setProtectionStatus({
                title: "Bảo vệ ngoại tuyến",
                subtitle: expiresLabel ? `Hiệu lực đến ${expiresLabel}` : "Đang dùng quy tắc đã lưu",
                note: "Quy tắc mới sẽ tự động cập nhật khi kết nối lại mạng gia đình.",
                tone: "warning",
                icon: "offline",
            });
            renderEmptyNotices("Lịch sử chặn sẽ hiển thị khi kết nối lại mạng gia đình.");
            return;
        }

        if (state === "awaiting_policy") {
            if (safetyStrip) safetyStrip.hidden = false;
            setProtectionStatus({
                title: "Đang đồng bộ",
                subtitle: "Đang chờ bố mẹ áp dụng quy tắc",
                tone: "primary",
                icon: "syncing",
            });
            return;
        }

        // Normal connected state: check whether protection is actually active
        if (safetyStrip) safetyStrip.hidden = false;
        const expiresMs = parseTimestampMs(info.expires_at);
        const expiringSoon = expiresMs > Date.now() && (expiresMs - Date.now()) <= EXPIRING_SOON_MS;
        const expiringNote = expiringSoon ? `Hiệu lực ngoại tuyến đến ${formatShortTime(info.expires_at)}.` : "";

        if (info.cached_page_protection === false) {
            setProtectionStatus({
                title: "Đang đồng bộ",
                subtitle: "Đang cập nhật quy tắc bảo vệ",
                note: expiringNote,
                tone: "primary",
                icon: "syncing",
            });
        } else {
            setProtectionStatus({
                title: "Đang bảo vệ",
                subtitle: "Đã đồng bộ quy tắc",
                note: expiringNote,
                tone: "success",
                icon: "protected",
            });
        }

        if (tracking?.protocol !== "v1") return;
        try {
            const response = await fetch(tracking.origin + "/api/v1/extension/notices?source=browser_navigation", {
                credentials: "omit",
                redirect: "error",
                headers: { Authorization: "Bearer " + tracking.token },
            });
            if (response.status === 401) {
                setProtectionStatus({
                    title: "Cần kiểm tra",
                    subtitle: "Phiên tiện ích đã hết hạn",
                    note: `Mở ${childPortal} để kết nối lại tiện ích.`,
                    tone: "danger",
                    icon: "warning",
                });
                configurePortalLink(pinnedOrigin, targetDeviceId, { primary: true });
                return;
            }
            if (response.ok) {
                const notices = await response.json();
                renderNotices(notices);
            } else {
                renderEmptyNotices("Chưa tải được lịch sử trang web bị chặn.");
            }
        } catch {
            renderEmptyNotices("Chưa tải được lịch sử trang web bị chặn.");
        }
    }

    await renderPopup();
})();
