import {API, node, pages} from '/assets/v1-api.js';
import {friendlyAppName, normalizeReportAppLabel, transparencySignature} from '/assets/v1-reports.js';
import {normalizeDomainInput, submitChildRequest} from './request-submit.js';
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
const presetTimeBtn = document.querySelector('#preset-time');
const presetAppealBtn = document.querySelector('#preset-appeal');
const requestAppealFields = document.querySelector('#request-appeal-fields');
const appealTargetWebBtn = document.querySelector('#appeal-target-web');
const appealTargetAppBtn = document.querySelector('#appeal-target-app');
const appealWebBox = document.querySelector('#appeal-web-box');
const appealAppBox = document.querySelector('#appeal-app-box');
const appealDomainInput = document.querySelector('#appeal-domain-input');
const appealDomainSuggestions = document.querySelector('#appeal-domain-suggestions');
const appealAppSelect = document.querySelector('#appeal-app-select');
const reauthButton = document.querySelector('#reauth');
const deviceReadyBar = document.querySelector('#device-id-ready-bar');
const deviceIdField = document.querySelector('#device-id-field');
const toggleDeviceIdBtn = document.querySelector('#toggle-device-id');
const extCard = document.querySelector('#child-ext-card');
const extStatus = document.querySelector('#child-ext-status');
const extFeedback = document.querySelector('#child-ext-feedback');
const extConnectBtn = document.querySelector('#child-ext-connect-btn');
const extGuideToggle = document.querySelector('#child-ext-guide-toggle');
const extGuideDrawer = document.querySelector('#child-ext-guide-drawer');
const extBrowserTabs = [...document.querySelectorAll('.child-browser-tab')];
const extStepsEdge = document.querySelector('#child-ext-steps-edge');
const extStepsChrome = document.querySelector('#child-ext-steps-chrome');

const SAVED_DEVICE_KEY = 'ogk_child_device_id';
const UUID_RE = /^[0-9a-fA-F-]{36}$/;

const PLACEHOLDERS = {
    time: 'Ví dụ: Bố mẹ cho con thêm 15 phút để làm xong bài tập nhé…',
    appealWeb: 'Ví dụ: Con cần mở trang web này để học bài nhé…',
    appealApp: 'Ví dụ: Con cần mở ứng dụng này để làm bài tập nhé…',
};

let child = null;
let currentDeviceId = '';
let generation = 0;
let polling = false;
let lastSig = '';
let statusTimer = null;
let extensionConnected = false;
let activeRequestContext = null;
let requestMode = 'time';
let appealTargetKind = 'web';
let latestBlockedDomains = [];
let latestBlockedApps = [];

function syncAppealFieldsVisibility() {
    const showManualAppeal = requestMode === 'appeal' && !activeRequestContext?.domain;
    if (requestAppealFields) requestAppealFields.hidden = !showManualAppeal;
    if (appealWebBox) appealWebBox.hidden = appealTargetKind !== 'web';
    if (appealAppBox) appealAppBox.hidden = appealTargetKind !== 'app';
    if (appealTargetWebBtn) appealTargetWebBtn.setAttribute('aria-pressed', appealTargetKind === 'web' ? 'true' : 'false');
    if (appealTargetAppBtn) appealTargetAppBtn.setAttribute('aria-pressed', appealTargetKind === 'app' ? 'true' : 'false');
    if (reasonInput) {
        reasonInput.placeholder = requestMode === 'time'
            ? PLACEHOLDERS.time
            : (appealTargetKind === 'app' ? PLACEHOLDERS.appealApp : PLACEHOLDERS.appealWeb);
    }
}

function setRequestMode(mode) {
    requestMode = mode === 'appeal' ? 'appeal' : 'time';
    if (presetTimeBtn) presetTimeBtn.setAttribute('aria-pressed', requestMode === 'time' ? 'true' : 'false');
    if (presetAppealBtn) presetAppealBtn.setAttribute('aria-pressed', requestMode === 'appeal' ? 'true' : 'false');
    syncAppealFieldsVisibility();
}

function setAppealTargetKind(kind) {
    appealTargetKind = kind === 'app' ? 'app' : 'web';
    syncAppealFieldsVisibility();
}

