import {node} from '/assets/v1-api.js';

export const ONLINE_THRESHOLD_SECONDS = 120;

export function deviceConnectionState(row, nowSeconds = Date.now() / 1000) {
    if (!row) return {state: 'none', label: 'Chưa có thiết bị'};
    if (!row.last_seen) return {state: 'pending', label: 'Chưa kết nối'};
    const age = Math.max(0, nowSeconds - row.last_seen);
    if (age <= ONLINE_THRESHOLD_SECONDS) return {state: 'online', label: 'Trực tuyến'};
    const mins = Math.round(age / 60);
    return {state: 'offline', label: mins < 60 ? `Ngoại tuyến (${mins} phút trước)` : `Ngoại tuyến (${Math.round(mins / 60)} giờ trước)`};
}

export function formatDeviceLabel(row, nowSeconds = Date.now() / 1000) {
    const conn = deviceConnectionState(row, nowSeconds);
    const shortId = String(row.id || '').slice(0, 8);
    const contact = row.last_seen ? `liên hệ lần cuối ${new Date(row.last_seen * 1000).toLocaleString()}` : 'chưa có tín hiệu';
    return `[${conn.label}] Máy ${shortId}… · ${contact}`;
}

export function formatSelectedStatus(row) {
    if (!row) return 'Chưa có thiết bị nào được ghép đôi.';
    return row.last_seen
        ? `Thiết bị đang chọn liên hệ lần cuối: ${new Date(row.last_seen * 1000).toLocaleString()}`
        : 'Thiết bị đang chọn chưa gửi tín hiệu kết nối.';
}

export function syncDeviceOptions(select, rows, statusElement = null) {
    const previous = select.value || '';
    const existing = [...select.childNodes];
    const sameOrder = existing.length === rows.length && rows.every((row, index) => existing[index].value === row.id);
    if (sameOrder) {
        rows.forEach((row, index) => {
            const label = formatDeviceLabel(row);
            if (existing[index].textContent !== label) existing[index].textContent = label;
        });
    } else {
        const nextSelected = rows.some(row => row.id === previous) ? previous : (rows[0]?.id || '');
        select.replaceChildren(...rows.map(row => {
            const option = node('option', formatDeviceLabel(row), {value: row.id});
            option.value = row.id;
            option.selected = row.id === nextSelected;
            return option;
        }));
        select.value = nextSelected;
    }
    const selected = select.value || '';
    const currentRow = rows.find(row => row.id === selected) || null;
    if (statusElement) {
        const conn = deviceConnectionState(currentRow);
        statusElement.textContent = formatSelectedStatus(currentRow);
        statusElement.setAttribute('data-connection', conn.state);
    }
    return {previous, selected, selectedChanged: selected !== previous, currentRow};
}

export async function refreshDeviceStatus(api, childId, select, statusElement = null, {isCurrent = () => true} = {}) {
    if (!childId) {
        select.replaceChildren();
        select.value = '';
        if (statusElement) {
            statusElement.textContent = '';
            statusElement.setAttribute('data-connection', 'none');
        }
        return {stale: false, previous: '', selected: '', selectedChanged: false, currentRow: null, rows: []};
    }
    const rows = await api.call(`children/${encodeURIComponent(childId)}/devices`);
    if (!isCurrent()) {
        return {stale: true, previous: select.value || '', selected: select.value || '', selectedChanged: false, currentRow: null, rows};
    }
    return {stale: false, rows, ...syncDeviceOptions(select, rows, statusElement)};
}
