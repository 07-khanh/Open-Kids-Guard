import {node, table} from '/assets/v1-api.js';

const WIPE_STATUS_LABELS = {
    'pending wipe': ['Đang chờ xóa trên máy con', 'badge-pending'],
    applied: ['Đã xác nhận xóa trên máy con', 'badge-applied'],
    wiped: ['Đã xóa sạch trên máy con', 'badge-applied'],
    completed: ['Đã hoàn tất xóa', 'badge-applied'],
};

export async function loadWipes(api, holder) {
    const rows = await api.call('deletions');
    if (!rows.length) {
        holder.replaceChildren(node('p', 'Chưa có yêu cầu xóa dữ liệu nào đang chờ hoặc đã hoàn tất.', {class: 'empty-state'}));
        return;
    }
    const headers = ['Yêu cầu xóa', 'Thiết bị', 'Trạng thái xóa'];
    const shortId = value => {
        const s = String(value || '');
        return s.length > 8 ? s.slice(0, 8).toUpperCase() : (s || '—');
    };
    const idCell = (prefix, fullId) => {
        const wrap = node('div');
        wrap.append(node('div', `${prefix} #${shortId(fullId)}`));
        const details = node('details', undefined, {class: 'rule-details'});
        details.append(
            node('summary', 'Mã kỹ thuật'),
            node('code', String(fullId || '')),
        );
        wrap.append(details);
        return wrap;
    };
    const tbl = table(
        headers,
        rows.map(row => {
            const [label, cls] = WIPE_STATUS_LABELS[row.status] || [row.status, 'badge-neutral'];
            return [
                idCell('Yêu cầu', row.deletion_id),
                idCell('Máy tính', row.device_id),
                node('span', label, {class: `badge ${cls}`}),
            ];
        }),
    );
    tbl.setAttribute('class', 'responsive-table');
    const tbody = tbl.childNodes?.[1];
    if (tbody?.childNodes) {
        for (const tr of tbody.childNodes) {
            (tr.childNodes || []).forEach((td, idx) => td.setAttribute('data-label', headers[idx] || ''));
        }
    }
    holder.replaceChildren(tbl);
}

export async function deleteProfile(api, selected, confirmDeletion, childName = '') {
    const targetLabel = childName ? `hồ sơ "${childName}"` : 'hồ sơ trẻ này';
    const promptText = `Bạn có chắc chắn muốn xóa toàn bộ dữ liệu của ${targetLabel}?\n\n`
        + '• Toàn bộ lịch sử hoạt động, yêu cầu và quy tắc trên máy chủ sẽ bị xóa ngay lập tức.\n'
        + '• Các thiết bị liên kết sẽ bị thu hồi quyền truy cập.\n'
        + '• Nếu máy con đang ngoại tuyến, trạng thái sẽ giữ ở mục "Đang chờ xóa trên máy con" cho đến khi thiết bị kết nối lại và xác nhận xóa xong.\n\n'
        + 'Thao tác này không thể hoàn tác.';
    if (!selected || !confirmDeletion(promptText)) return false;
    await api.call(`children/${encodeURIComponent(selected)}`, undefined, 'DELETE');
    return true;
}
