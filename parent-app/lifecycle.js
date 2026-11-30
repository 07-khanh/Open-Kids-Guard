import {table} from '/assets/v1-api.js';

export async function loadWipes(api, holder) {
    const rows = await api.call('deletions');
    holder.replaceChildren(table(['Deletion', 'Device', 'Wipe state'],
        rows.map(row => [row.deletion_id, row.device_id, row.status])));
}

export async function deleteProfile(api, selected, confirmDeletion) {
    if (!selected || !confirmDeletion('Delete all server data and access for this child? Offline devices will show pending wipe until they reconnect. This cannot be undone.')) return false;
    await api.call(`children/${encodeURIComponent(selected)}`, undefined, 'DELETE');
    return true;
}
