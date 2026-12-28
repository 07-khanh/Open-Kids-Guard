// Timing signal only. Never read titles, headings, metadata, URLs or page content.
(() => {
    let timerId = null;
    const stop = () => {
        if (timerId != null && typeof clearInterval === "function") {
            clearInterval(timerId);
        }
        timerId = null;
    };
    const isInvalidated = error => /extension context invalidated/i.test(String(error?.message || error || ""));

    timerId = setInterval(() => {
        if (document.hidden) return;
        const runtime = typeof chrome !== "undefined" ? chrome?.runtime : null;
        if (!runtime || typeof runtime.sendMessage !== "function" || ("id" in runtime && !runtime.id)) {
            stop();
            return;
        }
        try {
            const pending = runtime.sendMessage({ type: "pulse" });
            if (pending && typeof pending.catch === "function") {
                pending.catch(error => {
                    if (isInvalidated(error) || ("id" in runtime && !runtime.id)) {
                        stop();
                    }
                });
            }
        } catch (error) {
            if (isInvalidated(error) || ("id" in runtime && !runtime.id)) {
                stop();
            }
        }
    }, 4000);
})();
