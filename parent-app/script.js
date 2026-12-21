import {API, node, table} from '/assets/v1-api.js';
import {loadTransparency, transparencySignature} from '/assets/v1-reports.js';
import {PolicyEditor} from './policy-editor.js';
import {loadWipes, deleteProfile} from './lifecycle.js';
import {deviceConnectionState, refreshDeviceStatus} from './device-status.js';
import {formatCommandAction, renderCommandBadge, renderOnboardingGuide} from './onboarding-guide.js';

const api = new API(), editor = new PolicyEditor(document.querySelector('#policy'));
const child = document.querySelector('#child'), device = document.querySelector('#device');
const deviceStatus = document.querySelector('#device-status');
const deviceConnBadge = document.querySelector('#device-conn-badge');
const copyChildLink = document.querySelector('#copy-child-link');
const pinSettingsLink = document.querySelector('#pin-settings-link');
const headerActions = document.querySelector('#header-actions');
const onboardingGuide = document.querySelector('#onboarding-guide');
const quotaCards = document.querySelector('#quota-cards');
const pendingReqBadge = document.querySelector('#pending-req-badge');
const status = document.querySelector('#status');
let generation = 0, deviceGeneration = 0, polling = false, latestDevices = [], latestSelectedDevice = null;
let lastTransparencySig = '', lastPendingRequestKey = '', lastHeartbeatKey = '', lastTransparencyPollAt = 0;

const fmtMinutes = seconds => {
    const total = Math.max(0, Math.round(seconds || 0));
    const hrs = Math.floor(total / 3600);
    const mins = Math.floor((total % 3600) / 60);
    return hrs > 0 ? `${hrs}g ${mins}p (${Math.round(total / 60)} phút)` : `${Math.round(total / 60)} phút`;
};

const updateGuide = () => renderOnboardingGuide(onboardingGuide, {
    childrenCount: child.childNodes.length,
    devices: latestDevices,
    selectedDevice: latestSelectedDevice,
    policyPublished: Boolean(editor.current && editor.current.published),
});

const message = (text, state = 'info') => { status.textContent = text; status.setAttribute('data-state', state); };
const run = async action => { try { await action(); } catch (error) { message(error.message, 'error'); } };
const devicePath = () => { if (!device.value) throw Error('Hãy ghép đôi và chọn thiết bị trước.'); return `devices/${encodeURIComponent(device.value)}`; };

function choices(input, values, label) {
    input.replaceChildren(...values.map(value => node('option', label(value), {value: value.id})));
}

function updateConnectionBadge() {
    if (!deviceConnBadge) return;
    const conn = deviceConnectionState(latestSelectedDevice);
    const cls = conn.state === 'online' ? 'badge-online' : (conn.state === 'pending' ? 'badge-pending' : 'badge-offline');
    deviceConnBadge.className = `badge ${cls}`;
    deviceConnBadge.textContent = conn.label;
    if (copyChildLink) copyChildLink.hidden = !device.value;
    if (pinSettingsLink) {
        pinSettingsLink.href = device.value
            ? `v1-auth.html?device_id=${encodeURIComponent(device.value)}`
            : 'v1-auth.html';
    }
}

function updateDeviceButtons() {
    document.querySelectorAll('[data-command], #policy button, #exception button, #repair-device, #revoke-device').forEach(button => {
        button.disabled = !device.value;
    });
    updateConnectionBadge();
}

