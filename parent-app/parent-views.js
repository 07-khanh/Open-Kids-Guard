/**
 * Parent Dashboard view renderers for OpenGuard Kids (/parent/).
 * Renders state-aware Overview, analytical Activity Reports, unified Child Requests Inbox,
 * Device Management, and human-readable Audit History from verified backend data.
 * Never uses innerHTML; all untrusted strings go through textContent/text nodes.
 */
import {node} from '/assets/v1-api.js';
import {
    buildAppDisambiguationInfo,
    buildSvgBarChart,
    describeAuditEntry,
    formatDurationHuman,
    formatMinutesCompact,
    formatViDate,
    formatViDateTime,
    formatViShortDate,
    friendlyAppName,
    friendlyDuration,
    isSystemOrInternalApp,
    normalizeFriendlyAppLabel,
    normalizeReportAppLabel,
} from '/assets/v1-reports.js';
import {deviceConnectionState, formatDeviceName} from './device-status.js';
import {formatCommandAction, renderCommandBadge, renderOnboardingGuide} from './onboarding-guide.js';
import {OGK_TERMS} from '/assets/ogk-terminology.js';

const CATEGORY_LABELS = OGK_TERMS.categories;

const REQUEST_STATUS = {
    pending: [OGK_TERMS.requests.statuses.pending, 'badge-pending'],
    approved: [OGK_TERMS.requests.statuses.approved, 'badge-approved'],
    denied: [OGK_TERMS.requests.statuses.denied, 'badge-denied'],
    answered: [OGK_TERMS.requests.statuses.answered, 'badge-answered'],
};

const ROLE_LABELS = OGK_TERMS.audit.roles;

const LOCK_LABELS = {
    locked: [OGK_TERMS.enforcement.manualLocked, 'badge-warning'],
    unlocked: [OGK_TERMS.enforcement.manualUnlocked, 'badge-online'],
    normal: [OGK_TERMS.enforcement.scheduledAndLimited, 'badge-neutral'],
};

export {formatMinutesCompact};

export function formatMinutesText(seconds) {
    const total = Math.max(0, Math.round(Number(seconds) || 0));
    const hrs = Math.floor(total / 3600);
    const mins = Math.floor((total % 3600) / 60);
    if (total === 0) return '0 phút';
    return hrs > 0 ? (mins > 0 ? `${hrs} giờ ${mins} phút` : `${hrs} giờ`) : `${Math.round(total / 60)} phút`;
}

export function formatTimestamp(value, timeZone) {
    return formatViDateTime(value, timeZone);
}

function createDesktopSvg() {
    if (typeof document.createElementNS !== 'function') return null;
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('width', '22');
    svg.setAttribute('height', '22');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '1.9');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.setAttribute('aria-hidden', 'true');
    const rect = document.createElementNS(ns, 'rect');
    rect.setAttribute('x', '3'); rect.setAttribute('y', '4');
    rect.setAttribute('width', '18'); rect.setAttribute('height', '12'); rect.setAttribute('rx', '2');
    const p1 = document.createElementNS(ns, 'path');
    p1.setAttribute('d', 'M8 20h8M12 16v4');
    svg.append(rect, p1);
    return svg;
}

export function responsiveTable(headers, rows) {
    const wrap = node('div', undefined, {class: 'table-wrap'});
    const tbl = node('table', undefined, {class: 'responsive-table'});
    const headRow = node('tr');
    headers.forEach(label => headRow.append(node('th', label)));
    const thead = node('thead');
    thead.append(headRow);
    tbl.append(thead);
    const tbody = node('tbody');
    rows.forEach(row => {
        const tr = node('tr');
        row.forEach((cell, idx) => {
            const td = node('td', undefined, {'data-label': headers[idx] || ''});
            td.append(cell instanceof Node ? cell : document.createTextNode(String(cell ?? '—')));
            tr.append(td);
        });
        tbody.append(tr);
    });
    tbl.append(tbody);
    wrap.append(tbl);
    return wrap;
}

export {isSystemOrInternalApp};

function buildUnifiedRankList(items, {
    valueFn,
    formatFn,
    labelFn = null,
    subtleNoteFn = null,
    techDetailFn = null,
    showShare = false,
    showRank = true,
    tone = 'primary',
    emptyText = 'Chưa có dữ liệu.',
} = {}) {
    if (!items || !items.length) {
        return node('p', emptyText, {class: 'empty-state'});
    }
    const maxVal = Math.max(1, ...items.map(item => Number(valueFn(item)) || 0));
    const totalVal = Math.max(1, items.reduce((s, item) => s + (Number(valueFn(item)) || 0), 0));
    const list = node('div', undefined, {class: 'unified-rank-list'});
    items.forEach((item, index) => {
        const val = Number(valueFn(item)) || 0;
        const primaryLabel = labelFn ? labelFn(item) : item.subject;
        const subtleNote = subtleNoteFn ? subtleNoteFn(item) : '';
        const techText = techDetailFn ? techDetailFn(item) : '';
        const sharePct = Math.round((val / totalVal) * 100);
        // When share % is displayed, size the bar to actual share % so a 34% item does not visually imply 100%.
        const barPct = showShare
            ? Math.max(2, Math.min(100, sharePct))
            : Math.max(4, Math.min(100, Math.round((val / maxVal) * 100)));

        const rowWrap = node('div', undefined, {class: 'unified-rank-item'});
        const row = node('div', undefined, {class: `rank-row${showRank ? '' : ' no-rank'}${techText ? ' has-tech' : ''}`});
        if (showRank) {
            const numCls = tone === 'amber' ? 'rank-num tone-amber' : (tone === 'danger' ? 'rank-num tone-danger' : 'rank-num');
            row.append(node('span', String(index + 1), {class: numCls, 'aria-hidden': 'true'}));
        }

        const info = node('div', undefined, {class: 'rank-info'});
        const nameLine = node('div', undefined, {class: 'rank-name-line'});
        nameLine.append(node('span', primaryLabel, {class: 'rank-name', title: primaryLabel}));
        if (subtleNote) {
            nameLine.append(node('span', `(${subtleNote})`, {class: 'rank-subtle-note'}));
        }
        info.append(nameLine);
        const track = node('div', undefined, {class: 'rank-track'});
        const fillCls = tone === 'amber' ? 'rank-fill tone-amber' : (tone === 'danger' ? 'rank-fill tone-danger' : 'rank-fill');
        const fill = node('div', undefined, {class: fillCls});
        fill.style.width = `${barPct}%`;
        track.append(fill);
        info.append(track);

        const metrics = node('div', undefined, {class: 'rank-metrics'});
        metrics.append(node('span', formatFn(val), {class: 'rank-value'}));
        if (showShare) {
            metrics.append(node('span', `${sharePct}%`, {class: 'rank-share'}));
        }

        row.append(info, metrics);
        rowWrap.append(row);

        if (techText) {
            const tech = node('details', undefined, {class: 'rank-inline-disclosure'});
            const toggle = node('summary', '▾', {
                class: 'rank-chevron-btn',
                title: 'Xem chi tiết kỹ thuật',
                'aria-label': `Chi tiết kỹ thuật cho ${primaryLabel}`,
            });
            tech.append(toggle, node('div', techText, {class: 'rank-tech-body'}));
            rowWrap.append(tech);
        }
        list.append(rowWrap);
    });
    return list;
}

export function classifyRequestKind(reason, row = null) {
    const rk = row?.request_kind || '';
    if (rk === 'site_limit' || row?.block_kind === 'expired') {
        return {kind: 'time', workflowKind: 'site_limit', label: 'Hết giờ trang web', cls: 'badge-pending'};
    }
    if (rk === 'schedule' || row?.block_kind === 'curfew') {
        return {kind: 'unlock', workflowKind: 'schedule', label: 'Ngoài giờ cho phép', cls: 'badge-pending'};
    }
    if (rk === 'website' || (row?.domain && !['expired', 'daily', 'curfew'].includes(row?.block_kind))) {
        return {kind: 'appeal', workflowKind: 'website', label: 'Báo chặn nhầm', cls: 'badge-warning'};
    }
    if (rk === 'app' || (row?.target_type === 'app' && (row?.app_process_name || row?.subject))) {
        return {kind: 'appeal', workflowKind: 'app', label: 'Yêu cầu ứng dụng', cls: 'badge-warning'};
    }
    if (rk === 'time' || row?.block_kind === 'daily' || row?.target_type === 'time') {
        return {kind: 'time', workflowKind: 'time', label: 'Xin thêm giờ', cls: 'badge-pending'};
    }
    if (rk === 'unlock' || row?.target_type === 'unlock') {
        return {kind: 'unlock', workflowKind: 'unlock', label: 'Xin mở khóa', cls: 'badge-pending'};
    }
    if (rk === 'legacy_website') {
        return {kind: 'appeal', workflowKind: 'legacy_website', label: 'Báo chặn nhầm', cls: 'badge-neutral'};
    }
    if (rk === 'legacy_app') {
        return {kind: 'appeal', workflowKind: 'legacy_app', label: 'Yêu cầu ứng dụng', cls: 'badge-neutral'};
    }
    const text = String(reason || '').toLowerCase();
    if (/ứng dụng|\.exe\b|\bmy app\b/.test(text)) {
        return {kind: 'appeal', workflowKind: 'legacy_app', label: 'Yêu cầu ứng dụng', cls: 'badge-neutral'};
    }
    if (/chặn nhầm|bị chặn|mở trang|mở web|tên miền|trang web|website|blocked|unblock|appeal/.test(text)) {
        return {kind: 'appeal', workflowKind: 'legacy_website', label: 'Báo chặn nhầm', cls: 'badge-neutral'};
    }
    if (/thêm giờ|thêm thời gian|15 phút|hết giờ|gia hạn|more time|extra/.test(text)) {
        return {kind: 'time', workflowKind: 'time', label: 'Xin thêm giờ', cls: 'badge-pending'};
    }
    if (/mở khóa|mở máy|ngoài lịch|giờ nghỉ|unlock|curfew/.test(text)) {
        return {kind: 'unlock', workflowKind: 'unlock', label: 'Xin mở khóa', cls: 'badge-pending'};
    }
    return {kind: 'other', workflowKind: 'general', label: 'Yêu cầu của con', cls: 'badge-neutral'};
}

export function requestEffectPreview(action, {domain = '', processName = ''} = {}) {
    switch (action) {
        case 'add_15m':
            return {
                tone: 'success',
                text: 'Khi xác nhận: Cộng thêm 15 phút vào thời gian sử dụng hôm nay của con (chỉ áp dụng trong ngày, không cộng dồn sang ngày mai).',
            };
        case 'unlock':
            return {
                tone: 'success',
                text: 'Khi xác nhận: Gỡ trạng thái khóa thủ công trên thiết bị. Giới hạn ngày và lịch hàng tuần không thay đổi.',
            };
        case 'allow_domain':
            return {
                tone: 'info',
                text: `Khi xác nhận: Sẽ cho phép truy cập tên miền "${domain || '(chưa nhập)'}" và toàn bộ tên miền con trên thiết bị này (vẫn tuân theo giới hạn thời gian chung).`,
            };
        case 'allow_app':
            return {
                tone: 'info',
                text: `Khi xác nhận: Cập nhật quy tắc để cho phép ứng dụng "${processName || '(chưa nhập)'}" đã xác minh.`,
            };
        case 'deny':
            return {
                tone: 'danger',
                text: 'Khi xác nhận: Từ chối yêu cầu này và gửi lời nhắn giải thích cho con. Quy tắc hiện tại không thay đổi.',
            };
        default:
            return {
                tone: 'info',
                text: 'Khi xác nhận: Gửi lời nhắn phản hồi cho con. Quy tắc và thời gian sử dụng không thay đổi.',
            };
    }
}

