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

    function isAllowedBridgePage() {
        if (location.protocol === "https:") return true;
        const host = String(location.hostname || "").replace(/^\[|\]$/g, "").toLowerCase();
        return host === "localhost" || host === "127.0.0.1" || host === "::1";
    }

    window.addEventListener("mmt-web-connect", async event => {
        if (document.documentElement.dataset.mmtDashboard !== "child") return;
        if (!isAllowedBridgePage()) {
            if (document.documentElement.dataset.mmtWebTracking !== "connected") {
                document.documentElement.dataset.mmtWebTracking = "rejected";
            }
            return;
        }
        if (!chrome?.runtime?.id) {
            if (!document.documentElement.dataset.mmtWebTracking) {
                document.documentElement.dataset.mmtWebTracking = "stale";
            }
            return;
        }
        try {
            const { token, protocol, expires_in } = event.detail || {};
            const response = await chrome.runtime.sendMessage({
                type: "connect",
                origin: location.origin,
                token, protocol, expires_in
            });
            if (response?.connected === true) {
                delete document.documentElement.dataset.mmtWebTrackingReason;
                delete document.documentElement.dataset.mmtWebTrackingTrustedOrigin;
                document.documentElement.dataset.mmtWebTracking = "connected";
            } else if (document.documentElement.dataset.mmtWebTracking !== "connected") {
                if (typeof response?.reason === "string" && response.reason) {
                    document.documentElement.dataset.mmtWebTrackingReason = response.reason;
                }
                if (typeof response?.trusted_origin === "string" && response.trusted_origin) {
                    document.documentElement.dataset.mmtWebTrackingTrustedOrigin = response.trusted_origin;
                }
                document.documentElement.dataset.mmtWebTracking = "rejected";
            }
        } catch (error) {
            if (document.documentElement.dataset.mmtWebTracking !== "connected") {
                document.documentElement.dataset.mmtWebTracking = isContextInvalidated(error) ? "stale" : "error";
            }
        }
    });
})();
