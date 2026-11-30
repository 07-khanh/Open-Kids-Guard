let csrf;
const statusText = document.querySelector('#status');
async function api(path, body) {
    const response = await fetch('/api/v1/' + path, {
        method: body === undefined ? 'GET' : 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', ...(csrf ? {'X-CSRF-Token': csrf} : {})},
        body: body === undefined ? undefined : JSON.stringify(body)
    });
    if (!response.ok) throw Error(response.status === 429 ? 'Too many attempts. Retry in fifteen minutes.' : 'Please sign in with the PIN assigned to this device.');
    return response.status === 204 ? null : response.json();
}
document.querySelector('#login').onsubmit = async event => {
    event.preventDefault();
    try {
        const form = event.target;
        const result = await api('auth/child-login', Object.fromEntries(new FormData(form)));
        form.elements.pin.value = '';
        csrf = result.csrf_token;
        const [child] = await api('children');
        const [events, audit] = await Promise.all([api(`children/${child.id}/events`), api(`children/${child.id}/audit`)]);
        document.querySelector('#reports').textContent = JSON.stringify({events, audit}, null, 2);
        document.querySelector('#connect').disabled = document.querySelector('#logout').disabled = false;
        statusText.textContent = 'Signed in. Your activity and rule history appear below.';
    } catch (error) { statusText.textContent = error.message; }
};
document.querySelector('#connect').onclick = async () => {
    try {
        const result = await api('auth/extension-credential', {});
        window.dispatchEvent(new CustomEvent('mmt-web-connect', {detail: {token: result.extension_token, protocol: 'v1'}}));
        statusText.textContent = 'Connection sent to the installed extension. Open its popup to check status and notices.';
    } catch (error) { statusText.textContent = error.message; }
};
document.querySelector('#logout').onclick = async () => {
    try { await api('auth/logout', {}); } catch (error) { statusText.textContent = error.message; return; }
    csrf = undefined;
    document.querySelector('#reports').textContent = '';
    document.querySelector('#connect').disabled = document.querySelector('#logout').disabled = true;
    statusText.textContent = 'Signed out. The visible agent continues timing and enforcement.';
};
