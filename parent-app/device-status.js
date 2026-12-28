import {node} from '/assets/v1-api.js';
import {formatViDateTime} from '/assets/v1-reports.js';
import {OGK_TERMS} from '/assets/ogk-terminology.js';

const CONN_TERMS = OGK_TERMS.connectivity;

export const ONLINE_THRESHOLD_SECONDS = 120;

export function deviceConnectionState(row, nowSeconds = Date.now() / 1000) {
    if (!row) return {state: 'none', label: CONN_TERMS.noDevice};
    if (!row.last_seen) return {state: 'pending', label: CONN_TERMS.neverConnected};
    const age = Math.max(0, nowSeconds - row.last_seen);
    if (age <= ONLINE_THRESHOLD_SECONDS) return {state: 'online', label: CONN_TERMS.online};
    const mins = Math.round(age / 60);
    if (mins < 60) return {state: 'offline', label: `${CONN_TERMS.offline} (${mins} phút trước)`};
    const hrs = Math.round(mins / 60);
    if (hrs < 48) return {state: 'offline', label: `${CONN_TERMS.offline} (${hrs} giờ trước)`};
    return {state: 'offline', label: `${CONN_TERMS.offline} (${Math.round(hrs / 24)} ngày trước)`};
}

export function formatDeviceName(row, allDevices = [], childName = '') {
    if (!row) return CONN_TERMS.noDevice;
    if (row.name && String(row.name).trim()) return String(row.name).trim();
    const list = Array.isArray(allDevices) ? allDevices : [];
    const idx = list.findIndex(d => d && d.id === row.id);
    if (list.length <= 1) {
        return childName ? `Máy tính của ${childName}` : 'Máy tính Windows';
    }
    const num = idx >= 0 ? idx + 1 : 1;
    return `Máy tính Windows ${num}`;
}

export function formatDeviceLabel(row, nowSeconds = Date.now() / 1000, {devices = [], childName = ''} = {}) {
    const conn = deviceConnectionState(row, nowSeconds);
    const name = formatDeviceName(row, devices, childName);
    const shortStatus = conn.state === 'online'
        ? CONN_TERMS.online
        : (conn.state === 'pending' ? CONN_TERMS.neverConnected : CONN_TERMS.offline);
    return `${name} · ${shortStatus}`;
}

export function formatSelectedStatus(row, allDevices = [], childName = '') {
    if (!row) return 'Chưa có thiết bị nào được ghép đôi.';
    const name = formatDeviceName(row, allDevices, childName);
    return row.last_seen
        ? `${name} · ${CONN_TERMS.lastContactLabel}: ${formatViDateTime(row.last_seen)}`
        : `${name} · Chưa từng kết nối với máy chủ`;
}

export function syncDeviceOptions(select, rows, statusElement = null, {childName = ''} = {}) {
    const previous = select.value || '';
    const existing = [...select.childNodes];
    const hasPlaceholder = existing.length === 1 && existing[0].value === '';
    if (!rows.length) {
        if (!hasPlaceholder) {
            const placeholder = node('option', CONN_TERMS.noDevice, {value: '', disabled: ''});
            placeholder.value = '';
            placeholder.selected = true;
            select.replaceChildren(placeholder);
        }
        select.value = '';
        if (statusElement) {
            statusElement.textContent = formatSelectedStatus(null, [], childName);
            statusElement.setAttribute('data-connection', 'none');
        }
        return {previous, selected: '', selectedChanged: previous !== '', currentRow: null};
    }
    const sameOrder = !hasPlaceholder && existing.length === rows.length && rows.every((row, index) => existing[index].value === row.id);
    if (sameOrder) {
        rows.forEach((row, index) => {
            const label = formatDeviceLabel(row, Date.now() / 1000, {devices: rows, childName});
            if (existing[index].textContent !== label) existing[index].textContent = label;
        });
    } else {
        const nextSelected = rows.some(row => row.id === previous) ? previous : (rows[0]?.id || '');
        select.replaceChildren(...rows.map(row => {
            const option = node('option', formatDeviceLabel(row, Date.now() / 1000, {devices: rows, childName}), {value: row.id});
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
        statusElement.textContent = formatSelectedStatus(currentRow, rows, childName);
        statusElement.setAttribute('data-connection', conn.state);
    }
    return {previous, selected, selectedChanged: selected !== previous, currentRow};
}

export async function refreshDeviceStatus(api, childId, select, statusElement = null, {isCurrent = () => true, childName = ''} = {}) {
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
    return {stale: false, rows, ...syncDeviceOptions(select, rows, statusElement, {childName})};
}

export function extractValidatedRemoteOrigin(info) {
    for (const candidate of [info?.primary_origin, info?.child_url, info?.kids_url, info?.server_api_url]) {
        if (typeof candidate !== 'string' || !candidate.trim()) continue;
        try {
            const parsed = new URL(candidate);
            if (parsed.protocol === 'https:' && parsed.host) return parsed.origin;
        } catch {
            // Ignore malformed candidate and fall through.
        }
    }
    return '';
}

export function buildRemoteChildPortalUrl(targetDeviceId, origin, fallbackOrigin = '') {
    const base = (typeof origin === 'string' && origin.trim())
        ? origin.trim().replace(/\/+$/, '')
        : String(fallbackOrigin || '').trim().replace(/\/+$/, '');
    const id = encodeURIComponent(String(targetDeviceId || ''));
    return id ? `${base}/child/?device_id=${id}` : `${base}/child/`;
}
