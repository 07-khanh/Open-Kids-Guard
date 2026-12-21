import {API} from '/assets/v1-api.js';
const api = new API(), status = document.querySelector('#status');
const setStatus = (text, state = 'info') => { status.textContent = text; status.setAttribute('data-state', state); };
const run = async action => { try { await action(); } catch (error) { setStatus(error.message, 'error'); } };
const loginForm = document.querySelector('#login');
const pinForm = document.querySelector('#pin');

const prefillDevice = new URLSearchParams(location.search).get('device_id');
if (prefillDevice && /^[0-9a-fA-F-]{36}$/.test(prefillDevice.trim())) {
    pinForm.elements.device_id.value = prefillDevice.trim();
}

loginForm.onsubmit = event => {
    event.preventDefault();
    run(async () => {
        await api.login('auth/login', Object.fromEntries(new FormData(event.target)));
        event.target.elements.password.value = '';
        setStatus('Đã đăng nhập phụ huynh. Bạn có thể đặt mã PIN cho thiết bị bên cạnh.', 'success');
    });
};

pinForm.onsubmit = event => {
    event.preventDefault();
    run(async () => {
        const values = Object.fromEntries(new FormData(event.target));
        await api.call(`devices/${encodeURIComponent(values.device_id.trim())}/child-pin`, {pin: values.pin}, 'PUT');
        event.target.elements.pin.value = '';
        setStatus('Đã cập nhật mã PIN. Phiên trang của con và tiện ích trình duyệt cũ đã bị thu hồi; việc đếm giờ vẫn tiếp tục.', 'success');
    });
};

document.querySelector('#logout').onclick = () => run(async () => {
    await api.logout();
    setStatus('Đã đăng xuất.', 'info');
});

for (const form of [loginForm, pinForm]) {
    const btn = form.querySelector('button[type="submit"], button:not([type="button"])');
    if (btn) btn.disabled = false;
}
const scriptWarning = document.querySelector('#script-warning');
if (scriptWarning) scriptWarning.hidden = true;