export function policySyncSummary(deviceRow, policyEnvelope) {
    if (!deviceRow) {
        return {state: 'none', cls: 'badge-neutral', label: 'Chưa chọn thiết bị', detail: 'Chọn hoặc kết nối thiết bị Windows để cấu hình quy tắc.'};
    }
    if (!policyEnvelope || !policyEnvelope.published) {
        return {
            state: 'unpublished',
            cls: 'badge-pending',
            label: 'Chưa áp dụng quy tắc',
            detail: 'Đang hiển thị gợi ý mặc định cho trẻ 6–11 tuổi. Nhấn "Lưu & áp dụng" để kích hoạt.',
        };
    }
    const ver = policyEnvelope.policy?.policy_version;
    const issuedMs = policyEnvelope.policy?.issued_at ? Date.parse(policyEnvelope.policy.issued_at) : 0;
    const seenMs = deviceRow.last_seen ? deviceRow.last_seen * 1000 : 0;
    if (!seenMs) {
        return {
            state: 'waiting_device',
            cls: 'badge-pending',
            label: 'Đã lưu · Chờ thiết bị kết nối',
            detail: `Đã lưu quy tắc lúc ${formatTimestamp(policyEnvelope.policy?.issued_at)}. Thiết bị sẽ nhận ngay khi kết nối lần đầu.`,
        };
    }
    if (issuedMs && seenMs >= issuedMs) {
        return {
            state: 'synced',
            cls: 'badge-applied',
            label: 'Đã áp dụng',
            detail: `Quy tắc phiên bản ${ver} đã đồng bộ với thiết bị (kết nối gần nhất ${formatTimestamp(deviceRow.last_seen)}).`,
        };
    }
    return {
        state: 'pending_sync',
        cls: 'badge-pending',
        label: 'Đang chờ máy con đồng bộ',
        detail: `Quy tắc mới đã lưu lúc ${formatTimestamp(policyEnvelope.policy?.issued_at)} và sẽ tự động áp dụng khi máy con kết nối.`,
    };
}

/**
 * Determine whether the report actually has telemetry vs missing data (never show
 * missing telemetry as confirmed "0 phút").
 */
export function hasReportTelemetry(report, devices = [], selectedDevice = null) {
    if (!report) return false;
    if (typeof report.has_telemetry === 'boolean') return report.has_telemetry;
    const daily = report.daily || [];
    const anyActivity = daily.some(r =>
        (r.overall_seconds || 0) > 0
        || (r.app_seconds || 0) > 0
        || (r.domain_seconds || 0) > 0
        || (r.blocked_apps || 0) > 0
        || (r.blocked_domains || 0) > 0,
    ) || (report.top_apps?.length || 0) > 0 || (report.top_domains?.length || 0) > 0;
    if (anyActivity) return true;
    if (report.today_quota?.has_telemetry) return true;
    const anyConnected = selectedDevice
        ? Boolean(selectedDevice.last_seen)
        : (devices || []).some(d => Boolean(d?.last_seen));
    return anyConnected;
}

export function hasTodayTelemetry(report, selectedDevice = null, devices = []) {
    if (!report) return false;
    const q = report.today_quota;
    if (q && typeof q.has_telemetry === 'boolean') return q.has_telemetry;
    if (q && (q.used_seconds || 0) > 0) return true;
    const lastDay = report.daily?.at(-1);
    if (lastDay && typeof lastDay.has_telemetry === 'boolean') return lastDay.has_telemetry;
    if (lastDay && (lastDay.overall_seconds || 0) > 0) return true;
    const anyConnected = selectedDevice
        ? Boolean(selectedDevice.last_seen)
        : (devices || []).some(d => Boolean(d?.last_seen));
    return anyConnected;
}

function buildRankList(items, {valueFn, formatFn, labelFn = null, subLabelFn = null, tone = 'primary', emptyText = 'Chưa có dữ liệu.'} = {}) {
    if (!items || !items.length) {
        return node('p', emptyText, {class: 'empty-state'});
    }
    const maxVal = Math.max(1, ...items.map(item => Number(valueFn(item)) || 0));
    const list = node('div', undefined, {class: 'rank-list'});
    items.forEach((item, index) => {
        const val = Number(valueFn(item)) || 0;
        const primaryLabel = labelFn ? labelFn(item) : item.subject;
        const secondaryLabel = subLabelFn ? subLabelFn(item) : '';
        const row = node('div', undefined, {class: 'rank-row'});
        const numCls = tone === 'amber' ? 'rank-num tone-amber' : (tone === 'danger' ? 'rank-num tone-danger' : 'rank-num');
        row.append(node('span', String(index + 1), {class: numCls, 'aria-hidden': 'true'}));
        const info = node('div', undefined, {class: 'rank-info'});
        const titleEl = node('div', primaryLabel, {class: 'rank-name', title: item.subject});
        if (secondaryLabel && secondaryLabel.toLowerCase() !== primaryLabel.toLowerCase()) {
            titleEl.append(node('span', ` · ${secondaryLabel}`, {class: 'rank-sub'}));
        }
        info.append(titleEl);
        const track = node('div', undefined, {class: 'rank-track'});
        const fillCls = tone === 'amber' ? 'rank-fill tone-amber' : (tone === 'danger' ? 'rank-fill tone-danger' : 'rank-fill');
        const fill = node('div', undefined, {class: fillCls});
        fill.style.width = `${Math.max(4, Math.round((val / maxVal) * 100))}%`;
        track.append(fill);
        info.append(track);
        row.append(info, node('span', formatFn(val), {class: 'rank-value'}));
        list.append(row);
    });
    return list;
}

function buildSkeletonKpis() {
    const frag = document.createDocumentFragment();
    for (let i = 0; i < 4; i++) {
        const card = node('article', undefined, {class: 'kpi-card'});
        card.append(
            node('div', '', {class: 'skeleton', style: 'height:12px;width:90px;'}),
            node('div', '', {class: 'skeleton', style: 'height:28px;width:120px;margin-top:6px;'}),
            node('div', '', {class: 'skeleton', style: 'height:14px;width:80%;margin-top:6px;'}),
        );
        frag.append(card);
    }
    return frag;
}

