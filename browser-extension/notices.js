(async () => {
    const {tracking} = await chrome.storage.session.get('tracking');
    const status = document.querySelector('#status');
    if (tracking?.protocol !== 'v1') {
        status.textContent = 'Connect from the HTTPS child PIN page first.';
        return;
    }
    try {
        const responses = await Promise.all(['status', 'notices'].map(path => fetch(
            tracking.origin + '/api/v1/extension/' + path,
            {credentials: 'omit', redirect: 'error', headers: {Authorization: 'Bearer ' + tracking.token}}
        )));
        if (responses.some(response => !response.ok)) throw Error('Please reconnect from the child PIN page.');
        const [state, notices] = await Promise.all(responses.map(response => response.json()));
        status.textContent = `Device ${state.device_id}; policy version ${state.policy_version ?? 'awaiting policy'}.`;
        document.querySelector('#notices').textContent = JSON.stringify(notices, null, 2);
    } catch (error) { status.textContent = error.message; }
})();
