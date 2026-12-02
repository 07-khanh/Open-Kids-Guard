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

    win.dispatchEvent(new CustomEvent('mmt-web-ping'));
    const pingDeadline = Date.now() + pingTimeoutMs;
    while (Date.now() < pingDeadline) {
        if (dataset.mmtWebBridge === 'ready') break;
        await new Promise(resolve => setTimeout(resolve, pollIntervalMs));
    }

    if (dataset.mmtWebBridge !== 'ready') {
        const stale = dataset.mmtWebBridge === 'stale';
        const message = stale
            ? 'The browser extension was disabled, re-enabled, or reloaded while this tab was open, so its page bridge is stale. Reload this page (F5 / Ctrl+R), sign in again, and click Connect. Agent DNS enforcement remains active independently.'
            : 'No response from the browser extension in this tab. Confirm it is installed and enabled in Edge/Chrome. If you just enabled or reloaded it while this tab was open, reload this page (F5 / Ctrl+R), sign in again, and click Connect. Agent DNS enforcement remains active independently.';
        setStatus(message, 'error');
        return {connected: false, reason: stale ? 'stale_bridge' : 'no_bridge'};
    }

    const result = await api.call('auth/extension-credential', {});
    win.dispatchEvent(new CustomEvent('mmt-web-connect', {
        detail: {token: result.extension_token, protocol: 'v1'},
    }));
    setStatus('Connecting to browser extension…', 'info');

    const connectDeadline = Date.now() + connectTimeoutMs;
    while (Date.now() < connectDeadline) {
        if (dataset.mmtWebTracking === 'connected') {
            setStatus('Browser extension connected. Open its toolbar icon to confirm policy version and cached-page protection.', 'success');
            return {connected: true, reason: 'connected'};
        }
        if (dataset.mmtWebTracking === 'rejected') {
            setStatus('The browser extension rejected the connection (origin, path, token, or server check failed). Confirm this page is loaded over HTTPS /child/ and try again.', 'error');
            return {connected: false, reason: 'rejected'};
        }
        await new Promise(resolve => setTimeout(resolve, pollIntervalMs));
    }

    const state = dataset.mmtWebTracking;
    const stale = state === 'stale';
    const message = stale
        ? 'The browser extension bridge became stale during connection. Reload this page (F5 / Ctrl+R), sign in again, and click Connect. Agent DNS enforcement remains active independently.'
        : 'Timed out waiting for the browser extension to confirm connection. Confirm it is enabled in Edge/Chrome, or reload this page (F5 / Ctrl+R), sign in again, and click Connect. Agent DNS enforcement remains active independently.';
    setStatus(message, 'error');
    return {connected: false, reason: stale ? 'stale_bridge' : 'timeout'};
}
