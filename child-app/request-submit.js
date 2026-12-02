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

    const reason = (reasonInput?.value ?? '').trim();
    if (!reason) {
        setFeedback('Enter your request reason before sending.', 'error');
        return {submitted: false, refreshed: false, staleSession: false};
    }
    if (!childId) {
        setFeedback('Your session is no longer active. Nothing was sent — sign in again to submit.', 'error', {showReauth: true});
        return {submitted: false, refreshed: false, staleSession: true};
    }

    if (submitButton) submitButton.disabled = true;
    setFeedback('Sending request…', 'info', {showReauth: false});
    let record;
    try {
        record = await api.call(`children/${encodeURIComponent(childId)}/requests`, {reason});
    } catch (error) {
        const stale = isStaleSession(error);
        const detail = error?.message || 'Request failed.';
        const guidance = stale
            ? `${detail} Your draft text is kept below — click "Sign in again" and then submit once.`
            : detail;
        setFeedback(guidance, 'error', {showReauth: stale});
        if (submitButton) submitButton.disabled = false;
        return {submitted: false, refreshed: false, staleSession: stale, error};
    }

    // Request is committed on the server: clear the form before refreshing history so
    // a refresh failure never looks like the request failed to submit.
    try { form?.reset?.(); } catch {}
    if (reasonInput) reasonInput.value = '';
    try {
        await refresh();
        setFeedback('Your request was saved for your parent and added to your history below.', 'success', {showReauth: false});
        return {submitted: true, refreshed: true, staleSession: false, record};
    } catch (refreshError) {
        const stale = isStaleSession(refreshError);
        const msg = `Your request WAS saved for your parent, but refreshing the history list failed (${refreshError?.message || 'refresh error'}). Click "Refresh my reports" instead of resending to avoid duplicates.`;
        setFeedback(msg, 'error', {showReauth: stale});
        return {submitted: true, refreshed: false, staleSession: stale, record, error: refreshError};
    } finally {
        if (submitButton) submitButton.disabled = false;
    }
}
