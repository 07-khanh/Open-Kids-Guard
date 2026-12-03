(async () => {
    const badge = document.querySelector("#badge");
    const status = document.querySelector("#status");
    const detail = document.querySelector("#detail");
    const reconnect = document.querySelector("#reconnect");
    const noticesEl = document.querySelector("#notices");

    const info = await chrome.runtime.sendMessage({ type: "get-status" }).catch(() => null);
    const state = info?.state || "disconnected";
    badge.className = "badge " + state;

    const labels = {
        connected: "Đã kết nối · Chặn trang đã lưu đệm ĐANG BẬT",
        offline_cached: "Ngoại tuyến · Dùng chính sách đã đồng bộ",
        awaiting_policy: "Đã kết nối · Chờ chính sách",
        expired: "Hết hạn · Đã tạm ngưng chặn trang đã lưu đệm",
        disconnected: "Chưa kết nối · Chặn trang đã lưu đệm KHÔNG HOẠT ĐỘNG",
    };
    badge.textContent = labels[state] || labels.disconnected;

    if (info?.last_origin && (state === "disconnected" || state === "expired")) {
        reconnect.href = new URL("/child/", info.last_origin).href;
        reconnect.hidden = false;
    }

    if (state === "disconnected") {
        if (info?.reason === "browser_restarted") {
            status.textContent = "Trình duyệt vừa khởi động lại nên phiên 12 giờ của tiện ích đã được xóa. Chặn trang đã lưu đệm hiện KHÔNG hoạt động.";
            detail.textContent = "Để bật lại: mở trang Góc Của Con (/child/) qua HTTPS và đăng nhập lại bằng mã PIN thiết bị. Bộ lọc DNS của OGK-Agent trên Windows vẫn tiếp tục chặn độc lập các truy vấn tên miền mới.";
        } else if (info?.reason === "revoked_or_expired_token") {
            status.textContent = "Phiên tiện ích đã hết hạn hoặc bị thu hồi (đổi PIN, ghép nối lại hoặc gỡ thiết bị). Chặn trang đã lưu đệm đã tắt.";
            detail.textContent = "Mở trang Góc Của Con (/child/) và nhập mã PIN thiết bị để kết nối lại nếu thiết bị vẫn đang hoạt động. Lọc DNS của OGK-Agent hoạt động độc lập với tiện ích.";
        } else {
            status.textContent = "Tiện ích chưa được kết nối với Góc Của Con. Chặn trang đã lưu đệm hiện KHÔNG hoạt động.";
            detail.textContent = "Mở trang Góc Của Con (/child/) bằng HTTPS và đăng nhập mã PIN thiết bị để bật bảo vệ trang đã lưu đệm. Bộ lọc DNS của OGK-Agent vẫn hoạt động độc lập cho truy vấn mới.";
        }
        return;
    }

    if (state === "expired") {
        status.textContent = `Chính sách v${info.policy_version ?? "?"} đã hết hạn (${info.expires_at || "không rõ"}). Tiện ích đã tự động tạm ngưng chặn (fail-open).`;
        detail.textContent = "Kết nối lại mạng gia đình và làm mới phiên để nhận chính sách mới có chữ ký. Khi hết hạn quá 7 ngày, cả OGK-Agent và tiện ích đều tạm ngưng hạn chế và giữ nguyên điểm đến khẩn cấp.";
        return;
    }

    if (state === "offline_cached") {
        status.textContent = `Không liên lạc được với máy chủ. Đang dùng bản sao chính sách v${info.policy_version ?? "?"} trong phiên trình duyệt này (hết hạn ${info.expires_at || "không rõ"}).`;
        detail.textContent = "Lưu ý: thay đổi quy tắc hoặc thu hồi mã truy cập trên máy chủ chỉ có hiệu lực sau khi kết nối mạng trở lại. Bộ lọc DNS của OGK-Agent vẫn chạy độc lập.";
        return;
    }

    if (state === "awaiting_policy") {
        status.textContent = `Thiết bị ${info.device_id || "—"} đã kết nối nhưng chưa có chính sách được phát hành.`;
        detail.textContent = "Phụ huynh hãy phát hành chính sách phiên bản 1 trong bảng điều khiển để bật chặn trang đã lưu đệm.";
        return;
    }

    const { tracking } = await chrome.storage.session.get("tracking");
    status.textContent = `Thiết bị ${info.device_id || "—"} · Chính sách v${info.policy_version ?? "?"} · Hết hạn ${info.expires_at || "—"}.`;
    detail.textContent = "Chặn trang đã lưu đệm (disk/memory cache, Back/Forward, tab đang mở) đang hoạt động đồng bộ với bộ lọc DNS độc lập của OGK-Agent. Các điểm đến khẩn cấp (tongdai111.vn, cổng trường học) luôn được giữ mở.";

    if (tracking?.protocol !== "v1") return;
    try {
        const response = await fetch(tracking.origin + "/api/v1/extension/notices", {
            credentials: "omit",
            redirect: "error",
            headers: { Authorization: "Bearer " + tracking.token },
        });
        if (response.status === 401) {
            badge.className = "badge disconnected";
            badge.textContent = labels.disconnected;
            status.textContent = "Phiên tiện ích đã hết hạn hoặc bị thu hồi. Hãy kết nối lại từ Góc Của Con.";
            return;
        }
        if (response.ok) {
            const notices = await response.json();
            noticesEl.textContent = JSON.stringify(notices, null, 2);
            noticesEl.hidden = false;
        }
    } catch {
        // Keep connected status summary if notices fetch fails momentarily.
    }
})();