/** 1. STATE-AWARE OVERVIEW RENDERER */
export function renderOverview({
    onboardingEl,
    offlineBannerEl,
    activeContentEl,
    quickControlsEl,
    contextSubEl,
    quotaCardsEl,
    policyPillEl,
    chartCardEl,
    appsCardEl,
    requestsCardEl,
    childrenCount = 0,
    childName = '',
    devices = [],
    report,
    requests,
    selectedDevice,
    policyEnvelope,
    activeScheduleExceptionUntil = null,
    timeZone = undefined,
    loading = false,
    onJumpTab,
    onStartBinding,
    onManageProfiles,
    onOpenPin,
    onQuickPublishPolicy,
    onRepairDevice,
}) {
    const published = Boolean(policyEnvelope?.published);
    const hasConnectedDevice = Boolean(selectedDevice?.last_seen);
    const onboardingSummary = onboardingEl
        ? renderOnboardingGuide(onboardingEl, {
            childrenCount,
            devices,
            selectedDevice,
            policyPublished: published,
            hasPin: selectedDevice?.has_pin,
            onManageProfiles,
            onStartBinding,
            onOpenRules: () => onJumpTab?.('screen-time'),
            onOpenPin,
            onQuickPublishPolicy,
            onRepairDevice,
        })
        : null;

    // First-time setup mode: show onboarding checklist prominently and hide noisy empty analytical cards
    const isFirstTimeSetup = !loading && (!childrenCount || !devices.length || (!hasConnectedDevice && !published));
    if (onboardingEl) {
        onboardingEl.hidden = loading || Boolean(onboardingSummary?.complete);
    }
    if (activeContentEl) {
        activeContentEl.hidden = isFirstTimeSetup;
    }

    // Offline contextual banner (only for previously connected devices currently offline)
    const conn = deviceConnectionState(selectedDevice);
    if (offlineBannerEl) {
        if (!loading && !isFirstTimeSetup && conn.state === 'offline') {
            offlineBannerEl.hidden = false;
            offlineBannerEl.replaceChildren();
            const devName = formatDeviceName(selectedDevice, devices, childName);
            const pendingCount = selectedDevice?.pending_commands_count || 0;
            const textWrap = node('div', undefined, {class: 'state-banner-copy'});
            textWrap.append(
                node('strong', `${devName} hiện đang ngoại tuyến`),
                node('p', `Kết nối gần nhất lúc ${formatTimestamp(selectedDevice.last_seen)}. Quy tắc đã lưu vẫn tiếp tục bảo vệ thiết bị khi không có mạng (tối đa 7 ngày).${pendingCount > 0 ? ` Hiện có ${pendingCount} lệnh đang chờ thực thi khi máy kết nối lại.` : ' Mọi lệnh điều khiển gửi lúc này sẽ tự động áp dụng khi máy kết nối lại.'}`),
            );
            offlineBannerEl.append(textWrap);
        } else {
            offlineBannerEl.hidden = true;
            offlineBannerEl.replaceChildren();
        }
    }

    if (isFirstTimeSetup) return;

    if (contextSubEl) {
        if (selectedDevice && conn.state === 'offline') {
            contextSubEl.hidden = false;
            contextSubEl.textContent = `Đồng bộ gần nhất ${formatTimestamp(selectedDevice.last_seen)}`;
        } else {
            contextSubEl.hidden = true;
            contextSubEl.textContent = '';
        }
    }

    if (quickControlsEl) {
        const sub = document.querySelector('#quick-controls-sub');
        if (sub) {
            if (conn.state === 'offline') {
                sub.hidden = false;
                sub.textContent = 'Thiết bị đang ngoại tuyến — lệnh sẽ tự áp dụng khi kết nối lại.';
            } else if (conn.state === 'pending') {
                sub.hidden = false;
                sub.textContent = 'Thiết bị chưa kết nối lần đầu.';
            } else {
                sub.hidden = true;
                sub.textContent = '';
            }
        }
    }

    const q = report?.today_quota || null;
    const pending = (requests || []).filter(r => r.status === 'pending');
    const sync = policySyncSummary(selectedDevice, policyEnvelope);
    const telemetryAvailable = hasReportTelemetry(report, devices, selectedDevice);
    const todayTelemetry = hasTodayTelemetry(report, selectedDevice, devices);

    if (policyPillEl) {
        policyPillEl.className = `badge ${sync.cls}`;
        policyPillEl.textContent = sync.label;
    }

    // 4-KPI Grid
    if (quotaCardsEl) {
        quotaCardsEl.replaceChildren();
        if (loading) {
            quotaCardsEl.append(buildSkeletonKpis());
        } else {
            // KPI 1: Today's screen time
            if (!q) {
                const emptyKpi = node('article', undefined, {class: 'kpi-card primary-accent'});
                emptyKpi.append(
                    node('span', 'Thời gian hôm nay', {class: 'kpi-label'}),
                    node('span', 'Chưa áp dụng quy tắc', {class: 'kpi-value', style: 'font-size:18px;'}),
                    node('p', 'Lưu & áp dụng quy tắc ở mục Thời gian sử dụng để bắt đầu tính giới hạn hàng ngày.', {class: 'kpi-meta'}),
                );
                const act = node('div', undefined, {class: 'kpi-action-row'});
                const btn = node('button', 'Thiết lập thời gian →', {type: 'button', class: 'link-btn', style: 'padding-left:0;'});
                btn.onclick = () => onJumpTab?.('screen-time');
                act.append(btn);
                emptyKpi.append(act);
                quotaCardsEl.append(emptyKpi);
            } else if (!todayTelemetry) {
                const noDataKpi = node('article', undefined, {class: 'kpi-card primary-accent'});
                noDataKpi.append(
                    node('span', 'Thời gian hôm nay', {class: 'kpi-label'}),
                    node('span', 'Chưa có dữ liệu', {class: 'kpi-value', style: 'font-size:19px;'}),
                    node('p', `Giới hạn hôm nay: ${formatMinutesCompact(q.effective_limit_seconds)}. Chưa nhận dữ liệu sử dụng trong ngày hôm nay.`, {class: 'kpi-meta'}),
                );
                quotaCardsEl.append(noDataKpi);
            } else {
                const pct = q.effective_limit_seconds > 0
                    ? Math.min(100, Math.round((q.used_seconds / q.effective_limit_seconds) * 100))
                    : 100;
                const level = pct >= 90 ? 'high' : (pct >= 75 ? 'warn' : 'ok');
                const grantNote = q.grant_seconds > 0
                    ? ` (gồm +${Math.round(q.grant_seconds / 60)} phút tặng thêm)`
                    : '';

                const timeCard = node('article', undefined, {class: `kpi-card primary-accent quota-level-${level}`});
                timeCard.append(
                    node('span', 'Còn lại hôm nay', {class: 'kpi-label'}),
                    node('span', formatMinutesCompact(q.remaining_seconds), {class: 'kpi-value', 'data-level': level}),
                    node('p', `Đã dùng ${formatMinutesCompact(q.used_seconds)} / ${formatMinutesCompact(q.effective_limit_seconds)}${grantNote}`, {class: 'kpi-meta'}),
                );
                const barWrap = node('div', undefined, {class: 'quota-bar-wrap'});
                const bar = node('div', undefined, {
                    class: 'quota-bar', role: 'progressbar',
                    'aria-valuenow': String(pct), 'aria-valuemin': '0', 'aria-valuemax': '100',
                });
                const fill = node('div', undefined, {class: 'quota-bar-fill', 'data-level': level});
                fill.style.width = `${pct}%`;
                bar.append(fill);
                barWrap.append(bar);
                timeCard.append(barWrap);
                quotaCardsEl.append(timeCard);
            }

            // KPI 2: Device Connectivity & Enforcement
            const [lockLabel, lockCls] = LOCK_LABELS[selectedDevice?.manual_lock_state || 'normal'] || LOCK_LABELS.normal;
            const devCard = node('article', undefined, {class: 'kpi-card'});
            const badgesRow = node('div', undefined, {style: 'display:flex;flex-wrap:wrap;gap:6px;margin-top:2px;'});
            badgesRow.append(node('span', lockLabel, {class: `badge ${lockCls}`}));
            if (selectedDevice?.pending_commands_count > 0) {
                badgesRow.append(node('span', `${selectedDevice.pending_commands_count} lệnh chờ`, {class: 'badge badge-pending'}));
            }
            devCard.append(
                node('span', 'Trạng thái thiết bị', {class: 'kpi-label'}),
                node('span', conn.label, {class: 'kpi-value', style: 'font-size:18px;'}),
                badgesRow,
            );
            if (conn.state !== 'online') {
                devCard.append(node('p', selectedDevice?.last_seen
                    ? `Kết nối gần nhất: ${formatTimestamp(selectedDevice.last_seen, timeZone)}`
                    : 'Chưa kết nối lần đầu.', {class: 'kpi-meta'}));
            }
            if (activeScheduleExceptionUntil) {
                devCard.append(node('p', `Ngoài lịch đến ${formatTimestamp(activeScheduleExceptionUntil, timeZone)}`, {class: 'kpi-meta'}));
            }
            quotaCardsEl.append(devCard);

            // KPI 3: Blocked Events (application blocks + confirmed browser navigation blocks)
            const blockedCard = node('article', undefined, {class: 'kpi-card'});
            if (!telemetryAvailable) {
                blockedCard.append(
                    node('span', 'Lượt chặn', {class: 'kpi-label'}),
                    node('span', 'Chưa có dữ liệu', {class: 'kpi-value', style: 'font-size:19px;'}),
                );
            } else {
                const blockedTotal = report?.blocked_attempts ?? 0;
                const todayDaily = report?.daily?.at(-1) || null;
                const todayWebBlocks = todayDaily ? (todayDaily.blocked_web_navigations ?? todayDaily.blocked_domains ?? 0) : 0;
                const todayBlocked = todayDaily ? ((todayDaily.blocked_apps || 0) + todayWebBlocks) : 0;
                const hasBrowserData = report?.has_browser_telemetry !== false;
                blockedCard.append(
                    node('span', `Lượt chặn (${report?.days || 7} ngày)`, {class: 'kpi-label'}),
                    node('span', `${blockedTotal} lượt`, {class: 'kpi-value'}),
                );
                if (!hasBrowserData) {
                    blockedCard.append(node('p', 'Chưa có dữ liệu chặn từ trình duyệt', {class: 'kpi-meta'}));
                } else if (todayBlocked > 0) {
                    blockedCard.append(node('p', `Hôm nay: ${todayBlocked} lượt`, {class: 'kpi-meta'}));
                }
            }
            const blkAction = node('div', undefined, {class: 'kpi-action-row'});
            const blkBtn = node('button', 'Xem chi tiết →', {type: 'button', class: 'link-btn', style: 'padding-left:0;'});
            blkBtn.onclick = () => onJumpTab?.('reports', 'blocked');
            blkAction.append(blkBtn);
            blockedCard.append(blkAction);
            quotaCardsEl.append(blockedCard);

            // KPI 4: Pending Child Requests
            const reqCard = node('article', undefined, {class: 'kpi-card'});
            reqCard.append(
                node('span', 'Yêu cầu của con', {class: 'kpi-label'}),
                node('span', `${pending.length} đang chờ`, {class: 'kpi-value'}),
            );
            if (pending.length > 0) {
                reqCard.append(node('p', 'Cần phụ huynh xem và phản hồi', {class: 'kpi-meta'}));
            }
            const reqAction = node('div', undefined, {class: 'kpi-action-row'});
            const reqBtn = node('button', pending.length > 0 ? 'Xem & phản hồi →' : 'Mở hộp thư →', {type: 'button', class: 'link-btn', style: 'padding-left:0;'});
            reqBtn.onclick = () => onJumpTab?.('requests', 'pending');
            reqAction.append(reqBtn);
            reqCard.append(reqAction);
            quotaCardsEl.append(reqCard);
        }
    }

    // Compact 7-day SVG Usage Chart
    if (chartCardEl) {
        chartCardEl.replaceChildren();
        const head = node('div', undefined, {class: 'section-head'});
        head.append(node('h2', 'Thời gian sử dụng (7 ngày)'));
        const moreBtn = node('button', 'Báo cáo chi tiết →', {type: 'button', class: 'link-btn'});
        moreBtn.onclick = () => onJumpTab?.('reports', 'usage');
        head.append(moreBtn);
        chartCardEl.append(head);

        if (loading) {
            chartCardEl.append(node('div', '', {class: 'skeleton', style: 'height:170px;width:100%;'}));
        } else if (!telemetryAvailable) {
            chartCardEl.append(node('p', 'Chưa có dữ liệu hoạt động từ thiết bị.', {class: 'empty-state-compact'}));
        } else {
            const daily = (report?.daily || []).slice(-7);
            const totalWeek = daily.reduce((sum, r) => sum + (r.overall_seconds || 0), 0);
            chartCardEl.append(buildSvgBarChart(daily, {
                valueFn: r => Math.round((r.overall_seconds || 0) / 60),
                labelFn: r => formatViShortDate(r.day),
                tooltipFn: (r, mins) => `${formatViDate(r.day)}: ${r.has_telemetry === false ? 'Chưa có dữ liệu' : `${mins} phút`}`,
                unit: 'phút',
                ariaLabel: 'Biểu đồ thời lượng sử dụng 7 ngày gần nhất theo phút',
                height: 185,
            }));
            chartCardEl.append(node('p', `Tổng ${daily.length} ngày: ${formatMinutesText(totalWeek)}`, {class: 'muted', style: 'margin-top:4px;font-size:12.5px;'}));
        }
    }

    // Top 5 User Applications Summary (exclude OGK internals & system helpers from prominent overview)
    if (appsCardEl) {
        appsCardEl.replaceChildren();
        const head = node('div', undefined, {class: 'section-head'});
        head.append(node('h2', 'Ứng dụng dùng nhiều nhất'));
        const moreBtn = node('button', 'Xem Top 10 →', {type: 'button', class: 'link-btn'});
        moreBtn.onclick = () => onJumpTab?.('reports', 'apps');
        head.append(moreBtn);
        appsCardEl.append(head);
        if (loading) {
            appsCardEl.append(node('div', '', {class: 'skeleton', style: 'height:140px;width:100%;'}));
        } else {
            const userApps = (report?.top_apps || []).filter(r => !isSystemOrInternalApp(r.subject)).slice(0, 5);
            const disambigMap = buildAppDisambiguationInfo(userApps);
            appsCardEl.append(buildUnifiedRankList(userApps, {
                valueFn: r => r.duration_sec,
                formatFn: sec => formatDurationHuman(sec),
                labelFn: r => normalizeReportAppLabel(r),
                subtleNoteFn: r => disambigMap.get(r)?.subtle || '',
                emptyText: telemetryAvailable ? 'Chưa ghi nhận thời lượng ứng dụng trong 7 ngày qua.' : 'Chưa có dữ liệu ứng dụng.',
            }));
        }
    }

    // Recent Pending Requests Requiring Attention
    if (requestsCardEl) {
        requestsCardEl.replaceChildren();
        const head = node('div', undefined, {class: 'section-head'});
        head.append(node('h2', 'Yêu cầu của con'));
        const moreBtn = node('button', 'Xem tất cả →', {type: 'button', class: 'link-btn'});
        moreBtn.onclick = () => onJumpTab?.('requests', 'pending');
        head.append(moreBtn);
        requestsCardEl.append(head);

        if (loading) {
            requestsCardEl.append(node('div', '', {class: 'skeleton', style: 'height:80px;width:100%;'}));
        } else if (!pending.length) {
            requestsCardEl.append(node('p', 'Không có yêu cầu nào đang chờ.', {class: 'empty-state-compact'}));
        } else {
            const list = node('div', undefined, {class: 'compact-list'});
            const toEpochMs = value => {
                if (typeof value === 'number') return value > 1e12 ? value : value * 1000;
                const parsed = Date.parse(value || '');
                return Number.isFinite(parsed) ? parsed : 0;
            };
            const newestPending = [...pending].sort((a, b) => toEpochMs(b.created_at) - toEpochMs(a.created_at));
            for (const req of newestPending.slice(0, 3)) {
                const kind = classifyRequestKind(req.reason, req);
                const item = node('div', undefined, {class: 'compact-list-row'});
                const body = node('div', undefined, {class: 'compact-list-copy'});
                const meta = node('div', undefined, {class: 'compact-list-meta'});
                meta.append(
                    node('span', kind.label, {class: `badge ${kind.cls}`}),
                    node('span', formatTimestamp(req.created_at), {class: 'muted'}),
                );
                body.append(meta, node('p', req.reason, {class: 'compact-list-text'}));
                const go = node('button', 'Phản hồi', {type: 'button', class: 'btn-secondary btn-sm'});
                go.onclick = () => onJumpTab?.('requests', 'pending');
                item.append(body, go);
                list.append(item);
            }
            requestsCardEl.append(list);
        }
    }
}

