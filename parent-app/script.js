import {API, node, table} from '/assets/v1-api.js';
import {loadTransparency, transparencySignature} from '/assets/v1-reports.js';
import {PolicyEditor} from './policy-editor.js';
import {loadWipes, deleteProfile} from './lifecycle.js';
import {refreshDeviceStatus} from './device-status.js';
import {formatCommandState, renderOnboardingGuide} from './onboarding-guide.js';
const api = new API(), editor = new PolicyEditor(document.querySelector('#policy'));
const child = document.querySelector('#child'), device = document.querySelector('#device');
const deviceStatus = document.querySelector('#device-status');
const onboardingGuide = document.querySelector('#onboarding-guide');
const status = document.querySelector('#status');
let generation = 0, deviceGeneration = 0, polling = false, latestDevices = [], latestSelectedDevice = null;
let lastTransparencySig = '', lastPendingRequestKey = '', lastHeartbeatKey = '', lastTransparencyPollAt = 0;
const updateGuide = () => renderOnboardingGuide(onboardingGuide, {
    childrenCount: child.childNodes.length,
    devices: latestDevices,
    selectedDevice: latestSelectedDevice,
    policyPublished: Boolean(editor.current && editor.current.published),
});
const message = (text, state = 'info') => { status.textContent = text; status.setAttribute('data-state', state); };
const run = async action => { try { await action(); } catch (error) { message(error.message, 'error'); } };
const devicePath = () => { if (!device.value) throw Error('Enroll and select a device first.'); return `devices/${encodeURIComponent(device.value)}`; };
function choices(input, values, label) { input.replaceChildren(...values.map(value => node('option', label(value), {value: value.id}))); }
function updateDeviceButtons() {
    document.querySelectorAll('[data-command], #policy button, #exception button, #repair-device, #revoke-device').forEach(button => { button.disabled = !device.value; });
}
async function syncDevices({loadOnSelectionChange = true} = {}) {
    const selectedChild = child.value, seq = ++deviceGeneration;
    const outcome = await refreshDeviceStatus(api, selectedChild, device, deviceStatus, {
        isCurrent: () => seq === deviceGeneration && selectedChild === child.value,
    });
    if (outcome.stale) return outcome;
    latestDevices = outcome.rows || [];
    latestSelectedDevice = outcome.currentRow || null;
    updateDeviceButtons();
    if (loadOnSelectionChange && outcome.selectedChanged) {
        if (outcome.selected) await Promise.all([loadPolicy(), commands()]);
        else { editor.current = null; document.querySelector('#commands').replaceChildren(); }
    }
    updateGuide();
    return outcome;
}
async function commands() {
    if (!device.value) { document.querySelector('#commands').replaceChildren(); return; }
    const selected = device.value, rows = await api.call(devicePath() + '/commands');
    if (selected !== device.value) return;
    document.querySelector('#commands').replaceChildren(table(['Command', 'Sequence', 'Delivery expiry', 'State'], rows.map(row => [row.command.action, row.command.sequence, new Date(row.command.expires_at).toLocaleString(), formatCommandState(row)])));
}
async function deletions() {
    await loadWipes(api, document.querySelector('#deletions'));
}
function hasActiveRequestDraft(controls) {
    if (!controls) return false;
    if (document.activeElement && controls.contains(document.activeElement)) return true;
    return [...controls.querySelectorAll('input, textarea')].some(el => Boolean(el.value && el.value.trim()));
}
async function refreshTransparency({background = false} = {}) {
    if (!child.value) return;
    const selected = child.value, seq = ++generation;
    const holder = node('div');
    const result = await loadTransparency(api, selected, holder, Number(document.querySelector('#range').value));
    if (seq !== generation || selected !== child.value) return;
    lastTransparencyPollAt = Date.now();
    const sig = transparencySignature(result);
    if (!background || sig !== lastTransparencySig) {
        lastTransparencySig = sig;
        document.querySelector('#transparency').replaceChildren(...holder.childNodes);
    }
    const pending = result.requests.filter(row => row.status === 'pending');
    const pendingKey = pending.map(row => row.request_id).join(',');
    const controls = document.querySelector('#request-controls');
    if (background && (pendingKey === lastPendingRequestKey || hasActiveRequestDraft(controls))) {
        return;
    }
    lastPendingRequestKey = pendingKey;
    controls.replaceChildren();
    for (const request of pending) {
        const form = node('form'), description = node('p', request.reason);
        const action = node('select', undefined, {'aria-label': 'Request decision'});
        for (const [value, label] of [['reply','Reply only'], ['deny','Deny'], ['add_15m','Approve 15 minutes'], ['unlock','Approve manual unlock'], ['allow_domain','Approve this explicit domain'], ['allow_app','Approve this enrolled executable']]) action.append(node('option', label, {value}));
        const domain = node('input', undefined, {placeholder: 'Domain to approve, e.g. chess.com', 'aria-label': 'Explicit approval domain'});
        const process = node('input', undefined, {placeholder: 'Enrolled executable name', 'aria-label': 'Approved app name'});
        const hash = node('input', undefined, {placeholder: 'Verified SHA-256 (64 characters)', 'aria-label': 'Approved executable hash'});
        const feedback = node('input', undefined, {required: '', maxlength: '2000', placeholder: 'Explain your decision', 'aria-label': 'Response'});
        const submit = node('button', 'Send decision');
        form.append(description, node('p', `Request device: ${request.device_id || 'Not recorded; selected device will be used'}. Policy approval uses the selected device. App approval requires a verified hash and replaces conflicting name/hash rules.`), action, domain, process, hash, feedback, submit);
        form.onsubmit = event => { event.preventDefault(); run(async () => {
            submit.disabled = true;
            try {
                const payload = {action: action.value, feedback: feedback.value};
                if (['unlock','add_15m','allow_domain','allow_app'].includes(action.value)) payload.device_id = ['allow_domain','allow_app'].includes(action.value) ? device.value : request.device_id || device.value;
                if (action.value === 'allow_domain') { if (!domain.value.trim()) throw Error('Enter the explicit domain to approve.'); payload.domain = domain.value.trim().toLowerCase(); }
                if (action.value === 'allow_app') { payload.process_name = process.value.trim(); payload.sha256 = hash.value.trim().toLowerCase(); }
                await api.call(`children/${selected}/requests/${request.request_id}/review`, payload);
                message('Decision saved. Approved commands are queued; policy approval is visible in rule history.');
                await Promise.all([refresh(), loadPolicy()]);
            } finally { submit.disabled = false; }
        }); };
        controls.append(form);
    }
    if (!controls.childNodes.length) controls.append(node('p', 'No pending requests.'));
}
async function refresh({includeDevices = true} = {}) {
    await Promise.all(includeDevices ? [deletions(), syncDevices()] : [deletions()]);
    if (!child.value) return;
    await refreshTransparency({background: false});
    await commands();
}
async function loadPolicy() { editor.current = null; if (device.value) { const id = device.value, result = await api.call(devicePath() + '/policy'); if (id === device.value) editor.load(result); } updateGuide(); }
async function loadChild() {
    generation++; deviceGeneration++;
    document.querySelector('#transparency').replaceChildren(); document.querySelector('#request-controls').replaceChildren();
    editor.current = null; editor.setDirty(false); latestDevices = []; latestSelectedDevice = null; lastTransparencySig = ''; lastPendingRequestKey = ''; lastHeartbeatKey = ''; device.replaceChildren(); device.value = ''; deviceStatus.textContent = '';
    document.querySelector('#commands').replaceChildren();
    document.querySelectorAll('[data-command], #policy button, #exception button, #pair, #delete-child').forEach(button => { button.disabled = !child.value; });
    updateGuide();
    await deletions();
    document.querySelector('#pairing').textContent = '';
    if (!child.value) return;
    const outcome = await syncDevices({loadOnSelectionChange: false});
    if (outcome.stale) return;
    await Promise.all([loadPolicy(), refresh({includeDevices: false})]);
}
async function children() { choices(child, await api.call('children'), row => row.name); await loadChild(); }
const loginForm = document.querySelector('#login');
const loginSubmit = loginForm.querySelector('button[type="submit"], button:not([type="button"])');
const scriptWarning = document.querySelector('#script-warning');
loginForm.onsubmit = event => { event.preventDefault(); run(async () => {
    const form = event.target; await api.login('auth/login', Object.fromEntries(new FormData(form))); form.elements.password.value = '';
    document.querySelector('#workspace').hidden = false; form.hidden = true; await children(); message('Signed in.');
}); };
if (loginSubmit) loginSubmit.disabled = false;
if (scriptWarning) scriptWarning.hidden = true;
document.querySelector('#logout').onclick = () => run(async () => {
    await api.logout(); generation++; deviceGeneration++; editor.current = null;
    document.querySelector('#workspace').hidden = true; document.querySelector('#login').hidden = false;
    for (const id of ['transparency', 'request-controls', 'commands', 'schedule', 'app-rules', 'domain-rules', 'category-rules', 'child', 'device', 'deletions']) document.querySelector('#' + id).replaceChildren();
    device.value = ''; deviceStatus.textContent = '';
    document.querySelector('#policy').reset(); document.querySelector('#pairing').textContent = ''; message('Signed out.');
});
child.onchange = () => run(loadChild);
device.onchange = () => run(async () => { await Promise.all([syncDevices({loadOnSelectionChange: false}), loadPolicy(), commands()]); });
document.querySelector('#refresh').onclick = () => run(refresh); document.querySelector('#range').onchange = () => run(refresh);
document.querySelectorAll('[data-command]').forEach(button => { button.onclick = () => run(async () => {
    button.disabled = true;
    try { await api.call(devicePath() + '/commands', {action: button.dataset.command}); message('Command queued. Check its delivery state below.'); await commands(); }
    finally { button.disabled = false; }
}); });
document.querySelector('#exception').onsubmit = event => { event.preventDefault(); run(async () => {
    await api.call(devicePath() + '/commands', {action: 'schedule_exception', expires_at: new Date(event.target.elements.expires.value).toISOString()});
    message('Expiry-bound schedule exception queued for this device.'); await Promise.all([commands(), refresh()]);
}); };
document.querySelector('#policy').onsubmit = event => { event.preventDefault(); run(async () => {
    const selected = device.value, value = editor.value(); if (value.device_id !== selected) throw Error('Reload the selected device policy.');
    await api.call(devicePath() + '/policy', value, 'PUT'); message('Signed policy published. Connected agents check within 60 seconds.');
    await Promise.all([loadPolicy(), refresh()]);
}); };
for (const [id, preset] of [['all-slots', 'all'], ['no-slots', 'none'], ['preset-school', 'school'], ['preset-daytime', 'daytime']]) {
    const button = document.querySelector('#' + id);
    if (button) button.onclick = () => editor.applySchedulePreset(preset);
}
document.querySelector('#new-child').onsubmit = event => { event.preventDefault(); run(async () => {
    await api.call('children', Object.fromEntries(new FormData(event.target))); event.target.reset(); await children(); message('Child profile created.');
}); };
document.querySelector('#pair').onclick = () => run(async () => { if (!child.value) throw Error('Choose a child first.'); const result = await api.call(`children/${child.value}/pairing`, {}); document.querySelector('#pairing').textContent = `Pairing code: ${result.code} — expires in 10 minutes. Verify server trust before enrollment.`; });
document.querySelector('#repair-device').onclick = () => run(async () => {
    if (!device.value) throw Error('Select a device first.');
    if (!window.confirm('Revoke existing credentials on this device and issue a 10-minute re-pairing code?')) return;
    const result = await api.call(devicePath() + '/pairing', {});
    document.querySelector('#pairing').textContent = `Re-pairing code: ${result.code} — expires in 10 minutes. Previous device tokens and child PIN were revoked.`;
    message('Device credentials revoked and re-pairing code created.');
    await refresh();
});
document.querySelector('#revoke-device').onclick = () => run(async () => {
    if (!device.value) throw Error('Select a device first.');
    if (!window.confirm('Revoke this device? Its access/refresh tokens, child PIN and extension session will stop working immediately.')) return;
    await api.call(devicePath(), undefined, 'DELETE');
    document.querySelector('#pairing').textContent = '';
    message('Device revoked. Credentials and child PIN invalidated.');
    await loadChild();
});
// Poll device contact, delivery state, and usage reports without discarding unsaved policy or request drafts.
async function pollStatus() {
    if (!api.csrf || document.hidden || polling) return;
    polling = true;
    try {
        await Promise.all([syncDevices(), commands(), deletions()]);
        const heartbeatKey = latestDevices.map(row => `${row.id}:${row.last_seen || 0}`).join(',');
        const heartbeatChanged = heartbeatKey !== lastHeartbeatKey;
        lastHeartbeatKey = heartbeatKey;
        if (child.value && (heartbeatChanged || Date.now() - lastTransparencyPollAt >= 15000)) {
            await refreshTransparency({background: true});
        }
    }
    finally { polling = false; }
}
setInterval(() => { run(pollStatus); }, 3000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) run(pollStatus); });
document.querySelector('#delete-child').onclick = () => run(async () => {
    const selected = child.value;
    const button = document.querySelector('#delete-child'); button.disabled = true;
    try {
        if (!await deleteProfile(api, selected, window.confirm.bind(window))) return;
        generation++; editor.current = null;
        document.querySelector('#policy').reset();
        for (const id of ['schedule', 'app-rules', 'domain-rules', 'category-rules']) document.querySelector('#' + id).replaceChildren();
        await children();
        message('Server data deleted and credentials revoked. Check pending wipe status for every device.');
    } finally { button.disabled = !child.value; }
});
