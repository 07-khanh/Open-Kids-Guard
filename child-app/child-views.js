/**
 * Child-specific UI renderers for OpenGuard Kids (/child/).
 * Renders only real backend data belonging to the signed-in child profile
 * across four calm, age-appropriate areas: Home, Usage, Requests, Rules.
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
    isSystemOrInternalApp,
    normalizeFriendlyAppLabel,
    normalizeReportAppLabel,
} from '/assets/v1-reports.js';
import {OGK_TERMS} from '/assets/ogk-terminology.js';

const DAY_NAMES = ['Thứ 2', 'Thứ 3', 'Thứ 4', 'Thứ 5', 'Thứ 6', 'Thứ 7', 'Chủ nhật'];

const CATEGORY_LABELS = OGK_TERMS.categories;

const ACTION_BADGES = {
    allow: ['Được phép', 'safe'],
    ask: [OGK_TERMS.ruleActions.ask, 'ask'],
    block: ['Đang chặn', 'block'],
};

const GROUP_LABELS = {
    ...OGK_TERMS.appGroups,
    other: 'Nhóm khác',
};

const REQ_STATUS = {
    pending: [OGK_TERMS.requests.childStatuses.pending, 'badge-pending'],
    approved: [OGK_TERMS.requests.childStatuses.approved, 'badge-approved'],
    denied: [OGK_TERMS.requests.childStatuses.denied, 'badge-denied'],
    answered: [OGK_TERMS.requests.childStatuses.answered, 'badge-answered'],
};

export function formatMinutesShort(seconds) {
    return formatMinutesCompact(seconds);
}

export function formatSlotTime(slotIndex) {
    const idx = ((slotIndex % 48) + 48) % 48;
    const h = String(Math.floor(idx / 2)).padStart(2, '0');
    const m = idx % 2 ? '30' : '00';
    return `${h}:${m}`;
}

export function slotRangesForDay(dayBits) {
    if (!dayBits || dayBits.length !== 48) return [];
    const ranges = [];
    let start = null;
    for (let i = 0; i < 48; i++) {
        if (dayBits[i] === '1' && start === null) start = i;
        else if (dayBits[i] !== '1' && start !== null) {
            ranges.push(`${formatSlotTime(start)} – ${formatSlotTime(i)}`);
            start = null;
        }
    }
    if (start !== null) ranges.push(`${formatSlotTime(start)} – 24:00`);
    return ranges;
}

export function currentLocalSlot(tzName, now = new Date()) {
    try {
        const parts = new Intl.DateTimeFormat('en-US', {
            timeZone: tzName || 'Asia/Ho_Chi_Minh',
            weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
        }).formatToParts(now);
        const wdMap = {Mon: 0, Tue: 1, Wed: 2, Thu: 3, Fri: 4, Sat: 5, Sun: 6};
        const day = wdMap[parts.find(p => p.type === 'weekday')?.value] ?? 0;
        const hour = Number(parts.find(p => p.type === 'hour')?.value ?? 0);
        const minute = Number(parts.find(p => p.type === 'minute')?.value ?? 0);
        return {day, slot: hour * 2 + (minute >= 30 ? 1 : 0), hour, minute};
    } catch {
        return {day: 0, slot: 16, hour: 8, minute: 0};
    }
}

export function summarizeWeeklySchedule(weeklySchedule) {
    if (!weeklySchedule || weeklySchedule.length !== 336) return [];
    const perDay = DAY_NAMES.map((name, dayIdx) => {
        const bits = weeklySchedule.slice(dayIdx * 48, (dayIdx + 1) * 48);
        const ranges = slotRangesForDay(bits);
        return {name, text: ranges.length ? ranges.join(', ') : 'Nghỉ cả ngày'};
    });
    const grouped = [];
    for (const item of perDay) {
        const prev = grouped[grouped.length - 1];
        if (prev && prev.text === item.text) {
            prev.endName = item.name;
        } else {
            grouped.push({startName: item.name, endName: null, text: item.text});
        }
    }
    return grouped.map(g => ({
        label: g.endName ? `${g.startName} – ${g.endName}` : g.startName,
        hours: g.text,
    }));
}

function fmtWhen(value) {
    return value ? formatViDateTime(value) : '';
}

function timestampMs(value) {
    if (value == null || value === '') return 0;
    if (typeof value === 'number') return value > 1e12 ? value : value * 1000;
    const parsed = Date.parse(value);
    return Number.isNaN(parsed) ? 0 : parsed;
}

export function sortRequestsNewestFirst(requests) {
    return [...(requests || [])]
        .map((row, idx) => ({row, idx}))
        .sort((a, b) => {
            const ta = timestampMs(a.row?.created_at);
            const tb = timestampMs(b.row?.created_at);
            if (ta !== tb) return tb - ta;
            return b.idx - a.idx;
        })
        .map(entry => entry.row);
}

function createSvg(tag, attrs = {}) {
    const el = typeof document.createElementNS === 'function'
        ? document.createElementNS('http://www.w3.org/2000/svg', tag)
        : document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    return el;
}

function deviceStatusInfo(devices, nowSec = Date.now() / 1000) {
    const rows = Array.isArray(devices) ? devices : [];
    const active = rows.find(d => d.last_seen && (nowSec - d.last_seen) <= 120);
    if (active) return {label: 'Máy tính hoạt động', cls: 'badge-online'};
    if (rows.some(d => d.last_seen)) return {label: 'Máy tính đang nghỉ', cls: 'badge-neutral'};
    if (rows.length) return {label: 'Chưa kết nối máy tính', cls: 'badge-pending'};
    return {label: 'Chưa có thiết bị', cls: 'badge-neutral'};
}

function reportHasTelemetry(report, devices = []) {
    if (!report) return false;
    if (typeof report.has_telemetry === 'boolean') return report.has_telemetry;
    const daily = report.daily || [];
    if (daily.some(r => (r.overall_seconds || 0) > 0 || (r.app_seconds || 0) > 0 || (r.domain_seconds || 0) > 0)) return true;
    if (report.today_quota && (report.today_quota.has_telemetry || (report.today_quota.used_seconds || 0) > 0)) return true;
    return (devices || []).some(d => Boolean(d?.last_seen));
}

function todayHasTelemetry(report, devices = []) {
    if (!report) return false;
    const q = report.today_quota;
    if (q && typeof q.has_telemetry === 'boolean') return q.has_telemetry;
    if (q && (q.used_seconds || 0) > 0) return true;
    const lastDay = report.daily?.at(-1);
    if (lastDay && typeof lastDay.has_telemetry === 'boolean') return lastDay.has_telemetry;
    if (lastDay && (lastDay.overall_seconds || 0) > 0) return true;
    return (devices || []).some(d => Boolean(d?.last_seen));
}

function buildChildRankList(items, {
    labelFn,
    subtleNoteFn = null,
    tone = 'primary',
    showShare = true,
    emptyText = 'Chưa có dữ liệu.',
} = {}) {
    if (!items || !items.length) {
        return node('p', emptyText, {class: 'empty-state'});
    }
    const top = items.slice(0, 10);
    const maxVal = Math.max(1, ...top.map(r => Number(r.duration_sec) || 0));
    const totalVal = Math.max(1, top.reduce((s, r) => s + (Number(r.duration_sec) || 0), 0));
    const list = node('div', undefined, {class: 'unified-rank-list'});

    top.forEach((item, index) => {
        const val = Number(item.duration_sec) || 0;
        const primaryLabel = labelFn ? labelFn(item) : item.subject;
        const subtleNote = subtleNoteFn ? subtleNoteFn(item) : '';
        const sharePct = Math.round((val / totalVal) * 100);
        const barPct = showShare
            ? Math.max(2, Math.min(100, sharePct))
            : Math.max(4, Math.min(100, Math.round((val / maxVal) * 100)));

        const rowWrap = node('div', undefined, {class: 'unified-rank-item'});
        const row = node('div', undefined, {class: 'rank-row'});
        const numCls = tone === 'amber' ? 'rank-num tone-amber' : 'rank-num';
        row.append(node('span', String(index + 1), {class: numCls, 'aria-hidden': 'true'}));

        const info = node('div', undefined, {class: 'rank-info'});
        const nameLine = node('div', undefined, {class: 'rank-name-line'});
        nameLine.append(node('span', primaryLabel, {class: 'rank-name', title: primaryLabel}));
        if (subtleNote) {
            nameLine.append(node('span', `(${subtleNote})`, {class: 'rank-subtle-note'}));
        }
        info.append(nameLine);

        const track = node('div', undefined, {class: 'rank-track'});
        const fillCls = tone === 'amber' ? 'rank-fill tone-amber' : 'rank-fill';
        const fill = node('div', undefined, {class: fillCls});
        fill.style.width = `${barPct}%`;
        track.append(fill);
        info.append(track);

        const metrics = node('div', undefined, {class: 'rank-metrics'});
        metrics.append(node('span', formatDurationHuman(val, {showSecondsUnderMinute: true}), {class: 'rank-value'}));
        if (showShare) {
            metrics.append(node('span', `${sharePct}%`, {class: 'rank-share'}));
        }

        row.append(info, metrics);
        rowWrap.append(row);
        list.append(rowWrap);
    });
    return list;
}

/** 1. HOME VIEW */
export function renderHomeHero(container, {report, devices, policy}) {
    container.replaceChildren();
    const q = report?.today_quota || null;
    const tz = report?.timezone || policy?.timezone || 'Asia/Ho_Chi_Minh';
    const schedule = q?.weekly_schedule || policy?.weekly_schedule || '';
    const {day, slot} = currentLocalSlot(tz);
    const inAllowedWindow = schedule.length === 336 ? schedule[day * 48 + slot] === '1' : true;
    const hasTodayData = todayHasTelemetry(report, devices);

    const devState = deviceStatusInfo(devices);
    const topBadges = node('div', undefined, {class: 'child-hero-top'});
    topBadges.append(
        node('span', devState.label, {class: `badge ${devState.cls}`}),
        node('span', inAllowedWindow ? 'Trong giờ được phép' : 'Ngoài giờ được phép', {
            class: `badge ${inAllowedWindow ? 'badge-applied' : 'badge-pending'}`,
        }),
    );

    const remSec = q ? Math.max(0, q.remaining_seconds || 0) : null;
    const usedSec = q ? Math.max(0, q.used_seconds || 0) : (report?.daily?.at(-1)?.overall_seconds || 0);
    const effSec = q ? Math.max(0, q.effective_limit_seconds || 0) : 0;
    const remRatio = effSec > 0 && remSec != null && hasTodayData ? Math.max(0, Math.min(1, remSec / effSec)) : 1;
    const usedPct = effSec > 0 && hasTodayData ? Math.min(100, Math.round((usedSec / effSec) * 100)) : 0;
    const level = !q || !hasTodayData ? 'ok' : (usedPct >= 90 || remSec <= 60 ? 'high' : (usedPct >= 75 ? 'warn' : 'ok'));

    const radius = 80;
    const circ = 2 * Math.PI * radius;
    const offset = q && hasTodayData ? circ * (1 - remRatio) : circ;

    const ringWrap = node('div', undefined, {class: 'child-ring-wrap'});
    const svg = createSvg('svg', {viewBox: '0 0 192 192', class: 'child-ring-svg', 'aria-hidden': 'true'});
    svg.append(
        createSvg('circle', {cx: 96, cy: 96, r: radius, class: 'child-ring-track'}),
        createSvg('circle', {
            cx: 96, cy: 96, r: radius, class: 'child-ring-fill', 'data-level': level,
            'stroke-dasharray': circ.toFixed(1),
            'stroke-dashoffset': offset.toFixed(1),
        }),
    );
    const center = node('div', undefined, {class: 'child-ring-center'});
    center.append(
        node('span', 'Thời gian còn lại', {class: 'child-ring-label'}),
        node('span', q ? (hasTodayData ? formatMinutesCompact(remSec) : 'Chưa có dữ liệu') : 'Chưa đặt', {class: 'child-ring-value'}),
    );
    if (q && q.grant_seconds > 0) {
        center.append(node('span', `+${Math.round(q.grant_seconds / 60)} phút tặng thêm`, {class: 'child-ring-sub'}));
    } else if (!q) {
        center.append(node('span', 'Chưa áp dụng quy tắc', {class: 'child-ring-sub'}));
    } else if (!hasTodayData) {
        center.append(node('span', 'Chưa có dữ liệu hôm nay', {class: 'child-ring-sub'}));
    }
    ringWrap.append(svg, center);

    const metrics = node('div', undefined, {class: 'child-hero-metrics'});
    const tile = (label, value) => {
        const box = node('div', undefined, {class: 'child-metric-tile'});
        box.append(node('span', label, {class: 'child-metric-label'}), node('span', value, {class: 'child-metric-value'}));
        return box;
    };
    metrics.append(
        tile('Đã dùng hôm nay', hasTodayData ? formatMinutesCompact(usedSec) : 'Chưa có dữ liệu'),
        tile('Giới hạn hôm nay', q ? formatMinutesCompact(effSec) : 'Chưa đặt'),
    );

    container.append(topBadges, ringWrap, metrics);
}

