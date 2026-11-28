const adultContent = /(?<![\p{L}\p{N}])(?:phim\s*(?:18\+|người lớn|cấp 3)|video\s*khiêu dâm|sex videos?|porn(?:ographic)? videos?|hardcore porn)(?![\p{L}\p{N}])/iu;
const educationalContext = /giáo dục giới tính|phòng chống|tác hại(?: của)?|sex education|prevention of|harms of/iu;
const pageHost = location.hostname.replace(/\.$/, "");
const publicHostname = pageHost.includes(".") && !/^[\d.]+$|\.(?:local|localhost|internal|lan|home\.arpa)$/i.test(pageHost);
const youtube = pageHost === "youtube.com" || pageHost.endsWith(".youtube.com");
let reportedPage;
let warningPending = false;

function visibleHeadings(selector) {
    return Array.from(document.querySelectorAll(selector)).slice(0, 3)
        .filter(heading => heading.getClientRects().length && getComputedStyle(heading).visibility === "visible")
        .map(heading => heading.innerText.slice(0, 512));
}

setInterval(async () => {
    if (document.hidden) return;
    chrome.runtime.sendMessage({ type: "pulse" }).catch(() => {});
    if (!publicHostname || warningPending) return;

    const url = new URL(location.href);
    let pageKey = url.pathname;
    if (youtube) {
        if (url.pathname === "/watch" && url.searchParams.get("v")) pageKey += "?" + url.searchParams.get("v");
        else if (!/^\/(?:shorts|live)\/[^/]+\/?$/.test(url.pathname)) return;
    }
    if (reportedPage === pageKey) return;

    const headings = visibleHeadings(youtube
        ? "ytd-watch-metadata h1, ytd-reel-video-renderer[is-active] h2"
        : "main h1, article h1");
    const metadata = Array.from(document.head?.querySelectorAll(
        'meta[name="description"], meta[property="og:description"], meta[property="og:title"]'
    ) || []).slice(0, 3).map(tag => tag.content.slice(0, 1024));
    const title = document.title.slice(0, 512);
    // Prefer on-page video titles on YouTube, where page metadata can lag behind navigation.
    const text = youtube && headings.length ? headings : [title, ...headings, ...metadata];
    if (!text.some(value => {
        const normalized = value.normalize("NFC").replace(/\s+/g, " ");
        return adultContent.test(normalized) && !educationalContext.test(normalized);
    })) return;

    warningPending = true;
    try {
        const result = await chrome.runtime.sendMessage({ type: "suspected-adult-content" });
        if (result?.handled === true) reportedPage = pageKey;
    } catch {
        // A later pulse can retry when the extension or tracking session reconnects.
    } finally {
        warningPending = false;
    }
}, 4000);
