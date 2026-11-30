import {API} from '/assets/v1-api.js';
const api = new API(), status = document.querySelector('#status');
const run = async action => { try { await action(); } catch (error) { status.textContent = error.message; } };
document.querySelector('#login').onsubmit = event => { event.preventDefault(); run(async () => {
    await api.login('auth/login', Object.fromEntries(new FormData(event.target)));
    event.target.elements.password.value = ''; status.textContent = 'Signed in.';
}); };
document.querySelector('#pin').onsubmit = event => { event.preventDefault(); run(async () => {
    const values = Object.fromEntries(new FormData(event.target));
    await api.call(`devices/${encodeURIComponent(values.device_id)}/child-pin`, {pin: values.pin}, 'PUT');
    event.target.elements.pin.value = ''; status.textContent = 'PIN set. Child and extension sessions revoked; agent timing continues.';
}); };
document.querySelector('#logout').onclick = () => run(async () => { await api.logout(); status.textContent = 'Signed out.'; });
