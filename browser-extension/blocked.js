const reasons = {
    adult: ["Trang 18+ đã bị chặn", "Tên miền này thuộc bộ lọc 18+ của MMT."],
    blocked: ["Trang web đang bị chặn", "Phụ huynh đã chặn tên miền này."],
    ask: ["Trang này cần xin phép", "Gửi yêu cầu để phụ huynh xem và quyết định.", "Xin phép"],
    expired: ["Trang web đã hết giờ", "Bạn có thể xin thêm thời gian cho trang này.", "Xin thêm giờ"],
    daily: ["Đã hết giờ sử dụng hôm nay", "Bạn có thể xin thêm thời gian dùng máy.", "Xin thêm giờ"],
    curfew: ["Đang trong giờ giới nghiêm", "Bạn có thể mở lại trang khi giờ giới nghiêm kết thúc."]
};
const params = new URLSearchParams(location.search);
const kind = Object.hasOwn(reasons, params.get("kind")) ? params.get("kind") : "blocked";
const hostValue = params.get("host")?.toLowerCase().replace(/\.$/, "") || "";
const host = /^[a-z0-9.-]{1,253}$/.test(hostValue) ? hostValue : "";
const versionParam = params.get("v");
const [heading, explanation, action] = reasons[kind];
document.title = "OGK-Agent · " + heading;
document.getElementById("heading").textContent = heading;
document.getElementById("explanation").textContent = explanation;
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
    dashboard = new URL("/child/", context.origin).href;
    if (context.reason) {
        document.getElementById("explanation").textContent = context.reason;
    }
    const meta = document.getElementById("meta");
    if (meta && isV1) {
        const versionText = context.policy_version ?? versionParam;
        const parts = [];
        if (context.author) parts.push("Người đặt quy tắc: " + context.author);
        if (versionText) parts.push("Chính sách v" + versionText);
        if (context.still_blocked === false) {
            parts.push("Quy tắc mới đã cho phép tên miền này — bạn có thể mở lại.");
        }
        if (parts.length) {
            meta.textContent = parts.join(" · ");
            meta.hidden = false;
        }
    }
    if (context.used_seconds != null && ["expired", "daily"].includes(kind)) {
        const used = document.getElementById("used");
        const minutes = Math.floor(context.used_seconds / 60);
        const seconds = context.used_seconds % 60;
        used.textContent = `Đã dùng ${minutes} phút${seconds ? " " + seconds + " giây" : ""}.`;
        used.hidden = false;
    }
    if (isV1 && host) {
        const request = document.getElementById("request");
        const url = new URL(dashboard);
        url.searchParams.set("web_request", kind);
        url.searchParams.set("host", host);
        request.href = url.href;
        request.textContent = action || "Mở Góc Của Con / Xin phép";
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
