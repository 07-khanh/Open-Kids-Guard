import {node, table, pages} from './v1-api.js';

const minutes = seconds => (seconds / 60).toFixed(1);
export const friendlyDuration = seconds => {
    const total = Math.max(0, Math.round(seconds || 0));
    const hrs = Math.floor(total / 3600);
    const mins = Math.floor((total % 3600) / 60);
    return hrs > 0 ? `${hrs}g ${mins}p (${minutes(total)} min)` : `${minutes(total)} min`;
};
const when = value => value ? new Date(typeof value === 'number' ? value * 1000 : value).toLocaleString() : 'Chưa ghi nhận';

const CATEGORY_LABELS = {
    education: 'Giáo dục (education)',
    entertainment: 'Giải trí phù hợp (entertainment)',
    social: 'Mạng xã hội (social)',
    games: 'Trò chơi (games)',
    age_inappropriate: 'Không phù hợp lứa tuổi (age_inappropriate)',
    unclassified: 'Chưa phân loại (unclassified)',
};

const REQUEST_STATUS = {
    pending: ['Đang chờ phụ huynh', 'badge-pending'],
    approved: ['Đã đồng ý', 'badge-approved'],
    denied: ['Từ chối', 'badge-denied'],
    answered: ['Đã phản hồi', 'badge-answered'],
};

const ROLE_LABELS = {
    parent: 'Phụ huynh',
    'child-view': 'Trẻ em',
    admin: 'Quản trị viên',
};

const ACTION_LABELS = {
    policy_changed: 'Cập nhật quy tắc sử dụng',
    override_granted: 'Tặng thêm giờ / Ngoại lệ lịch',
    command_issued: 'Gửi lệnh điều khiển',
    request_reviewed: 'Phản hồi yêu cầu của trẻ',
    device_enrolled: 'Ghép đôi thiết bị mới',
    device_revoked: 'Thu hồi quyền thiết bị',
    credentials_reset: 'Đặt lại mã PIN / mật khẩu',
    role_changed: 'Thay đổi vai trò tài khoản',
    child_created: 'Tạo hồ sơ trẻ',
    pairing_created: 'Tạo mã ghép đôi',
    data_deleted: 'Xóa toàn bộ dữ liệu hồ sơ',
};

const CMD_NAMES = {
    lock_now: 'Khóa máy ngay',
    unlock: 'Mở khóa thủ công',
    add_15m: 'Thêm 15 phút',
    schedule_exception: 'Ngoại lệ khung giờ',
    wipe_local_data: 'Xóa dữ liệu trên máy con',
    reply: 'Chỉ phản hồi văn bản',
    deny: 'Từ chối yêu cầu',
    allow_domain: 'Mở khóa tên miền',
    allow_app: 'Cho phép ứng dụng',
};

export function summarizeAuditChange(row) {
    const action = row?.action || '';
    const before = row?.before || null;
    const after = row?.after || null;
    if (action === 'policy_changed') {
        const oldPol = before?.policy;
        const newPol = after?.policy;
        if (newPol) {
            const ver = oldPol ? `v${oldPol.policy_version} → v${newPol.policy_version}` : `v${newPol.policy_version}`;
            const wd = Math.round((newPol.daily_quotas?.weekday_seconds || 0) / 60);
            const we = Math.round((newPol.daily_quotas?.weekend_seconds || 0) / 60);
            return `Chính sách ${ver} (Ngày thường ${wd} phút, Cuối tuần ${we} phút)`;
        }
    }
    if (action === 'override_granted') {
        if (after?.grant_seconds) return `Tặng thêm +${Math.round(after.grant_seconds / 60)} phút vào quỹ hôm nay`;
        if (after?.schedule_expires_at) return `Cho phép dùng ngoài lịch tới ${when(after.schedule_expires_at)}`;
    }
    if (action === 'command_issued' && after?.command_action) {
        return `Lệnh: ${CMD_NAMES[after.command_action] || after.command_action}`;
    }
    if (action === 'request_reviewed') {
        const decision = REQUEST_STATUS[after?.request_status]?.[0] || after?.request_status || 'Đã xử lý';
        const act = after?.command_action ? ` (${CMD_NAMES[after.command_action] || after.command_action})` : '';
        return `Quyết định: ${decision}${act}`;
    }
    if (action === 'device_enrolled') return 'Thiết bị mới đã được ghép đôi thành công';
    if (action === 'device_revoked') return 'Đã thu hồi token và phiên đăng nhập của thiết bị';
    if (action === 'credentials_reset') return 'Đã đặt lại mã PIN hoặc mật khẩu';
    if (action === 'child_created') return 'Đã tạo hồ sơ trẻ mới';
    if (action === 'pairing_created') return 'Đã tạo mã ghép đôi tạm thời (10 phút)';
    if (action === 'data_deleted') return 'Đã xóa dữ liệu hồ sơ theo yêu cầu phụ huynh';
    return ACTION_LABELS[action] || action;
}

function svgIcon(kind) {
    if (typeof document.createElementNS !== 'function') return null;
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('width', '26');
    svg.setAttribute('height', '26');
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
    const q = report?.today_quota;
    const quotaKey = q ? `${q.effective_limit_seconds}:${q.used_seconds}:${q.grant_seconds}:${q.policy_version}` : '';
    return `${report?.timezone || ''}|${report?.blocked_attempts || 0}|${quotaKey}|${daily}|${reqs}|${audits}`;
}

