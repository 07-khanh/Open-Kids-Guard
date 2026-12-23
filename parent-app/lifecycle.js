import {table} from '/assets/v1-api.js';

const WIPE_STATUS_LABELS = {
    'pending wipe': 'Đang chờ xóa trên máy con',
    wiped: 'Đã xóa sạch trên máy con',
    completed: 'Đã hoàn tất xóa',
};

export async function loadWipes(api, holder) {
    const rows = await api.call('deletions');
    holder.replaceChildren(table(
        ['Mã yêu cầu xóa', 'Thiết bị', 'Trạng thái xóa'],
        rows.map(row => [row.deletion_id, row.device_id, WIPE_STATUS_LABELS[row.status] || row.status]),
    ));
}

export async function deleteProfile(api, selected, confirmDeletion) {
    if (!selected || !confirmDeletion('Xóa toàn bộ dữ liệu trên máy chủ và thu hồi quyền truy cập của trẻ này? Thiết bị ngoại tuyến sẽ hiển thị trạng thái chờ xóa cho tới khi kết nối lại. Thao tác này không thể hoàn tác.')) return false;
    await api.call(`children/${encodeURIComponent(selected)}`, undefined, 'DELETE');
    return true;
}
