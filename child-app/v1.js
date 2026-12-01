import {API, node} from '/assets/v1-api.js';
import {loadTransparency} from '/assets/v1-reports.js';
const api = new API(), statusText = document.querySelector('#status');
const requestForm = document.querySelector('#request');
const reasonInput = requestForm.elements.reason;
let child, generation = 0;
const run = async action => { try { await action(); } catch (error) { statusText.textContent = error.message; } };

function captureAppealQuery() {
    const params = new URLSearchParams(location.search);
    const kind = params.get('web_request');
    const host = (params.get('host') || '').trim().toLowerCase().replace(/\.$/, '');
    if (!kind && !host) return;
    const validHost = /^[a-z0-9.-]{1,253}$/.test(host) ? host : '';
    const prefix = kind === 'expired' || kind === 'daily' ? 'Xin thêm giờ' : 'Con nghĩ trang này bị chặn nhầm';
    const prefill = validHost ? `${prefix}: ${validHost} — ` : `${prefix}: `;
    try { sessionStorage.setItem('mmt_pending_appeal', prefill); } catch {}
}

function applyPendingAppeal() {
    let saved = '';
    try { saved = sessionStorage.getItem('mmt_pending_appeal') || ''; } catch {}
    if (saved && !reasonInput.value.trim()) {
        reasonInput.value = saved;
        try { sessionStorage.removeItem('mmt_pending_appeal'); } catch {}
    }
}

captureAppealQuery();

async function refresh() {
    if (!child) return;
    const seq = ++generation, holder = node('div');
    await loadTransparency(api, child.id, holder, Number(document.querySelector('#range').value));
    if (seq === generation && child) document.querySelector('#reports').replaceChildren(...holder.childNodes);
}

document.querySelector('#login').onsubmit = event => { event.preventDefault(); run(async () => {
    const form = event.target; await api.login('auth/child-login', Object.fromEntries(new FormData(form))); form.elements.pin.value = '';
    [child] = await api.call('children'); document.querySelector('#workspace').hidden = false; form.hidden = true;
    applyPendingAppeal();
    await refresh(); statusText.textContent = 'Signed in. See your time, websites, requests and rule changes below.';
}); };

document.querySelector('#connect').onclick = () => run(async () => {
    delete document.documentElement.dataset.mmtWebTracking;
    const result = await api.call('auth/extension-credential', {});
    window.dispatchEvent(new CustomEvent('mmt-web-connect', {detail: {token: result.extension_token, protocol: 'v1'}}));
    statusText.textContent = 'Connecting to browser extension…';
    const deadline = Date.now() + 1500;
    while (Date.now() < deadline) {
        if (document.documentElement.dataset.mmtWebTracking === 'connected') {
            statusText.textContent = 'Browser extension connected. Open its toolbar icon to confirm policy version and cached-page protection.';
            return;
        }
        await new Promise(resolve => setTimeout(resolve, 100));
    }
    statusText.textContent = 'No response from the browser extension. Confirm it is installed and enabled in Edge/Chrome, then click Connect again. Agent DNS enforcement remains active independently.';
});

document.querySelector('#preset-time')?.addEventListener('click', () => {
    reasonInput.value = 'Xin thêm giờ: ';
    reasonInput.focus();
});
document.querySelector('#preset-appeal')?.addEventListener('click', () => {
    reasonInput.value = 'Con nghĩ trang này bị chặn nhầm: ';
    reasonInput.focus();
});

document.querySelector('#logout').onclick = () => run(async () => {
    await api.logout(); child = null; generation++;
    document.querySelector('#reports').replaceChildren(); requestForm.reset();
    document.querySelector('#workspace').hidden = true; document.querySelector('#login').hidden = false;
    statusText.textContent = 'Signed out. The visible agent continues timing and enforcement.';
});

requestForm.onsubmit = event => { event.preventDefault(); run(async () => {
    await api.call(`children/${child.id}/requests`, Object.fromEntries(new FormData(event.target)));
    event.target.reset(); statusText.textContent = 'Your request was saved for your parent. You can see its response here.'; await refresh();
}); };

document.querySelector('#refresh').onclick = () => run(refresh);
document.querySelector('#range').onchange = () => run(refresh);