/** 2. ACTIVITY REPORTS RENDERER (4 sub-views: usage, apps, domains, blocked) */
export function renderActivityReports(container, {
    report,
    requests,
    devices = [],
    selectedDevice = null,
    subtab = 'usage',
    deviceLabel = 'Tất cả thiết bị',
    loading = false,
    error = '',
    onRetry,
    onJumpRequests,
}) {
    container.replaceChildren();
    if (loading) {
        const skel = node('section');
        skel.append(
            node('div', '', {class: 'skeleton', style: 'height:20px;width:200px;margin-bottom:14px;'}),
            node('div', '', {class: 'skeleton', style: 'height:220px;width:100%;'}),
        );
        container.append(skel);
        return;
    }
    if (error) {
        const errBox = node('div', undefined, {class: 'form-feedback', 'data-state': 'error', role: 'alert'});
        errBox.append(node('span', `Không thể tải báo cáo hoạt động: ${error}`));
        if (typeof onRetry === 'function') {
            const retry = node('button', 'Thử lại', {type: 'button', class: 'btn-secondary', style: 'margin-left:12px;'});
            retry.onclick = () => onRetry();
            errBox.append(retry);
        }
        container.append(errBox);
        return;
    }
    if (!report) {
        container.append(node('p', 'Chọn hồ sơ trẻ để xem báo cáo hoạt động.', {class: 'empty-state'}));
        return;
    }

    const daily = report.daily || [];
    const weekly = report.weekly || [];
    const telemetryAvailable = hasReportTelemetry(report, devices, selectedDevice);
    const totalSec = daily.reduce((s, r) => s + (r.overall_seconds || 0), 0);
    const recordedDaysCount = daily.filter(r => r.has_telemetry !== false).length;
    const avgDenom = recordedDaysCount || daily.length;
    const avgSec = avgDenom ? Math.round(totalSec / avgDenom) : 0;
    const totalBlockedApps = daily.reduce((s, r) => s + (r.blocked_apps || 0), 0);
    const totalBlockedNavs = report.blocked_web_navigations_total ?? daily.reduce((s, r) => s + (r.blocked_web_navigations ?? r.blocked_domains ?? 0), 0);
    const totalBlockedDns = report.blocked_dns_requests_total ?? daily.reduce((s, r) => s + (r.blocked_dns_requests || 0), 0);
    const totalRawDns = report.raw_blocked_dns_requests_total ?? daily.reduce((s, r) => s + (r.raw_blocked_dns_requests || 0), 0);
    const hasBrowserTelemetry = report.has_browser_telemetry !== false;
    const totalBlockedPrimary = totalBlockedApps + totalBlockedNavs;
    const pendingReqs = (requests || []).filter(r => r.status === 'pending').length;

    const conn = deviceConnectionState(selectedDevice);
    const syncedAt = report.last_synced_at || selectedDevice?.last_seen || null;
    if (conn.state === 'offline' && selectedDevice?.last_seen) {
        const staleNote = node('div', undefined, {class: 'info-callout warn'});
        staleNote.append(
            node('strong', 'Dữ liệu tính đến lần đồng bộ gần nhất'),
            node('p', `Thiết bị hiện ngoại tuyến (${formatTimestamp(selectedDevice.last_seen)}). Hoạt động phát sinh khi mất mạng sẽ cập nhật sau khi kết nối lại.`),
        );
        container.append(staleNote);
    }

    if (subtab === 'usage') {
        const kpis = node('div', undefined, {class: 'kpi-grid'});
        const makeKpi = (label, value, meta) => {
            const c = node('article', undefined, {class: 'kpi-card'});
            c.append(node('span', label, {class: 'kpi-label'}), node('span', value, {class: 'kpi-value'}));
            if (meta) c.append(node('p', meta, {class: 'kpi-meta'}));
            return c;
        };
        const avgLabel = recordedDaysCount > 0 && recordedDaysCount < daily.length
            ? 'Trung bình / ngày có dữ liệu'
            : 'Trung bình mỗi ngày';
        const avgMeta = recordedDaysCount > 0 && recordedDaysCount < daily.length
            ? `Trên ${recordedDaysCount}/${daily.length} ngày có ghi nhận`
            : `Từ ${formatViDate(report.start)}`;
        const blockedMeta = !telemetryAvailable
            ? ''
            : (hasBrowserTelemetry
                ? `${totalBlockedApps} ứng dụng · ${totalBlockedNavs} trang web`
                : `${totalBlockedApps} ứng dụng · chưa có dữ liệu trình duyệt`);
        kpis.append(
            makeKpi(`Tổng thời lượng (${report.days} ngày)`, telemetryAvailable ? formatMinutesCompact(totalSec) : 'Chưa có dữ liệu', ''),
            makeKpi(avgLabel, telemetryAvailable ? formatMinutesCompact(avgSec) : 'Chưa có dữ liệu', avgMeta),
            makeKpi('Tổng lượt chặn', telemetryAvailable ? `${totalBlockedPrimary} lượt` : 'Chưa có dữ liệu', blockedMeta),
            makeKpi('Yêu cầu của con', `${(requests || []).length} yêu cầu`, pendingReqs > 0 ? `${pendingReqs} đang chờ duyệt` : ''),
        );
        container.append(kpis);

        if (!telemetryAvailable) {
            const emptyCard = node('section');
            emptyCard.append(
                node('h2', 'Chưa có dữ liệu sử dụng'),
                node('p', 'Báo cáo theo ngày sẽ xuất hiện khi thiết bị của con bắt đầu ghi nhận hoạt động.', {class: 'empty-state-compact'}),
            );
            container.append(emptyCard);
            return;
        }

        const showWeekly = (report.days || daily.length) > 7 && weekly.length > 1;
        const chartDays = daily.slice(-14);
        const dailySec = node('section');
        const dailyHead = node('div', undefined, {class: 'section-head'});
        dailyHead.append(node('h2', 'Thời lượng sử dụng theo ngày'));
        dailySec.append(dailyHead);
        dailySec.append(buildSvgBarChart(chartDays, {
            valueFn: r => Math.round((r.overall_seconds || 0) / 60),
            labelFn: r => formatViShortDate(r.day),
            tooltipFn: (r, mins) => `${formatViDate(r.day)}: ${r.has_telemetry === false ? 'Chưa có dữ liệu' : formatMinutesCompact(mins * 60)}`,
            unit: 'phút',
            ariaLabel: 'Biểu đồ thời lượng sử dụng theo ngày tính bằng phút',
            height: 172,
            viewWidth: showWeekly ? 560 : 880,
        }));
        if (daily.length > 14) {
            dailySec.append(node('p', `Biểu đồ hiển thị 14 ngày gần nhất; xem đủ ${daily.length} ngày ở bảng bên dưới.`, {class: 'muted', style: 'margin-top:6px;font-size:12.5px;'}));
        }

        if (showWeekly) {
            const chartsGrid = node('div', undefined, {class: 'charts'});
            const weeklySec = node('section');
            weeklySec.append(node('h2', 'Thời lượng sử dụng theo tuần'));
            weeklySec.append(buildSvgBarChart(weekly, {
                valueFn: r => Math.round((r.overall_seconds || 0) / 60),
                labelFn: r => `Tuần ${formatViShortDate(r.week_start)}`,
                tooltipFn: (r, mins) => `Tuần từ ${formatViDate(r.week_start)}: ${formatMinutesCompact(mins * 60)}`,
                unit: 'phút',
                ariaLabel: 'Biểu đồ thời lượng sử dụng theo tuần tính bằng phút',
                height: 172,
                viewWidth: 560,
            }));
            chartsGrid.append(dailySec, weeklySec);
            container.append(chartsGrid);
        } else {
            container.append(dailySec);
        }

        // Daily detail table (consistent rounded human duration matching KPI & chart values)
        const tableSec = node('section');
        const head = node('div', undefined, {class: 'section-head'});
        head.append(node('h2', 'Chi tiết theo ngày'));
        if (typeof onJumpRequests === 'function') {
            const reqLink = node('button', `Yêu cầu của con (${(requests || []).length}) →`, {type: 'button', class: 'link-btn'});
            reqLink.onclick = () => onJumpRequests();
            head.append(reqLink);
        }
        tableSec.append(head);
        tableSec.append(responsiveTable(
            ['Ngày', 'Tổng thời gian', 'Ứng dụng', 'Trang web', 'Chặn ứng dụng', 'Chặn trang web'],
            [...daily].reverse().map(row => {
                const webBlk = row.blocked_web_navigations ?? row.blocked_domains ?? 0;
                const dayHasBrowser = row.has_browser_telemetry ?? hasBrowserTelemetry;
                const missing = row.has_telemetry === false && !row.overall_seconds && !row.app_seconds && !row.domain_seconds && !row.blocked_apps && !webBlk;
                return [
                    formatViDate(row.day),
                    missing ? 'Chưa có dữ liệu' : formatDurationHuman(row.overall_seconds),
                    missing ? '—' : formatDurationHuman(row.app_seconds),
                    missing ? '—' : formatDurationHuman(row.domain_seconds),
                    missing ? '—' : String(row.blocked_apps),
                    missing ? '—' : (!dayHasBrowser && webBlk === 0 ? '—' : String(webBlk)),
                ];
            }),
        ));
        container.append(tableSec);
        return;
    }

    if (subtab === 'apps') {
        const allApps = report.top_apps || [];
        const userApps = allApps.filter(r => !isSystemOrInternalApp(r.subject));
        const systemApps = allApps.filter(r => isSystemOrInternalApp(r.subject));
        const disambigMap = buildAppDisambiguationInfo(userApps);
        const sysGroupLabel = OGK_TERMS.systemApps?.groupLabel || 'Ứng dụng hệ thống & nền';

        const sec = node('section');
        sec.append(node('h2', 'Thời gian sử dụng ứng dụng'));
        sec.append(buildUnifiedRankList(userApps, {
            valueFn: r => r.duration_sec,
            formatFn: secVal => formatDurationHuman(secVal, {showSecondsUnderMinute: true}),
            labelFn: r => normalizeReportAppLabel(r),
            subtleNoteFn: r => disambigMap.get(r)?.subtle || '',
            showShare: true,
            techDetailFn: r => {
                const parts = [`Tệp thực thi: ${r.subject}`];
                const aliases = Array.isArray(r.observed_subjects)
                    ? r.observed_subjects.filter(name => name.toLowerCase() !== String(r.subject || '').toLowerCase())
                    : [];
                if (aliases.length) parts.push(`Cũng chạy dưới tên: ${aliases.join(', ')}`);
                const info = disambigMap.get(r);
                if (info?.tech) parts.push(info.tech);
                else if (r.sha256) parts.push(`SHA-256: ${String(r.sha256).slice(0, 16)}…`);
                else parts.push('Bản cũ · chưa xác minh');
                return parts.join(' · ');
            },
            emptyText: telemetryAvailable
                ? 'Không có thời lượng ứng dụng nào trong khoảng thời gian đã chọn.'
                : 'Chưa có dữ liệu sử dụng ứng dụng từ thiết bị.',
        }));
        if (systemApps.length) {
            const sysDisambig = buildAppDisambiguationInfo(systemApps);
            const sysDetails = node('details', undefined, {class: 'tech-details'});
            sysDetails.append(
                node('summary', `${sysGroupLabel} (${systemApps.length})`),
                buildUnifiedRankList(systemApps, {
                    valueFn: r => r.duration_sec,
                    formatFn: secVal => formatDurationHuman(secVal, {showSecondsUnderMinute: true}),
                    labelFn: r => normalizeReportAppLabel(r),
                    subtleNoteFn: r => sysDisambig.get(r)?.subtle || '',
                    techDetailFn: r => `${r.subject}${r.sha256 ? ` · SHA-256: ${String(r.sha256).slice(0, 16)}…` : ''}`,
                }),
            );
            sec.append(sysDetails);
        }
        container.append(sec);
        return;
    }

    if (subtab === 'domains') {
        const domains = report.top_domains || [];
        const queries = report.domain_queries_top || [];
        const categories = Object.entries(report.category_seconds || {})
            .sort((a, b) => (Number(b[1]) || 0) - (Number(a[1]) || 0));

        const grid = node('div', undefined, {class: 'reports-two-col'});
        const domSec = node('section');
        domSec.append(node('h2', 'Thời gian trên trang web'));
        domSec.append(buildUnifiedRankList(domains, {
            valueFn: r => r.duration_sec,
            formatFn: secVal => formatDurationHuman(secVal, {showSecondsUnderMinute: true}),
            showShare: true,
            tone: 'amber',
            emptyText: !telemetryAvailable
                ? 'Chưa có dữ liệu duyệt web từ thiết bị.'
                : (!hasBrowserTelemetry
                    ? 'Chưa có dữ liệu duyệt web (cần bật tiện ích trình duyệt).'
                    : 'Không có thời lượng duyệt web nào trong khoảng thời gian đã chọn.'),
        }));

        const catSec = node('section');
        catSec.append(node('h2', 'Theo nhóm nội dung'));
        if (categories.length) {
            catSec.append(buildUnifiedRankList(
                categories.map(([key, secVal]) => ({subject: CATEGORY_LABELS[key] || key, duration_sec: secVal})),
                {
                    valueFn: r => r.duration_sec,
                    formatFn: secVal => formatDurationHuman(secVal, {showSecondsUnderMinute: true}),
                    showShare: true,
                    showRank: false,
                },
            ));
        } else {
            catSec.append(node('p', 'Chưa có dữ liệu theo nhóm nội dung.', {class: 'empty-state-compact'}));
        }
        grid.append(domSec, catSec);
        container.append(grid);

        if (queries.length) {
            const dnsDetails = node('details', undefined, {class: 'tech-details'});
            dnsDetails.append(
                node('summary', `Chi tiết kỹ thuật · Truy vấn tên miền DNS (${queries.length})`),
                node('p', 'Chỉ phản ánh số lần máy tính tra cứu địa chỉ mạng (bao gồm cả kết nối nền của hệ thống); không đồng nghĩa lượt truy cập chủ động hay thời lượng xem trang.', {class: 'muted', style: 'margin-bottom:8px;'}),
                responsiveTable(
                    ['Hạng', 'Tên miền', 'Số lần tra cứu DNS'],
                    queries.map((r, i) => [`#${i + 1}`, r.subject, `${r.count} lần`]),
                ),
            );
            container.append(dnsDetails);
        }
        return;
    }

    if (subtab === 'blocked') {
        const bApps = report.blocked_apps_top || [];
        const bNavs = report.blocked_navigations_top || report.blocked_domains_top || [];
        const bDns = report.blocked_dns_top || [];

        const kpis = node('div', undefined, {class: 'kpi-grid kpi-grid-3'});
        const makeBlkKpi = (label, value, meta) => {
            const c = node('article', undefined, {class: 'kpi-card'});
            c.append(node('span', label, {class: 'kpi-label'}), node('span', value, {class: 'kpi-value'}));
            if (meta) c.append(node('p', meta, {class: 'kpi-meta'}));
            return c;
        };
        kpis.append(
            makeBlkKpi('Tổng lượt chặn', telemetryAvailable ? `${totalBlockedPrimary} lượt` : 'Chưa có dữ liệu', ''),
            makeBlkKpi('Chặn ứng dụng', telemetryAvailable ? `${totalBlockedApps} lượt` : 'Chưa có dữ liệu', ''),
            makeBlkKpi(
                'Chặn trang web',
                !telemetryAvailable || !hasBrowserTelemetry ? 'Chưa có dữ liệu' : `${totalBlockedNavs} lượt`,
                telemetryAvailable && !hasBrowserTelemetry ? 'Cần kết nối tiện ích trình duyệt' : '',
            ),
        );
        container.append(kpis);

        const headCard = node('section');
        const head = node('div', undefined, {class: 'section-head'});
        head.append(node('h2', 'Lượt chặn theo ngày'));
        if (typeof onJumpRequests === 'function') {
            const btn = node('button', 'Yêu cầu báo chặn nhầm →', {type: 'button', class: 'link-btn'});
            btn.onclick = () => onJumpRequests();
            head.append(btn);
        }
        headCard.append(head);

        if (!telemetryAvailable) {
            headCard.append(node('p', 'Chưa có dữ liệu lượt chặn từ thiết bị.', {class: 'empty-state-compact'}));
        } else if (totalBlockedApps === 0 && totalBlockedNavs === 0) {
            headCard.append(node(
                'p',
                hasBrowserTelemetry
                    ? 'Không có lượt chặn ứng dụng hay điều hướng trình duyệt nào trong khoảng thời gian này.'
                    : 'Chưa có lượt chặn ứng dụng nào (dữ liệu chặn trang web cần kết nối tiện ích trình duyệt).',
                {class: 'empty-state-compact'},
            ));
        } else {
            headCard.append(buildSvgBarChart(daily.slice(-14), {
                valueFn: r => (r.blocked_apps || 0) + (r.blocked_web_navigations ?? r.blocked_domains ?? 0),
                labelFn: r => formatViShortDate(r.day),
                tooltipFn: (r, cnt) => {
                    const navs = r.blocked_web_navigations ?? r.blocked_domains ?? 0;
                    return `${formatViDate(r.day)}: ${cnt} lượt chặn (${r.blocked_apps || 0} ứng dụng, ${navs} trang web)`;
                },
                tone: 'danger',
                unit: 'lượt',
                ariaLabel: 'Biểu đồ số lượt chặn theo ngày',
                height: 162,
                viewWidth: 880,
            }));
        }
        container.append(headCard);

        if (telemetryAvailable && (bApps.length || bNavs.length || bDns.length || totalRawDns > 0 || syncedAt)) {
            if (bApps.length || bNavs.length || !hasBrowserTelemetry) {
                const grid = node('div', undefined, {class: 'charts'});
                const appBlkSec = node('section');
                appBlkSec.append(node('h2', 'Ứng dụng bị chặn'));
                const blkDisambig = buildAppDisambiguationInfo(bApps);
                appBlkSec.append(buildUnifiedRankList(bApps, {
                    valueFn: r => r.count,
                    formatFn: c => `${c} lần`,
                    labelFn: r => normalizeReportAppLabel(r),
                    subtleNoteFn: r => blkDisambig.get(r)?.subtle || '',
                    techDetailFn: r => {
                        const aliases = Array.isArray(r.observed_subjects)
                            ? r.observed_subjects.filter(name => name.toLowerCase() !== String(r.subject || '').toLowerCase())
                            : [];
                        const base = aliases.length ? `${r.subject} · cũng chạy dưới tên: ${aliases.join(', ')}` : r.subject;
                        const info = blkDisambig.get(r);
                        return info?.tech ? `${base} · ${info.tech}` : base;
                    },
                    tone: 'danger',
                    emptyText: 'Không có ứng dụng nào bị chặn.',
                }));
                const domBlkSec = node('section');
                domBlkSec.append(node('h2', 'Trang web bị chặn'));
                domBlkSec.append(buildUnifiedRankList(bNavs, {
                    valueFn: r => r.count,
                    formatFn: c => `${c} lần`,
                    tone: 'danger',
                    emptyText: hasBrowserTelemetry
                        ? 'Không có lượt chặn trang web nào.'
                        : 'Chưa có dữ liệu chặn từ tiện ích trình duyệt.',
                }));
                grid.append(appBlkSec, domBlkSec);
                container.append(grid);
            }

            if (bNavs.length || bDns.length || totalRawDns > 0 || syncedAt) {
                const techDetails = node('details', undefined, {class: 'tech-details'});
                techDetails.append(node('summary', 'Chi tiết kỹ thuật · Chặn DNS & trình duyệt'));

                const summaryStrip = node('div', undefined, {class: 'tech-summary-strip'});
                const makeTechStat = (label, val, sub) => {
                    const box = node('div', undefined, {class: 'tech-summary-stat'});
                    box.append(node('span', label, {class: 'tech-summary-label'}), node('strong', val, {class: 'tech-summary-val'}));
                    if (sub) box.append(node('span', sub, {class: 'tech-summary-sub'}));
                    return box;
                };
                summaryStrip.append(
                    makeTechStat('Điều hướng trình duyệt bị chặn', hasBrowserTelemetry ? `${totalBlockedNavs} lượt` : 'Chưa có dữ liệu', 'Xác nhận từ tiện ích trình duyệt'),
                    makeTechStat(
                        'Yêu cầu DNS bị chặn',
                        `${totalBlockedDns} đợt`,
                        totalRawDns > totalBlockedDns ? `Gộp 30 giây · ${totalRawDns} truy vấn thô` : 'Gộp theo đợt 30 giây',
                    ),
                );
                if (syncedAt) {
                    summaryStrip.append(makeTechStat('Đồng bộ gần nhất:', formatTimestamp(syncedAt), ''));
                }
                techDetails.append(
                    summaryStrip,
                    node('p', 'Yêu cầu DNS mức mạng có thể phát sinh từ kết nối nền hoặc gợi ý trước của trình duyệt (không nhất thiết là lượt mở trang chủ động) nên không cộng vào thống kê chặn trang web chính.', {class: 'muted', style: 'margin:8px 0 0;font-size:12px;'}),
                );

                if (bNavs.length || bDns.length) {
                    const perDomain = node('details', undefined, {class: 'rule-details', style: 'margin-top:10px;'});
                    perDomain.append(node('summary', 'Xem chi tiết theo từng tên miền'));
                    const detailGrid = node('div', undefined, {class: 'charts', style: 'margin:8px 0 0;'});
                    if (bNavs.length) {
                        const navSec = node('div', undefined, {class: 'tech-subpanel'});
                        navSec.append(
                            node('h3', 'Điều hướng trình duyệt', {style: 'margin:0 0 8px;font-size:13.5px;'}),
                            responsiveTable(
                                ['Tên miền', 'Lượt mở'],
                                bNavs.map(r => [r.subject, `${r.count} lượt`]),
                            ),
                        );
                        detailGrid.append(navSec);
                    }
                    if (bDns.length) {
                        const dnsSec = node('div', undefined, {class: 'tech-subpanel'});
                        dnsSec.append(
                            node('h3', 'Yêu cầu DNS mức mạng', {style: 'margin:0 0 8px;font-size:13.5px;'}),
                            responsiveTable(
                                ['Tên miền', 'Đợt chặn (30 giây)'],
                                bDns.map(r => [r.subject, `${r.count} đợt`]),
                            ),
                        );
                        detailGrid.append(dnsSec);
                    }
                    perDomain.append(detailGrid);
                    techDetails.append(perDomain);
                }
                container.append(techDetails);
            }
        }
    }
}

