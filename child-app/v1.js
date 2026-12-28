import {API, pages} from '/assets/v1-api.js';
import {transparencySignature} from '/assets/v1-reports.js';
import {submitChildRequest} from './request-submit.js';
import {connectExtensionBridge, probeExtensionBridge} from './extension-connect.js';
import {
    renderHomeHero,
    renderTodayScheduleCard,
    renderHomeRecentUpdates,
    renderMyUsage,
    renderMyRequestsHistory,
    renderMyRules,
} from './child-views.js';

const api = new API();
const statusText = document.querySelector('#status');
const authScreen = document.querySelector('#auth-screen');
const workspace = document.querySelector('#workspace');
const childNameBadge = document.querySelector('#child-name-badge');
const loginForm = document.querySelector('#login');
const loginSubmit = loginForm.querySelector('button[type="submit"], button:not([type="button"])');
const scriptWarning = document.querySelector('#script-warning');
const headerActions = document.querySelector('#child-header-actions');
const heroContainer = document.querySelector('#child-hero');
const scheduleContainer = document.querySelector('#child-today-schedule');
const updatesContainer = document.querySelector('#child-home-updates');
const usageContainer = document.querySelector('#child-usage-content');
const requestsHistoryContainer = document.querySelector('#reports');
const rulesContainer = document.querySelector('#child-rules-content');
const reqBadge = document.querySelector('#child-req-badge');
const requestForm = document.querySelector('#request');
const reasonInput = requestForm.elements.reason;
const requestSubmit = requestForm.querySelector('button[type="submit"], button:not([type="button"])');
const requestFeedback = document.querySelector('#request-feedback');
const requestContextChip = document.querySelector('#request-context-chip');
const requestContextTitle = document.querySelector('#request-context-title');
const requestContextDomain = document.querySelector('#request-context-domain');
const requestContextClear = document.querySelector('#request-context-clear');
const reauthButton = document.querySelector('#reauth');
const deviceReadyBar = document.querySelector('#device-id-ready-bar');
const deviceIdField = document.querySelector('#device-id-field');
const toggleDeviceIdBtn = document.querySelector('#toggle-device-id');
const extCard = document.querySelector('#child-ext-card');
const extTitle = document.querySelector('#child-ext-title');
const extDesc = document.querySelector('#child-ext-desc');
const extConnectBtn = document.querySelector('#child-ext-connect-btn');
const extGuideToggle = document.querySelector('#child-ext-guide-toggle');
const extGuideDrawer = document.querySelector('#child-ext-guide-drawer');
const extBrowserTabs = [...document.querySelectorAll('.child-browser-tab')];
const extStepsEdge = document.querySelector('#child-ext-steps-edge');
const extStepsChrome = document.querySelector('#child-ext-steps-chrome');

const SAVED_DEVICE_KEY = 'ogk_child_device_id';
const UUID_RE = /^[0-9a-fA-F-]{36}$/;

let child = null;
let currentDeviceId = '';
let generation = 0;
let polling = false;
let lastSig = '';
let statusTimer = null;
let extensionConnected = false;
let activeRequestContext = null;

function setRequestContext(ctx) {
    const domain = String(ctx?.domain || '').trim().toLowerCase().replace(/\.+$/, '');
    if (!domain || !/^[a-z0-9.-]{1,253}$/.test(domain)) {
        activeRequestContext = null;
        if (requestContextChip) requestContextChip.hidden = true;
        if (requestContextDomain) requestContextDomain.textContent = '';
        return;
    }
    const blockKind = String(ctx?.blockKind || ctx?.kind || '').trim();
    activeRequestContext = {
        targetType: 'domain',
        domain,
        blockKind: ['blocked', 'adult', 'ask', 'expired', 'daily', 'curfew'].includes(blockKind) ? blockKind : '',
    };
    if (requestContextTitle) {
        requestContextTitle.textContent = ['expired', 'daily'].includes(activeRequestContext.blockKind)
            ? 'Đang xin thêm thời gian cho trang web'
            : 'Trang web đang báo chặn nhầm / xin phép mở';
    }
    if (requestContextDomain) requestContextDomain.textContent = domain;
    if (requestContextChip) requestContextChip.hidden = false;
}

