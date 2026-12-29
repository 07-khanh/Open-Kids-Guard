import {API, isStaleSessionError, node, pages} from '/assets/v1-api.js';
import {formatViDate, reportStartBounds, transparencySignature} from '/assets/v1-reports.js';
import {
    DEFAULT_HOUSEHOLD_TZ,
    addDaysIso,
    attachViDatePicker,
    attachViTimePicker,
    defaultExceptionDateTime,
    formatIsoToViDate,
    getTodayInTimeZone,
    validateReportCustomRange,
    validateScheduleException,
} from '/assets/vi-datetime.js';
import {PolicyEditor, PROCESS_NAME_RE} from './policy-editor.js';
import {loadWipes, deleteProfile} from './lifecycle.js';
import {
    buildRemoteChildPortalUrl,
    deviceConnectionState,
    extractValidatedRemoteOrigin,
    formatDeviceLabel,
    formatDeviceName,
    refreshDeviceStatus,
} from './device-status.js';
import {BindingViewController, buildInitialPolicyPayload} from './binding-wizard.js';
import {
    formatTimestamp,
    policySyncSummary,
    renderActivityReports,
    renderAuditHistory,
    renderCommandHistoryTable,
    renderDevicesList,
    renderEnrollmentRecords,
    renderOverview,
    renderUnifiedRequestsInbox,
} from './parent-views.js';

const api = new API();
const policyForm = document.querySelector('#policy');
const editor = new PolicyEditor(policyForm);

const child = document.querySelector('#child');
const device = document.querySelector('#device');
const authScreen = document.querySelector('#auth-screen');
const workspace = document.querySelector('#workspace');
const bindingViewEl = document.querySelector('#binding-view');
const sidebarEl = document.querySelector('#app-sidebar');
const sidebarToggle = document.querySelector('#sidebar-toggle');
const sidebarClose = document.querySelector('#sidebar-close');
const sidebarBackdrop = document.querySelector('#sidebar-backdrop');
const pageTitleEl = document.querySelector('#page-title');
const onboardingCardEl = document.querySelector('#onboarding-card');
const offlineBannerEl = document.querySelector('#offline-notice-banner');
const overviewErrorEl = document.querySelector('#overview-error-banner');
const overviewActiveEl = document.querySelector('#overview-active-content');
const overviewQuickControlsEl = document.querySelector('#overview-quick-controls');
const overviewContextSubEl = document.querySelector('#overview-context-sub');
const deviceStatus = document.querySelector('#device-status');
const deviceConnBadge = document.querySelector('#device-conn-badge');
const pinSettingsLink = document.querySelector('#pin-settings-link');
const headerActions = document.querySelector('#header-actions');
const quotaCards = document.querySelector('#quota-cards');
const overviewPolicyPill = document.querySelector('#overview-policy-pill');
const overviewChartCard = document.querySelector('#overview-chart-card');
const overviewAppsCard = document.querySelector('#overview-apps-card');
const overviewRequestsCard = document.querySelector('#overview-requests-card');
const pendingReqBadge = document.querySelector('#pending-req-badge');
const topbarReqCount = document.querySelector('#topbar-req-count');
const topbarRequestsBtn = document.querySelector('#topbar-requests-btn');
const reportsViewEl = document.querySelector('#reports-view');
const reportRangeEl = document.querySelector('#range');
const reportStartEl = document.querySelector('#report-start');
const reportStartTriggerEl = document.querySelector('#report-start-trigger');
const reportCustomDaysEl = document.querySelector('#report-custom-days');
const applyReportCustomBtn = document.querySelector('#apply-report-custom-btn');
const reportDeviceFilterEl = document.querySelector('#report-device-filter');
const reportCustomStartWrap = document.querySelector('#report-custom-start-wrap');
const reportFilterErrorEl = document.querySelector('#report-filter-error');
const reportRangeSummaryEl = document.querySelector('#report-range-summary');
const reportSyncMetaEl = document.querySelector('#report-sync-meta');
const devicesListEl = document.querySelector('#devices-list');
const deviceCommandsListEl = document.querySelector('#device-commands-list');
const enrollmentRecordsEl = document.querySelector('#enrollment-records');
const requestControlsEl = document.querySelector('#request-controls');
const auditHistoryEl = document.querySelector('#audit-history');
const auditActionFilterEl = document.querySelector('#audit-action-filter');
const policySyncBadge = document.querySelector('#policy-sync-badge');
const policySyncBadgeApps = document.querySelector('#policy-sync-badge-apps');
const scheduleEditorWrap = document.querySelector('#schedule-editor-wrap');
const deleteChildNameEl = document.querySelector('#delete-child-name');
const profileModalBackdrop = document.querySelector('#profile-modal-backdrop');
const profileModalClose = document.querySelector('#profile-modal-close');
const profileListEl = document.querySelector('#profile-list');
const addAppModalBackdrop = document.querySelector('#add-app-modal-backdrop');
const addAppModalClose = document.querySelector('#add-app-modal-close');
const addAppModalDone = document.querySelector('#add-app-modal-done');
const openAddAppModalBtn = document.querySelector('#open-add-app-modal-btn');
const pinModalBackdrop = document.querySelector('#pin-modal-backdrop');
const pinModalTitle = document.querySelector('#pin-modal-title');
const pinModalClose = document.querySelector('#pin-modal-close');
const pinModalCancel = document.querySelector('#pin-modal-cancel');
const pinModalReauth = document.querySelector('#pin-modal-reauth');
const pinModalForm = document.querySelector('#pin-modal-form');
const pinModalDeviceRow = document.querySelector('#pin-modal-device-row');
const pinModalDeviceReadonly = document.querySelector('#pin-modal-device-readonly');
const pinModalDeviceName = document.querySelector('#pin-modal-device-name');
const pinModalDeviceMeta = document.querySelector('#pin-modal-device-meta');
const pinModalDevice = document.querySelector('#pin-modal-device');
const pinModalSummary = document.querySelector('#pin-modal-summary');
const pinModalFeedback = document.querySelector('#pin-modal-feedback');
const pinModalSubmit = document.querySelector('#pin-modal-submit');
const pinModalChildCard = document.querySelector('#pin-modal-child-card');
const pinModalSuccessTitle = document.querySelector('#pin-modal-success-title');
const pinModalChildUrl = document.querySelector('#pin-modal-child-url');
const pinModalCopyUrl = document.querySelector('#pin-modal-copy-url');
const pinModalDone = document.querySelector('#pin-modal-done');
const pinModalEditAgain = document.querySelector('#pin-modal-edit-again');
const openExceptionModalBtn = document.querySelector('#open-exception-modal-btn');
const exceptionModalBackdrop = document.querySelector('#exception-modal-backdrop');
const exceptionModalClose = document.querySelector('#exception-modal-close');
const exceptionModalCancel = document.querySelector('#exception-modal-cancel');
const exceptionModalSubmit = document.querySelector('#exception-modal-submit');
const exceptionModalFeedback = document.querySelector('#exception-modal-feedback');
const exceptionFormEl = document.querySelector('#exception');
const exceptionDateEl = document.querySelector('#exception-date');
const exceptionDateTriggerEl = document.querySelector('#exception-date-trigger');
const exceptionTimeEl = document.querySelector('#exception-time');
const exceptionTimeTriggerEl = document.querySelector('#exception-time-trigger');
const status = document.querySelector('#status');

let generation = 0;
let deviceGeneration = 0;
let policyGeneration = 0;
let commandsGeneration = 0;
let deviceAppsGeneration = 0;
let polling = false;
let isLoadingChild = false;
let lastLoadError = '';
let latestChildren = [];
let latestDevices = [];
let latestSelectedDevice = null;
let latestPolicyEnvelope = null;
let latestReport = null;
let latestFilteredReport = null;
let latestAudit = [];
let latestRequests = [];
let latestCommands = [];
let latestDeviceApps = [];
let cachedRemoteChildOrigin = '';
let activeTab = 'overview';
const subtabs = {
    reports: 'usage',
    'apps-web': 'apps',
    requests: 'pending',
    'audit-privacy': 'audit',
};

let lastTransparencySig = '';
let lastPendingRequestKey = '';
let lastHeartbeatKey = '';
let lastDevicesRenderKey = '';
let lastFilteredReportError = '';
let lastTransparencyPollAt = 0;
let appliedReportFilter = {mode: 'preset', days: 7, startIso: ''};
let exceptionSubmitting = false;

const activeHouseholdTimeZone = () => latestReport?.timezone || latestPolicyEnvelope?.policy?.timezone || DEFAULT_HOUSEHOLD_TZ;
const activeHouseholdTodayIso = () => (
    latestReport?.today_quota?.day
    || latestReport?.daily?.at(-1)?.day
    || getTodayInTimeZone(activeHouseholdTimeZone())
);

function setReportFilterError(text = '') {
    if (!reportFilterErrorEl) return;
    const msg = String(text || '').trim();
    reportFilterErrorEl.textContent = msg;
    reportFilterErrorEl.hidden = !msg;
}

function setExceptionModalFeedback(text = '', state = 'error') {
    if (!exceptionModalFeedback) return;
    const msg = String(text || '').trim();
    exceptionModalFeedback.textContent = msg;
    exceptionModalFeedback.setAttribute('data-state', state);
    exceptionModalFeedback.hidden = !msg;
}

function activeScheduleExceptionUntil(rows = latestCommands) {
    const nowMs = Date.now();
    let best = null;
    for (const row of rows || []) {
        if (row?.command?.action !== 'schedule_exception') continue;
        if (row?.status !== 'applied') continue;
        const exp = row?.command?.expires_at;
        const expMs = exp ? Date.parse(exp) : NaN;
        if (Number.isFinite(expMs) && expMs > nowMs && (!best || expMs > best.ms)) {
            best = {ms: expMs, iso: exp};
        }
    }
    return best ? best.iso : null;
}