export function renderTodayScheduleCard(container, {report, policy}) {
    container.replaceChildren();
    const tz = report?.timezone || policy?.timezone || 'Asia/Ho_Chi_Minh';
    const schedule = report?.today_quota?.weekly_schedule || policy?.weekly_schedule || '';
    const {day, hour, minute} = currentLocalSlot(tz);

    const head = node('div', undefined, {class: 'child-card-head'});
    head.append(node('h2', `Lịch hôm nay (${DAY_NAMES[day]})`));
    container.append(head);

    if (schedule.length !== 336) {
        container.append(node('p', 'Bố mẹ chưa thiết lập khung giờ cho hôm nay.', {class: 'muted'}));
        return;
    }

    const dayBits = schedule.slice(day * 48, (day + 1) * 48);
    const wrap = node('div', undefined, {class: 'child-timeline-wrap'});
    const bar = node('div', undefined, {class: 'child-timeline-bar', role: 'img', 'aria-label': `Biểu đồ khung giờ hôm nay (${DAY_NAMES[day]})`});
    for (let i = 0; i < 48; i++) {
        const classes = ['child-slot'];
        if (dayBits[i] === '1') classes.push('allowed');
        if (i % 2 === 0) classes.push('is-hour-start');
        if (i % 12 === 0) classes.push('is-major-hour');
        bar.append(node('span', '', {class: classes.join(' ')}));
    }

    const totalMins = Math.max(0, Math.min(1440, (Number(hour) || 0) * 60 + (Number(minute) || 0)));
    const nowPct = Math.max(0.5, Math.min(99.5, (totalMins / 1440) * 100));
    const hh = String(Number(hour) || 0).padStart(2, '0');
    const mm = String(Number(minute) || 0).padStart(2, '0');
    const nowPin = node('span', '', {
        class: 'child-now-pin',
        title: `Hiện tại (${hh}:${mm})`,
        'aria-hidden': 'true',
    });
    nowPin.style.left = `${nowPct.toFixed(2)}%`;
    wrap.append(bar, nowPin);

    const axis = node('div', undefined, {class: 'child-timeline-axis'});
    for (const mark of ['00:00', '06:00', '12:00', '18:00', '24:00']) axis.append(node('span', mark));

    const ranges = slotRangesForDay(dayBits);
    const summaryText = ranges.length
        ? `Khung giờ được phép: ${ranges.join(', ')}`
        : 'Hôm nay là ngày nghỉ không dùng máy.';

    container.append(wrap, axis, node('p', summaryText, {class: 'child-schedule-summary'}));
}