requestContextClear?.addEventListener('click', () => setRequestContext(null));

function syncDeviceIdVisibility({forceShow = false} = {}) {
    const val = String(loginForm.elements.device_id.value || '').trim();
    const valid = UUID_RE.test(val);
    const collapse = valid && !forceShow;
    if (deviceReadyBar) deviceReadyBar.hidden = !collapse;
    if (deviceIdField) deviceIdField.hidden = collapse;
    if (collapse) {
        loginForm.elements.pin?.focus?.();
    }
}

toggleDeviceIdBtn?.addEventListener('click', () => {
    syncDeviceIdVisibility({forceShow: true});
    loginForm.elements.device_id?.focus?.();
});

function selectGuideBrowser(browser) {
    extBrowserTabs.forEach(tab => {
        tab.setAttribute('aria-selected', tab.dataset.browser === browser ? 'true' : 'false');
    });
    if (extStepsEdge) extStepsEdge.hidden = browser !== 'edge';
    if (extStepsChrome) extStepsChrome.hidden = browser !== 'chrome';
}
extBrowserTabs.forEach(tab => {
    tab.addEventListener('click', () => selectGuideBrowser(tab.dataset.browser || 'edge'));
});

extGuideToggle?.addEventListener('click', () => {
    if (!extGuideDrawer) return;
    const willOpen = extGuideDrawer.hidden;
    extGuideDrawer.hidden = !willOpen;
    extGuideToggle.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
    extGuideToggle.textContent = willOpen ? 'Ẩn hướng dẫn' : 'Hướng dẫn cài đặt';
});

async function refreshExtensionBanner() {
    if (!extCard || !child) return;
    if (extensionConnected) {
        extCard.hidden = true;
        return;
    }
    const probe = await probeExtensionBridge();
    if (!child || extensionConnected) return;
    extCard.hidden = false;
    if (probe === 'ready') {
        if (extTitle) extTitle.textContent = 'Tiện ích trình duyệt sẵn sàng kết nối';
        if (extDesc) extDesc.textContent = 'Nhấn "Kết nối tiện ích" để đồng bộ quy tắc bảo vệ trình duyệt cho phiên này. Bảo vệ ở mức máy tính (Agent) hoạt động tách biệt với tiện ích — xem trạng thái máy tính ở thẻ phía trên.';
        if (extConnectBtn) extConnectBtn.textContent = 'Kết nối tiện ích';
    } else if (probe === 'stale') {
        if (extTitle) extTitle.textContent = 'Tiện ích trình duyệt vừa tải lại — cần làm mới trang';
        if (extDesc) extDesc.textContent = 'Hãy nhấn F5 (hoặc Ctrl+R) tải lại trang, đăng nhập lại rồi nhấn "Kết nối tiện ích". Bảo vệ ở mức máy tính (Agent) hoạt động tách biệt với tiện ích — xem trạng thái máy tính ở thẻ phía trên.';
        if (extConnectBtn) extConnectBtn.textContent = 'Thử kết nối lại';
    } else {
        if (extTitle) extTitle.textContent = 'Tiện ích trình duyệt chưa kết nối với trang này';
        if (extDesc) extDesc.textContent = 'Chưa xác định được tiện ích chưa cài hay đang tắt. Bảo vệ ở mức máy tính (Agent) chạy tách biệt với tiện ích — hãy xem trạng thái máy tính ở thẻ phía trên hoặc xem hướng dẫn cài đặt Chrome/Edge.';
        if (extConnectBtn) extConnectBtn.textContent = 'Thử kết nối tiện ích';
    }
}

const setStatus = (text, state = 'info') => {
    statusText.textContent = text;
    statusText.setAttribute('data-state', state);
    if (statusTimer) { clearTimeout(statusTimer); statusTimer = null; }
    if (text && state !== 'error') {
        statusTimer = setTimeout(() => { statusText.textContent = ''; }, 6000);
    }
};
const run = async action => { try { await action(); } catch (error) { setStatus(error.message, 'error'); } };

