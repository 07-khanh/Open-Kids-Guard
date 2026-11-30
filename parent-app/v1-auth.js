let csrf;
const status = document.querySelector('#status');
async function api(path, body, method = 'POST') {
    const response = await fetch('/api/v1/' + path, {method, credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', ...(csrf ? {'X-CSRF-Token': csrf} : {})},
        body: JSON.stringify(body)});
    if (!response.ok) throw Error(`Request failed (${response.status}). Check your account, device ownership and session.`);
    return response.status === 204 ? null : response.json();
}
document.querySelector('#login').onsubmit = async event => {
    event.preventDefault();
    try {
        const form = event.target;
        const result = await api('auth/login', Object.fromEntries(new FormData(form)));
        form.elements.password.value = '';
        csrf = result.csrf_token;
        status.textContent = 'Signed in.';
    } catch (error) { status.textContent = error.message; }
};
document.querySelector('#pin').onsubmit = async event => {
    event.preventDefault();
    try {
        const form = event.target;
        const values = Object.fromEntries(new FormData(form));
        await api(`devices/${encodeURIComponent(values.device_id)}/child-pin`, {pin: values.pin}, 'PUT');
        form.elements.pin.value = '';
        status.textContent = 'PIN set. Child and extension sessions revoked; agent timing continues.';
    } catch (error) { status.textContent = error.message; }
};
document.querySelector('#logout').onclick = async () => {
    try { await api('auth/logout', {}); csrf = undefined; status.textContent = 'Signed out.'; }
    catch (error) { status.textContent = error.message; }
};