export function renderHomeRecentUpdates(container, {requests, onSeeAll}) {
    container.replaceChildren();
    const head = node('div', undefined, {class: 'child-card-head'});
    head.append(node('h2', 'Yêu cầu gần đây'));
    if (requests.length > 0 && typeof onSeeAll === 'function') {
        const more = node('button', 'Xem tất cả →', {type: 'button', class: 'child-link-btn'});
        more.onclick = () => onSeeAll();
        head.append(more);
    }
    container.append(head);

    const recent = sortRequestsNewestFirst(requests).slice(0, 3);
    if (!recent.length) {
        container.append(node('p', 'Chưa có yêu cầu hoặc phản hồi mới.', {class: 'empty-state'}));
        return;
    }
    container.append(buildRequestCardList(recent));
}

/** 2. USAGE VIEW */
export function renderMyUsage(container, report, devices = []) {
    container.replaceChildren();
    const daily = report?.daily || [];
    const weekly = report?.weekly || [];
    const hasData = reportHasTelemetry(report, devices);
    const hasToday = todayHasTelemetry(report, devices);
    const todaySec = report?.today_quota?.used_seconds ?? (daily.at(-1)?.overall_seconds || 0);
    const totalPeriodSec = daily.reduce((sum, r) => sum + (r.overall_seconds || 0), 0);

    // Summary stats + SVG chart
    const statsCard = node('section', undefined, {class: 'child-card'});
    statsCard.append(node('h2', 'Thời gian sử dụng'));
    const stats = node('div', undefined, {class: 'child-usage-stats'});
    const makeStat = (label, value) => {
        const box = node('div', undefined, {class: 'child-quota-pill'});
        box.append(node('span', label), node('strong', value));
        return box;
    };
    stats.append(
        makeStat('Hôm nay', hasToday ? formatDurationHuman(todaySec) : 'Chưa có dữ liệu'),
        makeStat(`Tổng ${daily.length} ngày qua`, hasData ? formatDurationHuman(totalPeriodSec) : 'Chưa có dữ liệu'),
    );
    statsCard.append(stats);

    if (!hasData) {
        statsCard.append(node('p', 'Chưa có dữ liệu sử dụng trong khoảng thời gian này.', {class: 'empty-state'}));
    } else {
        const chartRows = daily.slice(-14);
        statsCard.append(buildSvgBarChart(chartRows, {
            valueFn: r => Math.round((r.overall_seconds || 0) / 60),
            labelFn: r => formatViShortDate(r.day),
            tooltipFn: (r, mins) => `${formatViDate(r.day)}: ${r.has_telemetry === false ? 'Chưa có dữ liệu' : formatMinutesCompact(mins * 60)}`,
            unit: 'phút',
            ariaLabel: 'Biểu đồ thời lượng sử dụng theo ngày',
            height: 172,
            viewWidth: 720,
        }));

        const showWeekly = (report?.days || daily.length) > 7 && weekly.length > 1;
        if (showWeekly) {
            statsCard.append(node('h3', 'Tổng theo tuần'));
            const wkList = node('div', undefined, {class: 'child-rule-rows'});
            for (const w of weekly) {
                const row = node('div', undefined, {class: 'child-rule-row'});
                const weekVal = w.has_telemetry === false && !(w.overall_seconds > 0)
                    ? 'Chưa có dữ liệu'
                    : formatDurationHuman(w.overall_seconds);
                row.append(node('span', `Tuần từ ${formatViDate(w.week_start)}`), node('strong', weekVal));
                wkList.append(row);
            }
            statsCard.append(wkList);
        }
    }
    container.append(statsCard);

    // Application usage card (matching Parent Dashboard classification, naming, and legacy handling)
    const allApps = report?.top_apps || [];
    const userApps = allApps.filter(r => !isSystemOrInternalApp(r.subject));
    const systemApps = allApps.filter(r => isSystemOrInternalApp(r.subject));
    const userDisambig = buildAppDisambiguationInfo(userApps);
    const sysGroupLabel = OGK_TERMS.systemApps?.groupLabel || 'Ứng dụng hệ thống & nền';

    const appsCard = node('section', undefined, {class: 'child-card'});
    appsCard.append(node('h2', 'Ứng dụng dùng nhiều nhất'));
    appsCard.append(buildChildRankList(userApps, {
        labelFn: r => normalizeReportAppLabel(r),
        subtleNoteFn: r => userDisambig.get(r)?.subtle || '',
        tone: 'primary',
        showShare: true,
        emptyText: 'Chưa có dữ liệu ứng dụng.',
    }));
    if (systemApps.length) {
        const sysDisambig = buildAppDisambiguationInfo(systemApps);
        const sysDetails = node('details', undefined, {class: 'tech-details'});
        sysDetails.append(
            node('summary', `${sysGroupLabel} (${systemApps.length})`),
            buildChildRankList(systemApps, {
                labelFn: r => normalizeReportAppLabel(r),
                subtleNoteFn: r => sysDisambig.get(r)?.subtle || '',
                tone: 'primary',
                showShare: false,
            }),
        );
        appsCard.append(sysDetails);
    }
    container.append(appsCard);

    // Website usage card (confirmed active browser visits only, yellow bars, no permanent subtitle)
    const webCard = node('section', undefined, {class: 'child-card'});
    webCard.append(node('h2', 'Thời gian trên trang web'));
    webCard.append(buildChildRankList(report?.top_domains || [], {
        labelFn: r => r.subject,
        tone: 'amber',
        showShare: true,
        emptyText: report?.has_browser_telemetry === false
            ? 'Chưa có dữ liệu trang web (cần kết nối tiện ích trình duyệt).'
            : 'Chưa có dữ liệu trang web.',
    }));
    container.append(webCard);

    // Concise privacy disclosure (accessible without cluttering the website heading)
    const privacyDetails = node('details', undefined, {class: 'tech-details child-privacy-disclosure'});
    privacyDetails.append(
        node('summary', 'Quyền riêng tư của con'),
        node('p', 'OpenGuard Kids chỉ ghi nhận tên miền chính khi con mở trình duyệt và thời lượng sử dụng; không lưu địa chỉ trang chi tiết, nội dung tin nhắn hay từ khóa tìm kiếm.'),
    );
    container.append(privacyDetails);
}