export async function loadTransparency(api, childId, container, days = 7) {
    // The same owned endpoints and renderer serve parent and child (NT5).
    const path = `children/${encodeURIComponent(childId)}`;
    const [report, audit, requests] = await Promise.all([
        api.call(`${path}/reports?days=${days}`), pages(api, `${path}/audit`), pages(api, `${path}/requests`)
    ]);
    container.replaceChildren();
    const latestDay = report.daily && report.daily.length ? report.daily[report.daily.length - 1] : null;
    const todaySeconds = report.today_quota ? report.today_quota.used_seconds : (latestDay ? latestDay.overall_seconds : 0);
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
        node('p', `Múi giờ gia đình: ${report.timezone}. Tổng cộng ${report.blocked_attempts} lượt chặn trong khoảng thời gian này.`, {class: 'muted'}),
        node('p', 'Thời gian tổng phản ánh thời gian dùng máy thực tế trên tất cả thiết bị. Thời gian từng ứng dụng và website chỉ giúp giải thích chi tiết, không cộng dồn thêm vào tổng thời gian.', {class: 'muted'})
    );

    const charts = node('div', undefined, {class: 'charts'});
    for (const [key, label] of [['daily', 'Biểu đồ theo ngày (Daily minutes)'], ['weekly', 'Biểu đồ theo tuần (Weekly minutes)']]) {
        const section = node('section');
        section.append(node('h3', label));
        const max = Math.max(1, ...report[key].map(row => row.overall_seconds));
        report[key].forEach(row => {
            const line = node('div', undefined, {class: 'bar-row'});
            const bar = node('meter', undefined, {min: '0', max: String(max), value: String(row.overall_seconds)});
            bar.setAttribute('aria-label', `${row.day || row.week_start}: ${minutes(row.overall_seconds)} minutes`);
            line.append(node('span', row.day || row.week_start), bar, node('span', `${minutes(row.overall_seconds)} p`));
            section.append(line);
        });
        charts.append(section);
    }
    container.append(charts);

    container.append(
        node('h3', 'Chi tiết theo ngày'),
        table(
            ['Ngày', 'Tổng (phút)', 'Ứng dụng (phút)', 'Trang web (phút)', 'Chặn ứng dụng', 'Chặn trang web'],
            report.daily.map(row => [row.day, minutes(row.overall_seconds), minutes(row.app_seconds), minutes(row.domain_seconds), String(row.blocked_apps), String(row.blocked_domains)])
        )
    );

    for (const [key, label, emptyMsg] of [
        ['top_apps', 'Top 10 ứng dụng · Top 10 applications', 'Chưa có dữ liệu sử dụng ứng dụng trong khoảng thời gian này.'],
        ['top_domains', 'Top 10 trang web · Top 10 websites', 'Chưa có dữ liệu truy cập trang web trong khoảng thời gian này.'],
    ]) {
        container.append(node('h3', label));
        if (report[key] && report[key].length) {
            container.append(table(['Tên (Name)', 'Thời lượng (phút)'], report[key].map(row => [row.subject, minutes(row.duration_sec)])));
        } else {
            container.append(node('p', emptyMsg, {class: 'empty-state'}));
        }
    }

    container.append(node('h3', 'Nhóm nội dung trang web · Website categories'));
    const catEntries = Object.entries(report.category_seconds || {});
    if (catEntries.length) {
        container.append(table(['Nhóm (Category)', 'Thời lượng (phút)'], catEntries.map(([key, value]) => [CATEGORY_LABELS[key] || key, minutes(value)])));
    } else {
        container.append(node('p', 'Chưa có dữ liệu phân loại trang web trong khoảng thời gian này.', {class: 'empty-state'}));
    }

    container.append(node('h3', 'Yêu cầu của con và phản hồi của phụ huynh'));
    if (requests.length) {
        container.append(table(
            ['Thời gian gửi', 'Nội dung yêu cầu', 'Trạng thái', 'Phản hồi của phụ huynh', 'Thời điểm trả lời'],
            requests.map(row => {
                const [statusLabel, badgeCls] = REQUEST_STATUS[row.status] || [row.status, 'badge-neutral'];
                return [
                    when(row.created_at),
                    row.reason,
                    node('span', statusLabel, {class: `badge ${badgeCls}`}),
                    row.feedback || 'Đang chờ phụ huynh phản hồi',
                    when(row.decided_at),
                ];
            })
        ));
    } else {
        container.append(node('p', 'Chưa có yêu cầu nào được gửi.', {class: 'empty-state'}));
    }

    container.append(
        node('h3', 'Nhật ký thay đổi quy tắc · Who changed the rules'),
        node('p', 'Cả phụ huynh và trẻ đều xem cùng một nhật ký này. Mở từng mục để xem chi tiết giá trị cũ và mới.', {class: 'muted'})
    );
    if (audit.length) {
        const recentAudit = [...audit].reverse();
        container.append(table(
            ['Thời điểm', 'Người thực hiện', 'Địa chỉ IP', 'Thao tác', 'Nội dung thay đổi'],
            recentAudit.map(row => {
                const actorRole = ROLE_LABELS[row.actor?.role] || row.actor?.role || 'Hệ thống';
                const actionLabel = ACTION_LABELS[row.action] || row.action;
                const summary = summarizeAuditChange(row);
                const cell = node('div');
                cell.append(node('div', summary));
                const details = node('details');
                details.append(
                    node('summary', 'Xem chi tiết kỹ thuật (Cũ → Mới)'),
                    node('pre', JSON.stringify({old: row.before, new: row.after}, null, 2))
                );
                cell.append(details);
                return [when(row.ts), actorRole, row.source_ip || '—', actionLabel, cell];
            })
        ));
    } else {
        container.append(node('p', 'Chưa có thay đổi quy tắc nào được ghi nhận.', {class: 'empty-state'}));
    }
    return {report, audit, requests};
}