function formatReportErrorMessage(err) {
    const raw = String(err?.message || err || '').trim();
    if (!raw || /ninety household days|report range|422/i.test(raw)) {
        const bounds = reportStartBounds(appliedReportFilter.days || 7, activeHouseholdTodayIso(), activeHouseholdTimeZone());
        return `Khoảng ngày báo cáo phải nằm trong 90 ngày gần nhất (ngày bắt đầu từ ${formatIsoToViDate(bounds.min)} đến ${formatIsoToViDate(bounds.max)}).`;
    }
    return raw;
}

let statusTimer = null;
const message = (text, state = 'info') => {
    status.textContent = text;
    status.setAttribute('data-state', state);
    if (statusTimer) { clearTimeout(statusTimer); statusTimer = null; }
    if (text && state !== 'error') {
        statusTimer = setTimeout(() => { status.textContent = ''; }, 5000);
    }
};
const run = async action => { try { await action(); } catch (error) { message(error.message, 'error'); } };
const devicePath = () => {
    if (!device.value) throw Error('Hãy kết nối và chọn thiết bị trước.');
    return `devices/${encodeURIComponent(device.value)}`;
};
const selectedChildName = () => child.options?.[child.selectedIndex]?.textContent || '';

function setSidebarOpen(open) {
    if (!sidebarEl) return;
    const next = Boolean(open);
    sidebarEl.classList.toggle('is-open', next);
    if (sidebarBackdrop) sidebarBackdrop.hidden = !next;
    sidebarToggle?.setAttribute('aria-expanded', next ? 'true' : 'false');
    if (next) sidebarClose?.focus?.();
}
sidebarToggle?.addEventListener('click', () => setSidebarOpen(!sidebarEl?.classList.contains('is-open')));
sidebarClose?.addEventListener('click', () => { setSidebarOpen(false); sidebarToggle?.focus?.(); });
sidebarBackdrop?.addEventListener('click', () => setSidebarOpen(false));

// Profile Management Modal
function renderProfileModalList() {
    if (!profileListEl) return;
    profileListEl.replaceChildren();
    if (!latestChildren.length) {
        profileListEl.append(node('p', 'Chưa có hồ sơ nào. Nhập tên con bên dưới để tạo hồ sơ đầu tiên.', {class: 'empty-state'}));
        return;
    }
    for (const row of latestChildren) {
        const isCurrent = row.id === child.value;
        const item = node('div', undefined, {class: `profile-list-item${isCurrent ? ' is-current' : ''}`});
        const left = node('div', undefined, {class: 'profile-list-info'});
        left.append(
            node('span', String(row.name || '?').slice(0, 1).toUpperCase(), {class: 'profile-avatar', 'aria-hidden': 'true'}),
            node('strong', row.name),
        );
        if (isCurrent) {
            item.append(left, node('span', 'Đang chọn', {class: 'badge badge-applied'}));
        } else {
            const pick = node('button', 'Chọn hồ sơ', {type: 'button', class: 'btn-secondary'});
            pick.onclick = () => run(async () => {
                child.value = row.id;
                closeProfileModal();
                await loadChild();
            });
            item.append(left, pick);
        }
        profileListEl.append(item);
    }
}

function openProfileModal() {
    if (!profileModalBackdrop) return;
    renderProfileModalList();
    profileModalBackdrop.hidden = false;
    profileModalBackdrop.querySelector('input[name="name"]')?.focus?.();
}

function closeProfileModal() {
    if (!profileModalBackdrop) return;
    profileModalBackdrop.hidden = true;
}

document.querySelector('#manage-profiles-btn')?.addEventListener('click', openProfileModal);
document.querySelector('#devices-manage-profiles')?.addEventListener('click', openProfileModal);
profileModalClose?.addEventListener('click', closeProfileModal);
profileModalBackdrop?.addEventListener('click', event => {
    if (event.target === profileModalBackdrop) closeProfileModal();
});

function syncCustomDateControls(isCustom) {
    const show = Boolean(isCustom);
    if (reportCustomStartWrap) reportCustomStartWrap.hidden = !show;
    if (!show) {
        reportDatePicker?.close?.();
        setReportFilterError('');
    }
}

const reportDatePicker = attachViDatePicker(reportStartEl, reportStartTriggerEl, {
    getBounds: () => {
        const days = Number(reportCustomDaysEl?.value || 7);
        const todayIso = activeHouseholdTodayIso();
        const {min, max} = reportStartBounds(days, todayIso, activeHouseholdTimeZone());
        return {minIso: min, maxIso: max, todayIso};
    },
    onSelect: () => {
        setReportFilterError('');
    },
});

const exceptionDatePicker = attachViDatePicker(exceptionDateEl, exceptionDateTriggerEl, {
    getBounds: () => {
        const todayIso = activeHouseholdTodayIso();
        return {
            minIso: todayIso,
            maxIso: addDaysIso(todayIso, 7),
            todayIso,
        };
    },
    onSelect: () => setExceptionModalFeedback(''),
});

const exceptionTimePicker = attachViTimePicker(exceptionTimeEl, exceptionTimeTriggerEl, {
    onSelect: () => setExceptionModalFeedback(''),
});

function openExceptionModal() {
    if (!exceptionModalBackdrop) return;
    if (!device.value) {
        message('Hãy chọn thiết bị trước khi cấp ngoại lệ lịch.', 'warning');
        return;
    }
    setSidebarOpen(false);
    const defaults = defaultExceptionDateTime(activeHouseholdTimeZone());
    if (exceptionDateEl) exceptionDateEl.value = defaults.viDate;
    if (exceptionTimeEl) exceptionTimeEl.value = defaults.time24;
    exceptionSubmitting = false;
    if (exceptionModalSubmit) exceptionModalSubmit.disabled = false;
    setExceptionModalFeedback('');
    exceptionModalBackdrop.hidden = false;
    exceptionDateEl?.focus?.();
}

function closeExceptionModal({restoreFocus = false} = {}) {
    if (!exceptionModalBackdrop) return;
    exceptionDatePicker?.close?.();
    exceptionTimePicker?.close?.();
    exceptionModalBackdrop.hidden = true;
    setExceptionModalFeedback('');
    if (restoreFocus) openExceptionModalBtn?.focus?.();
}

openExceptionModalBtn?.addEventListener('click', openExceptionModal);
exceptionModalClose?.addEventListener('click', () => closeExceptionModal({restoreFocus: true}));
exceptionModalCancel?.addEventListener('click', () => closeExceptionModal({restoreFocus: true}));
exceptionModalBackdrop?.addEventListener('click', event => {
    if (event.target === exceptionModalBackdrop) closeExceptionModal({restoreFocus: true});
});
exceptionDateEl?.addEventListener('input', () => setExceptionModalFeedback(''));
exceptionTimeEl?.addEventListener('input', () => setExceptionModalFeedback(''));

const TAB_TITLES = {
    overview: 'Tổng quan',
    reports: 'Báo cáo hoạt động',
    'screen-time': 'Thời gian sử dụng',
    'apps-web': 'Ứng dụng & Trang web',
    requests: 'Yêu cầu của con',
    devices: 'Thiết bị',
    'audit-privacy': 'Nhật ký & Quyền riêng tư',
};

const tabs = [...document.querySelectorAll('.sidebar-nav [role="tab"]')];
const panels = [...document.querySelectorAll('.main-content [role="tabpanel"]')];

function activateSubtab(group, name) {
    if (!subtabs[group]) return;
    subtabs[group] = name;
    document.querySelectorAll(`[data-subnav="${group}"] [role="tab"]`).forEach(btn => {
        const active = btn.dataset.subtab === name;
        btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    if (group === 'reports') {
        renderReportsView();
    } else if (group === 'apps-web') {
        for (const key of ['apps', 'websites', 'categories']) {
            const el = document.querySelector(`#apps-web-sub-${key}`);
            if (el) el.hidden = key !== name;
        }
    } else if (group === 'requests') {
        renderRequestsInboxView();
    } else if (group === 'audit-privacy') {
        for (const key of ['audit', 'privacy']) {
            const el = document.querySelector(`#audit-privacy-sub-${key}`);
            if (el) el.hidden = key !== name;
        }
    }
}

document.querySelectorAll('[data-subnav]').forEach(bar => {
    const group = bar.dataset.subnav;
    const btns = [...bar.querySelectorAll('[role="tab"]')];
    btns.forEach((btn, idx) => {
        btn.addEventListener('click', () => activateSubtab(group, btn.dataset.subtab));
        btn.addEventListener('keydown', event => {
            if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
            event.preventDefault();
            let next = idx;
            if (event.key === 'ArrowRight') next = (idx + 1) % btns.length;
            else if (event.key === 'ArrowLeft') next = (idx - 1 + btns.length) % btns.length;
            else if (event.key === 'Home') next = 0;
            else if (event.key === 'End') next = btns.length - 1;
            btns[next].focus();
            activateSubtab(group, btns[next].dataset.subtab);
        });
    });
});

function activateTab(tabName, subtabName = null) {
    if (activeTab !== tabName) {
        reportDatePicker?.close?.();
        if (status?.getAttribute('data-state') === 'error') {
            message('', 'info');
        }
    }
    activeTab = tabName;
    tabs.forEach(tab => {
        const active = tab.dataset.tab === tabName;
        tab.setAttribute('aria-selected', active ? 'true' : 'false');
        tab.tabIndex = active ? 0 : -1;
    });
    panels.forEach(panel => { panel.hidden = panel.dataset.panel !== tabName; });
    if (pageTitleEl && TAB_TITLES[tabName]) pageTitleEl.textContent = TAB_TITLES[tabName];
    if (subtabName && subtabs[tabName]) activateSubtab(tabName, subtabName);
    updateConnectionBadge();
    setSidebarOpen(false);
    if (typeof window !== 'undefined' && typeof window.scrollTo === 'function') window.scrollTo(0, 0);
}

tabs.forEach((tab, index) => {
    tab.addEventListener('click', () => activateTab(tab.dataset.tab));
    tab.addEventListener('keydown', event => {
        if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key)) return;
        event.preventDefault();
        let next = index;
        if (event.key === 'ArrowRight' || event.key === 'ArrowDown') next = (index + 1) % tabs.length;
        else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') next = (index - 1 + tabs.length) % tabs.length;
        else if (event.key === 'Home') next = 0;
        else if (event.key === 'End') next = tabs.length - 1;
        tabs[next].focus();
        activateTab(tabs[next].dataset.tab);
    });
});
document.querySelectorAll('[data-jump-tab]').forEach(btn => {
    btn.addEventListener('click', () => activateTab(btn.dataset.jumpTab, btn.dataset.jumpSubtab || null));
});
topbarRequestsBtn?.addEventListener('click', () => activateTab('requests', 'pending'));
activateTab('overview');

