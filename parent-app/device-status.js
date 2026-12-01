import {node} from '/assets/v1-api.js';

export function formatDeviceLabel(row) {
    return `${row.id} · ${row.last_seen ? 'last contact ' + new Date(row.last_seen * 1000).toLocaleString() : 'no heartbeat yet'}`;
}

export function formatSelectedStatus(row) {
    if (!row) return 'No enrolled devices.';
    return row.last_seen
        ? `Selected device last contact: ${new Date(row.last_seen * 1000).toLocaleString()}`
        : 'Selected device has not sent a heartbeat yet.';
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
    if (statusElement) statusElement.textContent = formatSelectedStatus(currentRow);
    return {previous, selected, selectedChanged: selected !== previous, currentRow};
}

export async function refreshDeviceStatus(api, childId, select, statusElement = null, {isCurrent = () => true} = {}) {
    if (!childId) {
        select.replaceChildren();
        select.value = '';
        if (statusElement) statusElement.textContent = '';
        return {stale: false, previous: '', selected: '', selectedChanged: false, currentRow: null, rows: []};
    }
    const rows = await api.call(`children/${encodeURIComponent(childId)}/devices`);
    if (!isCurrent()) {
        return {stale: true, previous: select.value || '', selected: select.value || '', selectedChanged: false, currentRow: null, rows};
    }
    return {stale: false, rows, ...syncDeviceOptions(select, rows, statusElement)};
}
