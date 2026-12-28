(async () => {
    const design = globalThis.OGKDesign || {};
    const badges = design.extensionBadges || {};
    const categories = design.terminology?.categories || {};
    const childPortal = design.terminology?.brand?.childPortal || "Góc của con";

    const badge = document.querySelector("#badge");
    const status = document.querySelector("#status");
    const detail = document.querySelector("#detail");
    const reconnect = document.querySelector("#reconnect");
    const resetOriginBtn = document.querySelector("#reset-origin");
    const noticesSection = document.querySelector("#notices-section");
    const noticesEl = document.querySelector("#notices");

    const toneToClass = {
        success: "ogk-badge-success",
        warning: "ogk-badge-warning",
        danger: "ogk-badge-danger",
        primary: "ogk-badge-primary",
    };

    function applyBadge(stateKey) {
        const entry = badges[stateKey] || badges.disconnected || {
            tone: "warning",
            label: "Chưa kết nối",
        };
        badge.className = `ogk-badge ${toneToClass[entry.tone] || "ogk-badge-neutral"}`;
        badge.textContent = entry.label;
    }

    function formatShortTime(value) {
        if (!value) return "";
        try {
            const d = new Date(typeof value === "number" ? value * 1000 : value);
            if (Number.isNaN(d.getTime())) return "";
            const dd = String(d.getDate()).padStart(2, "0");
            const mm = String(d.getMonth() + 1).padStart(2, "0");
            const hh = String(d.getHours()).padStart(2, "0");
            const min = String(d.getMinutes()).padStart(2, "0");
            return `${dd}/${mm}, ${hh}:${min}`;
        } catch {
            return "";
        }
    }

    function renderNotices(items) {
        noticesEl.replaceChildren();
        const rows = Array.isArray(items) ? items : (Array.isArray(items?.notices) ? items.notices : []);
        if (!rows.length) {
            const empty = document.createElement("div");
            empty.className = "ogk-empty";
            empty.textContent = "Chưa có trang web nào bị chặn gần đây.";
            noticesEl.append(empty);
            noticesSection.hidden = false;
            return;
        }
        rows.slice(0, 8).forEach(item => {
            const card = document.createElement("div");
            card.className = "popup-notice-item";
            const isBlockedApp = item.type === "blocked_app";
            const host = document.createElement("div");
            host.className = "popup-notice-host";
            host.textContent = item.domain || item.subject || item.host || (isBlockedApp ? "Ứng dụng đã chặn" : "Trang web đã chặn");
            const metaParts = [];
            if (isBlockedApp) metaParts.push("Ứng dụng bị chặn");
            else if (item.type === "blocked_domain" && !item.category && !item.reason) metaParts.push("Trang web bị chặn");
            if (item.category && categories[item.category]) metaParts.push(categories[item.category]);
            if (item.reason) metaParts.push(item.reason);
            const when = formatShortTime(item.ts || item.occurred_at || item.created_at || item.timestamp);
            if (when) metaParts.push(when);
            const meta = document.createElement("div");
            meta.className = "popup-notice-meta";
            meta.textContent = metaParts.join(" · ") || (isBlockedApp ? "Ứng dụng bị chặn theo quy tắc hiện hành" : "Bị chặn theo quy tắc hiện hành");
            card.append(host, meta);
            noticesEl.append(card);
        });
        noticesSection.hidden = false;
    }

    async function renderPopup() {
        const info = await chrome.runtime.sendMessage({ type: "get-status" }).catch(() => null);
        const state = info?.state || "disconnected";
        const pinnedOrigin = info?.trusted_origin || info?.last_origin || null;
        applyBadge(state);

        reconnect.hidden = true;
        if (resetOriginBtn) resetOriginBtn.hidden = true;

        if (pinnedOrigin && (state === "disconnected" || state === "expired")) {
            try {
                const reconnectUrl = new URL("/child/", pinnedOrigin);
                const targetDeviceId = info.device_id || info.last_device_id || "";
                if (targetDeviceId) reconnectUrl.searchParams.set("device_id", targetDeviceId);
                reconnect.href = reconnectUrl.href;
                reconnect.textContent = `Mở ${childPortal} (${new URL(pinnedOrigin).host})`;
                reconnect.hidden = false;
            } catch {
                reconnect.hidden = true;
            }
        }

        if (resetOriginBtn && pinnedOrigin && !info?.managed_origin && (state === "disconnected" || state === "expired")) {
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

        if (state === "disconnected") {
            if (info?.reason === "browser_restarted") {
                status.textContent = "Tiện ích trình duyệt cần kết nối lại sau khi trình duyệt khởi động lại.";
                detail.textContent = pinnedOrigin
                    ? `Đang gắn với máy chủ ${pinnedOrigin}. Mở ${childPortal} và nhập mã PIN để đồng bộ lại tiện ích (hoặc chọn "Đổi địa chỉ máy chủ đã lưu" nếu IP máy chủ đã đổi). Bảo vệ cốt lõi của OpenGuard Kids Agent trên máy tính vẫn hoạt động độc lập.`
                    : `Mở ${childPortal} và nhập mã PIN thiết bị để kết nối lại tiện ích. Bảo vệ cốt lõi của OpenGuard Kids Agent trên máy tính vẫn hoạt động độc lập.`;
            } else if (info?.reason === "revoked_or_expired_token" || info?.reason === "auth_rejected") {
                status.textContent = "Phiên kết nối tiện ích đã hết hạn hoặc bị thu hồi (có thể do đổi mã PIN).";
                detail.textContent = `Mở ${childPortal} và đăng nhập lại bằng mã PIN mới. Bảo vệ cốt lõi trên máy tính vẫn hoạt động độc lập.`;
            } else {
                status.textContent = `Tiện ích trình duyệt chưa được kết nối với ${childPortal}.`;
                detail.textContent = pinnedOrigin
                    ? `Đang lưu địa chỉ máy chủ ${pinnedOrigin}. Mở ${childPortal} trên đúng máy chủ gia đình (HTTPS) và nhấn "Tiện ích", hoặc nhấn "Đổi địa chỉ máy chủ đã lưu" nếu muốn chuyển máy chủ. Lưu ý: Bảo vệ cốt lõi của OpenGuard Kids Agent trên máy tính hoạt động độc lập với tiện ích này.`
                    : `Mở trang ${childPortal} bằng địa chỉ HTTPS của máy chủ gia đình, đăng nhập bằng mã PIN thiết bị rồi nhấn "Tiện ích". Lưu ý: Bảo vệ cốt lõi của OpenGuard Kids Agent trên máy tính hoạt động độc lập với tiện ích này.`;
            }
            return;
        }

        if (state === "expired") {
            status.textContent = "Quy tắc ngoại tuyến của tiện ích đã hết hạn quá 7 ngày nên tiện ích đã tạm ngưng chặn.";
            detail.textContent = "Hãy kết nối lại mạng gia đình và mở Góc của con để đồng bộ quy tắc mới nhất. Các trang học tập và hỗ trợ khẩn cấp luôn được giữ mở.";
            return;
        }

        if (state === "offline_cached") {
            status.textContent = "Không thể liên lạc với máy chủ gia đình. Tiện ích đang áp dụng quy tắc đã lưu gần nhất.";
            detail.textContent = "Mọi thay đổi quy tắc mới từ bố mẹ sẽ tự động cập nhật ngay khi kết nối lại mạng gia đình.";
            return;
        }

        if (state === "awaiting_policy") {
            status.textContent = "Tiện ích đã kết nối nhưng bố mẹ chưa áp dụng bộ quy tắc đầu tiên.";
            detail.textContent = "Ngay khi phụ huynh nhấn Lưu & áp dụng trên bảng điều khiển, trình duyệt sẽ tự động đồng bộ quy tắc.";
            return;
        }

        const { tracking } = await chrome.storage.session.get("tracking");
        const expiresLabel = formatShortTime(info.expires_at);
        const versionTag = info?.policy_version != null ? ` (v${info.policy_version})` : "";
        status.textContent = expiresLabel
            ? `Bảo vệ trình duyệt đang đồng bộ quy tắc${versionTag} (hiệu lực ngoại tuyến đến ${expiresLabel}).`
            : `Bảo vệ trình duyệt đang hoạt động và đồng bộ quy tắc${versionTag} với máy chủ gia đình.`;
        detail.textContent = "Các trang học tập của trường và tổng đài hỗ trợ trẻ em 111 (tongdai111.vn) luôn được phép truy cập.";

        if (tracking?.protocol !== "v1") return;
        try {
            const response = await fetch(tracking.origin + "/api/v1/extension/notices", {
                credentials: "omit",
                redirect: "error",
                headers: { Authorization: "Bearer " + tracking.token },
            });
            if (response.status === 401) {
                applyBadge("disconnected");
                status.textContent = `Phiên tiện ích đã hết hạn hoặc bị thu hồi. Hãy kết nối lại từ ${childPortal}.`;
                return;
            }
            if (response.ok) {
                const notices = await response.json();
                renderNotices(notices);
            }
        } catch {
            // Keep connected status summary if notices fetch fails momentarily.
        }
    }

    await renderPopup();
})();
