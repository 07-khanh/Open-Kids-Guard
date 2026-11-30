import {API, node} from '/assets/v1-api.js';
import {loadTransparency} from '/assets/v1-reports.js';
const api = new API(), statusText = document.querySelector('#status');
let child, generation = 0;
const run = async action => { try { await action(); } catch (error) { statusText.textContent = error.message; } };
async function refresh() {
    if (!child) return;
    const seq = ++generation, holder = node('div');
    await loadTransparency(api, child.id, holder, Number(document.querySelector('#range').value));
    if (seq === generation && child) document.querySelector('#reports').replaceChildren(...holder.childNodes);
}
document.querySelector('#login').onsubmit = event => { event.preventDefault(); run(async () => {
    const form = event.target; await api.login('auth/child-login', Object.fromEntries(new FormData(form))); form.elements.pin.value = '';
    [child] = await api.call('children'); document.querySelector('#workspace').hidden = false; form.hidden = true;
    await refresh(); statusText.textContent = 'Signed in. See your time, websites, requests and rule changes below.';
}); };
document.querySelector('#connect').onclick = () => run(async () => {
    const result = await api.call('auth/extension-credential', {});
    window.dispatchEvent(new CustomEvent('mmt-web-connect', {detail: {token: result.extension_token, protocol: 'v1'}}));
    statusText.textContent = 'Connection sent to the installed extension. Open its popup to check status and notices.';
});
document.querySelector('#logout').onclick = () => run(async () => {
    await api.logout(); child = null; generation++;
    document.querySelector('#reports').replaceChildren(); document.querySelector('#request').reset();
    document.querySelector('#workspace').hidden = true; document.querySelector('#login').hidden = false;
    statusText.textContent = 'Signed out. The visible agent continues timing and enforcement.';
});
document.querySelector('#request').onsubmit = event => { event.preventDefault(); run(async () => {
    await api.call(`children/${child.id}/requests`, Object.fromEntries(new FormData(event.target)));
    event.target.reset(); statusText.textContent = 'Your request was saved for your parent. You can see its response here.'; await refresh();
}); };
document.querySelector('#refresh').onclick = () => run(refresh); document.querySelector('#range').onchange = () => run(refresh);