// Schedule desktop/mobile mode toggle (keep button pressed state synced with viewport default)
function syncScheduleToggleState(mode) {
    if (scheduleEditorWrap) scheduleEditorWrap.setAttribute('data-mode', mode);
    const effective = mode === 'auto'
        ? (typeof window !== 'undefined' && window.matchMedia?.('(max-width: 1023px)')?.matches ? 'intervals' : 'matrix')
        : mode;
    document.querySelectorAll('[data-schedule-mode]').forEach(other => {
        other.setAttribute('aria-pressed', other.dataset.scheduleMode === effective ? 'true' : 'false');
    });
}
document.querySelectorAll('[data-schedule-mode]').forEach(btn => {
    btn.addEventListener('click', () => syncScheduleToggleState(btn.dataset.scheduleMode));
});
if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
    const mq = window.matchMedia('(max-width: 1023px)');
    syncScheduleToggleState('auto');
    mq.addEventListener?.('change', () => {
        if (scheduleEditorWrap?.getAttribute('data-mode') === 'auto') syncScheduleToggleState('auto');
    });
}

// Numeric quota quick-set chips
document.querySelectorAll('[data-quota-field]').forEach(btn => {
    btn.addEventListener('click', () => {
        const field = policyForm?.elements?.[btn.dataset.quotaField];
        if (!field) return;
        field.value = btn.dataset.quotaVal;
        editor.syncQuotaPresetChips();
        editor.setDirty(true);
    });
});

// Section-level Add Rule buttons & Dedicated Add Application Modal
function openAddAppModal() {
    if (!addAppModalBackdrop) {
        editor.addRule('app');
        return;
    }
    if (!device.value) {
        message('Hãy chọn thiết bị trước khi thêm ứng dụng.', 'warning');
        return;
    }
    addAppModalBackdrop.hidden = false;
    editor.renderDetectedApps();
    if (!latestDeviceApps.length) {
        loadDeviceApps();
    }
    addAppModalBackdrop.querySelector('#inventory-app-search')?.focus?.();
}

function closeAddAppModal() {
    if (!addAppModalBackdrop) return;
    addAppModalBackdrop.hidden = true;
}

openAddAppModalBtn?.addEventListener('click', openAddAppModal);
addAppModalClose?.addEventListener('click', closeAddAppModal);
addAppModalDone?.addEventListener('click', closeAddAppModal);
addAppModalBackdrop?.addEventListener('click', event => {
    if (event.target === addAppModalBackdrop) closeAddAppModal();
});
document.querySelector('#add-app-rule-btn')?.addEventListener('click', () => {
    closeAddAppModal();
    editor.addRule('app');
});
document.querySelector('#refresh-device-apps-btn')?.addEventListener('click', () => run(async () => {
    if (!device.value) throw Error('Hãy chọn thiết bị trước.');
    message('Đang yêu cầu thiết bị cập nhật danh sách ứng dụng…', 'info');
    await loadDeviceApps({requestRefresh: true});
    message('Đã gửi yêu cầu làm mới danh sách ứng dụng.', 'success');
}));
document.querySelector('#add-domain-rule-btn')?.addEventListener('click', () => editor.addRule('domain'));
document.querySelector('#add-app-group-btn')?.addEventListener('click', () => editor.addRule('app_group'));

// Apps & Domains live search/filter bindings
document.querySelector('#app-search')?.addEventListener('input', e => editor.setFilter('appSearch', e.target.value));
document.querySelector('#app-action-filter')?.addEventListener('change', e => editor.setFilter('appAction', e.target.value));
document.querySelector('#app-group-filter')?.addEventListener('change', e => editor.setFilter('appGroup', e.target.value));
document.querySelector('#domain-search')?.addEventListener('input', e => editor.setFilter('domainSearch', e.target.value));
document.querySelector('#domain-action-filter')?.addEventListener('change', e => editor.setFilter('domainAction', e.target.value));
document.querySelector('#reset-categories-6-11')?.addEventListener('click', () => {
    editor.applyDefaultCategories6To11();
    message('Đã khôi phục cấu hình mặc định cho trẻ 6–11 tuổi. Nhấn "Lưu & áp dụng" để kích hoạt.', 'info');
});
document.querySelector('#policy-discard')?.addEventListener('click', () => run(async () => {
    await loadPolicy();
    message('Đã hủy các thay đổi chưa lưu.', 'info');
}));

auditActionFilterEl?.addEventListener('change', () => {
    renderAuditHistory(auditHistoryEl, latestAudit, {
        actionFilter: auditActionFilterEl.value,
        childName: selectedChildName(),
        devices: latestDevices,
        timeZone: activeHouseholdTimeZone(),
    });
});

const bindingView = new BindingViewController(bindingViewEl, {
    api,
    onClose: () => closeBindingView(),
    onCheckStatus: async () => {
        const outcome = await syncDevices({loadOnSelectionChange: true});
        return outcome?.rows || latestDevices;
    },
    onOpenPolicy: async deviceId => {
        closeBindingView();
        await syncDevices({loadOnSelectionChange: false});
        if (deviceId && [...device.options].some(opt => opt.value === deviceId)) {
            device.value = deviceId;
            await Promise.all([loadPolicy(), commands()]);
        }
        activateTab('screen-time');
    },
    onOpenPin: deviceId => {
        closeBindingView();
        openPinModal(deviceId);
    },
    onPolicyPublished: async deviceId => {
        await syncDevices({loadOnSelectionChange: false});
        if (deviceId && [...device.options].some(opt => opt.value === deviceId)) {
            device.value = deviceId;
            await Promise.all([loadPolicy(), commands()]);
        }
        renderAllOverviewAndReports();
    },
    onMessage: message,
});

function setPinModalFeedback(text, state = 'info') {
    if (!pinModalFeedback) return;
    pinModalFeedback.textContent = text;
    pinModalFeedback.setAttribute('data-state', state);
}

function updatePinModalSummary() {
    if (!pinModalDevice) return;
    const devId = pinModalDevice.value || '';
    const devRow = latestDevices.find(d => d.id === devId) || null;
    const singleDevice = latestDevices.length === 1;
    if (!devRow) {
        if (pinModalSummary) { pinModalSummary.hidden = true; pinModalSummary.replaceChildren(); }
        if (pinModalDeviceMeta) pinModalDeviceMeta.textContent = '';
        return;
    }
    const devName = formatDeviceName(devRow, latestDevices, selectedChildName());
    const conn = deviceConnectionState(devRow);
    const pinState = devRow.has_pin ? 'Đã có mã PIN (sẽ đặt lại)' : 'Chưa đặt mã PIN';
    const metaText = `${conn.label} · ${pinState}`;
    if (singleDevice && pinModalDeviceReadonly) {
        if (pinModalDeviceName) pinModalDeviceName.textContent = devName;
        if (pinModalDeviceMeta) pinModalDeviceMeta.textContent = metaText;
        if (pinModalSummary) { pinModalSummary.hidden = true; pinModalSummary.replaceChildren(); }
    } else if (pinModalSummary) {
        pinModalSummary.hidden = false;
        pinModalSummary.textContent = metaText;
    }
}

function closePinModal() {
    if (!pinModalBackdrop) return;
    pinModalBackdrop.hidden = true;
    if (pinModalForm) {
        pinModalForm.elements.pin.value = '';
        pinModalForm.elements.pin_confirm.value = '';
    }
    if (pinModalReauth) pinModalReauth.elements.password.value = '';
}