function renderQuotaOverview(report) {
    if (!quotaCards) return;
    quotaCards.replaceChildren();
    const q = report?.today_quota;
    if (!q) {
        quotaCards.append(node('p', 'Chưa có chính sách được phát hành cho hồ sơ này. Vào tab "Chính sách & Lịch tuần" để phát hành phiên bản đầu tiên.', {class: 'empty-state'}));
        return;
    }
    const pct = q.effective_limit_seconds > 0
        ? Math.min(100, Math.round((q.used_seconds / q.effective_limit_seconds) * 100))
        : 100;
    const level = pct >= 90 ? 'high' : (pct >= 75 ? 'warn' : 'ok');

    const usedCard = node('article', undefined, {class: 'summary-card highlight'});
    const usedBody = node('div');
    usedBody.append(
        node('h3', 'Còn lại hôm nay'),
        node('p', fmtMinutes(q.remaining_seconds), {class: 'summary-value'}),
        node('p', `Đã dùng ${fmtMinutes(q.used_seconds)} / ${fmtMinutes(q.effective_limit_seconds)} (${pct}%)`, {class: 'muted'})
    );
    const barWrap = node('div', undefined, {class: 'quota-bar-wrap'});
    const bar = node('div', undefined, {class: 'quota-bar', role: 'progressbar', 'aria-valuenow': String(pct), 'aria-valuemin': '0', 'aria-valuemax': '100'});
    const fill = node('div', undefined, {class: 'quota-bar-fill', 'data-level': level});
    fill.style.width = `${pct}%`;
    bar.append(fill);
    barWrap.append(bar);
    usedBody.append(barWrap);
    usedCard.append(usedBody);

    const effCard = node('article', undefined, {class: 'summary-card'});
    const effBody = node('div');
    const grantLine = q.grant_seconds > 0
        ? `Hạn mức gốc ${Math.round(q.base_limit_seconds / 60)} phút + Thưởng thêm ${Math.round(q.grant_seconds / 60)} phút`
        : `Hạn mức gốc ${Math.round(q.base_limit_seconds / 60)} phút (chưa cộng thêm giờ hôm nay)`;
    effBody.append(
        node('h3', 'Tổng hạn mức hiệu lực hôm nay'),
        node('p', fmtMinutes(q.effective_limit_seconds), {class: 'summary-value'}),
        node('p', grantLine, {class: 'muted'})
    );
    effCard.append(effBody);

    const syncCard = node('article', undefined, {class: 'summary-card'});
    const syncBody = node('div');
    const blockedCount = report?.blocked_attempts ?? 0;
    syncBody.append(
        node('h3', 'Chính sách & Lượt chặn'),
        node('p', `Phiên bản v${q.policy_version}`, {class: 'summary-value'}),
        node('p', `${blockedCount} lượt chặn trong kỳ báo cáo (${report.timezone})`, {class: 'muted'})
    );
    syncCard.append(syncBody);

    quotaCards.append(usedCard, effCard, syncCard);
}

