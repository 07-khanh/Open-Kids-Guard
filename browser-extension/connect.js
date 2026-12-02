// Run only on the child dashboard. The page performs its own authenticated token refresh.
(() => {
    if (globalThis.__mmtConnectBridgeInstalled) return;
    globalThis.__mmtConnectBridgeInstalled = true;

    function isContextInvalidated(error) {
        if (!chrome?.runtime?.id) return true;
        return /extension context invalidated/i.test(String(error?.message || error || ""));
    }

    window.addEventListener("mmt-web-ping", async () => {
        if (document.documentElement.dataset.mmtDashboard !== "child") return;
        if (!chrome?.runtime?.id) {
            if (!document.documentElement.dataset.mmtWebBridge) {
                document.documentElement.dataset.mmtWebBridge = "stale";
            }
            return;
        }
        try {
            const response = await chrome.runtime.sendMessage({ type: "ping" });
            if (response?.alive) {
                document.documentElement.dataset.mmtWebBridge = "ready";
            } else if (!document.documentElement.dataset.mmtWebBridge) {
                document.documentElement.dataset.mmtWebBridge = "stale";
            }
        } catch (error) {
            if (isContextInvalidated(error)) {
                if (!document.documentElement.dataset.mmtWebBridge) {
                    document.documentElement.dataset.mmtWebBridge = "stale";
                }
            }
        }
    });

    window.addEventListener("mmt-web-connect", async event => {
        if (document.documentElement.dataset.mmtDashboard !== "child") return;
        if (!chrome?.runtime?.id) {
            if (!document.documentElement.dataset.mmtWebTracking) {
                document.documentElement.dataset.mmtWebTracking = "stale";
            }
            return;
        }
        try {
            const { token, protocol } = event.detail || {};
            const response = await chrome.runtime.sendMessage({
                type: "connect",
                origin: location.origin,
                token, protocol
            });
            if (response?.connected === true) {
                document.documentElement.dataset.mmtWebTracking = "connected";
            } else if (document.documentElement.dataset.mmtWebTracking !== "connected") {
                document.documentElement.dataset.mmtWebTracking = "rejected";
            }
        } catch (error) {
            if (document.documentElement.dataset.mmtWebTracking !== "connected") {
                document.documentElement.dataset.mmtWebTracking = isContextInvalidated(error) ? "stale" : "error";
            }
        }
    });
})();