function openPinModal(targetDeviceId = '') {
    if (!pinModalBackdrop || !pinModalDevice) {
        const target = targetDeviceId ? `v1-auth.html?device_id=${encodeURIComponent(targetDeviceId)}` : 'v1-auth.html';
        location.href = target;
        return;
    }
    setSidebarOpen(false);
    pinModalDevice.replaceChildren();
    if (!latestDevices.length) {
        pinModalDevice.append(node('option', 'Chưa có thiết bị nào cho hồ sơ này', {value: ''}));
        pinModalDevice.value = '';
    } else {
        for (const dev of latestDevices) {
            const devName = formatDeviceName(dev, latestDevices, selectedChildName());
            pinModalDevice.append(node('option', devName, {value: dev.id}));
        }
        const preferred = targetDeviceId && latestDevices.some(d => d.id === targetDeviceId)
            ? targetDeviceId
            : (device.value || latestDevices[0].id);
        pinModalDevice.value = preferred;
    }
    const singleDevice = latestDevices.length === 1;
    if (pinModalDeviceRow) pinModalDeviceRow.hidden = singleDevice;
    if (pinModalDeviceReadonly) pinModalDeviceReadonly.hidden = !singleDevice;
    if (singleDevice && pinModalDeviceName) {
        const onlyDev = latestDevices[0];
        pinModalDeviceName.textContent = formatDeviceName(onlyDev, latestDevices, selectedChildName());
    }
    const chosenDev = latestDevices.find(d => d.id === pinModalDevice.value) || null;
    if (pinModalTitle) {
        pinModalTitle.textContent = chosenDev?.has_pin ? 'Đổi mã PIN cho Góc của con' : 'Đặt mã PIN cho Góc của con';
    }
    if (pinModalSubmit) {
        pinModalSubmit.textContent = chosenDev?.has_pin ? 'Cập nhật mã PIN' : 'Tạo mã PIN';
    }
    updatePinModalSummary();
    setPinModalFeedback('', 'info');
    if (pinModalChildCard) pinModalChildCard.hidden = true;
    const needsAuth = !api.csrf;
    if (pinModalReauth) pinModalReauth.hidden = !needsAuth;
    if (pinModalForm) pinModalForm.hidden = needsAuth;
    pinModalBackdrop.hidden = false;
    if (needsAuth) pinModalReauth?.elements?.password?.focus?.();
    else pinModalForm?.elements?.pin?.focus?.();
}

pinModalDevice?.addEventListener('change', () => {
    updatePinModalSummary();
    const chosenDev = latestDevices.find(d => d.id === pinModalDevice.value) || null;
    if (pinModalTitle) {
        pinModalTitle.textContent = chosenDev?.has_pin ? 'Đổi mã PIN cho Góc của con' : 'Đặt mã PIN cho Góc của con';
    }
    if (pinModalSubmit) {
        pinModalSubmit.textContent = chosenDev?.has_pin ? 'Cập nhật mã PIN' : 'Tạo mã PIN';
    }
});
pinModalClose?.addEventListener('click', closePinModal);
pinModalCancel?.addEventListener('click', closePinModal);
pinModalDone?.addEventListener('click', closePinModal);
pinModalEditAgain?.addEventListener('click', () => {
    if (pinModalChildCard) pinModalChildCard.hidden = true;
    if (pinModalForm) pinModalForm.hidden = false;
    setPinModalFeedback('', 'info');
    pinModalForm?.elements?.pin?.focus?.();
});
pinModalBackdrop?.addEventListener('click', event => {
    if (event.target === pinModalBackdrop) closePinModal();
});
pinModalCopyUrl?.addEventListener('click', () => {
    const targetId = pinModalDevice?.value || '';
    if (targetId) copyChildPortalUrl(targetId);
});
pinSettingsLink?.addEventListener('click', event => {
    if (!pinModalBackdrop) return;
    event.preventDefault();
    openPinModal(device.value);
});

pinModalReauth?.addEventListener('submit', event => {
    event.preventDefault();
    run(async () => {
        const values = Object.fromEntries(new FormData(event.target));
        await api.login('auth/login', values);
        event.target.elements.password.value = '';
        pinModalReauth.hidden = true;
        if (pinModalForm) pinModalForm.hidden = false;
        setPinModalFeedback('Đã xác nhận lại tài khoản phụ huynh. Bạn có thể lưu mã PIN ngay.', 'success');
        pinModalForm?.elements?.pin?.focus?.();
    });
});

pinModalForm?.addEventListener('submit', event => {
    event.preventDefault();
    run(async () => {
        const devId = (pinModalDevice?.value || '').trim();
        if (!devId) {
            setPinModalFeedback('Vui lòng chọn thiết bị cần đặt mã PIN.', 'error');
            return;
        }
        const pinVal = (pinModalForm.elements.pin.value || '').trim();
        const pinConfirm = (pinModalForm.elements.pin_confirm.value || '').trim();
        if (!/^[0-9]{6,12}$/.test(pinVal)) {
            setPinModalFeedback('Mã PIN phải gồm từ 6 đến 12 chữ số.', 'error');
            return;
        }
        if (pinVal !== pinConfirm) {
            setPinModalFeedback('Mã PIN xác nhận không khớp. Vui lòng nhập lại.', 'error');
            return;
        }
        if (pinModalSubmit) pinModalSubmit.disabled = true;
        setPinModalFeedback('Đang lưu mã PIN mới…', 'info');
        try {
            const devObj = latestDevices.find(d => d.id === devId);
            const devDisplayName = devObj ? formatDeviceName(devObj, latestDevices, selectedChildName()) : 'thiết bị đã chọn';
            const wasUpdate = Boolean(devObj?.has_pin);
            await api.call(`devices/${encodeURIComponent(devId)}/child-pin`, {pin: pinVal}, 'PUT');
            pinModalForm.elements.pin.value = '';
            pinModalForm.elements.pin_confirm.value = '';
            await syncDevices({loadOnSelectionChange: false});
            updatePinModalSummary();
            renderAllOverviewAndReports();
            setPinModalFeedback('', 'info');
            if (pinModalSuccessTitle) {
                pinModalSuccessTitle.textContent = wasUpdate
                    ? `✓ Đã cập nhật mã PIN cho ${devDisplayName}`
                    : `✓ Đã tạo mã PIN cho ${devDisplayName}`;
            }
            if (pinModalChildCard && pinModalChildUrl) {
                const remoteOrigin = await resolveRemoteChildOrigin();
                pinModalChildUrl.textContent = buildChildPortalUrl(devId, remoteOrigin);
                pinModalForm.hidden = true;
                pinModalChildCard.hidden = false;
                pinModalCopyUrl?.focus?.();
            }
            message('Đã cập nhật mã PIN cho Góc của con.', 'success');
        } catch (err) {
            if (isStaleSessionError(err) && pinModalReauth) {
                pinModalReauth.hidden = false;
                pinModalForm.hidden = true;
                setPinModalFeedback('Phiên đăng nhập cần xác nhận lại trước khi lưu mã PIN.', 'error');
                pinModalReauth.elements.password?.focus?.();
                return;
            }
            setPinModalFeedback(err?.message || 'Không thể lưu mã PIN.', 'error');
            throw err;
        } finally {
            if (pinModalSubmit) pinModalSubmit.disabled = false;
        }
    });
});

async function quickPublishInitialPolicy(targetDeviceId) {
    const devId = targetDeviceId || device.value;
    if (!devId) throw Error('Hãy chọn thiết bị trước.');
    const res = await api.call(`devices/${encodeURIComponent(devId)}/policy`);
    if (res?.published) {
        message('Thiết bị này đã có quy tắc bảo vệ.', 'info');
        await Promise.all([syncDevices({loadOnSelectionChange: false}), loadPolicy()]);
        renderAllOverviewAndReports();
        return;
    }
    const payload = buildInitialPolicyPayload(res.policy, 'primary_6_11');
    await api.call(`devices/${encodeURIComponent(devId)}/policy`, payload, 'PUT');
    if ([...device.options].some(opt => opt.value === devId)) device.value = devId;
    await Promise.all([syncDevices({loadOnSelectionChange: false}), loadPolicy(), commands()]);
    renderAllOverviewAndReports();
    message('Đã áp dụng quy tắc bảo vệ mặc định (6–11 tuổi). Máy tính của con sẽ hoàn tất thiết lập trong giây lát.', 'success');
}

function closeBindingView({restoreWorkspace = true} = {}) {
    if (!bindingView.active && bindingViewEl.hidden) return;
    bindingView.close();
    bindingViewEl.hidden = true;
    if (restoreWorkspace && api.csrf) workspace.hidden = false;
}

async function openBindingView({mode = 'new', repairDeviceId = null, repairBaselineSeen = null, existingPairing = null} = {}) {
    if (!child.value) throw Error('Hãy tạo và chọn hồ sơ trẻ trước khi kết nối thiết bị.');
    setSidebarOpen(false);
    const baselineIds = latestDevices.map(row => row.id);
    workspace.hidden = true;
    bindingViewEl.hidden = false;
    if (typeof window !== 'undefined' && typeof window.scrollTo === 'function') window.scrollTo(0, 0);
    const pairing = await bindingView.open({
        childId: child.value,
        childName: selectedChildName(),
        mode,
        repairDeviceId,
        repairBaselineSeen,
        baselineIds,
        existingPairing,
    });
    if (pairing && pairing.code) {
        document.querySelector('#pairing').textContent = mode === 'repair'
            ? `Mã kết nối lại: ${pairing.code} (hiệu lực 10 phút). Phiên đăng nhập và mã PIN cũ của thiết bị đã bị thu hồi.`
            : `Mã kết nối: ${pairing.code} (hiệu lực 10 phút). Đối chiếu vân tay SHA-256 chứng chỉ máy chủ trước khi nhập mã trên máy con.`;
        message(mode === 'repair'
            ? 'Đã thu hồi phiên cũ và tạo mã kết nối lại (hiệu lực 10 phút).'
            : 'Đã tạo mã kết nối 8 ký tự (hết hạn sau 10 phút).', mode === 'repair' ? 'warning' : 'success');
    }
}

function choices(input, values, label) {
    input.replaceChildren(...values.map(value => node('option', label(value), {value: value.id})));
}