// Accessible tab controller with keyboard navigation.
const tabs = [...document.querySelectorAll('[role="tab"]')];
const panels = [...document.querySelectorAll('[role="tabpanel"]')];
function activateTab(tabName) {
    tabs.forEach(tab => {
        const active = tab.dataset.tab === tabName;
        tab.setAttribute('aria-selected', active ? 'true' : 'false');
        tab.tabIndex = active ? 0 : -1;
    });
    panels.forEach(panel => { panel.hidden = panel.dataset.panel !== tabName; });
}
tabs.forEach((tab, index) => {
    tab.addEventListener('click', () => activateTab(tab.dataset.tab));
    tab.addEventListener('keydown', event => {
        if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
        event.preventDefault();
        let next = index;
        if (event.key === 'ArrowRight') next = (index + 1) % tabs.length;
        else if (event.key === 'ArrowLeft') next = (index - 1 + tabs.length) % tabs.length;
        else if (event.key === 'Home') next = 0;
        else if (event.key === 'End') next = tabs.length - 1;
        tabs[next].focus();
        activateTab(tabs[next].dataset.tab);
    });
});
activateTab('overview');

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
    const holder = document.querySelector('#commands');
    if (!device.value) { holder.replaceChildren(); return; }
    const selected = device.value, rows = await api.call(devicePath() + '/commands');
    if (selected !== device.value) return;
    if (!rows.length) {
        holder.replaceChildren(node('p', 'Chưa có lệnh điều khiển nào được gửi tới thiết bị này.', {class: 'empty-state'}));
        return;
    }
    const ordered = [...rows].reverse();
    holder.replaceChildren(table(
        ['Lệnh (Command)', 'Thứ tự', 'Hạn giao (Expiry)', 'Trạng thái xác nhận (State)'],
        ordered.map(row => [
            formatCommandAction(row.command.action),
            String(row.command.sequence),
            new Date(row.command.expires_at).toLocaleString(),
            renderCommandBadge(row),
        ])
    ));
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
    renderQuotaOverview(result.report);
    const sig = transparencySignature(result);
    if (!background || sig !== lastTransparencySig) {
        lastTransparencySig = sig;
        document.querySelector('#transparency').replaceChildren(...holder.childNodes);
    }
    const pending = result.requests.filter(row => row.status === 'pending');
    if (pendingReqBadge) {
        pendingReqBadge.textContent = String(pending.length);
        pendingReqBadge.hidden = pending.length === 0;
    }
    const pendingKey = pending.map(row => row.request_id).join(',');
    const controls = document.querySelector('#request-controls');
    if (background && (pendingKey === lastPendingRequestKey || hasActiveRequestDraft(controls))) {
        return;
    }
    lastPendingRequestKey = pendingKey;
    controls.replaceChildren();
    for (const request of pending) {
        const form = node('form', undefined, {class: 'request-card'});
        const description = node('p', request.reason, {class: 'request-reason'});
        const devShort = request.device_id ? `Máy ${String(request.device_id).slice(0, 8)}…` : 'Sử dụng máy đang chọn';
        const meta = node('p', `Thiết bị gửi: ${devShort}. Duyệt quy tắc tên miền/ứng dụng sẽ phát hành chính sách mới cho thiết bị đang chọn.`, {class: 'muted'});
        const action = node('select', undefined, {'aria-label': 'Request decision'});
        for (const [value, label] of [
            ['reply', 'Chỉ phản hồi văn bản (không đổi quy tắc)'],
            ['deny', 'Từ chối yêu cầu'],
            ['add_15m', 'Đồng ý: Cộng thêm 15 phút hôm nay'],
            ['unlock', 'Đồng ý: Mở khóa thủ công'],
            ['allow_domain', 'Đồng ý: Mở khóa tên miền cụ thể'],
            ['allow_app', 'Đồng ý: Cho phép ứng dụng đã kiểm tra SHA-256'],
        ]) action.append(node('option', label, {value}));
        const extra = node('div', undefined, {class: 'request-extra'});
        const domain = node('input', undefined, {placeholder: 'Tên miền cho phép, vd: chess.com', 'aria-label': 'Explicit approval domain', hidden: ''});
        const process = node('input', undefined, {placeholder: 'Tên tiến trình ứng dụng (.exe)', 'aria-label': 'Approved app name', hidden: ''});
        const hash = node('input', undefined, {placeholder: 'Mã băm SHA-256 (64 ký tự)', 'aria-label': 'Approved executable hash', hidden: ''});
        const toggleExtra = () => {
            domain.hidden = action.value !== 'allow_domain';
            process.hidden = action.value !== 'allow_app';
            hash.hidden = action.value !== 'allow_app';
        };
        action.addEventListener('change', toggleExtra);
        toggleExtra();
        extra.append(domain, process, hash);

        const row = node('div', undefined, {class: 'form-row'});
        const feedback = node('input', undefined, {required: '', maxlength: '2000', placeholder: 'Giải thích quyết định cho con…', 'aria-label': 'Response'});
        const submit = node('button', 'Gửi quyết định', {type: 'submit'});
        row.append(action, feedback, submit);
        form.append(description, meta, extra, row);
        form.onsubmit = event => {
            event.preventDefault();
            run(async () => {
                submit.disabled = true;
                message('Đang lưu quyết định tới máy chủ…', 'info');
                try {
                    const payload = {action: action.value, feedback: feedback.value};
                    if (['unlock', 'add_15m', 'allow_domain', 'allow_app'].includes(action.value)) {
                        payload.device_id = ['allow_domain', 'allow_app'].includes(action.value) ? device.value : (request.device_id || device.value);
                    }
                    if (action.value === 'allow_domain') {
                        if (!domain.value.trim()) throw Error('Hãy nhập tên miền cần cho phép.');
                        payload.domain = domain.value.trim().toLowerCase();
                    }
                    if (action.value === 'allow_app') {
                        payload.process_name = process.value.trim();
                        payload.sha256 = hash.value.trim().toLowerCase();
                    }
                    await api.call(`children/${selected}/requests/${request.request_id}/review`, payload);
                    message('Đã lưu quyết định. Lệnh đã được xếp hàng chờ máy con xác nhận; thay đổi chính sách hiển thị trong nhật ký.', 'success');
                    await Promise.all([refresh(), loadPolicy()]);
                } finally { submit.disabled = false; }
            });
        };
        controls.append(form);
    }
    if (!controls.childNodes.length) {
        controls.append(node('p', 'Không có yêu cầu nào đang chờ duyệt.', {class: 'empty-state'}));
    }
}