/** 5. UNIFIED CHILD REQUESTS INBOX RENDERER */
export function renderUnifiedRequestsInbox(container, {
    requests = [],
    filter = 'pending',
    childName = '',
    devices = [],
    deviceApps = [],
    selectedDeviceId = '',
    onSubmitReview,
}) {
    container.replaceChildren();
    const toEpochMs = value => {
        if (typeof value === 'number') return value > 1e12 ? value : value * 1000;
        const parsed = Date.parse(value || '');
        return Number.isFinite(parsed) ? parsed : 0;
    };
    const all = [...(requests || [])].sort((a, b) => {
        if (filter === 'all') {
            const aPend = a.status === 'pending' ? 1 : 0;
            const bPend = b.status === 'pending' ? 1 : 0;
            if (aPend !== bPend) return bPend - aPend;
        }
        return toEpochMs(b.created_at) - toEpochMs(a.created_at);
    });
    const filtered = all.filter(row => {
        if (filter === 'pending') return row.status === 'pending';
        if (filter === 'approved') return row.status === 'approved';
        if (filter === 'closed') return row.status === 'denied' || row.status === 'answered';
        return true;
    });

    if (!filtered.length) {
        const emptyByFilter = {
            pending: 'Không có yêu cầu đang chờ.',
            approved: 'Chưa có yêu cầu được duyệt.',
            closed: 'Chưa có yêu cầu đã từ chối hoặc phản hồi.',
            all: 'Con chưa gửi yêu cầu nào.',
        };
        container.append(node('p', emptyByFilter[filter] || emptyByFilter.all, {class: 'empty-state'}));
        return;
    }

    const deviceLabelFor = devId => {
        if (!devId) return '';
        const match = (devices || []).find(d => d.id === devId);
        return match ? formatDeviceName(match, devices, childName) : 'Máy tính của con';
    };

    const list = node('div', undefined, {class: 'inbox-list'});
    for (const row of filtered) {
        const [statusLabel, statusCls] = REQUEST_STATUS[row.status] || [row.status, 'badge-neutral'];
        const kind = classifyRequestKind(row.reason, row);
        const devLabel = deviceLabelFor(row.device_id);

        if (row.status === 'pending' && typeof onSubmitReview === 'function') {
            const form = node('form', undefined, {class: 'inbox-card is-pending'});
            const metaRow = node('div', undefined, {class: 'request-meta-row'});
            const badges = node('div', undefined, {class: 'inbox-meta-left'});
            badges.append(node('span', kind.label, {class: `badge ${kind.cls}`}));
            const ctxMeta = [childName, devLabel].filter(Boolean).join(' · ');
            if (ctxMeta) badges.append(node('span', ctxMeta, {class: 'muted'}));
            metaRow.append(badges, node('span', formatTimestamp(row.created_at), {class: 'muted', style: 'font-size:12px;'}));

            const description = node('div', row.reason, {class: 'inbox-child-message'});
            const replyBox = node('div', undefined, {class: 'inbox-reply-area'});

            const wk = kind.workflowKind || kind.kind;
            let domainInput = null;
            let appSelect = null;
            let processInput = null;
            let hashInput = null;
            let resolvedAppProc = row.app_process_name || (wk === 'app' ? row.subject : '') || '';
            let resolvedAppSha = row.app_sha256 || '';

            if (wk === 'website' && row.domain) {
                const targetBar = node('div', undefined, {class: 'inbox-target-bar'});
                targetBar.append(
                    node('span', 'Trang web:', {class: 'inbox-target-label'}),
                    node('strong', row.domain, {class: 'inbox-target-val'}),
                );
                replyBox.append(targetBar);
            } else if (wk === 'site_limit') {
                if (row.domain) {
                    const targetBar = node('div', undefined, {class: 'inbox-target-bar'});
                    targetBar.append(
                        node('span', 'Trang web:', {class: 'inbox-target-label'}),
                        node('strong', row.domain, {class: 'inbox-target-val'}),
                    );
                    replyBox.append(targetBar);
                }
                replyBox.append(node('p', 'Hết giới hạn riêng của trang web/nhóm nội dung. Điều chỉnh hạn mức trong mục Ứng dụng & Trang web nếu muốn gia hạn, rồi phản hồi hoặc từ chối tại đây.', {class: 'muted', style: 'margin:0;font-size:12.5px;'}));
            } else if (wk === 'schedule') {
                if (row.domain) {
                    const targetBar = node('div', undefined, {class: 'inbox-target-bar'});
                    targetBar.append(
                        node('span', 'Trang web:', {class: 'inbox-target-label'}),
                        node('strong', row.domain, {class: 'inbox-target-val'}),
                    );
                    replyBox.append(targetBar);
                }
                replyBox.append(node('p', 'Yêu cầu ngoài khung giờ lịch tuần. Dùng nút Cho phép ngoài lịch trong mục Tổng quan để cấp ngoại lệ tạm thời nếu cần, rồi phản hồi hoặc từ chối tại đây.', {class: 'muted', style: 'margin:0;font-size:12.5px;'}));
            } else if (wk === 'app') {
                const inventoryForDevice = (!row.device_id || !selectedDeviceId || row.device_id === selectedDeviceId)
                    ? (deviceApps || [])
                    : [];
                const candidates = Array.isArray(row.app_candidates) && row.app_candidates.length
                    ? row.app_candidates
                    : inventoryForDevice.filter(a => a?.process_name && a?.sha256 && a.process_name.toLowerCase() === resolvedAppProc.toLowerCase());
                if (!resolvedAppSha && candidates.length === 1) {
                    resolvedAppSha = candidates[0].sha256;
                }
                const dispApp = normalizeFriendlyAppLabel(row.app_display_name || candidates[0]?.display_name, resolvedAppProc);
                const targetBar = node('div', undefined, {class: 'inbox-target-bar'});
                targetBar.append(
                    node('span', 'Ứng dụng:', {class: 'inbox-target-label'}),
                    node('strong', dispApp, {class: 'inbox-target-val'}),
                );
                if (resolvedAppSha) {
                    targetBar.append(node('span', `Đã xác minh · ID ${resolvedAppSha.slice(0, 8)}`, {class: 'badge badge-applied'}));
                }
                replyBox.append(targetBar);
                if (candidates.length > 1) {
                    const pickWrap = node('label', 'Chọn đúng phiên bản ứng dụng', {class: 'inbox-confirm-field'});
                    appSelect = node('select', undefined, {'aria-label': 'Chọn phiên bản ứng dụng cần cho phép'});
                    appSelect.append(node('option', '— Chọn phiên bản ứng dụng —', {value: ''}));
                    for (const c of candidates) {
                        const cName = normalizeFriendlyAppLabel(c.display_name, c.process_name);
                        appSelect.append(node('option', `${cName} (${c.process_name} · ID ${c.sha256.slice(0, 8)})`, {value: `${c.process_name}|${c.sha256}`}));
                    }
                    pickWrap.append(appSelect);
                    replyBox.append(pickWrap);
                } else if (!resolvedAppSha) {
                    const confirmRow = node('div', undefined, {class: 'request-extra'});
                    processInput = node('input', undefined, {
                        value: resolvedAppProc,
                        placeholder: 'Tên tệp thực thi (.exe)',
                        'aria-label': 'Tên ứng dụng được duyệt',
                    });
                    hashInput = node('input', undefined, {
                        placeholder: 'Mã xác minh SHA-256 (64 ký tự)',
                        'aria-label': 'Mã băm SHA-256 ứng dụng',
                        class: 'mono-input',
                    });
                    confirmRow.append(processInput, hashInput);
                    replyBox.append(confirmRow);
                }
            } else if (wk === 'legacy_website') {
                const confirmWrap = node('label', 'Xác nhận tên miền cần cho phép', {class: 'inbox-confirm-field'});
                domainInput = node('input', undefined, {
                    placeholder: 'vd: example.com',
                    'aria-label': 'Tên miền được duyệt',
                });
                confirmWrap.append(domainInput);
                replyBox.append(confirmWrap);
            } else if (wk === 'legacy_app') {
                const extra = node('div', undefined, {class: 'request-extra'});
                if ((deviceApps || []).length > 0) {
                    appSelect = node('select', undefined, {'aria-label': 'Chọn ứng dụng phát hiện trên thiết bị'});
                    appSelect.append(node('option', '— Chọn ứng dụng trên thiết bị —', {value: ''}));
                    for (const appItem of deviceApps) {
                        if (!appItem?.process_name || !appItem?.sha256) continue;
                        const label = normalizeFriendlyAppLabel(appItem.display_name, appItem.process_name);
                        appSelect.append(node('option', `${label} (${appItem.process_name})`, {value: `${appItem.process_name}|${appItem.sha256}`}));
                    }
                    extra.append(appSelect);
                } else {
                    processInput = node('input', undefined, {placeholder: 'Tên tệp ứng dụng (.exe)', 'aria-label': 'Tên ứng dụng được duyệt'});
                    hashInput = node('input', undefined, {placeholder: 'Mã băm SHA-256 (64 ký tự)', 'aria-label': 'Mã băm SHA-256 ứng dụng', class: 'mono-input'});
                    extra.append(processInput, hashInput);
                }
                replyBox.append(extra);
            }

            const feedback = node('input', undefined, {
                maxlength: '2000',
                placeholder: ['general', 'site_limit', 'schedule'].includes(wk) ? 'Nhập lời nhắn gửi con…' : 'Lời nhắn gửi con (không bắt buộc)…',
                'aria-label': 'Phản hồi gửi con',
            });

            const submitAction = (chosenAction, clickedBtn) => {
                let targetDomain = row.domain || '';
                if (domainInput) targetDomain = domainInput.value.trim();
                let targetProc = resolvedAppProc;
                let targetSha = resolvedAppSha;
                if (appSelect && appSelect.value) {
                    const [pName, pSha] = String(appSelect.value).split('|');
                    targetProc = pName || targetProc;
                    targetSha = pSha || targetSha;
                }
                if (processInput) targetProc = processInput.value.trim();
                if (hashInput) targetSha = hashInput.value.trim();
                onSubmitReview({
                    request: row,
                    action: chosenAction,
                    feedback: feedback.value,
                    domain: targetDomain,
                    processName: targetProc,
                    sha256: targetSha,
                    selectedDeviceId,
                    submitButton: clickedBtn,
                });
            };

            const ctrlRow = node('div', undefined, {class: 'inbox-response-row'});
            const actionsWrap = node('div', undefined, {class: 'inbox-action-buttons'});

            const addActionBtn = (label, chosenAction, cls) => {
                const btn = node('button', label, {
                    type: 'button',
                    class: cls,
                    'data-review-action': chosenAction,
                });
                btn.onclick = () => submitAction(chosenAction, btn);
                actionsWrap.append(btn);
                return btn;
            };

            let primaryBtn = null;
            if (wk === 'website') {
                primaryBtn = addActionBtn('Cho phép trang web', 'allow_domain', '');
                addActionBtn('Từ chối', 'deny', 'btn-secondary');
            } else if (wk === 'app') {
                primaryBtn = addActionBtn('Cho phép ứng dụng', 'allow_app', '');
                addActionBtn('Từ chối', 'deny', 'btn-secondary');
            } else if (wk === 'time') {
                primaryBtn = addActionBtn('Tặng thêm 15 phút', 'add_15m', '');
                addActionBtn('Từ chối', 'deny', 'btn-secondary');
            } else if (wk === 'unlock') {
                primaryBtn = addActionBtn('Mở khóa máy', 'unlock', '');
                addActionBtn('Từ chối', 'deny', 'btn-secondary');
            } else if (wk === 'legacy_website') {
                primaryBtn = addActionBtn('Cho phép trang web', 'allow_domain', '');
                addActionBtn('Chỉ gửi lời nhắn', 'reply', 'btn-secondary');
                addActionBtn('Từ chối', 'deny', 'btn-secondary');
            } else if (wk === 'legacy_app') {
                primaryBtn = addActionBtn('Cho phép ứng dụng', 'allow_app', '');
                addActionBtn('Chỉ gửi lời nhắn', 'reply', 'btn-secondary');
                addActionBtn('Từ chối', 'deny', 'btn-secondary');
            } else {
                primaryBtn = addActionBtn('Gửi lời nhắn', 'reply', '');
                addActionBtn('Từ chối', 'deny', 'btn-secondary');
            }

            ctrlRow.append(feedback, actionsWrap);
            replyBox.append(ctrlRow);
            form.append(metaRow, description, replyBox);

            form.onsubmit = event => {
                event.preventDefault();
                const defaultAction = primaryBtn?.getAttribute('data-review-action') || 'reply';
                submitAction(defaultAction, primaryBtn);
            };
            list.append(form);
        } else {
            const card = node('article', undefined, {class: 'inbox-card'});
            const head = node('div', undefined, {class: 'request-meta-row'});
            const left = node('div', undefined, {class: 'inbox-meta-left'});
            left.append(
                node('span', statusLabel, {class: `badge ${statusCls}`}),
                node('span', kind.label, {class: 'muted', style: 'font-weight:600;'}),
            );
            if (row.domain) left.append(node('span', `Trang web: ${row.domain}`, {class: 'badge badge-neutral'}));
            else if (row.app_process_name) {
                const friendly = normalizeFriendlyAppLabel(row.app_display_name, row.app_process_name);
                left.append(node('span', `Ứng dụng: ${friendly}`, {class: 'badge badge-neutral'}));
            }
            const ctxMeta = [childName, devLabel].filter(Boolean).join(' · ');
            if (ctxMeta) left.append(node('span', ctxMeta, {class: 'muted'}));
            head.append(left, node('span', formatTimestamp(row.created_at), {class: 'muted', style: 'font-size:12px;'}));
            card.append(head, node('div', row.reason, {class: 'inbox-child-message'}));

            if (row.feedback) {
                const reply = node('div', undefined, {class: 'inbox-parent-reply'});
                reply.append(
                    node('div', `Phản hồi của phụ huynh · ${formatTimestamp(row.decided_at)}`, {class: 'inbox-reply-meta'}),
                    node('p', row.feedback, {style: 'margin:0;'}),
                );
                card.append(reply);
            }
            list.append(card);
        }
    }
    container.append(list);
}

