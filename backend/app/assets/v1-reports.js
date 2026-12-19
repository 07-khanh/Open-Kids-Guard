import {node, table, pages} from './v1-api.js';

const minutes = seconds => (seconds / 60).toFixed(1);
const friendlyDuration = seconds => {
    const total = Math.max(0, Math.round(seconds || 0));
    const hrs = Math.floor(total / 3600);
    const mins = Math.floor((total % 3600) / 60);
    return hrs > 0 ? `${hrs}g ${mins}p (${minutes(total)} min)` : `${minutes(total)} min`;
};
const when = value => value ? new Date(typeof value === 'number' ? value * 1000 : value).toLocaleString() : 'Not recorded';

function svgIcon(kind) {
    if (typeof document.createElementNS !== 'function') return null;
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('width', '28');
    svg.setAttribute('height', '28');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('class', 'summary-icon');
    const path = document.createElementNS(ns, 'path');
    path.setAttribute('fill', 'none');
    path.setAttribute('stroke', 'currentColor');
    path.setAttribute('stroke-width', '2');
    path.setAttribute('stroke-linecap', 'round');
    path.setAttribute('stroke-linejoin', 'round');
    if (kind === 'clock') {
        path.setAttribute('d', 'M12 6v6l4 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z');
    } else if (kind === 'shield') {
        path.setAttribute('d', 'M12 3l7 4v5c0 5-3.5 8-7 9-3.5-1-7-4-7-9V7l7-4z');
    } else {
        path.setAttribute('d', 'M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z');
    }
    svg.appendChild(path);
    return svg;
}

function summaryCard(kind, title, value, detail) {
    const card = node('article', undefined, {class: 'summary-card'});
    const icon = svgIcon(kind);
    if (icon) card.append(icon);
    const body = node('div');
    body.append(node('h3', title), node('p', value, {class: 'summary-value'}), node('p', detail, {class: 'muted'}));
    card.append(body);
    return card;
}

export function transparencySignature({report, audit, requests}) {
    const daily = (report?.daily || []).map(row => `${row.day}:${row.overall_seconds}:${row.app_seconds}:${row.domain_seconds}:${row.blocked_apps}:${row.blocked_domains}`).join(',');
    const reqs = (requests || []).map(row => `${row.request_id}:${row.status}:${row.decided_at || ''}`).join(',');
    const audits = (audit || []).length;
    return `${report?.timezone || ''}|${report?.blocked_attempts || 0}|${daily}|${reqs}|${audits}`;
}

export async function loadTransparency(api, childId, container, days = 7) {
    // The same owned endpoints and renderer serve parent and child.
    const path = `children/${encodeURIComponent(childId)}`;
    const [report, audit, requests] = await Promise.all([
        api.call(`${path}/reports?days=${days}`), pages(api, `${path}/audit`), pages(api, `${path}/requests`)
    ]);
    container.replaceChildren();
    const latestDay = report.daily && report.daily.length ? report.daily[report.daily.length - 1] : null;
    const todaySeconds = latestDay ? latestDay.overall_seconds : 0;
    const pendingCount = requests.filter(row => row.status === 'pending').length;

    const cards = node('div', undefined, {class: 'summary-cards'});
    cards.append(
        summaryCard('clock', 'Hôm nay · Today', friendlyDuration(todaySeconds), latestDay ? `Ngày ${latestDay.day} (${report.timezone})` : `Múi giờ ${report.timezone}`),
        summaryCard('shield', 'Lần bị chặn · Blocked attempts', String(report.blocked_attempts), 'Gửi yêu cầu nếu thấy trang bị chặn nhầm.'),
        summaryCard('chat', 'Yêu cầu · Requests', `${requests.length} (${pendingCount} đang chờ)`, 'Phụ huynh và em xem chung lịch sử phản hồi.')
    );

    container.append(
        node('h2', 'Today and this week — Hôm nay và tuần này'),
        cards,
        node('p', `Household time: ${report.timezone}. ${report.blocked_attempts} blocked attempts in this period.`),
        node('p', 'Overall time includes active use across devices. App and website time describes that use; it is not added to overall time. Missing uploads can make recent data incomplete.')
    );
    const charts = node('div', undefined, {class: 'charts'});
    for (const [key, label] of [['daily', 'Daily minutes'], ['weekly', 'Weekly minutes']]) {
        const section = node('section'); section.append(node('h3', label));
        const max = Math.max(1, ...report[key].map(row => row.overall_seconds));
        report[key].forEach(row => {
            const line = node('div', undefined, {class: 'bar-row'});
            const bar = node('meter', undefined, {min: '0', max: String(max), value: String(row.overall_seconds)});
            bar.setAttribute('aria-label', `${row.day || row.week_start}: ${minutes(row.overall_seconds)} minutes`);
            line.append(node('span', row.day || row.week_start), bar, node('span', minutes(row.overall_seconds))); section.append(line);
        }); charts.append(section);
    }
    container.append(charts, table(['Day', 'Overall min', 'App min', 'Website min', 'App blocks', 'Web blocks'],
        report.daily.map(row => [row.day, minutes(row.overall_seconds), minutes(row.app_seconds), minutes(row.domain_seconds), row.blocked_apps, row.blocked_domains])));
    for (const [key, label] of [['top_apps', 'Top 10 applications'], ['top_domains', 'Top 10 websites']]) {
        container.append(node('h3', label), table(['Name', 'Minutes'], report[key].map(row => [row.subject, minutes(row.duration_sec)])));
    }
    container.append(node('h3', 'Website categories'), table(['Category', 'Minutes'], Object.entries(report.category_seconds).map(([key, value]) => [key, minutes(value)])));
    container.append(node('h3', 'Your requests and parent responses'), table(['Sent', 'Request', 'Decision', 'Response', 'Decided'],
        requests.map(row => [when(row.created_at), row.reason, row.status, row.feedback, when(row.decided_at)])));
    container.append(node('h3', 'Who changed the rules'), node('p', 'You and your parent see this same history. Open a change to see its old and new values.'));
    container.append(table(['When', 'Actor', 'IP', 'Action', 'Old → new'], audit.map(row => {
        const details = node('details'); details.append(node('summary', 'View change'), node('pre', JSON.stringify({old: row.before, new: row.after}, null, 2)));
        return [when(row.ts), `${row.actor.role}: ${row.actor.principal_id}`, row.source_ip, row.action, details];
    })));
    return {report, audit, requests};
}
