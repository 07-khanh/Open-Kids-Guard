import {node, table, pages} from './v1-api.js';
const minutes = seconds => (seconds / 60).toFixed(1);
const when = value => value ? new Date(typeof value === 'number' ? value * 1000 : value).toLocaleString() : 'Not recorded';
export async function loadTransparency(api, childId, container, days = 7) {
    // The same owned endpoints and renderer serve parent and child.
    const path = `children/${encodeURIComponent(childId)}`;
    const [report, audit, requests] = await Promise.all([
        api.call(`${path}/reports?days=${days}`), pages(api, `${path}/audit`), pages(api, `${path}/requests`)
    ]);
    container.replaceChildren();
    container.append(node('h2', 'Today and this week'), node('p', `Household time: ${report.timezone}. ${report.blocked_attempts} blocked attempts in this period.`),
        node('p', 'Overall time includes active use across devices. App and website time describes that use; it is not added to overall time. Missing uploads can make recent data incomplete.'));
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