/** 3. REQUESTS VIEW */
export function buildRequestCardList(rows) {
    const list = node('div', undefined, {class: 'child-req-list'});
    for (const row of rows) {
        const card = node('article', undefined, {class: 'child-req-card'});
        const [label, cls] = REQ_STATUS[row.status] || ['Đang chờ bố mẹ', 'badge-pending'];
        const top = node('div', undefined, {class: 'child-req-top'});
        top.append(
            node('span', label, {class: `badge ${cls}`}),
            node('span', fmtWhen(row.created_at), {class: 'child-req-time'}),
        );
        card.append(top);

        const targetDomain = row.domain || (row.target_type === 'domain' ? row.subject : null);
        const targetApp = row.app_process_name || (row.target_type === 'app' ? row.subject : null);
        if (targetDomain) {
            card.append(node('div', `Trang web: ${targetDomain}`, {class: 'child-req-target'}));
        } else if (targetApp) {
            const friendly = normalizeFriendlyAppLabel(row.app_display_name, targetApp);
            card.append(node('div', `Ứng dụng: ${friendly}`, {class: 'child-req-target'}));
        }

        card.append(node('p', row.reason || '', {class: 'child-req-text'}));
        if (row.feedback) {
            const reply = node('div', undefined, {class: 'child-reply-bubble'});
            reply.append(
                node('span', 'Phản hồi của bố mẹ', {class: 'child-reply-label'}),
                node('span', row.feedback),
            );
            card.append(reply);
        }
        list.append(card);
    }
    return list;
}

