import {API, node} from '/assets/v1-api.js';
import {loadTransparency, transparencySignature} from '/assets/v1-reports.js';
import {submitChildRequest} from './request-submit.js';
import {connectExtensionBridge} from './extension-connect.js';
const api = new API(), statusText = document.querySelector('#status');
const requestForm = document.querySelector('#request');
const reasonInput = requestForm.elements.reason;
const requestSubmit = requestForm.querySelector('button[type="submit"], button:not([type="button"])');
const requestFeedback = document.querySelector('#request-feedback');
const reauthButton = document.querySelector('#reauth');
let child, generation = 0, polling = false, lastTransparencySig = '';
const setStatus = (text, state = 'info') => {
    statusText.textContent = text;
    statusText.setAttribute('data-state', state);
};
const run = async action => { try { await action(); } catch (error) { setStatus(error.message, 'error'); } };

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
    if (saved) {
        if (!reasonInput.value.trim()) reasonInput.value = saved;
        try { sessionStorage.removeItem('mmt_pending_appeal'); } catch {}
    }
}

captureAppealQuery();

async function refresh({background = false} = {}) {
    if (!child) return;
    const seq = ++generation, holder = node('div');
    const result = await loadTransparency(api, child.id, holder, Number(document.querySelector('#range').value));
    if (seq !== generation || !child) return;
    const sig = transparencySignature(result);
    if (!background || sig !== lastTransparencySig) {
        lastTransparencySig = sig;
        document.querySelector('#reports').replaceChildren(...holder.childNodes);
    }
}

const loginForm = document.querySelector('#login');
const loginSubmit = loginForm.querySelector('button[type="submit"], button:not([type="button"])');
const scriptWarning = document.querySelector('#script-warning');
loginForm.onsubmit = event => { event.preventDefault(); run(async () => {
    const form = event.target; await api.login('auth/child-login', Object.fromEntries(new FormData(form))); form.elements.pin.value = '';
    [child] = await api.call('children'); document.querySelector('#workspace').hidden = false; form.hidden = true;
    if (requestFeedback) { requestFeedback.textContent = ''; requestFeedback.setAttribute('data-state', 'info'); }
    if (reauthButton) reauthButton.hidden = true;
    applyPendingAppeal();
    await refresh(); setStatus('Signed in. See your time, websites, requests and rule changes below.', 'success');
}); };
if (loginSubmit) loginSubmit.disabled = false;
if (scriptWarning) scriptWarning.hidden = true;

document.querySelector('#connect').onclick = () => run(async () => {
    await connectExtensionBridge({api, setStatus});
});

document.querySelector('#preset-time')?.addEventListener('click', () => {
    reasonInput.value = 'Xin thêm giờ: ';
    reasonInput.focus();
});
document.querySelector('#preset-appeal')?.addEventListener('click', () => {
    reasonInput.value = 'Con nghĩ trang này bị chặn nhầm: ';
    reasonInput.focus();
});

reauthButton?.addEventListener('click', () => {
    const draft = reasonInput.value;
    if (draft.trim()) {
        try { sessionStorage.setItem('mmt_pending_appeal', draft); } catch {}
    }
    api.csrf = null;
    child = null;
    generation++;
    document.querySelector('#reports').replaceChildren();
    document.querySelector('#workspace').hidden = true;
    document.querySelector('#login').hidden = false;
    reauthButton.hidden = true;
    setStatus('Sign in again with your Device ID and PIN. Your draft request will be restored after sign-in.', 'info');
});

document.querySelector('#logout').onclick = () => run(async () => {
    await api.logout(); child = null; generation++; lastTransparencySig = '';
    document.querySelector('#reports').replaceChildren(); requestForm.reset();
    if (requestFeedback) { requestFeedback.textContent = ''; requestFeedback.setAttribute('data-state', 'info'); }
    if (reauthButton) reauthButton.hidden = true;
    document.querySelector('#workspace').hidden = true; document.querySelector('#login').hidden = false;
    setStatus('Signed out. The visible agent continues timing and enforcement.', 'info');
});

requestForm.onsubmit = event => {
    event.preventDefault();
    submitChildRequest({
        api,
        childId: child?.id || null,
        form: requestForm,
        reasonInput,
        submitButton: requestSubmit,
        feedbackEl: requestFeedback,
        reauthButton,
        setStatus,
        refresh,
    });
};

document.querySelector('#refresh').onclick = () => run(() => refresh({background: false}));
document.querySelector('#range').onchange = () => run(() => refresh({background: false}));

// Periodically refresh reports while visible without discarding any unsaved request draft.
async function pollReports() {
    if (!child || !api.csrf || document.hidden || polling) return;
    polling = true;
    try { await refresh({background: true}); }
    finally { polling = false; }
}
setInterval(() => { run(pollReports); }, 15000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) run(pollReports); });