function syncReportDeviceOptions(rows) {
    if (!reportDeviceFilterEl) return;
    const prev = reportDeviceFilterEl.value || '';
    const childNm = selectedChildName();
    const options = [node('option', 'Tất cả thiết bị của con', {value: ''})];
    for (const row of rows || []) {
        options.push(node('option', formatDeviceName(row, rows, childNm), {value: row.id}));
    }
    reportDeviceFilterEl.replaceChildren(...options);
    reportDeviceFilterEl.value = (rows || []).some(r => r.id === prev) ? prev : '';
}

function updatePolicySyncBadges() {
    const sync = policySyncSummary(latestSelectedDevice, latestPolicyEnvelope);
    for (const badge of [policySyncBadge, policySyncBadgeApps]) {
        if (!badge) continue;
        badge.className = `badge ${editor.dirty ? 'badge-warning' : sync.cls}`;
        badge.textContent = editor.dirty ? 'Có thay đổi chưa lưu' : sync.label;
    }
    const ssBadge = document.querySelector('#safesearch-overall-badge');
    if (ssBadge) {
        const published = Boolean(latestPolicyEnvelope?.published);
        ssBadge.className = `badge ${published ? (sync.state === 'synced' ? 'badge-applied' : 'badge-pending') : 'badge-neutral'}`;
        ssBadge.textContent = published ? (sync.state === 'synced' ? 'Đang áp dụng' : 'Chờ đồng bộ') : 'Chưa áp dụng';
    }
}

function updateConnectionBadge() {
    if (!deviceConnBadge) return;
    // The topbar device selector already displays the active device's online/offline status.
    // Only show this title badge when Reports is aggregating multiple devices (distinct scope).
    if (activeTab === 'reports' && !(reportDeviceFilterEl?.value || '') && latestDevices.length > 1) {
        deviceConnBadge.hidden = false;
        deviceConnBadge.className = 'badge badge-neutral';
        deviceConnBadge.textContent = `Tổng hợp ${latestDevices.length} thiết bị`;
        deviceConnBadge.title = 'Đang xem báo cáo gộp tất cả thiết bị của con';
    } else {
        deviceConnBadge.hidden = true;
    }
    if (pinSettingsLink) {
        pinSettingsLink.href = device.value
            ? `v1-auth.html?device_id=${encodeURIComponent(device.value)}`
            : 'v1-auth.html';
    }
    if (deleteChildNameEl) {
        deleteChildNameEl.textContent = selectedChildName() || 'hồ sơ đang chọn';
    }
    updatePolicySyncBadges();
}

async function resolveRemoteChildOrigin({forceRefresh = false} = {}) {
    if (!forceRefresh && cachedRemoteChildOrigin) return cachedRemoteChildOrigin;
    try {
        const info = await api.call('server/binding-info');
        const resolved = extractValidatedRemoteOrigin(info);
        if (resolved) {
            cachedRemoteChildOrigin = resolved;
            return resolved;
        }
    } catch {
        // Fall back to current page origin when server/binding-info is unavailable.
    }
    return location.origin;
}

function buildChildPortalUrl(targetDeviceId, origin = cachedRemoteChildOrigin || location.origin) {
    return buildRemoteChildPortalUrl(targetDeviceId, origin, location.origin);
}

function copyChildPortalUrl(targetDeviceId) {
    if (!targetDeviceId) throw Error('Hãy chọn thiết bị trước.');
    return resolveRemoteChildOrigin().then(origin => {
        const childUrl = buildChildPortalUrl(targetDeviceId, origin);
        if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
            return navigator.clipboard.writeText(childUrl).then(
                () => message(`Đã sao chép liên kết Góc của con: ${childUrl}`, 'success'),
                () => message(`Mở liên kết này trên trình duyệt máy con: ${childUrl}`, 'info'),
            );
        }
        message(`Mở liên kết này trên trình duyệt máy con: ${childUrl}`, 'info');
    });
}

async function handleRepairDevice(dev, devName) {
    if (!dev?.id) return;
    if (!window.confirm(`Ghép đôi lại "${devName}"?\n\nPhiên kết nối và mã PIN hiện tại của thiết bị này sẽ bị thu hồi và thay bằng mã kết nối mới có hiệu lực 10 phút.`)) return;
    const result = await api.call(`devices/${encodeURIComponent(dev.id)}/pairing`, {});
    await refresh();
    await openBindingView({
        mode: 'repair',
        repairDeviceId: dev.id,
        repairBaselineSeen: dev.last_seen ?? null,
        existingPairing: result,
    });
}

async function handleRevokeDevice(dev, devName) {
    if (!dev?.id) return;
    if (!window.confirm(`Gỡ kết nối "${devName}"?\n\nThiết bị này sẽ ngừng nhận quy tắc mới; mã PIN và phiên tiện ích trình duyệt trên máy sẽ bị vô hiệu hóa ngay lập tức.`)) return;
    await api.call(`devices/${encodeURIComponent(dev.id)}`, undefined, 'DELETE');
    document.querySelector('#pairing').textContent = '';
    message(`Đã gỡ kết nối "${devName}" và thu hồi quyền truy cập.`, 'warning');
    await loadChild();
}

function isPolicyNavigationButton(button) {
    if (!button) return false;
    return button.id === 'policy-discard'
        || button.getAttribute?.('role') === 'tab'
        || Boolean(button.dataset?.subtab)
        || Boolean(button.dataset?.scheduleMode);
}

function resetDeviceScopedState() {
    policyGeneration++;
    commandsGeneration++;
    deviceAppsGeneration++;
    latestDeviceApps = [];
    latestPolicyEnvelope = null;
    latestCommands = [];
    editor.current = null;
    editor.setDirty(false);
    editor.setDeviceAppInventory({loaded: false, loading: false, apps: [], error: ''});
    renderCommandHistoryTable(document.querySelector('#commands'), []);
    renderCommandHistoryTable(deviceCommandsListEl, []);
}

function resetParentSessionWorkspace({statusMessage = '', statusState = 'info'} = {}) {
    setSidebarOpen(false);
    closeProfileModal();
    closeAddAppModal();
    closePinModal();
    closeExceptionModal();
    closeBindingView({restoreWorkspace: false});
    reportDatePicker?.close?.();
    appliedReportFilter = {mode: 'preset', days: 7, startIso: ''};
    if (reportRangeEl) reportRangeEl.value = '7';
    if (reportCustomDaysEl) reportCustomDaysEl.value = '7';
    if (reportStartEl) reportStartEl.value = '';
    syncCustomDateControls(false);
    setReportFilterError('');
    cachedRemoteChildOrigin = '';
    generation++;
    deviceGeneration++;
    resetDeviceScopedState();
    editor.setDetectedApps([]);
    isLoadingChild = false;
    lastLoadError = '';
    lastDevicesRenderKey = '';
    lastTransparencySig = '';
    lastPendingRequestKey = '';
    lastHeartbeatKey = '';
    lastFilteredReportError = '';
    latestChildren = [];
    latestDevices = [];
    latestSelectedDevice = null;
    latestReport = null;
    latestFilteredReport = null;
    latestAudit = [];
    latestRequests = [];
    updateRequestCounts([]);
    workspace.hidden = true;
    if (headerActions) headerActions.hidden = true;
    if (authScreen) authScreen.hidden = false;
    document.querySelector('#login').hidden = false;
    for (const id of ['reports-view', 'request-controls', 'commands', 'device-commands-list', 'devices-list', 'enrollment-records', 'audit-history', 'schedule', 'schedule-mobile', 'app-rules', 'app-group-rules', 'domain-rules', 'category-rules', 'child', 'device', 'deletions', 'quota-cards', 'overview-chart-card', 'overview-apps-card', 'overview-requests-card']) {
        document.querySelector('#' + id)?.replaceChildren();
    }
    device.value = '';
    deviceStatus.textContent = '';
    policyForm.reset();
    document.querySelector('#pairing').textContent = '';
    if (statusMessage) message(statusMessage, statusState);
}

function updateDeviceButtons({force = false} = {}) {
    document.querySelectorAll('[data-command], #open-exception-modal-btn, #policy button, #exception button[type="submit"]').forEach(button => {
        if (isPolicyNavigationButton(button)) return;
        button.disabled = !device.value;
    });
    updateConnectionBadge();
    if (devicesListEl) {
        const renderKey = `${device.value}|${selectedChildName()}|` + latestDevices.map(d =>
            `${d.id}:${d.last_seen || 0}:${deviceConnectionState(d).state}:${d.latest_policy_version ?? ''}:${d.latest_policy_issued_at || ''}:${d.pending_commands_count || 0}:${d.manual_lock_state || ''}:${d.has_pin ? 1 : 0}`
        ).join(',');
        if (!force && renderKey === lastDevicesRenderKey) return;
        lastDevicesRenderKey = renderKey;
        renderDevicesList(devicesListEl, {
            devices: latestDevices,
            selectedDeviceId: device.value,
            childName: selectedChildName(),
            onSelectDevice: devId => run(async () => {
                if (device.value === devId) return;
                device.value = devId;
                latestSelectedDevice = latestDevices.find(d => d.id === devId) || null;
                resetDeviceScopedState();
                if (latestRequests.length && !hasActiveRequestDraft(requestControlsEl)) renderRequestsInboxView();
                await Promise.all([syncDevices({loadOnSelectionChange: false}), loadPolicy(), commands()]);
                renderAllOverviewAndReports();
            }),
            onCopyChildLink: devId => run(() => copyChildPortalUrl(devId)),
            onOpenPin: devId => openPinModal(devId),
            onRepairDevice: (dev, name) => run(() => handleRepairDevice(dev, name)),
            onRevokeDevice: (dev, name) => run(() => handleRevokeDevice(dev, name)),
        });
    }
}