// Keep backward-compatible export name if referenced by existing callers/tests
export function renderRequestHistory(container, requests, opts = {}) {
    return renderUnifiedRequestsInbox(container, {requests, ...opts});
}

/** 6. DEVICES PAGE RENDERER */
export function renderDevicesList(container, {
    devices,
    selectedDeviceId,
    childName,
    onSelectDevice,
    onCopyChildLink,
    onOpenPin,
    onRepairDevice,
    onRevokeDevice,
}) {
    // Preserve open <details> menus across background status updates so polling never closes active menus.
    const openKeys = new Set();
    const collectOpenDetails = el => {
        if (!el) return;
        const tag = (el.tagName || el.tag || '').toLowerCase();
        const key = el.getAttribute?.('data-details-key') || el.attributes?.['data-details-key'];
        const isOpen = tag === 'details' && (
            Boolean(el.open)
            || el.hasAttribute?.('open')
            || (el.attributes && Object.prototype.hasOwnProperty.call(el.attributes, 'open'))
        );
        if (isOpen && key) openKeys.add(key);
        for (const child of el.children || el.childNodes || []) collectOpenDetails(child);
    };
    collectOpenDetails(container);

    container.replaceChildren();
    if (!devices || !devices.length) {
        container.append(node('p', `Chưa có thiết bị nào kết nối cho ${childName || 'hồ sơ này'}. Nhấn "Kết nối thiết bị mới" để bắt đầu.`, {class: 'empty-state'}));
        return;
    }

    const grid = node('div', undefined, {class: 'device-grid'});
    const multiDevice = devices.length > 1;
    for (const dev of devices) {
        const isSelected = dev.id === selectedDeviceId;
        const devName = formatDeviceName(dev, devices, childName);
        const conn = deviceConnectionState(dev);
        const connCls = conn.state === 'online' ? 'badge-online' : (conn.state === 'pending' ? 'badge-pending' : 'badge-offline');
        const [lockLabel] = LOCK_LABELS[dev.manual_lock_state || 'normal'] || LOCK_LABELS.normal;

        const card = node('article', undefined, {class: `device-card${isSelected && multiDevice ? ' is-selected' : ''}`});
        const head = node('div', undefined, {class: 'device-card-head'});
        const titleLeft = node('div', undefined, {class: 'device-card-identity'});
        const iconBox = node('span', undefined, {class: 'device-card-icon', 'aria-hidden': 'true'});
        const svg = createDesktopSvg();
        if (svg) iconBox.append(svg);
        const titleWrap = node('div');
        titleWrap.append(
            node('div', devName, {class: 'device-card-title'}),
            node('div', dev.last_seen ? `Kết nối gần nhất: ${formatTimestamp(dev.last_seen)}` : 'Chưa kết nối lần đầu', {class: 'device-card-sub'}),
        );
        titleLeft.append(iconBox, titleWrap);
        head.append(titleLeft, node('span', conn.label, {class: `badge ${connCls}`}));
        card.append(head);

        const hasPendingCmds = (dev.pending_commands_count || 0) > 0;
        const rows = node('div', undefined, {class: `device-status-grid${hasPendingCmds ? ' has-4' : ''}`});
        const addRow = (k, vNode) => {
            const r = node('div', undefined, {class: 'device-status-cell'});
            r.append(node('span', k, {class: 'device-status-key'}), vNode instanceof Node ? vNode : node('span', String(vNode), {class: 'device-status-val'}));
            rows.append(r);
        };

        const polIssuedMs = dev.latest_policy_issued_at ? Date.parse(dev.latest_policy_issued_at) : 0;
        const seenMs = dev.last_seen ? dev.last_seen * 1000 : 0;
        const polSyncLabel = dev.latest_policy_version == null
            ? 'Chưa áp dụng quy tắc'
            : (seenMs && polIssuedMs && seenMs >= polIssuedMs ? 'Đã đồng bộ' : 'Chờ đồng bộ');
        addRow('Quy tắc', polSyncLabel);
        addRow('Chế độ sử dụng', lockLabel);
        addRow('Mã PIN Góc của con', dev.has_pin ? 'Đã thiết lập' : 'Chưa đặt');
        if (dev.pending_commands_count > 0) {
            addRow('Lệnh đang chờ', node('span', `${dev.pending_commands_count} lệnh chờ máy con`, {class: 'badge badge-pending'}));
        }
        card.append(rows);

        const actions = node('div', undefined, {class: 'device-card-actions'});
        if (multiDevice && !isSelected) {
            const selBtn = node('button', 'Chọn thiết bị', {type: 'button', class: 'btn-secondary btn-sm'});
            selBtn.onclick = () => onSelectDevice?.(dev.id);
            actions.append(selBtn);
        }

        let pinControl;
        if (typeof onOpenPin === 'function') {
            pinControl = node('button', dev.has_pin ? 'Đổi mã PIN' : 'Đặt mã PIN', {
                type: 'button',
                class: 'btn-secondary btn-sm',
            });
            pinControl.onclick = () => onOpenPin(dev.id);
        } else {
            pinControl = node('a', dev.has_pin ? 'Đổi mã PIN' : 'Đặt mã PIN', {
                href: `v1-auth.html?device_id=${encodeURIComponent(dev.id)}`,
                class: 'nav-link btn-sm',
            });
        }
        const copyBtn = node('button', 'Liên kết đăng nhập cho con', {
            type: 'button',
            class: 'btn-secondary btn-sm',
            title: 'Sao chép đường dẫn Góc của con đã điền sẵn thiết bị này',
        });
        copyBtn.onclick = () => onCopyChildLink?.(dev.id);
        actions.append(pinControl, copyBtn);

        if (typeof onRepairDevice === 'function' || typeof onRevokeDevice === 'function') {
            const menuKey = `${dev.id}:menu`;
            const menuAttrs = {class: 'device-action-menu', 'data-details-key': menuKey};
            if (openKeys.has(menuKey)) menuAttrs.open = '';
            const menu = node('details', undefined, menuAttrs);
            menu.append(node('summary', 'Khác ▾', {class: 'device-menu-trigger', 'aria-label': `Tùy chọn khác cho ${devName}`}));
            const panel = node('div', undefined, {class: 'device-menu-panel'});
            if (typeof onRepairDevice === 'function') {
                const repairBtn = node('button', 'Ghép đôi lại thiết bị', {type: 'button', class: 'device-menu-item'});
                repairBtn.onclick = () => {
                    menu.removeAttribute('open');
                    onRepairDevice(dev, devName);
                };
                panel.append(repairBtn);
            }
            if (typeof onRevokeDevice === 'function') {
                const revokeBtn = node('button', 'Gỡ kết nối & thu hồi quyền', {type: 'button', class: 'device-menu-item is-danger'});
                revokeBtn.onclick = () => {
                    menu.removeAttribute('open');
                    onRevokeDevice(dev, devName);
                };
                panel.append(revokeBtn);
            }
            menu.append(panel);
            actions.append(menu);
        }
        card.append(actions);

        const techKey = `${dev.id}:tech`;
        const techAttrs = {class: 'rule-details device-tech-details', 'data-details-key': techKey};
        if (openKeys.has(techKey)) techAttrs.open = '';
        const tech = node('details', undefined, techAttrs);
        tech.append(node('summary', 'Chi tiết kỹ thuật'));
        const techBody = node('div', undefined, {class: 'device-tech-rows'});
        const addTech = (k, v) => {
            const line = node('div', undefined, {class: 'device-tech-row'});
            line.append(node('span', k, {class: 'muted'}), node('code', String(v || '—')));
            techBody.append(line);
        };
        addTech('Mã thiết bị', dev.id);
        addTech('Phiên bản quy tắc', dev.latest_policy_version != null ? `v${dev.latest_policy_version}` : 'Chưa có');
        if (dev.latest_policy_issued_at) addTech('Lưu quy tắc lúc', formatTimestamp(dev.latest_policy_issued_at));
        tech.append(techBody);
        card.append(tech);

        grid.append(card);
    }
    container.append(grid);
}

