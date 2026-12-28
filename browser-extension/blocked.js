const design = globalThis.OGKDesign || {};
const brandName = design.terminology?.brand?.productName || "OpenGuard Kids";
const childPortal = design.terminology?.brand?.childPortal || "Góc của con";
const blockTerms = design.terminology?.blocking || {};

const reasons = {
    adult: [
        blockTerms.ageInappropriate || "Nội dung không phù hợp lứa tuổi",
        "Trang web này nằm trong danh sách nội dung không phù hợp với lứa tuổi.",
        null,
        { label: "Đã chặn", cls: "ogk-badge-danger" },
    ],
    blocked: [
        blockTerms.domainBlocked || "Trang web đang bị chặn",
        "Bố mẹ đang chặn truy cập vào trang web này.",
        null,
        { label: "Đã chặn", cls: "ogk-badge-danger" },
    ],
    ask: [
        blockTerms.askRequired || "Trang này cần xin phép",
        "Con có thể gửi yêu cầu để bố mẹ xem và mở quyền truy cập.",
        "Gửi yêu cầu xin phép",
        { label: "Cần xin phép", cls: "ogk-badge-warning" },
    ],
    expired: [
        blockTerms.siteQuotaExhausted || "Trang web đã hết thời gian hôm nay",
        "Con đã dùng hết thời gian cho phép của trang web này hôm nay.",
        "Xin thêm thời gian",
        { label: "Hết thời gian", cls: "ogk-badge-warning" },
    ],
    daily: [
        blockTerms.quotaExhausted || "Đã hết thời gian sử dụng hôm nay",
        "Con đã dùng hết thời gian máy tính trong ngày. Con có thể xin thêm giờ từ bố mẹ.",
        "Xin thêm thời gian",
        { label: "Hết thời gian", cls: "ogk-badge-warning" },
    ],
    curfew: [
        blockTerms.curfewActive || "Đang ngoài khung giờ cho phép",
        "Hiện chưa đến khung giờ dùng máy. Con có thể quay lại khi đến giờ cho phép.",
        null,
        { label: "Ngoài khung giờ", cls: "ogk-badge-primary" },
    ],
};

const params = new URLSearchParams(location.search);
const kind = Object.hasOwn(reasons, params.get("kind")) ? params.get("kind") : "blocked";
const hostValue = params.get("host")?.toLowerCase().replace(/\.$/, "") || "";
const host = /^[a-z0-9.-]{1,253}$/.test(hostValue) ? hostValue : "";
const [heading, explanation, action, badgeInfo] = reasons[kind];

document.title = `${brandName} · ${heading}`;
document.getElementById("heading").textContent = heading;
document.getElementById("explanation").textContent = explanation;

const badgeEl = document.getElementById("kind-badge");
if (badgeEl && badgeInfo) {
    badgeEl.textContent = badgeInfo.label;
    badgeEl.className = `ogk-badge ${badgeInfo.cls}`;
}

if (host) {
    const domain = document.getElementById("domain");
    domain.textContent = host;
    domain.hidden = false;
}

let dashboard;
let isV1 = false;
document.getElementById("back").addEventListener("click", () => {
    if (isV1) {
        location.replace(dashboard || "about:blank");
        return;
    }
    if (history.length > 1) history.back();
    else location.replace(dashboard || "about:blank");
});

chrome.runtime.sendMessage({ type: "blocked-page", kind, host }).then(context => {
    if (!context?.origin) return;
    isV1 = context.protocol === "v1";
    const dashboardUrl = new URL("/child/", context.origin);
    if (isV1 && context.device_id) {
        dashboardUrl.searchParams.set("device_id", context.device_id);
    }
    dashboard = dashboardUrl.href;
    if (context.reason) {
        document.getElementById("explanation").textContent = context.reason;
    }
    const meta = document.getElementById("meta");
    if (meta && isV1) {
        const parts = [];
        if (context.author) {
            parts.push(`${blockTerms.ruleAuthorLabel || "Người đặt quy tắc"}: ${context.author}`);
        }
        if (context.still_blocked === false) {
            parts.push("Quy tắc mới đã cho phép trang web này — con có thể thử mở lại.");
        }
        if (parts.length) {
            meta.textContent = parts.join(" · ");
            meta.hidden = false;
        }
    }
    if (context.used_seconds != null && ["expired", "daily"].includes(kind)) {
        const used = document.getElementById("used");
        const totalSec = Math.max(0, Math.round(Number(context.used_seconds) || 0));
        const hours = Math.floor(totalSec / 3600);
        const minutes = Math.floor((totalSec % 3600) / 60);
        const seconds = totalSec % 60;
        const label = hours > 0
            ? (minutes > 0 ? `${hours} giờ ${minutes} phút` : `${hours} giờ`)
            : (minutes > 0 ? `${minutes} phút${seconds ? ` ${seconds} giây` : ""}` : `${seconds} giây`);
        used.textContent = `Đã dùng ${label} hôm nay.`;
        used.hidden = false;
    }
    if (isV1 && host) {
        const request = document.getElementById("request");
        const url = new URL(dashboard);
        url.searchParams.set("web_request", kind);
        url.searchParams.set("host", host);
        request.href = url.href;
        request.textContent = action || `Mở ${childPortal} để gửi yêu cầu`;
        request.hidden = false;
    }
    if (isV1) {
        // Keep v1 extension enforcement pulse fresh while blocked.html is visible
        // (content script pulse.js only runs on http/https pages).
        const sendBlockedPulse = () => {
            if (!document.hidden) chrome.runtime.sendMessage({ type: "pulse" }).catch(() => {});
        };
        sendBlockedPulse();
        setInterval(sendBlockedPulse, 4000);
    } else if (action && (kind === "daily" || host)) {
        const request = document.getElementById("request");
        const url = new URL(dashboard);
        url.searchParams.set("web_request", kind);
        if (kind !== "daily") url.searchParams.set("host", host);
        request.href = url.href;
        request.textContent = action;
        request.hidden = false;
    }
}).catch(() => {});
