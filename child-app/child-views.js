/**
 * Child-specific UI renderers for OpenGuard Kids (/child/).
 * Renders only real backend data belonging to the signed-in child profile
 * across four calm, age-appropriate areas: Home, My Usage, My Requests, My Rules.
 */
import {node} from '/assets/v1-api.js';
import {
    buildSvgBarChart,
    describeAuditEntry,
    formatViDate,
    formatViDateTime,
    formatViShortDate,
    friendlyAppName,
} from '/assets/v1-reports.js';
import {OGK_TERMS} from '/assets/ogk-terminology.js';

const DAY_NAMES = ['Thứ 2', 'Thứ 3', 'Thứ 4', 'Thứ 5', 'Thứ 6', 'Thứ 7', 'Chủ nhật'];

const CATEGORY_LABELS = {
    ...OGK_TERMS.categories,
    entertainment: 'Giải trí phù hợp',
    age_inappropriate: 'Nội dung không phù hợp lứa tuổi',
    unclassified: 'Trang web khác',
};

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
    const total = Math.max(0, Math.round((Number(seconds) || 0) / 60));
    const hrs = Math.floor(total / 60);
    const mins = total % 60;
    if (hrs > 0) return mins > 0 ? `${hrs}g ${mins}p` : `${hrs} giờ`;
    return `${total} phút`;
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
        return {day, slot: hour * 2 + (minute >= 30 ? 1 : 0)};
    } catch {
        return {day: 0, slot: 16};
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
    if (active) return {label: 'Máy tính đang hoạt động', cls: 'badge-online'};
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
        node('span', inAllowedWindow ? 'Đang trong khung giờ được dùng' : 'Đang ngoài giờ dùng máy', {
            class: `badge ${inAllowedWindow ? 'badge-applied' : 'badge-pending'}`,
        }),
    );

    const remSec = q ? Math.max(0, q.remaining_seconds || 0) : null;
    const usedSec = q ? Math.max(0, q.used_seconds || 0) : (report?.daily?.at(-1)?.overall_seconds || 0);
    const effSec = q ? Math.max(0, q.effective_limit_seconds || 0) : 0;
    const remRatio = effSec > 0 && remSec != null && hasTodayData ? Math.max(0, Math.min(1, remSec / effSec)) : 1;
    const usedPct = effSec > 0 && hasTodayData ? Math.min(100, Math.round((usedSec / effSec) * 100)) : 0;
    const level = !q || !hasTodayData ? 'ok' : (usedPct >= 90 || remSec <= 60 ? 'high' : (usedPct >= 75 ? 'warn' : 'ok'));

    const radius = 74;
    const circ = 2 * Math.PI * radius;
    const offset = q && hasTodayData ? circ * (1 - remRatio) : circ;

    const ringWrap = node('div', undefined, {class: 'child-ring-wrap'});
    const svg = createSvg('svg', {viewBox: '0 0 176 176', class: 'child-ring-svg', 'aria-hidden': 'true'});
    svg.append(
        createSvg('circle', {cx: 88, cy: 88, r: radius, class: 'child-ring-track'}),
        createSvg('circle', {
            cx: 88, cy: 88, r: radius, class: 'child-ring-fill', 'data-level': level,
            'stroke-dasharray': circ.toFixed(1),
            'stroke-dashoffset': offset.toFixed(1),
        }),
    );
    const center = node('div', undefined, {class: 'child-ring-center'});
    center.append(
        node('span', 'Thời gian còn lại', {class: 'child-ring-label'}),
        node('span', q ? (hasTodayData ? formatMinutesShort(remSec) : 'Chưa có dữ liệu') : 'Chưa đặt', {class: 'child-ring-value'}),
    );
    if (q && q.grant_seconds > 0) {
        center.append(node('span', `+${Math.round(q.grant_seconds / 60)}p tặng thêm`, {class: 'child-ring-sub'}));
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
        tile('Đã dùng hôm nay', hasTodayData ? formatMinutesShort(usedSec) : 'Chưa có dữ liệu'),
        tile('Giới hạn hôm nay', q ? formatMinutesShort(effSec) : 'Chưa đặt'),
        tile('Mức đã dùng', q && hasTodayData ? `${usedPct}%` : '—'),
    );

    container.append(topBadges, ringWrap, metrics);
}