export function renderEnrollmentRecords(container, auditRows, {devices = [], childName = ''} = {}) {
    container.replaceChildren();
    const enrollments = [...(auditRows || [])].reverse().filter(row => row.action === 'device_enrolled');
    if (!enrollments.length) {
        container.append(node('p', 'Chưa có lịch sử ghép đôi.', {class: 'empty-state-compact'}));
        return;
    }
    const labelFor = devId => {
        if (!devId) return '—';
        const dev = (devices || []).find(d => d.id === devId);
        return dev ? formatDeviceName(dev, devices, childName) : 'Thiết bị đã gỡ kết nối';
    };
    container.append(responsiveTable(
        ['Thời điểm', 'Thiết bị', 'Người xác nhận', 'Kỹ thuật'],
        enrollments.map(row => {
            const tech = node('details', undefined, {class: 'rule-details'});
            tech.append(
                node('summary', 'Chi tiết'),
                node('code', row.source_ip || '—', {style: 'font-size:11.5px;'}),
            );
            return [
                formatTimestamp(row.ts),
                labelFor(row.after?.device_id),
                ROLE_LABELS[row.actor?.role] || row.actor?.role || 'Phụ huynh',
                tech,
            ];
        }),
    ));
}

export function renderCommandHistoryTable(container, rows, {timeZone} = {}) {
    container.replaceChildren();
    if (!rows || !rows.length) {
        container.append(node('p', 'Chưa có lệnh điều khiển nào.', {class: 'empty-state-compact'}));
        return;
    }
    const ordered = [...rows].reverse();
    container.append(responsiveTable(
        ['Thao tác', 'Hạn thực thi', 'Trạng thái'],
        ordered.map(row => [
            formatCommandAction(row.command.action),
            row.command.expires_at ? formatTimestamp(row.command.expires_at, timeZone) : '—',
            renderCommandBadge(row),
        ]),
    ));
}

