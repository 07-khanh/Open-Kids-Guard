/**
 * Normalize a user-typed domain or URL into a canonical lowercase hostname.
 * Returns empty string when invalid or an IP literal.
 */
export function normalizeDomainInput(raw) {
    let val = String(raw || '').trim().toLowerCase();
    if (!val) return '';
    val = val.replace(/^https?:\/\//, '');
    val = val.split(/[/?#]/)[0] || '';
    val = val.split(':')[0] || '';
    val = val.replace(/\.+$/, '');
    if (!val || val.length > 253) return '';
    if (/^\d{1,3}(\.\d{1,3}){3}$/.test(val)) return '';
    const labels = val.split('.');
    if (labels.length < 2) return '';
    if (!labels.every(lbl => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(lbl))) return '';
    return val;
}

const PROCESS_NAME_RE = /^[A-Za-z0-9_][A-Za-z0-9_. +()-]{0,122}\.exe$/i;

/**
 * Detect stale-session / CSRF failures across both typed APIError and plain Error objects
 * so this module stays compatible with any v1-api.js export surface.
 */
function isStaleSession(error) {
    if (error?.kind === 'session' || error?.kind === 'csrf') return true;
    if (error?.status === 401) return true;
    if (error?.status === 403 && /(csrf|session required|child session)/i.test(String(error?.detail || error?.message || ''))) {
        return true;
    }
    const msg = String(error?.message || '');
    return /^401\b/.test(msg) || (/^403\b/.test(msg) && /(csrf|session required|child session)/i.test(msg));
}

/**
 * Single-attempt child request submission with explicit inline + status feedback.
 * Never retries POST automatically (to prevent duplicate requests if delivery is uncertain).
 */
export async function submitChildRequest({
    api,
    childId,
    form,
    reasonInput,
    submitButton,
    feedbackEl,
    reauthButton,
    setStatus,
    refresh,
    requestContext = null,
    onSubmitted = null,
}) {
    if (submitButton?.disabled) {
        return {submitted: false, refreshed: false, staleSession: false, busy: true};
    }
    const setFeedback = (text, state = 'info', {showReauth = false} = {}) => {
        if (feedbackEl) {
            feedbackEl.textContent = text;
            feedbackEl.setAttribute('data-state', state);
        }
        if (reauthButton) {
            reauthButton.hidden = !showReauth;
        }
        if (setStatus) {
            setStatus(text, state);
        }
    };

    const rawDomain = String(requestContext?.domain || '').trim();
    const domain = rawDomain ? normalizeDomainInput(rawDomain) : '';
    const rawProcess = String(requestContext?.processName || requestContext?.process_name || '').trim();
    const processName = rawProcess && PROCESS_NAME_RE.test(rawProcess) ? rawProcess : '';
    const appDisplayName = String(requestContext?.displayName || '').trim();
    const blockKind = String(requestContext?.blockKind || requestContext?.kind || '').trim();
    const targetType = requestContext?.targetType || (domain ? 'domain' : (processName ? 'app' : null));

    if (rawDomain && !domain) {
        setFeedback('Tên miền trang web chưa hợp lệ (ví dụ: wikipedia.org).', 'error');
        return {submitted: false, refreshed: false, staleSession: false};
    }

    let reason = (reasonInput?.value ?? '').trim();
    if (!reason && domain) {
        reason = ['expired', 'daily'].includes(blockKind)
            ? `Xin thêm thời gian cho trang ${domain}`
            : `Báo chặn nhầm trang ${domain}`;
    } else if (!reason && processName) {
        reason = `Báo chặn nhầm ứng dụng ${appDisplayName || processName}`;
    }
    if (!reason) {
        setFeedback('Hãy nhập lời nhắn trước khi gửi nhé.', 'error');
        return {submitted: false, refreshed: false, staleSession: false};
    }
    if (!childId) {
        setFeedback('Phiên đăng nhập đã hết hạn. Chưa có yêu cầu nào được gửi — hãy đăng nhập lại rồi gửi.', 'error', {showReauth: true});
        return {submitted: false, refreshed: false, staleSession: true};
    }

    if (submitButton) submitButton.disabled = true;
    setFeedback('Đang gửi yêu cầu đến bố mẹ…', 'info', {showReauth: false});
    const payload = {reason};
    if (domain) {
        payload.target_type = 'domain';
        payload.domain = domain;
    } else if (processName) {
        payload.target_type = 'app';
        payload.process_name = processName;
    } else if (targetType === 'time' || targetType === 'unlock') {
        payload.target_type = targetType;
    }
    if (blockKind && ['blocked', 'adult', 'ask', 'expired', 'daily', 'curfew'].includes(blockKind)) {
        payload.block_kind = blockKind;
    }
    let record;
    try {
        record = await api.call(`children/${encodeURIComponent(childId)}/requests`, payload);
    } catch (error) {
        const stale = isStaleSession(error);
        const detail = error?.message || 'Không thể gửi yêu cầu.';
        const guidance = stale
            ? `${detail} Nội dung con viết vẫn được giữ bên dưới — hãy bấm "Đăng nhập lại" rồi gửi lại một lần.`
            : detail;
        setFeedback(guidance, 'error', {showReauth: stale});
        if (submitButton) submitButton.disabled = false;
        return {submitted: false, refreshed: false, staleSession: stale, error};
    }

    // Request is committed on the server: clear the form before refreshing history so
    // a refresh failure never looks like the request failed to submit.
    try { form?.reset?.(); } catch {}
    if (reasonInput) reasonInput.value = '';
    try { onSubmitted?.(); } catch {}
    try {
        await refresh();
        setFeedback('Đã gửi yêu cầu đến bố mẹ và lưu vào lịch sử bên dưới.', 'success', {showReauth: false});
        return {submitted: true, refreshed: true, staleSession: false, record};
    } catch (refreshError) {
        const stale = isStaleSession(refreshError);
        const msg = `Yêu cầu ĐÃ được lưu cho bố mẹ, nhưng chưa tải lại được danh sách (${refreshError?.message || 'lỗi tải lại'}). Hãy bấm "Làm mới" thay vì gửi lại để tránh gửi trùng.`;
        setFeedback(msg, 'error', {showReauth: stale});
        return {submitted: true, refreshed: false, staleSession: stale, record, error: refreshError};
    } finally {
        if (submitButton) submitButton.disabled = false;
    }
}