export function renderTodayScheduleCard(container, {report, policy}) {
    container.replaceChildren();
    const tz = report?.timezone || policy?.timezone || 'Asia/Ho_Chi_Minh';
    const schedule = report?.today_quota?.weekly_schedule || policy?.weekly_schedule || '';
    const {day, slot} = currentLocalSlot(tz);

    const head = node('div', undefined, {class: 'child-card-head'});
    head.append(node('h2', `Lịch hôm nay (${DAY_NAMES[day]})`));
    container.append(head);

    if (schedule.length !== 336) {
        container.append(node('p', 'Bố mẹ chưa thiết lập khung giờ cho hôm nay.', {class: 'muted'}));
        return;
    }

    const dayBits = schedule.slice(day * 48, (day + 1) * 48);
    const bar = node('div', undefined, {class: 'child-timeline-bar', role: 'img', 'aria-label': 'Biểu đồ khung giờ hôm nay'});
    for (let i = 0; i < 48; i++) {
        const cls = i === slot ? 'child-slot now' : (dayBits[i] === '1' ? 'child-slot allowed' : 'child-slot');
        bar.append(node('span', '', {class: cls}));
    }
    const axis = node('div', undefined, {class: 'child-timeline-axis'});
    for (const mark of ['00:00', '06:00', '12:00', '18:00', '24:00']) axis.append(node('span', mark));

    const ranges = slotRangesForDay(dayBits);
    const summaryText = ranges.length
        ? `Khung giờ được dùng: ${ranges.join(', ')}`
        : 'Hôm nay là ngày nghỉ không dùng máy.';

    container.append(bar, axis, node('p', summaryText, {class: 'child-schedule-summary'}));
}

export function renderHomeRecentUpdates(container, {requests, onSeeAll}) {
    container.replaceChildren();
    const head = node('div', undefined, {class: 'child-card-head'});
    head.append(node('h2', 'Phản hồi & Yêu cầu gần đây'));
    if (requests.length > 0 && typeof onSeeAll === 'function') {
        const more = node('button', 'Xem tất cả →', {type: 'button', class: 'child-link-btn'});
        more.onclick = () => onSeeAll();
        head.append(more);
    }
    container.append(head);

    const recent = [...requests].reverse().slice(0, 3);
    if (!recent.length) {
        container.append(node('p', 'Chưa có yêu cầu hoặc phản hồi mới.', {class: 'empty-state'}));
        return;
    }
    container.append(buildRequestCardList(recent));
}

/** 2. MY USAGE VIEW */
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
    statsCard.append(node('h2', 'Hôm nay em đã dùng gì'));
    const stats = node('div', undefined, {class: 'child-usage-stats'});
    const makeStat = (label, value) => {
        const box = node('div', undefined, {class: 'child-quota-pill'});
        box.append(node('span', label), node('strong', value));
        return box;
    };
    stats.append(
        makeStat('Hôm nay', hasToday ? formatMinutesShort(todaySec) : 'Chưa có dữ liệu'),
        makeStat(`Tổng ${daily.length} ngày qua`, hasData ? formatMinutesShort(totalPeriodSec) : 'Chưa có dữ liệu'),
    );
    statsCard.append(stats);

    if (!hasData) {
        statsCard.append(node('p', 'Chưa có dữ liệu sử dụng trong khoảng thời gian này. Biểu đồ sẽ hiển thị khi máy tính bắt đầu ghi nhận thời gian.', {class: 'empty-state'}));
    } else {
        const chartRows = daily.slice(-14);
        statsCard.append(buildSvgBarChart(chartRows, {
            valueFn: r => Math.round((r.overall_seconds || 0) / 60),
            labelFn: r => formatViShortDate(r.day),
            tooltipFn: (r, mins) => `${formatViDate(r.day)}: ${r.has_telemetry === false ? 'Chưa có dữ liệu' : `${mins} phút`}`,
            unit: 'phút',
            ariaLabel: 'Biểu đồ thời lượng sử dụng theo ngày của em',
            height: 195,
        }));

        if (weekly.length) {
            statsCard.append(node('h3', 'Tổng theo tuần'));
            const wkList = node('div', undefined, {class: 'child-rule-rows'});
            for (const w of weekly) {
                const row = node('div', undefined, {class: 'child-rule-row'});
                row.append(node('span', `Tuần từ ${formatViDate(w.week_start)}`), node('strong', formatMinutesShort(w.overall_seconds)));
                wkList.append(row);
            }
            statsCard.append(wkList);
        }
    }
    container.append(statsCard);

    // Personal application & website breakdown
    const makeRankCard = (title, rows, isWeb = false, emptyMsg = 'Chưa có dữ liệu.', subtitle = '') => {
        const card = node('section', undefined, {class: 'child-card'});
        card.append(node('h2', title));
        if (subtitle) card.append(node('p', subtitle, {class: 'muted'}));
        if (!rows || !rows.length) {
            card.append(node('p', emptyMsg, {class: 'empty-state'}));
            return card;
        }
        const top = rows.slice(0, 10);
        const maxDur = Math.max(1, ...top.map(r => r.duration_sec || 0));
        const list = node('div', undefined, {class: 'child-rank-list'});
        top.forEach(item => {
            const r = node('div', undefined, {class: 'child-rank-row'});
            const displayLabel = isWeb ? item.subject : friendlyAppName(item.subject);
            const letter = String(displayLabel || '?').replace(/^www\./, '').slice(0, 1).toUpperCase();
            r.append(node('span', letter, {class: `child-rank-badge${isWeb ? ' web' : ''}`, 'aria-hidden': 'true'}));
            const info = node('div', undefined, {class: 'child-rank-info'});
            info.append(node('div', displayLabel, {class: 'child-rank-name', title: item.subject}));
            const track = node('div', undefined, {class: 'child-rank-track'});
            const fill = node('div', undefined, {class: 'child-rank-fill'});
            fill.style.width = `${Math.max(4, Math.round(((item.duration_sec || 0) / maxDur) * 100))}%`;
            track.append(fill);
            info.append(track);
            r.append(info, node('span', formatMinutesShort(item.duration_sec), {class: 'child-rank-time'}));
            list.append(r);
        });
        card.append(list);
        return card;
    };

    container.append(
        makeRankCard('Top 10 ứng dụng em dùng nhiều', report?.top_apps, false, 'Chưa có dữ liệu ứng dụng.'),
        makeRankCard(
            'Top 10 trang web em truy cập nhiều',
            report?.top_domains,
            true,
            'Chưa có dữ liệu trang web.',
            'Chỉ ghi nhận tên miền chính khi mở trình duyệt; không lưu địa chỉ trang chi tiết hay từ khóa tìm kiếm.',
        ),
    );
}