/** 7. HUMAN-READABLE STRUCTURED AUDIT HISTORY RENDERER (Expandable rows, preserves open state) */
export function renderAuditHistory(container, auditRows, {actionFilter = '', childName = '', devices = [], timeZone} = {}) {
    const contextKey = `${childName || ''}|${actionFilter || ''}`;
    const openKeys = new Set();
    const sameContext = container?.dataset?.auditContext === contextKey;
    if (sameContext && typeof container.querySelectorAll === 'function') {
        for (const el of container.querySelectorAll('details[data-audit-key]')) {
            if (el.open || (typeof el.hasAttribute === 'function' && el.hasAttribute('open'))) {
                const k = el.getAttribute?.('data-audit-key') || el.attributes?.['data-audit-key'];
                if (k) openKeys.add(k);
            }
        }
    }
    if (container?.dataset) container.dataset.auditContext = contextKey;
    container.replaceChildren();
    const filtered = [...(auditRows || [])].reverse().filter(row => {
        if (!actionFilter) return true;
        if (actionFilter === 'device') {
            return ['device_enrolled', 'device_revoked', 'pairing_created', 'credentials_reset'].includes(row.action);
        }
        return row.action === actionFilter;
    });
    if (!filtered.length) {
        container.append(node('p', 'Chưa có thay đổi nào khớp với bộ lọc hiện tại.', {class: 'empty-state-compact'}));
        return;
    }

    const deviceLabelFn = devId => {
        if (!devId) return '';
        const found = (devices || []).find(d => d.id === devId);
        return found ? formatDeviceName(found, devices, childName) : 'Máy tính của con';
    };

    const list = node('div', undefined, {class: 'audit-timeline'});
    filtered.forEach((row, idx) => {
        const info = describeAuditEntry(row, {deviceLabelFn});
        const formattedTime = row.ts ? formatTimestamp(row.ts, timeZone) : info.timeLabel;
        const targetDev = info.deviceId ? deviceLabelFn(info.deviceId) : '';
        const targetScope = targetDev && childName && targetDev.toLowerCase().includes(childName.trim().toLowerCase())
            ? targetDev
            : `${childName || 'Hồ sơ của con'}${targetDev ? ` · ${targetDev}` : ''}`;

        const techEntries = [];
        if (info.sourceIp && info.sourceIp !== '—') techEntries.push(['Địa chỉ IP nguồn', info.sourceIp]);
        if (formattedTime) techEntries.push(['Thời gian ghi nhận', formattedTime]);
        if (info.version != null) {
            techEntries.push(['Phiên bản quy tắc', info.prevVersion != null ? `v${info.prevVersion} → v${info.version}` : `v${info.version}`]);
        }
        if (info.deviceId) techEntries.push(['Mã thiết bị', info.deviceId]);

        const hasMultiChanges = info.items.length > 1;
        const hasSingleChange = info.items.length === 1 && !info.selfEvident;
        const hasExpandable = techEntries.length > 0 || hasMultiChanges;

        const buildHeaderContent = ({withChevron = false} = {}) => {
            const top = node('div', undefined, {class: 'audit-row-top'});
            const main = node('div', undefined, {class: 'audit-row-main'});
            main.append(node('strong', info.title, {class: 'audit-timeline-title'}));
            if (info.summary && info.summary !== info.title) {
                main.append(node('p', info.summary, {class: 'audit-timeline-summary'}));
            }
            main.append(node('div', `${info.actorLabel} · ${targetScope}`, {class: 'audit-item-meta'}));

            if (hasSingleChange) {
                const change = info.items[0];
                const line = node('div', undefined, {class: 'audit-change-row audit-change-inline'});
                line.append(node('span', change.label, {class: 'audit-change-label'}));
                const vals = node('div', undefined, {class: 'audit-change-values'});
                if (change.before) {
                    vals.append(
                        node('span', change.before, {class: 'audit-val-before'}),
                        node('span', '→', {class: 'audit-val-arrow', 'aria-hidden': 'true'}),
                    );
                }
                vals.append(node('span', change.after, {class: 'audit-val-after'}));
                line.append(vals);
                main.append(line);
            }

            const right = node('div', undefined, {class: 'audit-row-right'});
            right.append(node('span', formattedTime, {class: 'audit-row-time muted'}));
            if (withChevron) {
                const chev = node('span', '', {class: 'audit-row-chevron', 'aria-hidden': 'true'});
                if (typeof document.createElementNS === 'function') {
                    const ns = 'http://www.w3.org/2000/svg';
                    const svg = document.createElementNS(ns, 'svg');
                    svg.setAttribute('viewBox', '0 0 24 24');
                    svg.setAttribute('width', '15');
                    svg.setAttribute('height', '15');
                    svg.setAttribute('fill', 'none');
                    svg.setAttribute('stroke', 'currentColor');
                    svg.setAttribute('stroke-width', '2');
                    svg.setAttribute('stroke-linecap', 'round');
                    svg.setAttribute('stroke-linejoin', 'round');
                    const poly = document.createElementNS(ns, 'polyline');
                    poly.setAttribute('points', '6 9 12 15 18 9');
                    svg.append(poly);
                    chev.append(svg);
                } else {
                    chev.textContent = '▾';
                }
                right.append(chev);
            }
            top.append(main, right);
            return top;
        };

        if (!hasExpandable) {
            const plain = node('article', undefined, {class: 'audit-timeline-item audit-timeline-static'});
            plain.append(buildHeaderContent({withChevron: false}));
            list.append(plain);
            return;
        }

        const recordKey = String(row.id || `${row.ts ?? ''}:${row.action || ''}:${info.deviceId || ''}:${info.version ?? ''}:${idx}`);
        const detailsAttrs = {class: 'audit-row-details', 'data-audit-key': recordKey};
        if (openKeys.has(recordKey)) detailsAttrs.open = '';
        const details = node('details', undefined, detailsAttrs);
        const summary = node('summary', undefined, {class: 'audit-row-summary'});
        summary.append(buildHeaderContent({withChevron: true}));
        details.append(summary);

        const body = node('div', undefined, {class: 'audit-row-body'});
        if (hasMultiChanges) {
            const changesWrap = node('div', undefined, {class: 'audit-changes-list'});
            for (const change of info.items) {
                const line = node('div', undefined, {class: 'audit-change-row'});
                line.append(node('span', change.label, {class: 'audit-change-label'}));
                const vals = node('div', undefined, {class: 'audit-change-values'});
                if (change.before) {
                    vals.append(
                        node('span', change.before, {class: 'audit-val-before'}),
                        node('span', '→', {class: 'audit-val-arrow', 'aria-hidden': 'true'}),
                    );
                }
                vals.append(node('span', change.after, {class: 'audit-val-after'}));
                line.append(vals);
                changesWrap.append(line);
            }
            body.append(changesWrap);
        }

        if (techEntries.length) {
            const techTitle = node('div', 'Chi tiết kỹ thuật', {class: 'audit-tech-heading'});
            const techGrid = node('div', undefined, {class: 'device-tech-rows'});
            for (const [k, v] of techEntries) {
                const r = node('div', undefined, {class: 'device-tech-row'});
                r.append(node('span', k, {class: 'muted'}), node('code', String(v || '—')));
                techGrid.append(r);
            }
            body.append(techTitle, techGrid);
        }

        details.append(body);
        list.append(details);
    });
    container.append(list);
}