function updateRequestCounts(requests) {
    const all = requests || [];
    const counts = {
        pending: all.filter(r => r.status === 'pending').length,
        approved: all.filter(r => r.status === 'approved').length,
        closed: all.filter(r => r.status === 'denied' || r.status === 'answered').length,
        all: all.length,
    };
    if (pendingReqBadge) {
        pendingReqBadge.textContent = String(counts.pending);
        pendingReqBadge.hidden = counts.pending === 0;
    }
    if (topbarReqCount) {
        topbarReqCount.textContent = String(counts.pending);
        topbarReqCount.hidden = counts.pending === 0;
    }
    for (const [key, count] of Object.entries(counts)) {
        const el = document.querySelector(`#req-count-${key}`);
        if (el) {
            el.textContent = String(count);
            el.hidden = count === 0;
        }
    }
}

function hasActiveRequestDraft(controls) {
    if (!controls) return false;
    if (document.activeElement && controls.contains(document.activeElement)) return true;
    return [...controls.querySelectorAll('input, textarea')].some(el => Boolean(el.value && el.value.trim()));
}

function renderRequestsInboxView() {
    if (!requestControlsEl) return;
    renderUnifiedRequestsInbox(requestControlsEl, {
        requests: latestRequests,
        filter: subtabs.requests,
        childName: selectedChildName(),
        devices: latestDevices,
        deviceApps: latestDeviceApps,
        selectedDeviceId: device.value,
        onSubmitReview: ({request, action, feedback, domain, processName, sha256, selectedDeviceId, submitButton}) => run(async () => {
            if (submitButton) submitButton.disabled = true;
            message('Đang lưu phản hồi…', 'info');
            try {
                const cleanedFeedback = String(feedback || '').trim();
                if (action === 'reply' && !cleanedFeedback) {
                    throw Error('Hãy nhập lời nhắn gửi con trước khi gửi.');
                }
                const payload = {action, feedback: cleanedFeedback};
                if (['unlock', 'add_15m', 'allow_domain', 'allow_app'].includes(action)) {
                    payload.device_id = request.device_id || selectedDeviceId;
                }
                if (action === 'allow_domain') {
                    const resolvedDomain = String(domain || request.domain || '').trim().toLowerCase().replace(/\.+$/, '');
                    if (!resolvedDomain) throw Error('Hãy nhập tên miền cần cho phép.');
                    payload.domain = resolvedDomain;
                }
                if (action === 'allow_app') {
                    const resolvedProc = String(processName || request.app_process_name || '').trim();
                    const resolvedSha = String(sha256 || request.app_sha256 || '').trim().toLowerCase();
                    if (!PROCESS_NAME_RE.test(resolvedProc) || !/^[a-f0-9]{64}$/.test(resolvedSha)) {
                        throw Error('Cần chọn đúng ứng dụng đã xác minh (tên tệp .exe và mã SHA-256).');
                    }
                    payload.process_name = resolvedProc;
                    payload.sha256 = resolvedSha;
                }
                await api.call(`children/${encodeURIComponent(child.value)}/requests/${request.request_id}/review`, payload);
                message('Đã lưu quyết định và gửi phản hồi cho con.', 'success');
                await Promise.all([refresh(), loadPolicy()]);
            } finally { if (submitButton) submitButton.disabled = false; }
        }),
    });
}

function renderReportsView() {
    const devFilter = reportDeviceFilterEl?.value || '';
    const matchedDev = devFilter ? latestDevices.find(d => d.id === devFilter) : latestSelectedDevice;
    const devLabel = devFilter && matchedDev
        ? formatDeviceName(matchedDev, latestDevices, selectedChildName())
        : 'Tất cả thiết bị của con';
    const tz = activeHouseholdTimeZone();
    const activeReport = lastFilteredReportError ? null : (latestFilteredReport || latestReport);
    if (reportRangeSummaryEl) {
        const daysList = activeReport?.daily || [];
        if (daysList.length >= 2) {
            reportRangeSummaryEl.textContent = `${formatViDate(daysList[0].day)} – ${formatViDate(daysList.at(-1).day)}`;
        } else if (daysList.length === 1) {
            reportRangeSummaryEl.textContent = formatViDate(daysList[0].day);
        } else {
            reportRangeSummaryEl.textContent = '';
        }
    }
    if (reportSyncMetaEl) {
        const syncedAt = activeReport?.last_synced_at || matchedDev?.last_seen || null;
        reportSyncMetaEl.textContent = syncedAt ? `Đồng bộ: ${formatTimestamp(syncedAt, tz)}` : '';
    }
    renderActivityReports(reportsViewEl, {
        report: activeReport,
        requests: latestRequests,
        devices: latestDevices,
        selectedDevice: matchedDev || null,
        subtab: subtabs.reports,
        deviceLabel: devLabel,
        loading: isLoadingChild,
        error: lastFilteredReportError || lastLoadError,
        onRetry: () => run(() => refresh()),
        onJumpRequests: () => activateTab('requests', 'pending'),
    });
}

function renderAllOverviewAndReports() {
    if (overviewErrorEl) {
        if (lastLoadError) {
            overviewErrorEl.hidden = false;
            overviewErrorEl.replaceChildren(node('span', `Không thể tải dữ liệu mới nhất: ${lastLoadError}`));
            const retryBtn = node('button', 'Thử lại', {type: 'button', class: 'btn-secondary', style: 'margin-left:10px;'});
            retryBtn.onclick = () => run(() => refresh());
            overviewErrorEl.append(retryBtn);
        } else {
            overviewErrorEl.hidden = true;
            overviewErrorEl.replaceChildren();
        }
    }

    const tz = activeHouseholdTimeZone();
    renderOverview({
        onboardingEl: onboardingCardEl,
        offlineBannerEl,
        activeContentEl: overviewActiveEl,
        quickControlsEl: overviewQuickControlsEl,
        contextSubEl: overviewContextSubEl,
        quotaCardsEl: quotaCards,
        policyPillEl: overviewPolicyPill,
        chartCardEl: overviewChartCard,
        appsCardEl: overviewAppsCard,
        requestsCardEl: overviewRequestsCard,
        childrenCount: latestChildren.length,
        childName: selectedChildName(),
        devices: latestDevices,
        report: latestReport,
        requests: latestRequests,
        selectedDevice: latestSelectedDevice,
        policyEnvelope: latestPolicyEnvelope,
        activeScheduleExceptionUntil: activeScheduleExceptionUntil(latestCommands),
        timeZone: tz,
        loading: isLoadingChild,
        onJumpTab: (tab, sub) => activateTab(tab, sub),
        onStartBinding: () => run(() => openBindingView({mode: 'new'})),
        onManageProfiles: openProfileModal,
        onOpenPin: devId => openPinModal(devId || device.value),
        onQuickPublishPolicy: devId => run(() => quickPublishInitialPolicy(devId)),
        onRepairDevice: dev => run(() => {
            const devName = formatDeviceName(dev, latestDevices, selectedChildName());
            return handleRepairDevice(dev, devName);
        }),
    });
    editor.setDetectedApps(latestReport?.top_apps || []);
    renderReportsView();
    renderEnrollmentRecords(enrollmentRecordsEl, latestAudit, {
        devices: latestDevices,
        childName: selectedChildName(),
    });
    renderAuditHistory(auditHistoryEl, latestAudit, {
        actionFilter: auditActionFilterEl?.value || '',
        childName: selectedChildName(),
        devices: latestDevices,
        timeZone: tz,
    });
}

async function syncDevices({loadOnSelectionChange = true} = {}) {
    const selectedChild = child.value, seq = ++deviceGeneration;
    const outcome = await refreshDeviceStatus(api, selectedChild, device, deviceStatus, {
        isCurrent: () => seq === deviceGeneration && selectedChild === child.value,
        childName: selectedChildName(),
    });
    if (outcome.stale) return outcome;
    latestDevices = outcome.rows || [];
    latestSelectedDevice = outcome.currentRow || null;
    syncReportDeviceOptions(latestDevices);
    updateDeviceButtons();
    if (loadOnSelectionChange && outcome.selectedChanged) {
        resetDeviceScopedState();
        if (latestRequests.length && !hasActiveRequestDraft(requestControlsEl)) renderRequestsInboxView();
        if (outcome.selected) await Promise.all([loadPolicy(), commands()]);
    }
    if (bindingView.active) bindingView.updateDevices(latestDevices);
    return outcome;
}

async function commands() {
    const overviewHolder = document.querySelector('#commands');
    if (!device.value) {
        commandsGeneration++;
        latestCommands = [];
        renderCommandHistoryTable(overviewHolder, []);
        renderCommandHistoryTable(deviceCommandsListEl, []);
        return;
    }
    const selectedChild = child.value, selected = device.value, seq = ++commandsGeneration;
    const rows = await api.call(devicePath() + '/commands');
    if (seq !== commandsGeneration || selectedChild !== child.value || selected !== device.value) return;
    latestCommands = rows;
    const tz = activeHouseholdTimeZone();
    renderCommandHistoryTable(overviewHolder, rows.slice(-6), {timeZone: tz});
    renderCommandHistoryTable(deviceCommandsListEl, rows, {timeZone: tz});
}

async function deletions() {
    await loadWipes(api, document.querySelector('#deletions'));
}

function buildReportQuery(days, startVal, deviceFilterVal) {
    const params = new URLSearchParams({days: String(days)});
    if (startVal) params.set('start', startVal);
    if (deviceFilterVal) params.set('device_id', deviceFilterVal);
    return params.toString();
}