function refreshAppealSuggestions({policy, report}) {
    const domSet = new Set();
    for (const r of (policy?.domain_rules || [])) {
        if ((r.action === 'block' || r.action === 'ask') && r.domain) domSet.add(String(r.domain).toLowerCase());
    }
    for (const r of (report?.blocked_navigations_top || report?.blocked_domains_top || [])) {
        if (r?.subject) domSet.add(String(r.subject).toLowerCase());
    }
    latestBlockedDomains = [...domSet].slice(0, 6);

    if (appealDomainSuggestions) {
        appealDomainSuggestions.replaceChildren();
        if (latestBlockedDomains.length) {
            for (const domain of latestBlockedDomains) {
                const chip = node('button', domain, {type: 'button', class: 'child-suggest-chip'});
                chip.onclick = () => {
                    if (appealDomainInput) {
                        appealDomainInput.value = domain;
                        appealDomainInput.focus();
                    }
                };
                appealDomainSuggestions.append(chip);
            }
            appealDomainSuggestions.hidden = false;
        } else {
            appealDomainSuggestions.hidden = true;
        }
    }

    const appByProc = new Map();
    for (const r of (policy?.app_rules || [])) {
        if (r.action === 'block' && r.process_name) {
            const key = String(r.process_name).toLowerCase();
            if (!appByProc.has(key)) {
                appByProc.set(key, {
                    processName: r.process_name,
                    displayName: friendlyAppName(r.process_name),
                });
            }
        }
    }
    for (const r of (report?.blocked_apps_top || [])) {
        if (r?.subject && /\.exe$/i.test(r.subject)) {
            const key = String(r.subject).toLowerCase();
            if (!appByProc.has(key)) {
                appByProc.set(key, {
                    processName: r.subject,
                    displayName: normalizeReportAppLabel(r),
                });
            } else if (r.display_name) {
                appByProc.get(key).displayName = normalizeReportAppLabel(r);
            }
        }
    }
    latestBlockedApps = [...appByProc.values()].sort((a, b) => a.displayName.localeCompare(b.displayName, 'vi'));

    if (appealAppSelect) {
        const prev = appealAppSelect.value;
        appealAppSelect.replaceChildren();
        if (!latestBlockedApps.length) {
            appealAppSelect.append(node('option', 'Chưa có ứng dụng bị chặn — mô tả trong lời nhắn', {value: ''}));
        } else {
            appealAppSelect.append(node('option', 'Chọn ứng dụng đang bị chặn…', {value: ''}));
            for (const app of latestBlockedApps) {
                appealAppSelect.append(node('option', app.displayName, {value: app.processName}));
            }
            appealAppSelect.append(node('option', 'Ứng dụng khác (mô tả trong lời nhắn)', {value: '__other__'}));
            if (prev && [...appealAppSelect.options].some(o => o.value === prev)) {
                appealAppSelect.value = prev;
            }
        }
    }
}