// 4-area child navigation controller
const tabs = [...document.querySelectorAll('.child-nav [role="tab"]')];
const panels = [...document.querySelectorAll('.child-main [role="tabpanel"]')];
function activateTab(tabName) {
    tabs.forEach(tab => {
        const active = tab.dataset.tab === tabName;
        tab.setAttribute('aria-selected', active ? 'true' : 'false');
        tab.tabIndex = active ? 0 : -1;
    });
    panels.forEach(panel => { panel.hidden = panel.dataset.panel !== tabName; });
    if (typeof window !== 'undefined' && typeof window.scrollTo === 'function') window.scrollTo(0, 0);
}
tabs.forEach((tab, index) => {
    tab.addEventListener('click', () => activateTab(tab.dataset.tab));
    tab.addEventListener('keydown', event => {
        if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
        event.preventDefault();
        let next = index;
        if (event.key === 'ArrowRight') next = (index + 1) % tabs.length;
        else if (event.key === 'ArrowLeft') next = (index - 1 + tabs.length) % tabs.length;
        else if (event.key === 'Home') next = 0;
        else if (event.key === 'End') next = tabs.length - 1;
        tabs[next].focus();
        activateTab(tabs[next].dataset.tab);
    });
});
activateTab('home');

function openRequestComposer(prefix) {
    activateTab('requests');
    if (prefix) reasonInput.value = prefix;
    reasonInput.focus();
}

function captureLaunchParams() {
    const params = new URLSearchParams(location.search);
    const devId = (params.get('device_id') || '').trim();
    if (UUID_RE.test(devId)) {
        loginForm.elements.device_id.value = devId;
        try { sessionStorage.setItem(SAVED_DEVICE_KEY, devId); } catch {}
    } else {
        try {
            const savedId = (sessionStorage.getItem(SAVED_DEVICE_KEY) || '').trim();
            if (UUID_RE.test(savedId) && !loginForm.elements.device_id.value.trim()) {
                loginForm.elements.device_id.value = savedId;
            }
        } catch {}
    }
    syncDeviceIdVisibility();
    const kind = params.get('web_request');
    const host = (params.get('host') || '').trim().toLowerCase().replace(/\.$/, '');
    if (kind || host) {
        const validHost = /^[a-z0-9.-]{1,253}$/.test(host) ? host : '';
        if (validHost) {
            try {
                sessionStorage.setItem('mmt_pending_appeal_ctx', JSON.stringify({
                    domain: validHost,
                    blockKind: kind || 'blocked',
                }));
            } catch {}
            const defaultNote = (kind === 'expired' || kind === 'daily')
                ? 'Bố mẹ cho con thêm thời gian để tiếp tục dùng trang này nhé.'
                : 'Con cần mở trang web này để học tập hoặc tra cứu.';
            try { sessionStorage.setItem('mmt_pending_appeal', defaultNote); } catch {}
        } else {
            const prefix = kind === 'expired' || kind === 'daily' ? 'Xin thêm giờ: ' : 'Con nghĩ trang này bị chặn nhầm: ';
            try { sessionStorage.setItem('mmt_pending_appeal', prefix); } catch {}
        }
    }
    if ((devId || kind || host) && typeof history !== 'undefined' && typeof history.replaceState === 'function') {
        try { history.replaceState(null, '', location.pathname); } catch {}
    }
}

function applyPendingAppeal() {
    let saved = '';
    let savedCtx = null;
    try { saved = sessionStorage.getItem('mmt_pending_appeal') || ''; } catch {}
    try {
        const raw = sessionStorage.getItem('mmt_pending_appeal_ctx');
        if (raw) savedCtx = JSON.parse(raw);
    } catch {}
    if (savedCtx?.domain) {
        setRequestContext(savedCtx);
        try { sessionStorage.removeItem('mmt_pending_appeal_ctx'); } catch {}
    }
    if (saved || savedCtx?.domain) {
        if (saved && !reasonInput.value.trim()) reasonInput.value = saved;
        try { sessionStorage.removeItem('mmt_pending_appeal'); } catch {}
        activateTab('requests');
    }
}

