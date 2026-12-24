import {API, node} from '/assets/v1-api.js';
import {deviceConnectionState, formatDeviceName} from './device-status.js';

const api = new API();
const status = document.querySelector('#status');
const pinFeedback = document.querySelector('#pin-feedback');
const loginForm = document.querySelector('#login');
const pinForm = document.querySelector('#pin');
const logoutBtn = document.querySelector('#logout');
if (logoutBtn) logoutBtn.hidden = true;
const authVerifiedBar = document.querySelector('#auth-verified-bar');
const authStepBadge = document.querySelector('#auth-step-badge');
const reauthToggle = document.querySelector('#reauth-toggle');
const childSelect = document.querySelector('#pin-child');
const deviceSelect = document.querySelector('#pin-device');
const devicePickerWrap = document.querySelector('#device-picker-wrap');
const summaryBox = document.querySelector('#selected-device-summary');
const manualFallback = document.querySelector('#manual-device-fallback');

let childrenRows = [];
let devicesByChild = new Map();
let targetDeviceId = '';

const prefillParam = (new URLSearchParams(location.search).get('device_id') || '').trim();
if (/^[0-9a-fA-F-]{36}$/.test(prefillParam)) {
    targetDeviceId = prefillParam;
    if (pinForm.elements.device_id) pinForm.elements.device_id.value = targetDeviceId;
}

const setStatus = (text, state = 'info') => {
    status.textContent = text;
    status.setAttribute('data-state', state);
};
const setPinFeedback = (text, state = 'info') => {
    if (!pinFeedback) return;
    pinFeedback.textContent = text;
    pinFeedback.setAttribute('data-state', state);
};
const run = async action => {
    try { await action(); }
    catch (error) {
        setStatus(error.message, 'error');
        setPinFeedback(error.message, 'error');
    }
};

function updateSelectedSummary() {
    if (!summaryBox) return;
    const childId = childSelect?.value || '';
    const devId = deviceSelect?.value || pinForm.elements.device_id?.value?.trim() || '';
    const childRow = childrenRows.find(c => c.id === childId) || null;
    const childDevices = devicesByChild.get(childId) || [];
    const devRow = childDevices.find(d => d.id === devId) || null;
    if (pinForm.elements.device_id && devId) {
        pinForm.elements.device_id.value = devId;
    }
    if (!childRow || !devRow) {
        summaryBox.hidden = true;
        summaryBox.replaceChildren();
        return;
    }
    const devName = formatDeviceName(devRow, childDevices, childRow.name);
    const conn = deviceConnectionState(devRow);
    const pinState = devRow.has_pin ? 'Đã có mã PIN (sẽ đặt lại)' : 'Chưa đặt mã PIN';
    summaryBox.hidden = false;
    summaryBox.replaceChildren(
        node('strong', `${childRow.name} · ${devName}`),
        node('p', `Trạng thái thiết bị: ${conn.label} · ${pinState}`),
    );
}

function populateDeviceDropdown(childId, preferredDeviceId = '') {
    if (!deviceSelect) return;
    const childRow = childrenRows.find(c => c.id === childId) || null;
    const list = devicesByChild.get(childId) || [];
    deviceSelect.replaceChildren();
    if (!list.length) {
        deviceSelect.append(node('option', 'Chưa có thiết bị nào cho hồ sơ này', {value: ''}));
        deviceSelect.value = '';
        updateSelectedSummary();
        return;
    }
    for (const dev of list) {
        const name = formatDeviceName(dev, list, childRow?.name || '');
        const conn = deviceConnectionState(dev);
        const opt = node('option', `${name} (${conn.label})`, {value: dev.id});
        deviceSelect.append(opt);
    }
    const match = preferredDeviceId && list.some(d => d.id === preferredDeviceId) ? preferredDeviceId : list[0].id;
    deviceSelect.value = match;
    updateSelectedSummary();
}

async function loadHouseholdDevices() {
    try {
        const kids = await api.call('children');
        childrenRows = Array.isArray(kids) ? kids : [];
        devicesByChild = new Map();
        await Promise.all(childrenRows.map(async kid => {
            try {
                const devs = await api.call(`children/${encodeURIComponent(kid.id)}/devices`);
                devicesByChild.set(kid.id, Array.isArray(devs) ? devs : []);
            } catch {
                devicesByChild.set(kid.id, []);
            }
        }));

        if (!childrenRows.length) {
            if (devicePickerWrap) devicePickerWrap.hidden = true;
            return false;
        }
        if (devicePickerWrap) devicePickerWrap.hidden = false;
        if (manualFallback) manualFallback.hidden = true;

        childSelect.replaceChildren(...childrenRows.map(c => node('option', c.name, {value: c.id})));
        let matchedChildId = childrenRows[0].id;
        if (targetDeviceId) {
            for (const kid of childrenRows) {
                if ((devicesByChild.get(kid.id) || []).some(d => d.id === targetDeviceId)) {
                    matchedChildId = kid.id;
                    break;
                }
            }
        }
        childSelect.value = matchedChildId;
        populateDeviceDropdown(matchedChildId, targetDeviceId);
        return true;
    } catch {
        if (devicePickerWrap) devicePickerWrap.hidden = true;
        if (manualFallback) manualFallback.hidden = false;
        return false;
    }
}