async function refresh({includeDevices = true} = {}) {
    await Promise.all(includeDevices ? [deletions(), syncDevices()] : [deletions()]);
    if (!child.value) return;
    await refreshTransparency({background: false});
    await commands();
}

async function loadPolicy() {
    editor.current = null;
    if (device.value) {
        const id = device.value, result = await api.call(devicePath() + '/policy');
        if (id === device.value) editor.load(result);
    }
    updateGuide();
}

async function loadChild() {
    generation++; deviceGeneration++;
    document.querySelector('#transparency').replaceChildren();
    document.querySelector('#request-controls').replaceChildren();
    if (quotaCards) quotaCards.replaceChildren();
    if (pendingReqBadge) pendingReqBadge.hidden = true;
    editor.current = null; editor.setDirty(false);
    latestDevices = []; latestSelectedDevice = null;
    lastTransparencySig = ''; lastPendingRequestKey = ''; lastHeartbeatKey = '';
    device.replaceChildren(); device.value = ''; deviceStatus.textContent = '';
    document.querySelector('#commands').replaceChildren();
    document.querySelectorAll('[data-command], #policy button, #exception button, #pair, #delete-child').forEach(button => {
        button.disabled = !child.value;
    });
    updateConnectionBadge();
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
loginForm.onsubmit = event => {
    event.preventDefault();
    run(async () => {
        const form = event.target;
        message('Đang đăng nhập…', 'info');
        await api.login('auth/login', Object.fromEntries(new FormData(form)));
        form.elements.password.value = '';
        document.querySelector('#workspace').hidden = false;
        if (headerActions) headerActions.hidden = false;
        form.hidden = true;
        await children();
        message('Đã đăng nhập. Bảng điều khiển đang hiển thị dữ liệu trực tiếp từ máy chủ gia đình.', 'success');
    });
};
if (loginSubmit) loginSubmit.disabled = false;
if (scriptWarning) scriptWarning.hidden = true;

document.querySelector('#logout').onclick = () => run(async () => {
    await api.logout(); generation++; deviceGeneration++; editor.current = null;
    document.querySelector('#workspace').hidden = true;
    if (headerActions) headerActions.hidden = true;
    document.querySelector('#login').hidden = false;
    for (const id of ['transparency', 'request-controls', 'commands', 'schedule', 'app-rules', 'app-group-rules', 'domain-rules', 'category-rules', 'child', 'device', 'deletions']) {
        document.querySelector('#' + id)?.replaceChildren();
    }
    if (quotaCards) quotaCards.replaceChildren();
    device.value = ''; deviceStatus.textContent = '';
    document.querySelector('#policy').reset();
    document.querySelector('#pairing').textContent = '';
    message('Đã đăng xuất an toàn.', 'info');
});

child.onchange = () => run(loadChild);
device.onchange = () => run(async () => {
    await Promise.all([syncDevices({loadOnSelectionChange: false}), loadPolicy(), commands()]);
});
document.querySelector('#refresh').onclick = () => run(async () => {
    message('Đang cập nhật dữ liệu mới nhất…', 'info');
    await refresh();
    message('Đã làm mới trạng thái thiết bị, báo cáo và lệnh.', 'success');
});
document.querySelector('#range').onchange = () => run(refresh);

copyChildLink?.addEventListener('click', () => run(async () => {
    if (!device.value) throw Error('Hãy chọn thiết bị trước.');
    const childUrl = `${location.origin}/child/?device_id=${encodeURIComponent(device.value)}`;
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        try {
            await navigator.clipboard.writeText(childUrl);
            message(`Đã sao chép liên kết đăng nhập cho con: ${childUrl}`, 'success');
            return;
        } catch {}
    }
    message(`Mở liên kết này trên trình duyệt máy con: ${childUrl}`, 'info');
}));

document.querySelectorAll('[data-command]').forEach(button => {
    button.onclick = () => run(async () => {
        button.disabled = true;
        message('Đang gửi lệnh tới máy chủ…', 'info');
        try {
            await api.call(devicePath() + '/commands', {action: button.dataset.command});
            message('Lệnh đã được xếp hàng chờ máy con (pending). Theo dõi trạng thái xác nhận "Đã áp dụng" trong bảng bên dưới.', 'warning');
            await commands();
        } finally { button.disabled = false; }
    });
});