async function refreshTransparency({background = false} = {}) {
    if (!child.value) return;
    const selected = child.value, seq = ++generation;
    const childPath = `children/${encodeURIComponent(selected)}`;
    const days = appliedReportFilter.days || 7;
    const startVal = appliedReportFilter.mode === 'custom' ? (appliedReportFilter.startIso || '') : '';
    const devFilterVal = reportDeviceFilterEl?.value || '';

    const needsSeparateFiltered = Boolean(devFilterVal || startVal);
    try {
        const [baseReport, filteredResult, audit, requests] = await Promise.all([
            api.call(`${childPath}/reports?days=${days}`),
            needsSeparateFiltered
                ? api.call(`${childPath}/reports?${buildReportQuery(days, startVal, devFilterVal)}`)
                    .then(data => ({data, error: ''}))
                    .catch(err => ({data: null, error: formatReportErrorMessage(err)}))
                : Promise.resolve({data: null, error: ''}),
            pages(api, `${childPath}/audit`),
            pages(api, `${childPath}/requests`),
        ]);
        if (seq !== generation || selected !== child.value) return;
        lastTransparencyPollAt = Date.now();
        lastLoadError = '';
        lastFilteredReportError = filteredResult.error || '';
        isLoadingChild = false;

        latestReport = baseReport;
        latestFilteredReport = needsSeparateFiltered ? filteredResult.data : baseReport;
        latestAudit = audit;
        latestRequests = requests;
        setReportFilterError(lastFilteredReportError);

        updateRequestCounts(requests);

        const sig = `${transparencySignature({report: latestFilteredReport || baseReport, audit, requests})}|${devFilterVal}|${startVal}|${days}|${lastFilteredReportError}`;
        if (!background || sig !== lastTransparencySig) {
            lastTransparencySig = sig;
            renderAllOverviewAndReports();
        }

        const pendingKey = requests.map(row => `${row.request_id}:${row.status}`).join(',');
        if (background && (pendingKey === lastPendingRequestKey || hasActiveRequestDraft(requestControlsEl))) {
            return;
        }
        lastPendingRequestKey = pendingKey;
        renderRequestsInboxView();
    } catch (err) {
        if (seq !== generation || selected !== child.value) return;
        isLoadingChild = false;
        lastLoadError = err?.message || 'Không thể tải dữ liệu từ máy chủ.';
        renderAllOverviewAndReports();
        if (!background) throw err;
    }
}

async function refresh({includeDevices = true} = {}) {
    await Promise.all(includeDevices ? [deletions(), syncDevices()] : [deletions()]);
    if (!child.value) return;
    await Promise.all([refreshTransparency({background: false}), commands()]);
}

async function loadDeviceApps({requestRefresh = false} = {}) {
    if (!device.value) {
        deviceAppsGeneration++;
        latestDeviceApps = [];
        editor.setDeviceAppInventory({loaded: false, loading: false, apps: [], error: ''});
        if (latestRequests.length && !hasActiveRequestDraft(requestControlsEl)) renderRequestsInboxView();
        return;
    }
    const selectedChild = child.value, id = device.value, seq = ++deviceAppsGeneration;
    editor.setDeviceAppInventory({
        loading: true,
        loaded: true,
        apps: requestRefresh ? latestDeviceApps : [],
        online: deviceConnectionState(latestSelectedDevice).state === 'online',
        error: '',
    });
    try {
        if (requestRefresh) {
            await api.call(`devices/${encodeURIComponent(id)}/apps/refresh`, {}).catch(() => null);
            await new Promise(resolve => setTimeout(resolve, 1500));
            if (seq !== deviceAppsGeneration || selectedChild !== child.value || id !== device.value) return;
        }
        const data = await api.call(`devices/${encodeURIComponent(id)}/apps`);
        if (seq !== deviceAppsGeneration || selectedChild !== child.value || id !== device.value) return;
        latestDeviceApps = Array.isArray(data?.apps) ? data.apps : [];
        editor.setDeviceAppInventory({
            loading: false,
            loaded: true,
            updated_at: data?.updated_at ?? null,
            online: Boolean(data?.online),
            apps: latestDeviceApps,
            error: '',
        });
        if (latestRequests.length && !hasActiveRequestDraft(requestControlsEl)) {
            renderRequestsInboxView();
        }
    } catch (err) {
        if (seq !== deviceAppsGeneration || selectedChild !== child.value || id !== device.value) return;
        editor.setDeviceAppInventory({
            loading: false,
            loaded: true,
            apps: latestDeviceApps,
            error: err?.message || 'Không thể tải danh sách ứng dụng.',
        });
    }
}

async function loadPolicy() {
    const selectedChild = child.value, id = device.value, seq = ++policyGeneration;
    editor.current = null;
    latestPolicyEnvelope = null;
    if (id) {
        const result = await api.call(`devices/${encodeURIComponent(id)}/policy`);
        if (seq !== policyGeneration || selectedChild !== child.value || id !== device.value) return;
        latestPolicyEnvelope = result;
        editor.load(result);
        loadDeviceApps();
    }
    updatePolicySyncBadges();
}

async function loadChild() {
    closeBindingView({restoreWorkspace: Boolean(api.csrf)});
    generation++; deviceGeneration++;
    resetDeviceScopedState();
    editor.setDetectedApps([]);
    isLoadingChild = Boolean(child.value);
    lastLoadError = '';
    latestDevices = []; latestSelectedDevice = null;
    latestReport = null; latestFilteredReport = null; latestAudit = []; latestRequests = [];
    lastTransparencySig = ''; lastPendingRequestKey = ''; lastHeartbeatKey = '';
    lastDevicesRenderKey = ''; lastFilteredReportError = '';
    if (requestControlsEl) requestControlsEl.replaceChildren();
    if (auditHistoryEl) auditHistoryEl.replaceChildren();
    if (enrollmentRecordsEl) enrollmentRecordsEl.replaceChildren();
    if (devicesListEl) devicesListEl.replaceChildren();
    updateRequestCounts([]);
    device.replaceChildren(); device.value = ''; deviceStatus.textContent = '';
    if (reportDeviceFilterEl) { reportDeviceFilterEl.replaceChildren(node('option', 'Tất cả thiết bị của con', {value: ''})); reportDeviceFilterEl.value = ''; }
    appliedReportFilter = {mode: 'preset', days: 7, startIso: ''};
    if (reportRangeEl) reportRangeEl.value = '7';
    if (reportCustomDaysEl) reportCustomDaysEl.value = '7';
    if (reportStartEl) reportStartEl.value = '';
    syncCustomDateControls(false);
    setReportFilterError('');
    document.querySelectorAll('[data-command], #open-exception-modal-btn, #policy button, #exception button[type="submit"], #pair, #delete-child').forEach(button => {
        if (isPolicyNavigationButton(button)) return;
        button.disabled = !child.value;
    });
    updateConnectionBadge();
    renderAllOverviewAndReports();
    await deletions();
    document.querySelector('#pairing').textContent = '';
    if (!child.value) {
        isLoadingChild = false;
        renderAllOverviewAndReports();
        return;
    }
    const outcome = await syncDevices({loadOnSelectionChange: false});
    if (outcome.stale) return;
    await Promise.all([loadPolicy(), refresh({includeDevices: false})]);
}

async function children() {
    latestChildren = await api.call('children');
    choices(child, latestChildren, row => row.name);
    await loadChild();
}

const loginForm = document.querySelector('#login');
const loginSubmit = loginForm.querySelector('button[type="submit"], button:not([type="button"])');
const scriptWarning = document.querySelector('#script-warning');
loginForm.onsubmit = event => {
    event.preventDefault();
    run(async () => {
        const form = event.target;
        message('Đang đăng nhập…', 'info');
        await api.login('auth/login', Object.fromEntries(new FormData(form)));
        form.elements.password.value = '';
        if (authScreen) authScreen.hidden = true;
        workspace.hidden = false;
        if (headerActions) headerActions.hidden = false;
        form.hidden = true;
        await children();
        message('Đã đăng nhập thành công.', 'success');
    });
};
if (loginSubmit) loginSubmit.disabled = false;
if (scriptWarning) scriptWarning.hidden = true;

document.querySelector('#logout').onclick = () => run(async () => {
    await api.logout();
    resetParentSessionWorkspace({statusMessage: 'Đã đăng xuất an toàn.', statusState: 'info'});
});

child.onchange = () => run(loadChild);
device.onchange = () => run(async () => {
    latestSelectedDevice = latestDevices.find(d => d.id === device.value) || null;
    resetDeviceScopedState();
    if (latestRequests.length && !hasActiveRequestDraft(requestControlsEl)) renderRequestsInboxView();
    await Promise.all([syncDevices({loadOnSelectionChange: false}), loadPolicy(), commands()]);
    renderAllOverviewAndReports();
});
document.querySelector('#refresh').onclick = () => run(async () => {
    message('Đang cập nhật dữ liệu…', 'info');
    await refresh();
    message('Đã cập nhật trạng thái và báo cáo mới nhất.', 'success');
});
reportRangeEl?.addEventListener('change', () => {
    const val = reportRangeEl.value;
    if (val === 'custom') {
        const customDays = Number(reportCustomDaysEl?.value || 7);
        if (reportStartEl && !reportStartEl.value.trim()) {
            const seedIso = appliedReportFilter.mode === 'custom' && appliedReportFilter.startIso
                ? appliedReportFilter.startIso
                : addDaysIso(activeHouseholdTodayIso(), -(customDays - 1));
            reportStartEl.value = formatIsoToViDate(seedIso);
        }
        syncCustomDateControls(true);
        reportStartEl?.focus?.();
        return;
    }
    const presetDays = [7, 28, 90].includes(Number(val)) ? Number(val) : 7;
    appliedReportFilter = {mode: 'preset', days: presetDays, startIso: ''};
    if (reportStartEl) reportStartEl.value = '';
    lastFilteredReportError = '';
    syncCustomDateControls(false);
    run(() => refreshTransparency({background: false}));
});