export function renderMyRequestsHistory(container, requests) {
    container.replaceChildren();
    const ordered = sortRequestsNewestFirst(requests);
    if (!ordered.length) {
        container.append(node('p', 'Con chưa gửi yêu cầu nào.', {class: 'empty-state'}));
        return;
    }
    container.append(buildRequestCardList(ordered));
}

function humanizeMinutesInText(text) {
    return String(text || '').replace(/\b(\d+)\s*phút\b/g, (_m, n) => formatMinutesCompact(Number(n) * 60));
}

function childFriendlyRuleValue(val) {
    const human = humanizeMinutesInText(val);
    if (human === 'Cho phép') return 'Được phép';
    if (human === 'Chặn') return 'Đang chặn';
    return human.replace(/^Cho phép\b/, 'Được phép').replace(/^Chặn\b/, 'Đang chặn');
}

export function formatChildAuditItem(row) {
    const info = describeAuditEntry(row);
    const lines = [];
    let title = info.title;

    if (row?.action === 'policy_changed') {
        if (info.items.length === 1) {
            const ch = info.items[0];
            if (ch.label === 'Giới hạn ngày thường' || ch.label === 'Giới hạn cuối tuần') {
                title = `Thay đổi ${ch.label.toLowerCase()}`;
                lines.push(`${humanizeMinutesInText(ch.before)} → ${humanizeMinutesInText(ch.after)}`);
            } else if (ch.before) {
                lines.push(`${childFriendlyRuleValue(ch.before)} → ${childFriendlyRuleValue(ch.after)}`);
            }
        } else if (info.items.length > 1) {
            title = humanizeMinutesInText(info.title);
            for (const ch of info.items.slice(0, 4)) {
                const beforeText = ch.before ? childFriendlyRuleValue(ch.before) : null;
                const afterText = childFriendlyRuleValue(ch.after);
                lines.push(`${ch.label}: ${beforeText ? `${beforeText} → ${afterText}` : afterText}`);
            }
        } else {
            title = humanizeMinutesInText(info.title);
            if (info.summary && info.summary !== info.title && !/Không lưu chi tiết trước\/sau/.test(info.summary)) {
                lines.push(humanizeMinutesInText(info.summary));
            }
        }
    } else if (info.summary && info.summary !== info.title) {
        lines.push(info.summary);
    }

    return {
        actorLabel: info.actorLabel,
        timeLabel: info.timeLabel,
        title,
        lines,
    };
}

