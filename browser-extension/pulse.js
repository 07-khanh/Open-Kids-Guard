// Timing signal only. Never read titles, headings, metadata, URLs or page content.
setInterval(() => {
    if (document.hidden) return;
    chrome.runtime.sendMessage({ type: "pulse" }).catch(() => {});
}, 4000);