document.querySelector('#exception').onsubmit = event => {
    event.preventDefault();
    run(async () => {
        message('Đang gửi ngoại lệ lịch…', 'info');
        await api.call(devicePath() + '/commands', {
            action: 'schedule_exception',
            expires_at: new Date(event.target.elements.expires.value).toISOString(),
        });
        message('Đã xếp hàng ngoại lệ lịch có thời hạn (pending). Chờ máy con xác nhận áp dụng.', 'warning');
        await Promise.all([commands(), refresh()]);
    });
};

document.querySelector('#policy').onsubmit = event => {
    event.preventDefault();
    run(async () => {
        const selected = device.value, value = editor.value();
        if (value.device_id !== selected) throw Error('Hãy tải lại chính sách cho thiết bị đang chọn.');
        message('Đang ký số và phát hành chính sách…', 'info');
        await api.call(devicePath() + '/policy', value, 'PUT');
        message('Đã phát hành phiên bản chính sách mới có chữ ký Ed25519. Máy con đang kết nối sẽ nhận trong vài giây (tối đa 60 giây).', 'success');
        await Promise.all([loadPolicy(), refresh()]);
    });
};

for (const [id, preset] of [['all-slots', 'all'], ['no-slots', 'none'], ['preset-school', 'school'], ['preset-daytime', 'daytime']]) {
    const button = document.querySelector('#' + id);
    if (button) button.onclick = () => editor.applySchedulePreset(preset);
}

document.querySelector('#new-child').onsubmit = event => {
    event.preventDefault();
    run(async () => {
        await api.call('children', Object.fromEntries(new FormData(event.target)));
        event.target.reset();
        await children();
        message('Đã tạo hồ sơ trẻ mới.', 'success');
    });
};

document.querySelector('#pair').onclick = () => run(async () => {
    if (!child.value) throw Error('Hãy chọn hồ sơ trẻ trước.');
    const result = await api.call(`children/${child.value}/pairing`, {});
    document.querySelector('#pairing').textContent = `Mã ghép đôi: ${result.code} — có hiệu lực 10 phút. Đối chiếu vân tay SHA-256 chứng chỉ máy chủ trước khi nhập mã trên máy con.`;
    message('Đã tạo mã ghép đôi 8 ký tự (hết hạn sau 10 phút).', 'success');
});

document.querySelector('#repair-device').onclick = () => run(async () => {
    if (!device.value) throw Error('Hãy chọn thiết bị trước.');
    if (!window.confirm('Thu hồi thông tin xác thực hiện tại của thiết bị này và tạo mã ghép đôi mới (10 phút)?')) return;
    const result = await api.call(devicePath() + '/pairing', {});
    document.querySelector('#pairing').textContent = `Mã ghép đôi lại: ${result.code} — có hiệu lực 10 phút. Token thiết bị và mã PIN cũ đã bị thu hồi.`;
    message('Đã thu hồi phiên cũ và tạo mã ghép đôi lại.', 'warning');
    await refresh();
});

document.querySelector('#revoke-device').onclick = () => run(async () => {
    if (!device.value) throw Error('Hãy chọn thiết bị trước.');
    if (!window.confirm('Thu hồi thiết bị này? Toàn bộ token, mã PIN và phiên tiện ích trình duyệt của máy sẽ ngừng hoạt động ngay lập tức.')) return;
    await api.call(devicePath(), undefined, 'DELETE');
    document.querySelector('#pairing').textContent = '';
    message('Đã thu hồi thiết bị và vô hiệu hóa mã PIN.', 'warning');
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
    } finally { polling = false; }
}
setInterval(() => { run(pollStatus); }, 3000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) run(pollStatus); });

document.querySelector('#delete-child').onclick = () => run(async () => {
    const selected = child.value;
    const button = document.querySelector('#delete-child');
    button.disabled = true;
    try {
        if (!await deleteProfile(api, selected, window.confirm.bind(window))) return;
        generation++; editor.current = null;
        document.querySelector('#policy').reset();
        for (const id of ['schedule', 'app-rules', 'app-group-rules', 'domain-rules', 'category-rules']) {
            document.querySelector('#' + id)?.replaceChildren();
        }
        await children();
        message('Đã xóa dữ liệu trên máy chủ và thu hồi quyền truy cập. Kiểm tra trạng thái chờ xóa (pending wipe) cho từng thiết bị.', 'warning');
    } finally { button.disabled = !child.value; }
});