function setRequestContext(ctx) {
    const domain = normalizeDomainInput(ctx?.domain || '');
    if (!domain) {
        activeRequestContext = null;
        if (requestContextChip) requestContextChip.hidden = true;
        if (requestContextDomain) requestContextDomain.textContent = '';
        syncAppealFieldsVisibility();
        return;
    }
    const blockKind = String(ctx?.blockKind || ctx?.kind || '').trim();
    const isTimeBlock = ['expired', 'daily'].includes(blockKind);
    const isCurfewBlock = blockKind === 'curfew';
    activeRequestContext = {
        targetType: 'domain',
        domain,
        blockKind: ['blocked', 'adult', 'ask', 'expired', 'daily', 'curfew'].includes(blockKind) ? blockKind : '',
    };
    if (requestContextTitle) {
        requestContextTitle.textContent = isCurfewBlock
            ? 'Đang xin sử dụng ngoài khung giờ'
            : (isTimeBlock
                ? 'Đang xin thêm thời gian cho trang web'
                : 'Trang web đang báo chặn nhầm');
    }
    if (requestContextDomain) requestContextDomain.textContent = domain;
    if (requestContextChip) requestContextChip.hidden = false;
    setRequestMode((isTimeBlock || isCurfewBlock) ? 'time' : 'appeal');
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

function setExtensionCardState({badgeText, badgeCls, connected = false, connectLabel = 'Kết nối tiện ích', feedback = ''}) {
    if (!extCard) return;
    extCard.hidden = false;
    extCard.classList.toggle('is-connected', connected);
    if (extStatus) {
        extStatus.textContent = badgeText;
        extStatus.className = `badge ${badgeCls}`;
    }
    if (extConnectBtn) {
        extConnectBtn.hidden = connected;
        extConnectBtn.textContent = connectLabel;
    }
    if (extFeedback) {
        extFeedback.textContent = feedback;
        extFeedback.hidden = !feedback;
    }
    if (connected && extGuideDrawer && extGuideToggle) {
        extGuideDrawer.hidden = true;
        extGuideToggle.setAttribute('aria-expanded', 'false');
        extGuideToggle.textContent = 'Hướng dẫn cài đặt';
    }
}

async function refreshExtensionBanner() {
    if (!extCard || !child) return;
    if (extensionConnected) {
        setExtensionCardState({badgeText: 'Đã kết nối', badgeCls: 'badge-applied', connected: true});
        return;
    }
    setExtensionCardState({badgeText: 'Đang kiểm tra…', badgeCls: 'badge-neutral', connected: false});
    const probe = await probeExtensionBridge();
    if (!child) return;
    if (extensionConnected) {
        setExtensionCardState({badgeText: 'Đã kết nối', badgeCls: 'badge-applied', connected: true});
        return;
    }
    if (probe === 'ready') {
        setExtensionCardState({badgeText: 'Sẵn sàng kết nối', badgeCls: 'badge-pending', connected: false, connectLabel: 'Kết nối tiện ích'});
    } else if (probe === 'stale') {
        setExtensionCardState({
            badgeText: 'Cần tải lại trang (F5)',
            badgeCls: 'badge-warning',
            connected: false,
            connectLabel: 'Kết nối tiện ích',
            feedback: 'Tiện ích vừa được tải lại. Hãy nhấn F5 tải lại trang rồi kết nối lại.',
        });
    } else {
        setExtensionCardState({badgeText: 'Chưa kết nối', badgeCls: 'badge-neutral', connected: false, connectLabel: 'Kết nối tiện ích'});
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
setRequestMode('time');

function openRequestComposer(mode) {
    activateTab('requests');
    if (mode === 'time') {
        setRequestContext(null);
        setRequestMode('time');
        reasonInput.focus();
    } else {
        setRequestMode('appeal');
        if (!activeRequestContext?.domain && appealTargetKind === 'web' && appealDomainInput) {
            appealDomainInput.focus();
        } else {
            reasonInput.focus();
        }
    }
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
    const host = normalizeDomainInput(params.get('host') || '');
    if (kind || host) {
        if (host) {
            try {
                sessionStorage.setItem('mmt_pending_appeal_ctx', JSON.stringify({
                    domain: host,
                    blockKind: kind || 'blocked',
                }));
            } catch {}
            const defaultNote = kind === 'curfew'
                ? 'Bố mẹ cho con sử dụng thêm ngoài khung giờ để hoàn thành việc học nhé.'
                : ((kind === 'expired' || kind === 'daily')
                    ? 'Bố mẹ cho con thêm thời gian để tiếp tục dùng trang này nhé.'
                    : 'Con cần mở trang web này để học tập hoặc tra cứu.');
            try { sessionStorage.setItem('mmt_pending_appeal', defaultNote); } catch {}
        } else {
            const modeHint = kind === 'expired' || kind === 'daily' ? 'time' : 'appeal';
            try { sessionStorage.setItem('mmt_pending_request_mode', modeHint); } catch {}
        }
    }
    if ((devId || kind || host) && typeof history !== 'undefined' && typeof history.replaceState === 'function') {
        try { history.replaceState(null, '', location.pathname); } catch {}
    }
}

function applyPendingAppeal() {
    let saved = '';
    let savedCtx = null;
    let savedMode = '';
    try { saved = sessionStorage.getItem('mmt_pending_appeal') || ''; } catch {}
    try { savedMode = sessionStorage.getItem('mmt_pending_request_mode') || ''; } catch {}
    try {
        const raw = sessionStorage.getItem('mmt_pending_appeal_ctx');
        if (raw) savedCtx = JSON.parse(raw);
    } catch {}
    if (savedCtx?.domain) {
        setRequestContext(savedCtx);
        try { sessionStorage.removeItem('mmt_pending_appeal_ctx'); } catch {}
    } else if (savedMode) {
        setRequestMode(savedMode);
        try { sessionStorage.removeItem('mmt_pending_request_mode'); } catch {}
    }
    if (saved || savedCtx?.domain || savedMode) {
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
        refreshAppealSuggestions({policy, report});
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
    setExtensionCardState({badgeText: 'Đang kết nối…', badgeCls: 'badge-pending', connected: false});
    const outcome = await connectExtensionBridge({api, setStatus});
    if (outcome?.connected) {
        extensionConnected = true;
        setExtensionCardState({badgeText: 'Đã kết nối', badgeCls: 'badge-applied', connected: true});
    } else {
        extensionConnected = false;
        const badgeText = outcome?.reason === 'stale_bridge' ? 'Cần tải lại trang (F5)' : 'Chưa kết nối được';
        const badgeCls = outcome?.reason === 'stale_bridge' ? 'badge-warning' : 'badge-denied';
        setExtensionCardState({badgeText, badgeCls, connected: false, connectLabel: 'Kết nối tiện ích'});
        if (outcome?.reason === 'no_bridge' && extGuideDrawer && extGuideToggle) {
            extGuideDrawer.hidden = false;
            extGuideToggle.setAttribute('aria-expanded', 'true');
            extGuideToggle.textContent = 'Ẩn hướng dẫn';
        }
    }
}

document.querySelector('#connect').onclick = () => run(triggerExtensionConnect);
extConnectBtn?.addEventListener('click', () => run(triggerExtensionConnect));

document.querySelector('#home-ask-time')?.addEventListener('click', () => openRequestComposer('time'));
document.querySelector('#home-report-block')?.addEventListener('click', () => openRequestComposer('appeal'));
presetTimeBtn?.addEventListener('click', () => {
    setRequestContext(null);
    setRequestMode('time');
    reasonInput.focus();
});
presetAppealBtn?.addEventListener('click', () => {
    setRequestMode('appeal');
    if (!activeRequestContext?.domain && appealTargetKind === 'web' && appealDomainInput) {
        appealDomainInput.focus();
    } else {
        reasonInput.focus();
    }
});
appealTargetWebBtn?.addEventListener('click', () => {
    setAppealTargetKind('web');
    appealDomainInput?.focus();
});
appealTargetAppBtn?.addEventListener('click', () => {
    setAppealTargetKind('app');
    appealAppSelect?.focus();
});

function clearChildViews() {
    for (const el of [heroContainer, scheduleContainer, updatesContainer, usageContainer, requestsHistoryContainer, rulesContainer]) {
        el?.replaceChildren();
    }
    latestBlockedDomains = [];
    latestBlockedApps = [];
    if (appealDomainSuggestions) {
        appealDomainSuggestions.replaceChildren();
        appealDomainSuggestions.hidden = true;
    }
    if (appealAppSelect) appealAppSelect.replaceChildren();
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
    extensionConnected = false;
    lastSig = '';
    generation++;
    clearChildViews();
    if (extCard) extCard.hidden = true;
    if (extGuideDrawer) extGuideDrawer.hidden = true;
    workspace.hidden = true;
    if (headerActions) headerActions.hidden = true;
    if (childNameBadge) childNameBadge.hidden = true;
    if (authScreen) authScreen.hidden = false;
    loginForm.hidden = false;
    reauthButton.hidden = true;
    setStatus('Hãy đăng nhập lại. Lời nhắn nháp của con sẽ được giữ nguyên.', 'info');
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
    setRequestMode('time');
    setAppealTargetKind('web');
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

function buildRequestSubmissionContext() {
    if (activeRequestContext?.domain) {
        return {ok: true, context: activeRequestContext};
    }
    if (requestMode === 'time') {
        return {ok: true, context: {targetType: 'time'}};
    }
    if (appealTargetKind === 'web') {
        const rawDomain = String(appealDomainInput?.value || '').trim();
        if (!rawDomain) {
            return {ok: false, error: 'Hãy nhập tên miền trang web bị chặn nhầm (ví dụ: wikipedia.org).'};
        }
        const clean = normalizeDomainInput(rawDomain);
        if (!clean) {
            return {ok: false, error: 'Tên miền trang web chưa hợp lệ (ví dụ: wikipedia.org).'};
        }
        return {ok: true, context: {targetType: 'domain', domain: clean, blockKind: 'blocked'}};
    }
    const selectedApp = String(appealAppSelect?.value || '').trim();
    if (selectedApp && selectedApp !== '__other__') {
        const found = latestBlockedApps.find(a => a.processName === selectedApp);
        return {
            ok: true,
            context: {
                targetType: 'app',
                processName: selectedApp,
                displayName: found?.displayName || friendlyAppName(selectedApp),
            },
        };
    }
    if (latestBlockedApps.length && !selectedApp) {
        return {ok: false, error: 'Hãy chọn ứng dụng bị chặn hoặc chọn "Ứng dụng khác".'};
    }
    return {ok: true, context: null};
}

requestForm.onsubmit = event => {
    event.preventDefault();
    const built = buildRequestSubmissionContext();
    if (!built.ok) {
        if (requestFeedback) {
            requestFeedback.textContent = built.error;
            requestFeedback.setAttribute('data-state', 'error');
        }
        setStatus(built.error, 'error');
        return;
    }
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
        requestContext: built.context,
        onSubmitted: () => {
            setRequestContext(null);
            if (appealDomainInput) appealDomainInput.value = '';
            if (appealAppSelect) appealAppSelect.value = '';
        },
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