captureLaunchParams();

async function refresh({background = false} = {}) {
    if (!child) return;
    const seq = ++generation;
    const days = Number(document.querySelector('#range').value || 7);
    const childPath = `children/${encodeURIComponent(child.id)}`;

    const [report, audit, requests, devices] = await Promise.all([
        api.call(`${childPath}/reports?days=${days}`),
        pages(api, `${childPath}/audit`),
        pages(api, `${childPath}/requests`),
        api.call(`${childPath}/devices`).catch(() => []),
    ]);
    if (seq !== generation || !child) return;

    const targetDeviceId = currentDeviceId || (devices[0]?.id || '');
    let policyEnvelope = null;
    if (targetDeviceId) {
        try {
            policyEnvelope = await api.call(`devices/${encodeURIComponent(targetDeviceId)}/policy`);
        } catch {
            policyEnvelope = null;
        }
    }
    if (seq !== generation || !child) return;

    const policyVer = policyEnvelope?.policy?.policy_version ?? '';
    const devSig = (devices || []).map(d => `${d.id}:${d.last_seen || 0}`).join(',');
    const sig = `${transparencySignature({report, audit, requests})}|${policyVer}|${devSig}|${days}`;

    const pendingCount = requests.filter(r => r.status === 'pending').length;
    if (reqBadge) {
        reqBadge.textContent = String(pendingCount);
        reqBadge.hidden = pendingCount === 0;
    }

    if (!background || sig !== lastSig) {
        lastSig = sig;
        const policy = policyEnvelope?.policy || null;
        renderHomeHero(heroContainer, {report, devices, policy});
        renderTodayScheduleCard(scheduleContainer, {report, policy});
        renderHomeRecentUpdates(updatesContainer, {
            requests,
            onSeeAll: () => activateTab('requests'),
        });
        renderMyUsage(usageContainer, report, devices);
        renderMyRequestsHistory(requestsHistoryContainer, requests);
        renderMyRules(rulesContainer, {policyEnvelope, audit});
    }
}

loginForm.onsubmit = event => {
    event.preventDefault();
    run(async () => {
        const form = event.target;
        const formValues = Object.fromEntries(new FormData(form));
        setStatus('Đang đăng nhập…', 'info');
        await api.login('auth/child-login', formValues);
        currentDeviceId = String(formValues.device_id || '').trim();
        if (UUID_RE.test(currentDeviceId)) {
            try { sessionStorage.setItem(SAVED_DEVICE_KEY, currentDeviceId); } catch {}
        }
        extensionConnected = false;
        form.elements.pin.value = '';
        [child] = await api.call('children');
        if (authScreen) authScreen.hidden = true;
        if (childNameBadge) {
            childNameBadge.textContent = `Chào ${child.name}`;
            childNameBadge.hidden = false;
        }
        workspace.hidden = false;
        if (headerActions) headerActions.hidden = false;
        form.hidden = true;
        if (requestFeedback) { requestFeedback.textContent = ''; requestFeedback.setAttribute('data-state', 'info'); }
        if (reauthButton) reauthButton.hidden = true;
        activateTab('home');
        applyPendingAppeal();
        await refresh();
        refreshExtensionBanner();
        setStatus(`Chào ${child.name}!`, 'success');
    });
};
if (loginSubmit) loginSubmit.disabled = false;
if (scriptWarning) scriptWarning.hidden = true;

async function triggerExtensionConnect() {
    const outcome = await connectExtensionBridge({api, setStatus});
    if (outcome?.connected) {
        extensionConnected = true;
        if (extCard) extCard.hidden = true;
    } else if (outcome?.reason === 'no_bridge' && extGuideDrawer && extGuideToggle) {
        extGuideDrawer.hidden = false;
        extGuideToggle.setAttribute('aria-expanded', 'true');
        extGuideToggle.textContent = 'Ẩn hướng dẫn';
    }
}

