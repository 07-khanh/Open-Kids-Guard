/**
 * Silent one-shot liveness probe for the browser-extension bridge.
 * Never mints credentials and never claims whether an unresponding bridge is
 * uninstalled, disabled, or merely awaiting page reload.
 */
export async function probeExtensionBridge({
    doc = document,
    win = window,
    pingTimeoutMs = 300,
    pollIntervalMs = 25,
} = {}) {
    const dataset = doc.documentElement.dataset;
    delete dataset.mmtWebBridge;
    win.dispatchEvent(new CustomEvent('mmt-web-ping'));
    const deadline = Date.now() + pingTimeoutMs;
    while (Date.now() < deadline) {
        if (dataset.mmtWebBridge === 'ready') return 'ready';
        if (dataset.mmtWebBridge === 'stale') return 'stale';
        await new Promise(resolve => setTimeout(resolve, pollIntervalMs));
    }
    return dataset.mmtWebBridge === 'stale' ? 'stale' : 'unconfirmed';
}

/**
 * Verified browser-extension handoff from the child dashboard.
 * Probes bridge liveness before minting a scoped extension credential so a stale
 * or missing content script never revokes an active credential or silently claims success.
 */
export async function connectExtensionBridge({
    api,
    doc = document,
    win = window,
    setStatus,
    pingTimeoutMs = 400,
    connectTimeoutMs = 2000,
    pollIntervalMs = 25,
}) {
    const dataset = doc.documentElement.dataset;
    delete dataset.mmtWebBridge;
    delete dataset.mmtWebTracking;
    delete dataset.mmtWebTrackingReason;
    delete dataset.mmtWebTrackingTrustedOrigin;

    win.dispatchEvent(new CustomEvent('mmt-web-ping'));
    const pingDeadline = Date.now() + pingTimeoutMs;
    while (Date.now() < pingDeadline) {
        if (dataset.mmtWebBridge === 'ready') break;
        await new Promise(resolve => setTimeout(resolve, pollIntervalMs));
    }

    if (dataset.mmtWebBridge !== 'ready') {
        const stale = dataset.mmtWebBridge === 'stale';
        const message = stale
            ? 'Tiện ích trình duyệt vừa được bật lại hoặc tải lại khi trang này đang mở. Hãy tải lại trang (F5 / Ctrl+R), đăng nhập lại rồi nhấn "Tiện ích". Việc lọc trang web trên máy tính vẫn đang hoạt động bình thường.'
            : 'Chưa nhận được phản hồi từ tiện ích trình duyệt. Hãy kiểm tra tiện ích OpenGuard Kids đã bật trên Chrome/Edge, sau đó tải lại trang (F5 / Ctrl+R) và thử kết nối lại. Việc lọc trang web trên máy tính vẫn đang hoạt động bình thường.';
        setStatus(message, 'error');
        return {connected: false, reason: stale ? 'stale_bridge' : 'no_bridge'};
    }

    const result = await api.call('auth/extension-credential', {});
    win.dispatchEvent(new CustomEvent('mmt-web-connect', {
        detail: {
            token: result.extension_token,
            protocol: 'v1',
            expires_in: result.expires_in,
        },
    }));
    setStatus('Đang kết nối tiện ích trình duyệt…', 'info');

    const connectDeadline = Date.now() + connectTimeoutMs;
    while (Date.now() < connectDeadline) {
        if (dataset.mmtWebTracking === 'connected') {
            setStatus('Đã kết nối tiện ích trình duyệt thành công.', 'success');
            return {connected: true, reason: 'connected'};
        }
        if (dataset.mmtWebTracking === 'rejected') {
            const rejectReason = dataset.mmtWebTrackingReason || 'rejected';
            const pinnedOrigin = dataset.mmtWebTrackingTrustedOrigin || '';
            let rejectMsg = 'Tiện ích trình duyệt từ chối kết nối (kiểm tra địa chỉ trang hoặc phiên đăng nhập). Hãy tải lại trang và thử lại.';
            if (rejectReason === 'origin_mismatch') {
                const originHint = pinnedOrigin ? ` (${pinnedOrigin})` : '';
                rejectMsg = `Tiện ích trình duyệt đang gắn với địa chỉ máy chủ cũ${originHint}. Hãy mở biểu tượng tiện ích OpenGuard Kids trên thanh công cụ trình duyệt, chọn "Đổi địa chỉ máy chủ đã lưu", rồi nhấn "Tiện ích" lại.`;
            } else if (rejectReason === 'network_or_tls_error') {
                rejectMsg = 'Tiện ích trình duyệt không thể kết nối HTTPS tới máy chủ gia đình (thường do Windows chưa tin cậy chứng chỉ HTTPS gia đình). Hãy hoàn tất bước tin cậy chứng chỉ trong Trợ lý OpenGuard Kids, đóng và mở lại trình duyệt rồi thử lại.';
            } else if (rejectReason === 'auth_rejected') {
                rejectMsg = 'Phiên đăng nhập Góc của con không còn hợp lệ hoặc mã PIN vừa thay đổi. Hãy đăng nhập lại bằng mã PIN thiết bị rồi nhấn "Tiện ích".';
            }
            setStatus(rejectMsg, 'error');
            const out = {connected: false, reason: rejectReason};
            if (pinnedOrigin) out.trustedOrigin = pinnedOrigin;
            return out;
        }
        await new Promise(resolve => setTimeout(resolve, pollIntervalMs));
    }

    const state = dataset.mmtWebTracking;
    const stale = state === 'stale';
    const message = stale
        ? 'Kết nối tới tiện ích trình duyệt bị gián đoạn. Hãy tải lại trang (F5 / Ctrl+R), đăng nhập lại rồi nhấn "Tiện ích".'
        : 'Hết thời gian chờ tiện ích trình duyệt phản hồi. Hãy kiểm tra tiện ích đã bật trên Chrome/Edge hoặc tải lại trang (F5 / Ctrl+R) rồi thử lại.';
    setStatus(message, 'error');
    return {connected: false, reason: stale ? 'stale_bridge' : 'timeout'};
}