/** 3. MY REQUESTS VIEW */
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
        if (row.domain) {
            card.append(node('div', `Trang web: ${row.domain}`, {class: 'badge badge-neutral', style: 'margin:4px 0;align-self:flex-start;'}));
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
    const ordered = [...(requests || [])].reverse();
    if (!ordered.length) {
        container.append(node('p', 'Em chưa gửi yêu cầu nào.', {class: 'empty-state'}));
        return;
    }
    container.append(buildRequestCardList(ordered));
}

/** 4. MY RULES VIEW */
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
            makePill('Ngày thường (T2 – T6)', formatMinutesShort(policy.daily_quotas?.weekday_seconds)),
            makePill('Cuối tuần (T7 – CN)', formatMinutesShort(policy.daily_quotas?.weekend_seconds)),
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
        timeCard.append(node('p', 'Giới hạn giúp em cân bằng giữa học tập, vui chơi và nghỉ ngơi.', {class: 'muted', style: 'margin-top:12px;'}));
    }
    container.append(timeCard);

    // 4b. Apps, Websites & Always-Allowed Safety Exemptions
    if (policy && published) {
        const filterCard = node('section', undefined, {class: 'child-card'});
        filterCard.append(node('h2', 'Ứng dụng và trang web'));

        const schools = policy.nt6_allowlist?.school_portals || [];
        const hotline = policy.nt6_allowlist?.hotline_domain || 'tongdai111.vn';
        filterCard.append(node('h3', 'Luôn được mở (Học tập & An toàn)'));
        const safeChips = node('div', undefined, {class: 'child-chips'});
        for (const site of [...schools, hotline]) {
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
                const lim = g.daily_limit_seconds == null ? 'Không giới hạn riêng' : `${formatMinutesShort(g.daily_limit_seconds)}/ngày`;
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
                const limNote = c.action === 'allow' && c.daily_limit_seconds != null ? ` · ${formatMinutesShort(c.daily_limit_seconds)}/ngày` : '';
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
                aChips.append(node('span', `${friendlyAppName(rule.process_name)} · ${actLabel}`, {class: `child-chip ${tone}`}));
            }
            filterCard.append(aChips);
        }

        const domRules = policy.domain_rules || [];
        if (domRules.length) {
            filterCard.append(node('h3', 'Quy tắc riêng cho trang web'));
            const dChips = node('div', undefined, {class: 'child-chips'});
            for (const rule of domRules) {
                const [actLabel, tone] = ACTION_BADGES[rule.action] || [rule.action, ''];
                dChips.append(node('span', `${rule.domain} · ${actLabel}`, {class: `child-chip ${tone}`}));
            }
            filterCard.append(dChips);
        }

        container.append(filterCard);
    }

    // 4c. Recent rule changes (human-readable, two-way transparency)
    const auditCard = node('section', undefined, {class: 'child-card'});
    auditCard.append(node('h2', 'Lịch sử thay đổi quy tắc'));
    const recentAudit = [...(audit || [])].reverse().slice(0, 15);
    if (!recentAudit.length) {
        auditCard.append(node('p', 'Chưa có thay đổi quy tắc nào.', {class: 'empty-state'}));
    } else {
        const list = node('div', undefined, {class: 'child-audit-list'});
        for (const row of recentAudit) {
            const info = describeAuditEntry(row);
            const item = node('div', undefined, {class: 'child-audit-item'});
            const head = node('div', undefined, {class: 'child-audit-head'});
            head.append(
                node('span', info.actorLabel),
                node('span', info.timeLabel),
            );
            item.append(head, node('div', info.summary, {class: 'child-audit-summary'}));
            if (info.items.length) {
                const subList = node('div', undefined, {class: 'child-audit-changes'});
                for (const ch of info.items.slice(0, 4)) {
                    const line = node('div', `${ch.label}: ${ch.before ? `${ch.before} → ${ch.after}` : ch.after}`, {class: 'child-audit-change-line'});
                    subList.append(line);
                }
                item.append(subList);
            }
            list.append(item);
        }
        auditCard.append(list);
    }
    container.append(auditCard);
}