childSelect?.addEventListener('change', () => populateDeviceDropdown(childSelect.value));
deviceSelect?.addEventListener('change', updateSelectedSummary);

reauthToggle?.addEventListener('click', () => {
    loginForm.hidden = false;
    if (authVerifiedBar) authVerifiedBar.hidden = true;
    if (authStepBadge) authStepBadge.textContent = '1';
    loginForm.elements.username?.focus?.();
});

loginForm.onsubmit = event => {
    event.preventDefault();
    run(async () => {
        setPinFeedback('', 'info');
        await api.login('auth/login', Object.fromEntries(new FormData(event.target)));
        event.target.elements.password.value = '';
        loginForm.hidden = true;
        if (authVerifiedBar) authVerifiedBar.hidden = false;
        if (logoutBtn) logoutBtn.hidden = false;
        if (authStepBadge) authStepBadge.textContent = '✓';
        await loadHouseholdDevices();
        setStatus('Đã xác thực phụ huynh. Bạn có thể nhập mã PIN mới ở bước 2.', 'success');
        pinForm.elements.pin?.focus?.();
    });
};

pinForm.onsubmit = event => {
    event.preventDefault();
    run(async () => {
        if (!api.csrf) {
            setPinFeedback('Vui lòng hoàn tất xác thực phụ huynh ở bước 1 trước khi lưu mã PIN.', 'error');
            loginForm.hidden = false;
            loginForm.elements.password?.focus?.();
            return;
        }
        const devId = (deviceSelect?.value || pinForm.elements.device_id?.value || '').trim();
        if (!devId) {
            setPinFeedback('Vui lòng chọn thiết bị cần đặt mã PIN.', 'error');
            return;
        }
        const pinVal = (pinForm.elements.pin.value || '').trim();
        const pinConfirm = (pinForm.elements.pin_confirm?.value || '').trim();
        if (!/^[0-9]{6,12}$/.test(pinVal)) {
            setPinFeedback('Mã PIN phải gồm từ 6 đến 12 chữ số.', 'error');
            return;
        }
        if (pinForm.elements.pin_confirm && pinVal !== pinConfirm) {
            setPinFeedback('Mã PIN xác nhận không khớp. Vui lòng nhập lại.', 'error');
            return;
        }
        const submitBtn = pinForm.querySelector('button[type="submit"]');
        if (submitBtn) submitBtn.disabled = true;
        setPinFeedback('Đang cập nhật mã PIN…', 'info');
        try {
            await api.call(`devices/${encodeURIComponent(devId)}/child-pin`, {pin: pinVal}, 'PUT');
            pinForm.elements.pin.value = '';
            if (pinForm.elements.pin_confirm) pinForm.elements.pin_confirm.value = '';
            await loadHouseholdDevices();
            const msg = 'Đã cập nhật mã PIN thành công. Các phiên đăng nhập cũ trên Góc của con và tiện ích trình duyệt đã được thu hồi; việc đếm giờ vẫn tiếp tục bình thường.';
            setPinFeedback(msg, 'success');
            setStatus('Đã cập nhật mã PIN cho thiết bị.', 'success');
        } finally {
            if (submitBtn) submitBtn.disabled = false;
        }
    });
};

document.querySelector('#logout').onclick = () => run(async () => {
    await api.logout();
    loginForm.hidden = false;
    if (authVerifiedBar) authVerifiedBar.hidden = true;
    if (logoutBtn) logoutBtn.hidden = true;
    if (authStepBadge) authStepBadge.textContent = '1';
    if (summaryBox) summaryBox.hidden = true;
    setPinFeedback('', 'info');
    setStatus('Đã đăng xuất an toàn.', 'info');
});

for (const form of [loginForm, pinForm]) {
    const btn = form.querySelector('button[type="submit"], button:not([type="button"])');
    if (btn) btn.disabled = false;
}
const scriptWarning = document.querySelector('#script-warning');
if (scriptWarning) scriptWarning.hidden = true;

// Probe active parent session cookie to pre-populate human-readable child & device selectors immediately.
loadHouseholdDevices();