/** 4. RULES VIEW */
export function renderMyRules(container, {policyEnvelope, audit}) {
    container.replaceChildren();
    const policy = policyEnvelope?.policy || null;
    const published = Boolean(policyEnvelope?.published);

    // 4a. Daily limits & schedule
    const timeCard = node('section', undefined, {class: 'child-card'});
    timeCard.append(node('h2', 'Giới hạn thời gian và lịch dùng máy'));
    if (!policy || !published) {
        timeCard.append(node('p', 'Bố mẹ chưa áp dụng quy tắc cho thiết bị này.', {class: 'empty-state'}));
    } else {
        const pills = node('div', undefined, {class: 'child-quota-pills'});
        const makePill = (label, value) => {
            const p = node('div', undefined, {class: 'child-quota-pill'});
            p.append(node('span', label), node('strong', value));
            return p;
        };
        pills.append(
            makePill('Giới hạn ngày thường (T2 – T6)', `${formatMinutesCompact(policy.daily_quotas?.weekday_seconds)} / ngày`),
            makePill('Giới hạn cuối tuần (T7 – CN)', `${formatMinutesCompact(policy.daily_quotas?.weekend_seconds)} / ngày`),
        );
        timeCard.append(pills);

        const schedRows = summarizeWeeklySchedule(policy.weekly_schedule);
        if (schedRows.length) {
            timeCard.append(node('h3', 'Khung giờ được phép'));
            const list = node('div', undefined, {class: 'child-rule-rows'});
            for (const row of schedRows) {
                const el = node('div', undefined, {class: 'child-rule-row'});
                el.append(node('strong', row.label), node('span', row.hours));
                list.append(el);
            }
            timeCard.append(list);
        }
    }
    container.append(timeCard);

    // 4b. Apps, Websites & Always-Allowed Safety Exemptions
    if (policy && published) {
        const filterCard = node('section', undefined, {class: 'child-card'});
        filterCard.append(node('h2', 'Ứng dụng & Trang web'));

        const schools = policy.nt6_allowlist?.school_portals || [];
        const hotline = policy.nt6_allowlist?.hotline_domain || 'tongdai111.vn';
        const safeSites = [...new Set([...schools, hotline].filter(Boolean))];
        filterCard.append(node('h3', 'Luôn được mở (Học tập & An toàn)'));
        const safeChips = node('div', undefined, {class: 'child-chips'});
        for (const site of safeSites) {
            safeChips.append(node('span', site, {class: 'child-chip safe'}));
        }
        filterCard.append(safeChips);

        const groups = policy.app_group_rules || [];
        if (groups.length) {
            filterCard.append(node('h3', 'Giới hạn theo nhóm ứng dụng'));
            const gList = node('div', undefined, {class: 'child-rule-rows'});
            for (const g of groups) {
                const row = node('div', undefined, {class: 'child-rule-row'});
                const name = GROUP_LABELS[g.group] || g.group;
                const lim = g.daily_limit_seconds == null ? 'Không giới hạn riêng' : `${formatMinutesCompact(g.daily_limit_seconds)}/ngày`;
                row.append(node('strong', name), node('span', lim));
                gList.append(row);
            }
            filterCard.append(gList);
        }

        const cats = policy.category_rules || [];
        if (cats.length) {
            filterCard.append(node('h3', 'Nhóm nội dung trang web'));
            const cList = node('div', undefined, {class: 'child-rule-rows'});
            for (const c of cats) {
                const row = node('div', undefined, {class: 'child-rule-row'});
                const [actLabel, tone] = ACTION_BADGES[c.action] || [c.action, ''];
                const limNote = c.action === 'allow' && c.daily_limit_seconds != null ? ` · ${formatMinutesCompact(c.daily_limit_seconds)}/ngày` : '';
                row.append(
                    node('span', CATEGORY_LABELS[c.category] || c.category),
                    node('span', `${actLabel}${limNote}`, {class: `child-chip ${tone}`}),
                );
                cList.append(row);
            }
            filterCard.append(cList);
        }

        const appRules = policy.app_rules || [];
        if (appRules.length) {
            filterCard.append(node('h3', 'Quy tắc riêng cho ứng dụng'));
            const aChips = node('div', undefined, {class: 'child-chips'});
            for (const rule of appRules) {
                const [actLabel, tone] = ACTION_BADGES[rule.action] || [rule.action, ''];
                const limNote = rule.action === 'allow' && rule.daily_limit_seconds != null
                    ? ` · ${formatMinutesCompact(rule.daily_limit_seconds)}/ngày`
                    : '';
                aChips.append(node('span', `${friendlyAppName(rule.process_name)} · ${actLabel}${limNote}`, {class: `child-chip ${tone}`}));
            }
            filterCard.append(aChips);
        }

        const domRules = policy.domain_rules || [];
        if (domRules.length) {
            filterCard.append(node('h3', 'Quy tắc riêng cho trang web'));
            const dChips = node('div', undefined, {class: 'child-chips'});
            for (const rule of domRules) {
                const [actLabel, tone] = ACTION_BADGES[rule.action] || [rule.action, ''];
                const limNote = rule.action === 'allow' && rule.daily_limit_seconds != null
                    ? ` · ${formatMinutesCompact(rule.daily_limit_seconds)}/ngày`
                    : '';
                dChips.append(node('span', `${rule.domain} · ${actLabel}${limNote}`, {class: `child-chip ${tone}`}));
            }
            filterCard.append(dChips);
        }

        container.append(filterCard);
    }

    // 4c. Recent rule changes (human-readable, non-repetitive two-way transparency)
    const auditCard = node('section', undefined, {class: 'child-card'});
    auditCard.append(node('h2', 'Lịch sử thay đổi quy tắc'));
    const recentAudit = [...(audit || [])].reverse().slice(0, 15);
    if (!recentAudit.length) {
        auditCard.append(node('p', 'Chưa có thay đổi quy tắc nào.', {class: 'empty-state'}));
    } else {
        const list = node('div', undefined, {class: 'audit-timeline'});
        for (const row of recentAudit) {
            const entry = formatChildAuditItem(row);
            const item = node('article', undefined, {class: 'audit-timeline-item'});
            const head = node('div', undefined, {class: 'child-audit-head'});
            head.append(
                node('span', entry.actorLabel),
                node('span', entry.timeLabel),
            );
            item.append(head, node('div', entry.title, {class: 'child-audit-summary'}));
            if (entry.lines.length) {
                const subList = node('div', undefined, {class: 'child-audit-changes'});
                for (const text of entry.lines) {
                    subList.append(node('div', text, {class: 'child-audit-change-line'}));
                }
                item.append(subList);
            }
            list.append(item);
        }
        auditCard.append(list);
    }
    container.append(auditCard);
}