function applyCustomReportRange() {
    const days = Number(reportCustomDaysEl?.value || 7);
    const check = validateReportCustomRange({
        startText: reportStartEl?.value || '',
        days,
        todayIso: activeHouseholdTodayIso(),
    });
    if (!check.ok) {
        setReportFilterError(check.message);
        reportStartEl?.focus?.();
        return;
    }
    if (reportStartEl) reportStartEl.value = check.formattedStart;
    setReportFilterError('');
    lastFilteredReportError = '';
    appliedReportFilter = {mode: 'custom', days: check.days, startIso: check.startIso};
    reportDatePicker?.close?.();
    run(() => refreshTransparency({background: false}));
}

applyReportCustomBtn?.addEventListener('click', applyCustomReportRange);
reportStartEl?.addEventListener('input', () => setReportFilterError(''));
reportStartEl?.addEventListener('keydown', event => {
    if (event.key === 'Enter') {
        event.preventDefault();
        applyCustomReportRange();
    }
});
reportCustomDaysEl?.addEventListener('change', () => setReportFilterError(''));
reportDeviceFilterEl?.addEventListener('change', () => {
    updateConnectionBadge();
    run(() => refreshTransparency({background: false}));
});

document.querySelectorAll('[data-command]').forEach(button => {
    button.onclick = () => run(async () => {
        button.disabled = true;
        message('Đang gửi lệnh điều khiển…', 'info');
        try {
            await api.call(devicePath() + '/commands', {action: button.dataset.command});
            const conn = deviceConnectionState(latestSelectedDevice);
            message(conn.state === 'online'
                ? 'Lệnh đã được xếp hàng chờ máy con xác nhận áp dụng.'
                : 'Thiết bị đang ngoại tuyến — lệnh đã được xếp hàng chờ máy con và sẽ tự động áp dụng khi kết nối lại.', 'warning');
            await Promise.all([commands(), syncDevices({loadOnSelectionChange: false})]);
            renderAllOverviewAndReports();
        } finally { button.disabled = false; }
    });
});

exceptionFormEl.onsubmit = event => {
    event.preventDefault();
    if (exceptionSubmitting) return;
    run(async () => {
        if (!device.value) {
            setExceptionModalFeedback('Hãy chọn thiết bị trước khi áp dụng ngoại lệ lịch.', 'error');
            return;
        }
        const tz = activeHouseholdTimeZone();
        const check = validateScheduleException({
            dateText: exceptionDateEl?.value || '',
            timeText: exceptionTimeEl?.value || '',
            timeZone: tz,
            now: new Date(),
        });
        if (!check.ok) {
            setExceptionModalFeedback(check.message, 'error');
            if (check.field === 'time') exceptionTimeEl?.focus?.();
            else exceptionDateEl?.focus?.();
            return;
        }
        if (exceptionDateEl) exceptionDateEl.value = check.viDate;
        if (exceptionTimeEl) exceptionTimeEl.value = check.time24;

        // Re-verify right before sending so near-boundary timestamps never pass stale.
        const freshCheck = validateScheduleException({
            dateText: check.viDate,
            timeText: check.time24,
            timeZone: tz,
            now: new Date(),
        });
        if (!freshCheck.ok) {
            setExceptionModalFeedback(freshCheck.message, 'error');
            return;
        }

        exceptionSubmitting = true;
        if (exceptionModalSubmit) exceptionModalSubmit.disabled = true;
        setExceptionModalFeedback('');
        message('Đang gửi ngoại lệ lịch…', 'info');
        try {
            await api.call(devicePath() + '/commands', {
                action: 'schedule_exception',
                expires_at: freshCheck.expiresAtIso,
            });
            closeExceptionModal({restoreFocus: true});
            const conn = deviceConnectionState(latestSelectedDevice);
            message(
                conn.state === 'online'
                    ? `Đã xếp hàng ngoại lệ lịch đến ${freshCheck.displayLabel} chờ máy con xác nhận áp dụng.`
                    : `Thiết bị đang ngoại tuyến — ngoại lệ lịch đến ${freshCheck.displayLabel} đã được xếp hàng và sẽ áp dụng khi kết nối lại.`,
                'warning',
            );
            await Promise.all([commands(), refresh()]);
        } catch (err) {
            setExceptionModalFeedback(err?.message || 'Không thể gửi ngoại lệ lịch.', 'error');
            throw err;
        } finally {
            exceptionSubmitting = false;
            if (exceptionModalSubmit) exceptionModalSubmit.disabled = !device.value;
        }
    });
};

policyForm.onsubmit = event => {
    event.preventDefault();
    run(async () => {
        const check = editor.validateBeforePublish();
        if (!check.ok) {
            activateTab(check.tab, check.subtab || null);
            throw Error(check.message);
        }
        const selected = device.value, value = editor.value();
        if (value.device_id !== selected) throw Error('Hãy tải lại quy tắc cho thiết bị đang chọn.');
        message('Đang lưu và áp dụng quy tắc…', 'info');
        await api.call(devicePath() + '/policy', value, 'PUT');
        const conn = deviceConnectionState(latestSelectedDevice);
        message(conn.state === 'online'
            ? 'Đã lưu & áp dụng quy tắc mới. Thiết bị sẽ tự động cập nhật trong giây lát.'
            : 'Đã lưu quy tắc mới. Thiết bị sẽ tự động nhận quy tắc ngay khi kết nối lại.', 'success');
        await Promise.all([loadPolicy(), refresh()]);
    });
};

for (const [id, preset] of [['all-slots', 'all'], ['no-slots', 'none'], ['preset-school', 'school'], ['preset-daytime', 'daytime']]) {
    const button = document.querySelector('#' + id);
    if (button) button.onclick = () => editor.applySchedulePreset(preset);
}

document.querySelector('#new-child').onsubmit = event => {
    event.preventDefault();
    run(async () => {
        const created = await api.call('children', Object.fromEntries(new FormData(event.target)));
        event.target.reset();
        closeProfileModal();
        await children();
        if (created?.id && [...child.options].some(o => o.value === created.id)) {
            child.value = created.id;
            await loadChild();
        }
        message('Đã tạo hồ sơ trẻ mới.', 'success');
    });
};

document.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
        if (exceptionDatePicker?.isOpen?.()) {
            exceptionDatePicker.close({returnFocus: true});
        } else if (exceptionTimePicker?.isOpen?.()) {
            exceptionTimePicker.close({returnFocus: true});
        } else if (reportDatePicker?.isOpen?.()) {
            reportDatePicker.close({returnFocus: true});
        } else if (exceptionModalBackdrop && !exceptionModalBackdrop.hidden) {
            closeExceptionModal({restoreFocus: true});
        } else if (addAppModalBackdrop && !addAppModalBackdrop.hidden) {
            closeAddAppModal();
        } else if (pinModalBackdrop && !pinModalBackdrop.hidden) {
            closePinModal();
        } else if (profileModalBackdrop && !profileModalBackdrop.hidden) {
            closeProfileModal();
        } else if (sidebarEl?.classList.contains('is-open')) {
            setSidebarOpen(false);
            sidebarToggle?.focus?.();
        } else if (bindingView.active) {
            closeBindingView();
        }
    }
});

document.querySelector('#pair').onclick = () => run(() => openBindingView({mode: 'new'}));

// Poll device contact, delivery state, and usage reports without discarding unsaved policy or request drafts.
async function pollStatus() {
    if (!api.csrf || document.hidden || polling) return;
    polling = true;
    try {
        await Promise.all([syncDevices(), commands(), deletions()]);
        const heartbeatKey = latestDevices.map(row => `${row.id}:${row.last_seen || 0}:${row.pending_commands_count || 0}:${row.manual_lock_state || ''}`).join(',');
        const heartbeatChanged = heartbeatKey !== lastHeartbeatKey;
        lastHeartbeatKey = heartbeatKey;
        if (child.value && (heartbeatChanged || Date.now() - lastTransparencyPollAt >= 10000)) {
            await refreshTransparency({background: true});
        }
    } catch (err) {
        if (err?.status === 401 || isStaleSessionError(err)) {
            api.csrf = null;
            resetParentSessionWorkspace({
                statusMessage: err.message || 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.',
                statusState: 'error',
            });
        }
    } finally { polling = false; }
}
setInterval(() => { pollStatus(); }, 3000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) pollStatus(); });

document.querySelector('#delete-child').onclick = () => run(async () => {
    const selected = child.value;
    const childNm = selectedChildName();
    const button = document.querySelector('#delete-child');
    button.disabled = true;
    try {
        if (!await deleteProfile(api, selected, window.confirm.bind(window), childNm)) return;
        generation++; editor.current = null; editor.setDirty(false);
        policyForm.reset();
        for (const id of ['schedule', 'schedule-mobile', 'app-rules', 'app-group-rules', 'domain-rules', 'category-rules']) {
            document.querySelector('#' + id)?.replaceChildren();
        }
        await children();
        message('Đã xóa dữ liệu trên máy chủ và gửi lệnh xóa cục bộ tới thiết bị. Theo dõi trạng thái xác nhận bên dưới.', 'warning');
    } finally { button.disabled = !child.value; }
});