document.querySelector('#connect').onclick = () => run(triggerExtensionConnect);
extConnectBtn?.addEventListener('click', () => run(triggerExtensionConnect));

document.querySelector('#home-ask-time')?.addEventListener('click', () => openRequestComposer('Xin thêm giờ: '));
document.querySelector('#home-report-block')?.addEventListener('click', () => openRequestComposer('Con nghĩ trang này bị chặn nhầm: '));
document.querySelector('#preset-time')?.addEventListener('click', () => {
    setRequestContext(null);
    reasonInput.value = 'Xin thêm giờ: ';
    reasonInput.focus();
});
document.querySelector('#preset-appeal')?.addEventListener('click', () => {
    reasonInput.value = activeRequestContext?.domain
        ? 'Con cần mở trang web này để học tập hoặc tra cứu.'
        : 'Con nghĩ trang này bị chặn nhầm: ';
    reasonInput.focus();
});

function clearChildViews() {
    for (const el of [heroContainer, scheduleContainer, updatesContainer, usageContainer, requestsHistoryContainer, rulesContainer]) {
        el?.replaceChildren();
    }
    if (reqBadge) reqBadge.hidden = true;
}

reauthButton?.addEventListener('click', () => {
    const draft = reasonInput.value;
    if (draft.trim()) {
        try { sessionStorage.setItem('mmt_pending_appeal', draft); } catch {}
    }
    if (activeRequestContext?.domain) {
        try { sessionStorage.setItem('mmt_pending_appeal_ctx', JSON.stringify(activeRequestContext)); } catch {}
    }
    api.csrf = null;
    child = null;
    generation++;
    clearChildViews();
    workspace.hidden = true;
    if (headerActions) headerActions.hidden = true;
    if (childNameBadge) childNameBadge.hidden = true;
    if (authScreen) authScreen.hidden = false;
    loginForm.hidden = false;
    reauthButton.hidden = true;
    setStatus('Hãy đăng nhập lại. Lời nhắn nháp của em sẽ được giữ nguyên.', 'info');
});

document.querySelector('#logout').onclick = () => run(async () => {
    await api.logout();
    child = null;
    currentDeviceId = '';
    extensionConnected = false;
    generation++;
    lastSig = '';
    clearChildViews();
    if (extCard) extCard.hidden = true;
    if (extGuideDrawer) extGuideDrawer.hidden = true;
    requestForm.reset();
    setRequestContext(null);
    if (requestFeedback) { requestFeedback.textContent = ''; requestFeedback.setAttribute('data-state', 'info'); }
    if (reauthButton) reauthButton.hidden = true;
    workspace.hidden = true;
    if (headerActions) headerActions.hidden = true;
    if (childNameBadge) childNameBadge.hidden = true;
    if (authScreen) authScreen.hidden = false;
    loginForm.hidden = false;
    syncDeviceIdVisibility();
    setStatus('Đã đăng xuất.', 'info');
});

requestForm.onsubmit = event => {
    event.preventDefault();
    submitChildRequest({
        api,
        childId: child?.id || null,
        form: requestForm,
        reasonInput,
        submitButton: requestSubmit,
        feedbackEl: requestFeedback,
        reauthButton,
        setStatus,
        refresh,
        requestContext: activeRequestContext,
        onSubmitted: () => setRequestContext(null),
    });
};

document.querySelector('#refresh').onclick = () => run(() => refresh({background: false}));
document.querySelector('#range').onchange = () => run(() => refresh({background: false}));

async function pollReports() {
    if (!child || !api.csrf || document.hidden || polling) return;
    polling = true;
    try {
        await refresh({background: true});
    } catch (err) {
        if (err?.status === 401 || err?.kind === 'session' || err?.kind === 'csrf') {
            api.csrf = null;
            if (reauthButton) reauthButton.hidden = false;
            setStatus(err.message || 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.', 'error');
        }
    } finally { polling = false; }
}
setInterval(() => { pollReports(); }, 15000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) pollReports(); });
