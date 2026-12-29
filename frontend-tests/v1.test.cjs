const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const root = path.resolve(__dirname, '..');
const apiURL = pathToFileURL(path.join(root, 'backend/app/assets/v1-api.js')).href;
const qrURL = pathToFileURL(path.join(root, 'backend/app/assets/qr-svg.js')).href;
const reportsURL = pathToFileURL(path.join(root, 'backend/app/assets/v1-reports.js')).href;
const viDateTimeURL = pathToFileURL(path.join(root, 'backend/app/assets/vi-datetime.js')).href;
const termsURL = pathToFileURL(path.join(root, 'backend/app/assets/ogk-terminology.js')).href;
async function moduleAt(relative) {
    let code = await fs.readFile(path.join(root, relative), 'utf8');
    const dir = path.dirname(path.join(root, relative));
    code = code
        .replaceAll("'/assets/v1-api.js'", JSON.stringify(apiURL))
        .replaceAll("'./v1-api.js'", JSON.stringify(apiURL))
        .replaceAll("'/assets/qr-svg.js'", JSON.stringify(qrURL))
        .replaceAll("'/assets/v1-reports.js'", JSON.stringify(reportsURL))
        .replaceAll("'/assets/vi-datetime.js'", JSON.stringify(viDateTimeURL))
        .replaceAll("'./vi-datetime.js'", JSON.stringify(viDateTimeURL))
        .replaceAll("'/assets/ogk-terminology.js'", JSON.stringify(termsURL))
        .replaceAll("'./ogk-terminology.js'", JSON.stringify(termsURL));
    // Resolve local sibling imports (e.g. ./device-status.js, ./onboarding-guide.js) recursively as data URLs
    const matches = [...code.matchAll(/from\s+['"](\.\/[^'"]+)['"]/g)];
    for (const m of matches) {
        const subRel = path.relative(root, path.join(dir, m[1]));
        let subCode = await fs.readFile(path.join(root, subRel), 'utf8');
        subCode = subCode
            .replaceAll("'/assets/v1-api.js'", JSON.stringify(apiURL))
            .replaceAll("'./v1-api.js'", JSON.stringify(apiURL))
            .replaceAll("'/assets/qr-svg.js'", JSON.stringify(qrURL))
            .replaceAll("'/assets/v1-reports.js'", JSON.stringify(reportsURL))
            .replaceAll("'/assets/vi-datetime.js'", JSON.stringify(viDateTimeURL))
            .replaceAll("'./vi-datetime.js'", JSON.stringify(viDateTimeURL))
            .replaceAll("'/assets/ogk-terminology.js'", JSON.stringify(termsURL))
            .replaceAll("'./ogk-terminology.js'", JSON.stringify(termsURL));
        const subDataUrl = 'data:text/javascript;base64,' + Buffer.from(subCode).toString('base64');
        code = code.replaceAll(`'${m[1]}'`, JSON.stringify(subDataUrl));
    }
    return import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));
}
class Element {
    constructor(tag) { this.tag = tag; this.childNodes = []; this.attributes = {}; this.style = {}; this.value = ''; this.checked = false; this._text = ''; }
    setAttribute(name, value) { this.attributes[name] = String(value); }
    append(...values) { this.childNodes.push(...values); }
    replaceChildren(...values) { this.childNodes = values; this._text = ''; }
    set textContent(value) { this._text = String(value); this.childNodes = []; }
    get textContent() { return this._text + this.childNodes.map(value => typeof value === 'string' ? value : value.textContent).join(' '); }
}
function dom() {
    global.Node = Element;
    const elements = new Map();
    global.document = {
        createElement: tag => new Element(tag), createTextNode: value => new Element('#text'),
        querySelector: selector => { if (!elements.has(selector)) elements.set(selector, new Element('div')); return elements.get(selector); }
    };
    document.createTextNode = value => { const node = new Element('#text'); node.textContent = value; return node; };
    return elements;
}
test('profile deletion requires confirmation, uses DELETE and retains visible pending wipe status safely', async () => {
    dom();
    const {deleteProfile, loadWipes} = await moduleAt('parent-app/lifecycle.js');
    const calls = [];
    const api = {call: async (...args) => { calls.push(args); return [{deletion_id: 'opaque-delete', device_id: '<script>', status: 'pending wipe'}]; }};
    assert.equal(await deleteProfile(api, '', () => true), false);
    assert.equal(await deleteProfile(api, 'child-id', () => false), false);
    assert.equal(calls.length, 0);
    assert.equal(await deleteProfile(api, 'child-id', () => true), true);
    assert.deepEqual(calls[0], ['children/child-id', undefined, 'DELETE']);
    const holder = new Element('div');
    await loadWipes(api, holder);
    assert.match(holder.textContent, /Đang chờ xóa trên máy con/);
    assert.match(holder.textContent, /<script>/);
    assert.equal(holder.childNodes[0].tag, 'table');
    const failed = {call: async () => { throw Error('403: CSRF verification failed'); }};
    await assert.rejects(deleteProfile(failed, 'child-id', () => true), /403/);
});
test('API sends only same-origin cookies and in-memory synchronizer CSRF; surfaces errors', async () => {
    const {API} = await moduleAt('backend/app/assets/v1-api.js');
    const calls = [];
    global.fetch = async (url, options) => { calls.push({url, options}); return {ok:true, status:200, json:async () => ({csrf_token:'csrf'})}; };
    const api = new API();
    await api.login('auth/login', {username:'parent', password:'test-only'});
    await api.call('devices/id/commands', {action:'add_15m'});
    assert.equal(calls[1].url, '/api/v1/devices/id/commands');
    assert.equal(calls[1].options.credentials, 'same-origin');
    assert.equal(calls[1].options.headers['X-CSRF-Token'], 'csrf');
    assert.equal(calls[1].options.headers.Authorization, undefined);
    assert.deepEqual(JSON.parse(calls[1].options.body), {action:'add_15m'});
    await api.call('children'); assert.equal(calls[2].options.body, undefined);
    global.fetch = async () => ({ok:false,status:403,json:async () => ({detail:'CSRF verification failed'})});
    await assert.rejects(api.call('children'), /403: CSRF verification failed/);
    global.fetch = async () => ({ok:true,status:204});
    await api.logout(); assert.equal(api.csrf, null);
});
test('policy editor preserves bindings, emits 336 slots, enrolled hashes and explicit limits', async () => {
    const elements = dom();
    const {PolicyEditor} = await moduleAt('parent-app/policy-editor.js');
    const form = {elements:Object.fromEntries(['weekday','weekend','key_id','schools'].map(name => [name,{value:''}]))};
    const editor = new PolicyEditor(form);
    const categories = ['education','entertainment','social','games','age_inappropriate','unclassified'];
    editor.load({published:true, policy:{policy_id:'old', parent_id:'parent',child_id:'child',device_id:'device', policy_version:4,
        key_id:'lab', timezone:'Asia/Ho_Chi_Minh',daily_quotas:{weekday_seconds:180,weekend_seconds:600},weekly_schedule:'1'.repeat(336),
        app_rules:[{process_name:'game.exe',sha256:'a'.repeat(64),action:'block',daily_limit_seconds:null}],
        domain_rules:[{domain:'pbskids.org',category:'entertainment',action:'allow',daily_limit_seconds:1800}],
        category_rules:categories.map(category => ({category,action:'allow',daily_limit_seconds:null})),nt6_allowlist:{school_portals:['moet.gov.vn'],hotline_domain:'111.vn',os_emergency:true},safesearch:[]}});
    assert.equal(editor.slots.length,336); editor.slots[0].checked = false;
    form.elements.weekday.value = '5'; form.elements.schools.value = 'moet.gov.vn\nschool.example';
    const value = editor.value();
    assert.equal(value.policy_version,5); assert.equal(value.weekly_schedule,'0'+'1'.repeat(335));
    assert.equal(value.device_id,'device'); assert.equal(value.daily_quotas.weekday_seconds,300);
    assert.equal(value.app_rules[0].sha256,'a'.repeat(64)); assert.equal(value.domain_rules[0].daily_limit_seconds,1800);
    assert.equal(new Date(value.expires_at)-new Date(value.issued_at),7*86400000);
    assert.deepEqual(value.nt6_allowlist.school_portals,['moet.gov.vn','school.example']);
    assert.equal(value.nt6_allowlist.hotline_domain,'tongdai111.vn');
    assert.ok(elements.get('#schedule').childNodes.length);
});
test('shared parent/child report view paginates history, separates lists and renders untrusted text safely', async () => {
    dom();
    const {loadTransparency} = await moduleAt('backend/app/assets/v1-reports.js');
    const hostile = '<img src=x onerror=alert(1)>';
    const calls = [];
    const api = {call:async route => {
        calls.push(route);
        if (route.includes('/reports?')) return {timezone:'Asia/Ho_Chi_Minh',blocked_attempts:2,
            daily:[{day:'2026-11-30',overall_seconds:180,app_seconds:60,domain_seconds:120,blocked_apps:1,blocked_domains:1}],
            weekly:[{week_start:'2026-11-30',overall_seconds:180}],top_apps:[{subject:'lesson.exe',duration_sec:60}],
            top_domains:[{subject:'pbskids.org',duration_sec:120}],category_seconds:{entertainment:120}};
        if (route.includes('/audit?')) return route.endsWith('offset=0') ? Array.from({length:100},(_,i)=>({ts:'2026-11-30T01:00:00Z',actor:{role:'parent',principal_id:'parent'},source_ip:'127.0.0.1',action:'policy_changed',before:null,after:{value:i}})) : [];
        return [{reason:hostile,status:'pending',feedback:null}];
    }};
    const holder = new Element('div');
    await loadTransparency(api,'child-id',holder);
    assert.ok(calls.includes('children/child-id/audit?offset=100'));
    for (const text of ['Top 10 ứng dụng','Top 10 trang web','lesson.exe','pbskids.org','Lịch sử thay đổi quy tắc',hostile]) assert.ok(holder.textContent.includes(text),text);
    const all = value => [value,...value.childNodes.flatMap(item => item instanceof Element ? all(item) : [])];
    assert.ok(!all(holder).some(element => element.tag === 'img'));
    assert.ok(!all(holder).some(element => element.tag === 'pre'));
    assert.equal(all(holder).filter(element => element.tag === 'meter').length,2);
});
test('device status refresh updates last-contact timestamps in place without discarding unsaved policy edits', async () => {
    dom();
    const {refreshDeviceStatus} = await moduleAt('parent-app/device-status.js');
    const {PolicyEditor} = await moduleAt('parent-app/policy-editor.js');
    const select = new Element('select');
    const statusLine = new Element('p');

    const form = {elements: Object.fromEntries(['weekday', 'weekend', 'key_id', 'schools'].map(name => [name, {value: ''}]))};
    const editor = new PolicyEditor(form);
    const categories = ['education', 'entertainment', 'social', 'games', 'age_inappropriate', 'unclassified'];
    editor.load({
        published: true,
        policy: {
            policy_id: 'old', parent_id: 'parent', child_id: 'child-1', device_id: 'dev-1', policy_version: 2,
            key_id: 'sign-v1', timezone: 'Asia/Ho_Chi_Minh',
            daily_quotas: {weekday_seconds: 1800, weekend_seconds: 3600}, weekly_schedule: '1'.repeat(336),
            app_rules: [], domain_rules: [],
            category_rules: categories.map(category => ({category, action: 'allow', daily_limit_seconds: null})),
            nt6_allowlist: {school_portals: ['school.example']}, safesearch: [],
        },
    });
    // Simulate unsaved parent edits in the policy editor.
    form.elements.weekday.value = '45';
    editor.slots[0].checked = false;

    const responses = [
        [{id: 'dev-1', child_id: 'child-1', last_seen: 1700000000}],
        [{id: 'dev-1', child_id: 'child-1', last_seen: 1700000120}],
        [{id: 'dev-1', child_id: 'child-1', last_seen: 1700000180}, {id: 'dev-2', child_id: 'child-1', last_seen: null}],
    ];
    let idx = 0;
    const api = {call: async route => { assert.equal(route, 'children/child-1/devices'); return responses[idx++]; }};

    // Initial load selects dev-1 (selection changed from empty -> dev-1).
    const first = await refreshDeviceStatus(api, 'child-1', select, statusLine);
    assert.equal(first.stale, false);
    assert.equal(first.selected, 'dev-1');
    assert.equal(first.selectedChanged, true);
    const initialOption = select.childNodes[0];
    const firstStatus = statusLine.textContent;
    assert.match(firstStatus, /Kết nối gần nhất:/);

    // Heartbeat refresh updates option text in place without replacing nodes or changing selection.
    const second = await refreshDeviceStatus(api, 'child-1', select, statusLine);
    assert.equal(second.stale, false);
    assert.equal(second.selected, 'dev-1');
    assert.equal(second.selectedChanged, false);
    assert.equal(select.childNodes[0], initialOption);
    assert.notEqual(statusLine.textContent, firstStatus);

    // A newly enrolled second device keeps dev-1 selected without resetting unsaved policy edits.
    const third = await refreshDeviceStatus(api, 'child-1', select, statusLine);
    assert.equal(third.stale, false);
    assert.equal(third.selected, 'dev-1');
    assert.equal(third.selectedChanged, false);
    assert.equal(select.childNodes.length, 2);
    assert.match(select.childNodes[1].textContent, /Chưa kết nối/);

    // Unsaved edits in PolicyEditor remain intact throughout all refreshes.
    const unsaved = editor.value();
    assert.equal(unsaved.daily_quotas.weekday_seconds, 2700);
    assert.equal(unsaved.weekly_schedule[0], '0');

    // Stale async response (after child switch) must not mutate DOM.
    const staleApi = {call: async () => [{id: 'other-dev', child_id: 'child-old', last_seen: 1700000999}]};
    const stale = await refreshDeviceStatus(staleApi, 'child-old', select, statusLine, {isCurrent: () => false});
    assert.equal(stale.stale, true);
    assert.equal(select.value, 'dev-1');
    assert.equal(select.childNodes.length, 2);

    // Verify parent-app/script.js wires syncDevices into both manual refresh and automatic polling.
    const scriptSource = await fs.readFile(path.join(root, 'parent-app/script.js'), 'utf8');
    assert.match(scriptSource, /async function refresh\([\s\S]*syncDevices\(\)/);
    assert.match(scriptSource, /async function pollStatus\(\)[\s\S]*syncDevices\(\)/);
    assert.match(scriptSource, /visibilitychange/);
});

test('child request submission surfaces actionable stale-session/CSRF and network errors without silent retries', async () => {
    dom();
    const {API} = await moduleAt('backend/app/assets/v1-api.js');
    const {submitChildRequest} = await moduleAt('child-app/request-submit.js');

    const makeHarness = () => {
        const reasonInput = new Element('textarea');
        reasonInput.value = 'Con nghĩ trang này bị chặn nhầm: example.com — bài tập';
        const submitButton = new Element('button');
        submitButton.disabled = false;
        const feedbackEl = new Element('p');
        const reauthButton = new Element('button');
        reauthButton.hidden = true;
        const statuses = [];
        let resetCount = 0;
        const form = {reset: () => { resetCount += 1; reasonInput.value = ''; }};
        return {
            reasonInput, submitButton, feedbackEl, reauthButton, statuses, form,
            getResetCount: () => resetCount,
            setStatus: (text, state) => statuses.push({text, state}),
        };
    };

    // 1. Stale CSRF / overwritten cookie (403) -> single attempt (no silent retry), draft kept,
    //    actionable inline + status error, and manual reauth button revealed.
    let fetchCalls = 0;
    global.fetch = async () => {
        fetchCalls += 1;
        return {ok: false, status: 403, json: async () => ({detail: 'CSRF verification failed'})};
    };
    const api = new API();
    api.csrf = 'stale-csrf';
    const h1 = makeHarness();
    let refreshed = 0;
    const r1 = await submitChildRequest({
        api, childId: 'child-1', form: h1.form, reasonInput: h1.reasonInput,
        submitButton: h1.submitButton, feedbackEl: h1.feedbackEl, reauthButton: h1.reauthButton,
        setStatus: h1.setStatus, refresh: async () => { refreshed += 1; },
    });
    assert.equal(fetchCalls, 1);
    assert.equal(r1.submitted, false);
    assert.equal(r1.staleSession, true);
    assert.equal(refreshed, 0);
    assert.equal(h1.getResetCount(), 0);
    assert.equal(h1.reasonInput.value, 'Con nghĩ trang này bị chặn nhầm: example.com — bài tập');
    assert.equal(h1.submitButton.disabled, false);
    assert.equal(h1.reauthButton.hidden, false);
    assert.equal(h1.feedbackEl.attributes['data-state'], 'error');
    assert.match(h1.feedbackEl.textContent, /403: CSRF verification failed/);
    assert.match(h1.feedbackEl.textContent, /Chưa có dữ liệu nào được gửi đi/);
    assert.equal(h1.statuses.at(-1).state, 'error');

    // 2. Expired session (401) -> single attempt, draft kept, manual reauth shown.
    fetchCalls = 0;
    global.fetch = async () => {
        fetchCalls += 1;
        return {ok: false, status: 401, json: async () => ({detail: 'Session required'})};
    };
    const h2 = makeHarness();
    const r2 = await submitChildRequest({
        api, childId: 'child-1', form: h2.form, reasonInput: h2.reasonInput,
        submitButton: h2.submitButton, feedbackEl: h2.feedbackEl, reauthButton: h2.reauthButton,
        setStatus: h2.setStatus, refresh: async () => {},
    });
    assert.equal(fetchCalls, 1);
    assert.equal(r2.submitted, false);
    assert.equal(r2.staleSession, true);
    assert.equal(h2.reauthButton.hidden, false);
    assert.match(h2.feedbackEl.textContent, /401: Session required/);

    // 3. Network failure -> single attempt (never silently retry), warns delivery uncertain.
    fetchCalls = 0;
    global.fetch = async () => {
        fetchCalls += 1;
        throw new TypeError('Failed to fetch');
    };
    const h3 = makeHarness();
    const r3 = await submitChildRequest({
        api, childId: 'child-1', form: h3.form, reasonInput: h3.reasonInput,
        submitButton: h3.submitButton, feedbackEl: h3.feedbackEl, reauthButton: h3.reauthButton,
        setStatus: h3.setStatus, refresh: async () => {},
    });
    assert.equal(fetchCalls, 1);
    assert.equal(r3.submitted, false);
    assert.equal(r3.staleSession, false);
    assert.equal(h3.reauthButton.hidden, true);
    assert.equal(h3.getResetCount(), 0);
    assert.match(h3.feedbackEl.textContent, /Trạng thái gửi chưa xác định/);
    assert.match(h3.feedbackEl.textContent, /tránh trùng lặp/);

    // 4. 201 Created followed by refresh failure -> form cleared, explicitly tells child
    //    the request WAS saved so they do not resend a duplicate.
    fetchCalls = 0;
    global.fetch = async () => {
        fetchCalls += 1;
        return {ok: true, status: 201, json: async () => ({request_id: 'req-1', status: 'pending'})};
    };
    const h4 = makeHarness();
    const r4 = await submitChildRequest({
        api, childId: 'child-1', form: h4.form, reasonInput: h4.reasonInput,
        submitButton: h4.submitButton, feedbackEl: h4.feedbackEl, reauthButton: h4.reauthButton,
        setStatus: h4.setStatus, refresh: async () => { throw new Error('temporary read failure'); },
    });
    assert.equal(fetchCalls, 1);
    assert.equal(r4.submitted, true);
    assert.equal(r4.refreshed, false);
    assert.equal(h4.getResetCount(), 1);
    assert.equal(h4.reasonInput.value, '');
    assert.match(h4.feedbackEl.textContent, /ĐÃ được lưu/);
    assert.match(h4.feedbackEl.textContent, /tránh gửi trùng/);

    // 5. 201 Created + refresh success -> single POST, green confirmation, reauth hidden.
    fetchCalls = 0;
    const h5 = makeHarness();
    let refreshed5 = 0;
    const r5 = await submitChildRequest({
        api, childId: 'child-1', form: h5.form, reasonInput: h5.reasonInput,
        submitButton: h5.submitButton, feedbackEl: h5.feedbackEl, reauthButton: h5.reauthButton,
        setStatus: h5.setStatus, refresh: async () => { refreshed5 += 1; },
    });
    assert.equal(fetchCalls, 1);
    assert.equal(r5.submitted, true);
    assert.equal(r5.refreshed, true);
    assert.equal(refreshed5, 1);
    assert.equal(h5.feedbackEl.attributes['data-state'], 'success');
    assert.equal(h5.reauthButton.hidden, true);
    assert.equal(h5.submitButton.disabled, false);

    // 6. In-flight guard prevents duplicate submissions while button is disabled.
    fetchCalls = 0;
    const h6 = makeHarness();
    h6.submitButton.disabled = true;
    const r6 = await submitChildRequest({
        api, childId: 'child-1', form: h6.form, reasonInput: h6.reasonInput,
        submitButton: h6.submitButton, feedbackEl: h6.feedbackEl, reauthButton: h6.reauthButton,
        setStatus: h6.setStatus, refresh: async () => {},
    });
    assert.equal(fetchCalls, 0);
    assert.equal(r6.busy, true);
});

test('child dashboard extension connect probes bridge liveness, reconnects re-injected bridges, and gives explicit reload guidance when stale/missing', async () => {
    const {connectExtensionBridge} = await moduleAt('child-app/extension-connect.js');
    const makeEnv = onEvent => {
        const dataset = {mmtDashboard: 'child'};
        const statuses = [];
        const minted = [];
        const doc = {documentElement: {dataset}};
        const win = {dispatchEvent: evt => onEvent(evt, dataset)};
        const api = {call: async (p, body) => { minted.push({p, body}); return {extension_token: 'a'.repeat(43)}; }};
        return {dataset, statuses, minted, doc, win, api, setStatus: (text, state) => statuses.push({text, state})};
    };

    // 1. Stale invalidated content script (no live bridge) -> does NOT mint token, shows explicit reload instruction.
    const e1 = makeEnv((evt, ds) => { if (evt.type === 'mmt-web-ping') ds.mmtWebBridge = 'stale'; });
    const r1 = await connectExtensionBridge({...e1, pingTimeoutMs: 40, connectTimeoutMs: 60, pollIntervalMs: 10});
    assert.deepEqual(r1, {connected: false, reason: 'stale_bridge'});
    assert.equal(e1.minted.length, 0);
    assert.equal(e1.statuses.at(-1).state, 'error');
    assert.match(e1.statuses.at(-1).text, /tải lại trang/i);

    // 2. Missing bridge (extension disabled/uninstalled) -> does NOT mint token, shows explicit enable + reload instruction.
    const e2 = makeEnv(() => {});
    const r2 = await connectExtensionBridge({...e2, pingTimeoutMs: 40, connectTimeoutMs: 60, pollIntervalMs: 10});
    assert.deepEqual(r2, {connected: false, reason: 'no_bridge'});
    assert.equal(e2.minted.length, 0);
    assert.match(e2.statuses.at(-1).text, /tải lại trang/i);

    // 3. Old stale world writes 'stale' first, newly re-injected live world writes 'ready' 15ms later -> reconnects!
    const e3 = makeEnv((evt, ds) => {
        if (evt.type === 'mmt-web-ping') {
            ds.mmtWebBridge = 'stale';
            setTimeout(() => { ds.mmtWebBridge = 'ready'; }, 15);
        }
        if (evt.type === 'mmt-web-connect') {
            setTimeout(() => { ds.mmtWebTracking = 'connected'; }, 15);
        }
    });
    const r3 = await connectExtensionBridge({...e3, pingTimeoutMs: 500, connectTimeoutMs: 500, pollIntervalMs: 10});
    assert.deepEqual(r3, {connected: true, reason: 'connected'});
    assert.equal(e3.minted.length, 1);
    assert.equal(e3.statuses.at(-1).state, 'success');

    // 4. Live bridge responds, but worker rejects origin/token check -> explicit rejection error, never silent success.
    const e4 = makeEnv((evt, ds) => {
        if (evt.type === 'mmt-web-ping') ds.mmtWebBridge = 'ready';
        if (evt.type === 'mmt-web-connect') ds.mmtWebTracking = 'rejected';
    });
    const r4 = await connectExtensionBridge({...e4, pingTimeoutMs: 150, connectTimeoutMs: 250, pollIntervalMs: 10});
    assert.deepEqual(r4, {connected: false, reason: 'rejected'});
    assert.equal(e4.statuses.at(-1).state, 'error');
    assert.match(e4.statuses.at(-1).text, /từ chối kết nối/i);
});
test('guided onboarding checklist, command error formatting, and schedule presets work cleanly', async () => {
    const elements = dom();
    const {computeOnboardingSteps, renderOnboardingGuide, formatCommandState} = await moduleAt('parent-app/onboarding-guide.js');
    const {PolicyEditor, schedulePresetBit} = await moduleAt('parent-app/policy-editor.js');

    assert.equal(formatCommandState({status: 'applied', error_code: null}), 'applied');
    assert.equal(formatCommandState({status: 'failed', error_code: 'untrusted_command_time'}), 'failed (untrusted_command_time)');

    const holder = new Element('section');
    const step1 = renderOnboardingGuide(holder, {childrenCount: 0, devices: [], selectedDevice: null, policyPublished: false});
    assert.equal(step1.complete, false);
    assert.equal(step1.nextIndex, 0);
    assert.match(holder.textContent, /Hoàn tất thiết lập ban đầu/);

    const step3 = computeOnboardingSteps({childrenCount: 1, devices: [{id: 'd1', last_seen: 1700000100}], selectedDevice: {id: 'd1', last_seen: 1700000100}, policyPublished: false});
    assert.equal(step3.nextIndex, 2);

    const complete = renderOnboardingGuide(holder, {childrenCount: 1, devices: [{id: 'd1', last_seen: 1700000100, has_pin: true}], selectedDevice: {id: 'd1', last_seen: 1700000100, has_pin: true}, policyPublished: true});
    assert.equal(complete.complete, true);
    assert.match(holder.textContent, /Thiết lập ban đầu đã hoàn tất/);

    // Verify schedule presets (Mon 07:00 = index 14 allowed; Mon 06:30 = index 13 blocked; Sat 07:30 = 5*48+15 blocked in school preset).
    assert.equal(schedulePresetBit('school', 13), false);
    assert.equal(schedulePresetBit('school', 14), true);
    assert.equal(schedulePresetBit('school', 5 * 48 + 15), false);
    assert.equal(schedulePresetBit('school', 5 * 48 + 16), true);

    const form = {elements: Object.fromEntries(['weekday', 'weekend', 'key_id', 'schools'].map(name => [name, {value: ''}]))};
    const editor = new PolicyEditor(form);
    const categories = ['education', 'entertainment', 'social', 'games', 'age_inappropriate', 'unclassified'];
    editor.load({
        published: true,
        policy: {
            policy_id: 'old', parent_id: 'parent', child_id: 'child', device_id: 'device', policy_version: 1,
            key_id: 'sign-v1', timezone: 'Asia/Ho_Chi_Minh', daily_quotas: {weekday_seconds: 1800, weekend_seconds: 3600},
            weekly_schedule: '0'.repeat(336), app_rules: [], domain_rules: [],
            category_rules: categories.map(category => ({category, action: 'allow', daily_limit_seconds: null})),
            nt6_allowlist: {school_portals: ['moet.gov.vn']}, safesearch: [],
        },
    });
    assert.equal(editor.dirty, false);
    editor.applySchedulePreset('daytime');
    assert.equal(editor.dirty, true);
    assert.equal(elements.get('#policy-dirty').hidden, false);
    assert.equal(editor.slots[13].checked, false);
    assert.equal(editor.slots[14].checked, true);
    assert.equal(editor.slots[41].checked, true);
    assert.equal(editor.slots[42].checked, false);

    const {transparencySignature} = await moduleAt('backend/app/assets/v1-reports.js');
    const baseData = {
        report: {timezone: 'Asia/Ho_Chi_Minh', blocked_attempts: 2, daily: [{day: '2026-12-19', overall_seconds: 120, app_seconds: 60, domain_seconds: 60, blocked_apps: 1, blocked_domains: 1}]},
        audit: [{id: 'a1'}],
        requests: [{request_id: 'r1', status: 'pending', decided_at: null}],
    };
    const sig1 = transparencySignature(baseData);
    assert.equal(sig1, transparencySignature(structuredClone(baseData)));
    const updated = structuredClone(baseData);
    updated.report.daily[0].overall_seconds = 180;
    assert.notEqual(sig1, transparencySignature(updated));
});
test('policy editor round-trips optional desktop app groups and group budgets', async () => {
    const elements = dom();
    const {PolicyEditor} = await moduleAt('parent-app/policy-editor.js');
    const form = {elements: Object.fromEntries(['weekday', 'weekend', 'key_id', 'schools'].map(name => [name, {value: ''}]))};
    const editor = new PolicyEditor(form);
    const categories = ['education', 'entertainment', 'social', 'games', 'age_inappropriate', 'unclassified'];
    editor.load({
        published: true,
        policy: {
            policy_id: 'old', parent_id: 'parent', child_id: 'child', device_id: 'device', policy_version: 2,
            key_id: 'sign-v1', timezone: 'Asia/Ho_Chi_Minh', daily_quotas: {weekday_seconds: 5400, weekend_seconds: 7200},
            weekly_schedule: '1'.repeat(336),
            app_rules: [
                {process_name: 'study.exe', sha256: '1'.repeat(64), action: 'allow', daily_limit_seconds: null, group: 'study'},
                {process_name: 'game.exe', sha256: '2'.repeat(64), action: 'allow', daily_limit_seconds: null, group: 'games'},
                {process_name: 'plain.exe', sha256: '3'.repeat(64), action: 'block', daily_limit_seconds: null},
            ],
            app_group_rules: [
                {group: 'study', daily_limit_seconds: null},
                {group: 'games', daily_limit_seconds: 2700},
            ],
            domain_rules: [],
            category_rules: categories.map(category => ({category, action: 'allow', daily_limit_seconds: null})),
            nt6_allowlist: {school_portals: ['moet.gov.vn'], hotline_domain: 'tongdai111.vn', os_emergency: true},
            safesearch: [],
        },
    });
    const out = editor.value();
    assert.equal(out.app_rules[0].group, 'study');
    assert.equal(out.app_rules[1].group, 'games');
    assert.equal(out.app_rules[2].group, null);
    assert.deepEqual(out.app_group_rules, [
        {group: 'study', daily_limit_seconds: null},
        {group: 'games', daily_limit_seconds: 2700},
    ]);
    assert.ok(elements.get('#app-group-rules').childNodes.length);
});

test('Step 8 UX helpers classify device connection state, command badges, onboarding collapse, and readable audit summaries', async () => {
    dom();
    const {deviceConnectionState, formatDeviceLabel} = await moduleAt('parent-app/device-status.js');
    const {renderCommandBadge, renderOnboardingGuide} = await moduleAt('parent-app/onboarding-guide.js');
    const {summarizeAuditChange} = await moduleAt('backend/app/assets/v1-reports.js');

    assert.equal(deviceConnectionState(null, 1000).state, 'none');
    assert.equal(deviceConnectionState({id: '11111111-1111-4111-8111-111111111111', last_seen: null}, 1000).state, 'pending');
    assert.equal(deviceConnectionState({id: '11111111-1111-4111-8111-111111111111', last_seen: 950}, 1000).state, 'online');
    assert.equal(deviceConnectionState({id: '11111111-1111-4111-8111-111111111111', last_seen: 500}, 1000).state, 'offline');
    const label = formatDeviceLabel({id: '11111111-1111-4111-8111-111111111111', last_seen: 980}, 1000);
    assert.match(label, /Trực tuyến/);
    assert.match(label, /Máy tính Windows/);
    assert.equal(label.includes('11111111-1111-4111-8111-111111111111'), false);

    const pendingBadge = renderCommandBadge({status: 'pending'});
    assert.match(pendingBadge.textContent, /Đang chờ máy con/);
    assert.match(pendingBadge.attributes.class, /badge-pending/);
    const appliedBadge = renderCommandBadge({status: 'applied'});
    assert.match(appliedBadge.textContent, /Đã áp dụng/);
    const failedBadge = renderCommandBadge({status: 'failed', error_code: 'tray_unavailable'});
    assert.match(failedBadge.textContent, /Thất bại/);
    assert.match(failedBadge.textContent, /Biểu tượng ứng dụng/);

    const container = new Element('div');
    renderOnboardingGuide(container, {
        childrenCount: 1,
        devices: [{id: 'd1', last_seen: 980, has_pin: true}],
        selectedDevice: {id: 'd1', last_seen: 980, has_pin: true},
        policyPublished: true,
    });
    assert.equal(container.childNodes[0].tag, 'details');

    const polSummary = summarizeAuditChange({
        action: 'policy_changed',
        before: {policy: {policy_version: 2}},
        after: {policy: {policy_version: 3, daily_quotas: {weekday_seconds: 5400, weekend_seconds: 7200}}},
    });
    assert.match(polSummary, /v2 → v3/);
    assert.match(polSummary, /90 phút/);
    assert.equal(polSummary.includes('{'), false);
    assert.match(summarizeAuditChange({action: 'override_granted', after: {grant_seconds: 900}}), /\+15 phút/);
});

test('local QR SVG renderer generates valid ISO finder/timing/dark-module matrix with zero external assets', async () => {
    dom();
    const {generateQrMatrix, renderQrSvg} = await moduleAt('backend/app/assets/qr-svg.js');

    const url = 'https://192.168.1.10:8008/kids';
    const result = generateQrMatrix(url);
    assert.equal(result.version, 3);
    assert.equal(result.size, 29);
    const m = result.matrix;
    // Top-left 7x7 finder outer border + 3x3 center dark.
    assert.equal(m[0][0], 1);
    assert.equal(m[3][3], 1);
    assert.equal(m[1][1], 0);
    // Dark module at (size - 8, 8).
    assert.equal(m[result.size - 8][8], 1);
    // Timing pattern alternating on row 6.
    assert.equal(m[6][8], 1);
    assert.equal(m[6][9], 0);
    assert.equal(m[6][10], 1);

    const svg = renderQrSvg(url, {label: 'LAN setup QR'});
    assert.equal(svg.tag, 'svg');
    assert.equal(svg.attributes.viewBox, '0 0 37 37');
    assert.equal(svg.attributes.role, 'img');
    assert.equal(svg.childNodes.length, 2);
    assert.equal(svg.childNodes[1].tag, 'path');
    assert.ok(svg.childNodes[1].attributes.d.length > 100);
});

test('dedicated 2-Step Binding view renders LAN QR, out-of-band hashes, 10-minute code, and transitions on bind', async () => {
    dom();
    const {
        formatPairingCode,
        formatCountdown,
        detectBindingCompletion,
        BindingViewController,
    } = await moduleAt('parent-app/binding-wizard.js');

    assert.equal(formatPairingCode('ab3k9m2q'), 'AB3K 9M2Q');
    assert.equal(formatCountdown(599), '09:59');
    assert.equal(formatCountdown(0), '00:00');
    assert.equal(detectBindingCompletion({mode: 'new', baselineIds: ['d1'], devices: [{id: 'd1'}]}).bound, false);
    assert.equal(detectBindingCompletion({mode: 'new', baselineIds: ['d1'], devices: [{id: 'd1'}, {id: 'd2'}]}).device.id, 'd2');
    assert.equal(
        detectBindingCompletion({mode: 'repair', repairDeviceId: 'd1', repairBaselineSeen: 100, devices: [{id: 'd1', last_seen: 100}]}).bound,
        false,
    );
    assert.equal(
        detectBindingCompletion({mode: 'repair', repairDeviceId: 'd1', repairBaselineSeen: 100, devices: [{id: 'd1', last_seen: 120}]}).bound,
        true,
    );

    const container = new Element('section');
    const calls = [];
    let closed = 0;
    let openedPolicy = null;
    const api = {
        call: async (route, body) => {
            calls.push({route, body});
            if (route === 'server/binding-info') {
                return {
                    kids_url: 'https://192.168.1.50:8008/kids',
                    server_api_url: 'https://192.168.1.50:8008/api/v1',
                    trust_configured: true,
                    certificate_fingerprint: 'AA:BB:CC:DD',
                    installer_available: true,
                    installer_filename: 'OGK-Agent-Windows.zip',
                    installer_size_bytes: 5 * 1024 * 1024,
                    installer_sha256: 'e'.repeat(64),
                };
            }
            if (route === 'children/child-1/pairing') {
                return {code: 'ABCD2345', expires_in: 600};
            }
            throw new Error(`Unexpected route: ${route}`);
        },
    };

    const controller = new BindingViewController(container, {
        api,
        onClose: () => { closed++; controller.close(); },
        onCheckStatus: async () => [{id: 'new-dev-1234', last_seen: null}],
        onOpenPolicy: id => { openedPolicy = id; },
        onMessage: () => {},
    });

    await controller.open({childId: 'child-1', childName: 'Bé Minh', mode: 'new', baselineIds: []});
    assert.ok(calls.some(c => c.route === 'server/binding-info'));
    assert.ok(calls.some(c => c.route === 'children/child-1/pairing'));
    assert.match(container.textContent, /https:\/\/192\.168\.1\.50:8008\/kids/);
    assert.match(container.textContent, /AA:BB:CC:DD/);
    assert.match(container.textContent, /e{64}/);
    assert.match(container.textContent, /ABCD 2345/);
    assert.match(container.textContent, /Mã dùng một lần/);

    const allNodes = rootEl => [rootEl, ...rootEl.childNodes.flatMap(n => n instanceof Element ? allNodes(n) : [])];
    assert.ok(allNodes(container).some(el => el.tag === 'svg'));

    // Trigger "Check binding status" and confirm transition to bound state.
    const checkBtn = allNodes(container).find(el => el.attributes.id === 'binding-check-status');
    assert.ok(checkBtn);
    await checkBtn.onclick();
    assert.match(container.textContent, /Đã kết nối thành công/);
    assert.match(container.textContent, /Bé Minh/);

    const backBtn = allNodes(container).find(el => el.attributes.id === 'binding-back');
    assert.ok(backBtn);
    backBtn.onclick();
    assert.equal(closed, 1);
    assert.equal(controller.active, false);
    assert.equal(openedPolicy, null);
});

test('child companion views render calm schedule summaries, hero ring, safe requests, and NT6 rules without admin clutter', async () => {
    dom();
    const {
        summarizeWeeklySchedule,
        renderHomeHero,
        renderTodayScheduleCard,
        renderMyUsage,
        renderMyRequestsHistory,
        renderMyRules,
    } = await moduleAt('child-app/child-views.js');

    const weekday = '0'.repeat(14) + '1'.repeat(28) + '0'.repeat(6); // 07:00 - 21:00
    const weekend = '0'.repeat(16) + '1'.repeat(27) + '0'.repeat(5); // 08:00 - 21:30
    const schedule = weekday.repeat(5) + weekend.repeat(2);
    const grouped = summarizeWeeklySchedule(schedule);
    assert.deepEqual(grouped, [
        {label: 'Thứ 2 – Thứ 6', hours: '07:00 – 21:00'},
        {label: 'Thứ 7 – Chủ nhật', hours: '08:00 – 21:30'},
    ]);

    const policy = {
        policy_version: 2,
        timezone: 'Asia/Ho_Chi_Minh',
        daily_quotas: {weekday_seconds: 5400, weekend_seconds: 7200},
        weekly_schedule: schedule,
        nt6_allowlist: {school_portals: ['moet.gov.vn'], hotline_domain: 'tongdai111.vn'},
        app_group_rules: [{group: 'games', daily_limit_seconds: 2700}],
        category_rules: [{category: 'education', action: 'allow', daily_limit_seconds: null}, {category: 'games', action: 'ask', daily_limit_seconds: 1800}],
        app_rules: [{process_name: 'game.exe', action: 'block'}],
        domain_rules: [{domain: 'khanacademy.org', action: 'allow'}],
    };
    const report = {
        timezone: 'Asia/Ho_Chi_Minh',
        today_quota: {
            remaining_seconds: 3600,
            used_seconds: 1800,
            effective_limit_seconds: 5400,
            base_limit_seconds: 4500,
            grant_seconds: 900,
            weekly_schedule: schedule,
            policy_version: 2,
        },
        daily: [{day: '2026-12-23', overall_seconds: 1800}],
        weekly: [{week_start: '2026-12-21', overall_seconds: 1800}],
        top_apps: [{subject: 'study.exe', duration_sec: 1200}],
        top_domains: [{subject: 'khanacademy.org', duration_sec: 600}],
    };
    const hostile = '<img src=x onerror=alert(1)>';
    const requests = [{request_id: 'r1', status: 'approved', reason: hostile, feedback: 'Đồng ý thêm 15 phút', created_at: '2026-12-23T10:00:00Z'}];
    const audit = [{ts: '2026-12-23T09:00:00Z', actor: {role: 'parent'}, action: 'override_granted', after: {grant_seconds: 900}}];

    const hero = new Element('section');
    renderHomeHero(hero, {report, devices: [{id: 'd1', last_seen: Date.now() / 1000}], policy});
    assert.match(hero.textContent, /Thời gian còn lại/);
    assert.match(hero.textContent, /1 giờ/);
    assert.match(hero.textContent, /\+15 phút tặng thêm/);

    const schedEl = new Element('section');
    renderTodayScheduleCard(schedEl, {report, policy});
    assert.match(schedEl.textContent, /Khung giờ được phép:/);

    const usageEl = new Element('div');
    renderMyUsage(usageEl, report);
    assert.match(usageEl.textContent, /Study/);
    assert.match(usageEl.textContent, /khanacademy\.org/);

    const reqEl = new Element('div');
    renderMyRequestsHistory(reqEl, requests);
    assert.match(reqEl.textContent, /Bố mẹ đã đồng ý/);
    assert.match(reqEl.textContent, /Đồng ý thêm 15 phút/);
    assert.ok(reqEl.textContent.includes(hostile));

    const rulesEl = new Element('div');
    renderMyRules(rulesEl, {policyEnvelope: {published: true, policy}, audit});
    assert.match(rulesEl.textContent, /moet\.gov\.vn/);
    assert.match(rulesEl.textContent, /tongdai111\.vn/);
    assert.match(rulesEl.textContent, /Thứ 2 – Thứ 6/);
    assert.match(rulesEl.textContent, /\+15 phút/);

    const allNodes = el => [el, ...el.childNodes.flatMap(n => n instanceof Element ? allNodes(n) : [])];
    assert.ok(!allNodes(reqEl).some(n => n.tag === 'img'));
    assert.ok(!allNodes(rulesEl).some(n => n.tag === 'pre'));
});

test('mobile weekly schedule interval editor preserves 7x48 30-min resolution, multi-interval days, and day copying', async () => {
    dom();
    const {PolicyEditor, bitsToIntervals, intervalsToBits} = await moduleAt('parent-app/policy-editor.js');

    // Multiple intervals in one day at 30-min resolution: 07:00-11:30 (14..23) and 14:30-21:00 (29..42).
    const bits = intervalsToBits([{start: 14, end: 23}, {start: 29, end: 42}]);
    assert.equal(bits.length, 48);
    assert.deepEqual(bitsToIntervals(bits), [{start: 14, end: 23}, {start: 29, end: 42}]);

    const form = {elements: Object.fromEntries(['weekday', 'weekend', 'key_id', 'schools'].map(name => [name, {value: ''}]))};
    const editor = new PolicyEditor(form);
    const categories = ['education', 'entertainment', 'social', 'games', 'age_inappropriate', 'unclassified'];
    editor.load({
        published: true,
        policy: {
            policy_id: 'p1', parent_id: 'parent', child_id: 'child', device_id: 'device', policy_version: 2,
            key_id: 'sign-v1', timezone: 'Asia/Ho_Chi_Minh',
            daily_quotas: {weekday_seconds: 180, weekend_seconds: 3600},
            weekly_schedule: '0'.repeat(336),
            app_rules: [], app_group_rules: [], domain_rules: [],
            category_rules: categories.map(category => ({category, action: 'allow', daily_limit_seconds: null})),
            nt6_allowlist: {school_portals: ['moet.gov.vn'], hotline_domain: 'tongdai111.vn', os_emergency: true},
            safesearch: [
                {provider: 'google', query_domains: ['google.com'], cname: 'forcesafesearch.google.com'},
                {provider: 'bing', query_domains: ['bing.com'], cname: 'strict.bing.com'},
            ],
        },
    });
    // Edit Monday via interval API -> updates underlying 336 slots & marks dirty.
    editor.setDayIntervals(0, [{start: 14, end: 23}, {start: 29, end: 42}]);
    assert.equal(editor.dirty, true);
    // Copy Monday to Tuesday..Friday (indices 1..4).
    editor.copyDaySchedule(0, [1, 2, 3, 4]);
    const out = editor.value();
    assert.equal(out.weekly_schedule.length, 336);
    assert.equal(out.weekly_schedule.slice(0, 48), bits);
    assert.equal(out.weekly_schedule.slice(4 * 48, 5 * 48), bits);
    assert.equal(out.weekly_schedule.slice(5 * 48, 6 * 48), '0'.repeat(48));
    // Verify 3-minute weekday quota survives round-trip cleanly.
    assert.equal(out.daily_quotas.weekday_seconds, 180);
});

test('parent redesigned views render accurate DNS vs duration labels, request effect previews, device separation, and safe audit diffs', async () => {
    dom();
    const {
        classifyRequestKind,
        requestEffectPreview,
        policySyncSummary,
        renderActivityReports,
        renderDevicesList,
        renderAuditHistory,
    } = await moduleAt('parent-app/parent-views.js');

    assert.equal(classifyRequestKind('Xin thêm giờ làm bài tập').kind, 'time');
    assert.equal(classifyRequestKind('Con nghĩ trang này bị chặn nhầm: chess.com').kind, 'appeal');
    assert.match(requestEffectPreview('add_15m').text, /15 phút/);
    assert.match(requestEffectPreview('allow_domain', {domain: 'chess.com'}).text, /chess\.com/);
    assert.equal(requestEffectPreview('deny').tone, 'danger');

    const syncPending = policySyncSummary(
        {id: 'd1', last_seen: 1000},
        {published: true, policy: {policy_version: 3, issued_at: new Date(2000 * 1000).toISOString()}},
    );
    assert.equal(syncPending.state, 'pending_sync');
    const syncDone = policySyncSummary(
        {id: 'd1', last_seen: 3000},
        {published: true, policy: {policy_version: 3, issued_at: new Date(2000 * 1000).toISOString()}},
    );
    assert.equal(syncDone.state, 'synced');

    const repContainer = new Element('div');
    const sampleReport = {
        timezone: 'Asia/Ho_Chi_Minh', start: '2026-12-18', days: 7, blocked_attempts: 3,
        daily: [{day: '2026-12-23', overall_seconds: 1800, app_seconds: 1200, domain_seconds: 600, blocked_apps: 1, blocked_domains: 2}],
        weekly: [{week_start: '2026-12-21', overall_seconds: 1800}],
        top_apps: [{subject: 'study.exe', duration_sec: 1200}],
        top_domains: [{subject: 'khanacademy.org', duration_sec: 600}],
        domain_queries_top: [{subject: 'cdn.example', count: 14}],
        blocked_apps_top: [{subject: 'game.exe', count: 1}],
        blocked_domains_top: [{subject: 'blocked.example', count: 2}],
        category_seconds: {education: 600},
    };
    renderActivityReports(repContainer, {report: sampleReport, requests: [], subtab: 'domains'});
    assert.match(repContainer.textContent, /không đồng nghĩa lượt truy cập chủ động/);
    assert.match(repContainer.textContent, /cdn\.example/);
    renderActivityReports(repContainer, {report: sampleReport, requests: [], subtab: 'blocked'});
    assert.match(repContainer.textContent, /game\.exe/);
    assert.match(repContainer.textContent, /blocked\.example/);

    const devContainer = new Element('div');
    renderDevicesList(devContainer, {
        devices: [{id: '11111111-1111-4111-8111-111111111111', last_seen: Math.floor(Date.now() / 1000) - 10, latest_policy_version: 3, manual_lock_state: 'locked', has_pin: true, pending_commands_count: 1}],
        selectedDeviceId: '11111111-1111-4111-8111-111111111111',
        childName: 'Bé Minh',
    });
    assert.match(devContainer.textContent, /Trực tuyến/);
    assert.match(devContainer.textContent, /Đang khóa thủ công/);
    assert.match(devContainer.textContent, /Đã thiết lập/);

    const auditContainer = new Element('div');
    const hostile = '<img src=x onerror=alert(1)>';
    renderAuditHistory(auditContainer, [{
        ts: '2026-12-23T10:00:00Z',
        actor: {role: 'parent', principal_id: 'parent-1'},
        source_ip: '192.168.1.20',
        action: 'policy_changed',
        before: {policy: {policy_version: 1, daily_quotas: {weekday_seconds: 5400, weekend_seconds: 7200}}},
        after: {policy: {policy_version: 2, daily_quotas: {weekday_seconds: 180, weekend_seconds: 7200}}},
    }], {childName: hostile});
    assert.match(auditContainer.textContent, /192\.168\.1\.20/);
    assert.match(auditContainer.textContent, /90 phút/);
    assert.match(auditContainer.textContent, /3 phút/);
    assert.ok(auditContainer.textContent.includes(hostile));
    const allNodes = el => [el, ...el.childNodes.flatMap(n => n instanceof Element ? allNodes(n) : [])];
    assert.ok(!allNodes(auditContainer).some(n => n.tag === 'img'));
    assert.ok(!allNodes(auditContainer).some(n => n.tag === 'pre'), 'Audit history must not render raw JSON <pre> blocks');
});

test('UX refinement guarantees: no academic jargon in HTML, honest missing telemetry, visual weekly grid, and structured PIN audit', async () => {
    const elements = dom();
    for (const rel of ['parent-app/index.html', 'parent-app/v1-auth.html', 'child-app/index.html', 'child-app/v1.html']) {
        const html = await fs.readFile(path.join(root, rel), 'utf8');
        for (const forbidden of [/\bNT[1-6]\b/, /3p \(Kiểm thử\)/, /Ed25519/, /AES-GCM/, /DPAPI/, /\bACL\b/, /Public Suffix List/, /WebSocket/, /Nhịp tim/i, /\(UUID\)/]) {
            assert.equal(forbidden.test(html), false, `${rel} still contains academic/technical term matching ${forbidden}`);
        }
    }

    const {renderOverview, renderAuditHistory, hasReportTelemetry} = await moduleAt('parent-app/parent-views.js');
    const noTelReport = {
        timezone: 'Asia/Ho_Chi_Minh', start: '2026-12-18', days: 7, has_telemetry: false,
        blocked_attempts: 0, daily: [{day: '2026-12-24', overall_seconds: 0, app_seconds: 0, domain_seconds: 0, blocked_apps: 0, blocked_domains: 0, has_telemetry: false}],
        weekly: [{week_start: '2026-12-21', overall_seconds: 0, has_telemetry: false}],
        top_apps: [], top_domains: [], category_seconds: {},
        today_quota: {effective_limit_seconds: 5400, base_limit_seconds: 5400, grant_seconds: 0, used_seconds: 0, remaining_seconds: 5400, policy_version: 1, has_telemetry: false},
    };
    assert.equal(hasReportTelemetry(noTelReport, [{id: 'd1', last_seen: null}], {id: 'd1', last_seen: null}), false);
    const kpiBox = new Element('div');
    const chartBox = new Element('section');
    renderOverview({
        quotaCardsEl: kpiBox, chartCardEl: chartBox,
        childrenCount: 1, childName: 'Bé Minh',
        devices: [{id: 'd1', last_seen: null}],
        selectedDevice: {id: 'd1', last_seen: null},
        policyEnvelope: {published: true, policy: {policy_version: 1, issued_at: new Date().toISOString()}},
        report: noTelReport, requests: [],
    });
    assert.match(kpiBox.textContent, /Chưa có dữ liệu/);
    assert.equal(/(?:^|[^\d])0 phút/.test(kpiBox.textContent), false);
    assert.match(chartBox.textContent, /Chưa có dữ liệu hoạt động/);

    const pinAuditEl = new Element('div');
    renderAuditHistory(pinAuditEl, [{
        ts: '2026-12-24T07:30:00Z',
        actor: {role: 'parent', principal_id: 'p1'},
        source_ip: '127.0.0.1',
        action: 'credentials_reset',
        before: null,
        after: {policy: null, role: null, device_id: 'd1', enabled: true, grant_seconds: null},
    }], {childName: 'Bé Minh', devices: [{id: 'd1', last_seen: null}]});
    assert.match(pinAuditEl.textContent, /mã PIN/i);
    assert.equal(pinAuditEl.textContent.includes('"policy": null'), false);
    assert.equal(pinAuditEl.textContent.includes('grant_seconds'), false);

    // Visual weekly schedule renders 336 gridcell buttons (not checkbox table)
    const {PolicyEditor} = await moduleAt('parent-app/policy-editor.js');
    const form = {elements: Object.fromEntries(['weekday', 'weekend', 'key_id', 'schools'].map(name => [name, {value: ''}]))};
    const editor = new PolicyEditor(form);
    const cats = ['education', 'entertainment', 'social', 'games', 'age_inappropriate', 'unclassified'];
    editor.load({
        published: true,
        policy: {
            policy_id: 'p1', parent_id: 'p', child_id: 'c', device_id: 'd1', policy_version: 1,
            key_id: 'k1', timezone: 'Asia/Ho_Chi_Minh',
            daily_quotas: {weekday_seconds: 180, weekend_seconds: 3600},
            weekly_schedule: '1'.repeat(336), app_rules: [], app_group_rules: [], domain_rules: [],
            category_rules: cats.map(category => ({category, action: 'allow', daily_limit_seconds: null})),
            nt6_allowlist: {school_portals: ['moet.gov.vn'], hotline_domain: 'tongdai111.vn', os_emergency: true},
            safesearch: [],
        },
    });
    const schedRoot = elements.get('#schedule');
    const allSched = el => [el, ...el.childNodes.flatMap(n => n instanceof Element ? allSched(n) : [])];
    const gridCells = allSched(schedRoot).filter(n => n.attributes?.role === 'gridcell');
    assert.equal(gridCells.length, 336);
    assert.equal(allSched(schedRoot).some(n => n.tag === 'input'), false);
});

test('F-P1-13 & F-P1-15: child missing-telemetry hero, preserved details menus, report bounds, policy validation, 422 array errors, and expired logout', async () => {
    const elements = dom();
    const {renderHomeHero} = await moduleAt('child-app/child-views.js');
    const {renderDevicesList} = await moduleAt('parent-app/parent-views.js');
    const {reportStartBounds} = await moduleAt('backend/app/assets/v1-reports.js');
    const {PolicyEditor} = await moduleAt('parent-app/policy-editor.js');
    const {API, formatAPIError} = await moduleAt('backend/app/assets/v1-api.js');

    // 1. F-P1-13: Child hero with missing telemetry shows "Chưa có dữ liệu" (never full budget) and neutral empty ring.
    const hero = new Element('div');
    renderHomeHero(hero, {
        report: {
            timezone: 'Asia/Ho_Chi_Minh', has_telemetry: false,
            daily: [{day: '2026-12-24', overall_seconds: 0, has_telemetry: false}],
            today_quota: {
                effective_limit_seconds: 5400, base_limit_seconds: 5400, grant_seconds: 0,
                used_seconds: 0, remaining_seconds: 5400, policy_version: 1,
                weekly_schedule: '1'.repeat(336), has_telemetry: false,
            },
        },
        devices: [{id: 'd1', last_seen: null}],
        policy: {timezone: 'Asia/Ho_Chi_Minh', weekly_schedule: '1'.repeat(336)},
    });
    const walk = el => [el, ...el.childNodes.flatMap(n => n instanceof Element ? walk(n) : [])];
    const heroNodes = walk(hero);
    const ringValue = heroNodes.find(n => n.attributes?.class === 'child-ring-value');
    assert.equal(ringValue?.textContent, 'Chưa có dữ liệu');
    const ringFill = heroNodes.find(n => n.attributes?.class === 'child-ring-fill');
    assert.equal(ringFill?.attributes['stroke-dashoffset'], ringFill?.attributes['stroke-dasharray']);

    // 2. F-P1-15(1): renderDevicesList preserves open <details> menus across re-renders.
    const devBox = new Element('div');
    const devs = [{
        id: 'dev-1', last_seen: Date.now() / 1000, latest_policy_version: 1,
        latest_policy_issued_at: new Date().toISOString(), pending_commands_count: 0,
        manual_lock_state: 'normal', has_pin: true,
    }];
    const opts = {
        devices: devs, selectedDeviceId: 'dev-1', childName: 'Bé Minh',
        onSelectDevice: () => {}, onCopyChildLink: () => {},
        onRepairDevice: () => {}, onRevokeDevice: () => {},
    };
    renderDevicesList(devBox, opts);
    const firstMenu = walk(devBox).find(n => n.tag === 'details' && n.attributes?.class?.includes('device-action-menu'));
    assert.ok(firstMenu);
    firstMenu.setAttribute('open', '');
    renderDevicesList(devBox, opts);
    const reMenu = walk(devBox).find(n => n.tag === 'details' && n.attributes?.class?.includes('device-action-menu'));
    assert.equal(reMenu.attributes.open, '', 'Open <details> action menu must survive device-list re-render');

    // 3. F-P1-15(2): reportStartBounds clamps min/max properly for 1, 7, and 90-day windows.
    assert.deepEqual(reportStartBounds(7, '2026-12-24'), {min: '2026-09-26', max: '2026-12-18'});
    assert.deepEqual(reportStartBounds(90, '2026-12-24'), {min: '2026-09-26', max: '2026-09-26'});
    assert.deepEqual(reportStartBounds(1, '2026-12-24'), {min: '2026-09-26', max: '2026-12-24'});

    // 4. F-P1-15(3): PolicyEditor.validateBeforePublish catches missing .exe, duplicate domains, duplicate app groups, and bad school portals.
    const form = {elements: Object.fromEntries(['weekday', 'weekend', 'key_id', 'schools'].map(name => [name, {value: ''}]))};
    const editor = new PolicyEditor(form);
    const cats = ['education', 'entertainment', 'social', 'games', 'age_inappropriate', 'unclassified'];
    const basePolicy = () => ({
        published: true,
        policy: {
            policy_id: 'p1', parent_id: 'p', child_id: 'c', device_id: 'd1', policy_version: 1,
            key_id: 'k1', timezone: 'Asia/Ho_Chi_Minh',
            daily_quotas: {weekday_seconds: 5400, weekend_seconds: 7200},
            weekly_schedule: '1'.repeat(336), app_rules: [], app_group_rules: [], domain_rules: [],
            category_rules: cats.map(category => ({category, action: 'allow', daily_limit_seconds: null})),
            nt6_allowlist: {school_portals: ['MOET.GOV.VN'], hotline_domain: 'tongdai111.vn', os_emergency: true},
            safesearch: [],
        },
    });
    // Missing .exe suffix
    const badApp = basePolicy();
    badApp.policy.app_rules = [{process_name: 'minecraft', sha256: 'a'.repeat(64), action: 'block', daily_limit_seconds: null, group: null}];
    editor.load(badApp);
    assert.equal(editor.validateBeforePublish().ok, false);

    // Duplicate app groups
    const dupGroup = basePolicy();
    dupGroup.policy.app_group_rules = [
        {group: 'games', daily_limit_seconds: 1800},
        {group: 'games', daily_limit_seconds: 3600},
    ];
    editor.load(dupGroup);
    assert.equal(editor.validateBeforePublish().ok, false);

    // Duplicate domains
    const dupDomain = basePolicy();
    dupDomain.policy.domain_rules = [
        {domain: 'game.example', category: 'games', action: 'block', include_subdomains: true, daily_limit_seconds: null},
        {domain: 'GAME.EXAMPLE', category: 'games', action: 'allow', include_subdomains: true, daily_limit_seconds: null},
    ];
    editor.load(dupDomain);
    assert.equal(editor.validateBeforePublish().ok, false);

    // Valid uppercase school portal normalized to lowercase by value()
    const okPol = basePolicy();
    editor.load(okPol);
    assert.equal(editor.validateBeforePublish().ok, true);
    assert.deepEqual(editor.value().nt6_allowlist.school_portals, ['moet.gov.vn']);

    // FastAPI 422 array detail formatted into actionable message
    const formatted422 = formatAPIError(422, [
        {loc: ['body', 'app_rules', 0, 'process_name'], msg: 'String should match pattern', type: 'string_pattern_mismatch'},
    ]);
    assert.match(formatted422.message, /app_rules/);
    assert.match(formatted422.message, /String should match pattern/);

    // 5. F-P1-15(4): API.logout() clears csrf and resolves cleanly on 401/expired session and when csrf is null.
    const prevFetch = globalThis.fetch;
    try {
        globalThis.fetch = async () => ({
            ok: false, status: 401, json: async () => ({detail: 'Session required'}),
        });
        const api = new API();
        api.csrf = 'stale-csrf-token';
        await api.logout();
        assert.equal(api.csrf, null, 'Expired-session logout must clear csrf and not trap user');

        let fetchCalled = false;
        globalThis.fetch = async () => { fetchCalled = true; return {ok: false, status: 403, json: async () => ({detail: 'CSRF verification failed'})}; };
        await api.logout();
        assert.equal(fetchCalled, false, 'Logout with null csrf must not fire a guaranteed 403 request');
    } finally {
        globalThis.fetch = prevFetch;
    }
});

test('F-P2-10: request review targets request.device_id, loadWipes uses collapsible technical IDs, and tablist groups have role=presentation', async () => {
    dom();
    const {loadWipes} = await moduleAt('parent-app/lifecycle.js');

    // 1. script.js must prefer request.device_id over selectedDeviceId for allow_domain/allow_app
    const scriptSource = await fs.readFile(path.join(root, 'parent-app/script.js'), 'utf8');
    assert.equal(
        scriptSource.includes('selectedDeviceId || request.device_id'),
        false,
        'allow_domain/allow_app review must prefer request.device_id over selectedDeviceId',
    );
    assert.match(scriptSource, /payload\.device_id\s*=\s*request\.device_id\s*\|\|\s*selectedDeviceId/);

    // 2. loadWipes formats friendly short device label and places full UUIDs in collapsible <details>
    const holder = new Element('div');
    await loadWipes({
        call: async () => [{
            deletion_id: '11111111-2222-4333-8444-555555555555',
            device_id: 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee',
            status: 'pending wipe',
        }],
    }, holder);
    const walk = el => [el, ...(el.childNodes || []).flatMap(walk)];
    const allNodes = walk(holder);
    assert.ok(allNodes.some(n => n.tag === 'details'), 'loadWipes should tuck raw UUIDs inside collapsible <details>');
    assert.match(holder.textContent, /11111111-2222-4333-8444-555555555555/);
    assert.match(holder.textContent, /aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee/);

    // 3. parent-app/index.html tablist group wrappers carry role="presentation"
    const parentHtml = await fs.readFile(path.join(root, 'parent-app/index.html'), 'utf8');
    const groups = parentHtml.match(/<div class="sidebar-group"[^>]*>/g) || [];
    assert.ok(groups.length >= 3);
    for (const tag of groups) {
        assert.match(tag, /role="presentation"/, `Expected role="presentation" on ${tag}`);
    }
});

test('Phase 1 onboarding: auto-polling binding, Safety Code + full SHA-256, 1-click initial policy confirmation, resumable checklist, and inline PIN modal', async () => {
    dom();
    const {
        formatSafetyCode,
        buildInitialPolicyPayload,
        BindingViewController,
    } = await moduleAt('parent-app/binding-wizard.js');
    const {
        computeOnboardingSteps,
        renderOnboardingGuide,
    } = await moduleAt('parent-app/onboarding-guide.js');

    // 1. Grouped Safety Code complements (never replaces) the full SHA-256 fingerprint
    assert.equal(formatSafetyCode('A1:B2:C3:D4:E5:F6:78:90:11:22:33:44'), 'A1B2 · C3D4 · E5F6 · 7890');
    assert.equal(formatSafetyCode('short'), '');

    // 2. Resumable state-derived checklist detects enrolled device awaiting initial policy v1
    const awaitingPolicy = computeOnboardingSteps({
        childrenCount: 1,
        devices: [{id: 'dev-1', last_seen: null, latest_policy_version: null, has_pin: false}],
        selectedDevice: {id: 'dev-1', last_seen: null, latest_policy_version: null, has_pin: false},
        policyPublished: false,
    });
    assert.equal(awaitingPolicy.awaitingInitialPolicy, true);
    assert.equal(awaitingPolicy.requiredComplete, false);
    assert.equal(awaitingPolicy.nextIndex, 2);

    let quickPublishedId = null;
    let repairedDev = null;
    const guideEl = new Element('section');
    renderOnboardingGuide(guideEl, {
        childrenCount: 1,
        devices: [{id: 'dev-1', last_seen: null, latest_policy_version: null, has_pin: false}],
        selectedDevice: {id: 'dev-1', last_seen: null, latest_policy_version: null, has_pin: false},
        policyPublished: false,
        onQuickPublishPolicy: id => { quickPublishedId = id; },
        onRepairDevice: dev => { repairedDev = dev; },
    });
    const walk = el => [el, ...(el.childNodes || []).flatMap(n => n instanceof Element ? walk(n) : [])];
    const quickBtn = walk(guideEl).find(el => el.attributes.id === 'onboarding-quick-publish');
    const repairBtn = walk(guideEl).find(el => el.attributes.id === 'onboarding-recover-repair');
    assert.ok(quickBtn, 'Expected 1-click initial policy recovery button');
    assert.ok(repairBtn, 'Expected re-pair recovery button to avoid duplicate devices');
    quickBtn.onclick();
    repairBtn.onclick();
    assert.equal(quickPublishedId, 'dev-1');
    assert.equal(repairedDev.id, 'dev-1');

    // 3. BindingViewController auto-polls, detects enrollment, shows preselected initial policy confirmation, and publishes v1
    const container = new Element('section');
    const apiCalls = [];
    let pollCount = 0;
    let publishedCallbackId = null;
    let openedPinId = null;
    const templatePolicy = {
        policy_id: '00000000-0000-4000-8000-000000000001',
        parent_id: 'parent-1',
        child_id: 'child-1',
        device_id: 'dev-new-1',
        policy_version: 1,
        key_id: 'sign-v1',
        timezone: 'Asia/Ho_Chi_Minh',
        daily_quotas: {weekday_seconds: 5400, weekend_seconds: 7200},
        weekly_schedule: '1'.repeat(336),
        app_rules: [],
        domain_rules: [],
        category_rules: [],
        nt6_allowlist: {school_portals: ['moet.gov.vn'], hotline_domain: 'tongdai111.vn', os_emergency: true},
        safesearch: [],
    };
    const builtMiddle = buildInitialPolicyPayload(templatePolicy, 'middle_12_15');
    assert.equal(builtMiddle.policy_version, 1);
    assert.equal(builtMiddle.daily_quotas.weekday_seconds, 7200);
    assert.equal(builtMiddle.daily_quotas.weekend_seconds, 10800);

    const api = {
        call: async (route, body, method) => {
            apiCalls.push({route, body, method});
            if (route === 'server/binding-info') {
                return {
                    kids_url: 'https://192.168.1.50:8008/kids/',
                    server_api_url: 'https://192.168.1.50:8008/api/v1',
                    trust_configured: true,
                    certificate_fingerprint: 'A1:B2:C3:D4:E5:F6:78:90:11:22:33:44:55:66:77:88:99:AA:BB:CC:DD:EE:FF:00:11:22:33:44:55:66:77:88',
                    installer_available: false,
                };
            }
            if (route === 'children/child-1/pairing') return {code: 'EFGH5678', expires_in: 600};
            if (route === 'devices/dev-new-1/policy' && method !== 'PUT') {
                return {published: false, policy: templatePolicy};
            }
            if (route === 'devices/dev-new-1/policy' && method === 'PUT') {
                return {policy: body, signature: 'sig'};
            }
            throw new Error(`Unexpected route: ${route}`);
        },
    };

    const controller = new BindingViewController(container, {
        api,
        pollIntervalMs: 15,
        onClose: () => controller.close(),
        onCheckStatus: async () => {
            pollCount++;
            return pollCount >= 2 ? [{id: 'dev-new-1', last_seen: null, latest_policy_version: null}] : [];
        },
        onOpenPolicy: () => {},
        onOpenPin: id => { openedPinId = id; },
        onPolicyPublished: id => { publishedCallbackId = id; },
        onMessage: () => {},
    });

    await controller.open({childId: 'child-1', childName: 'Bé An', mode: 'new', baselineIds: []});
    assert.match(container.textContent, /A1B2 · C3D4 · E5F6 · 7890/);
    assert.match(container.textContent, /A1:B2:C3:D4:E5:F6:78:90/);

    // Wait briefly for auto-poll to detect the newly enrolled device
    await new Promise(resolve => setTimeout(resolve, 80));
    assert.ok(pollCount >= 2, 'Auto-poll should detect newly enrolled device without manual clicks');
    const publishBtn = walk(container).find(el => el.attributes.id === 'binding-publish-initial');
    assert.ok(publishBtn, 'Expected 1-click initial policy confirmation button after enrollment');

    await controller.publishInitialPolicy();
    const putCall = apiCalls.find(c => c.route === 'devices/dev-new-1/policy' && c.method === 'PUT');
    assert.ok(putCall, 'Expected PUT devices/dev-new-1/policy call');
    assert.equal(putCall.body.policy_version, 1);
    assert.equal(publishedCallbackId, 'dev-new-1');

    const pinBtn = walk(container).find(el => el.attributes.id === 'binding-open-pin');
    assert.ok(pinBtn, 'Expected inline Set Child PIN button after policy publish');
    pinBtn.onclick();
    assert.equal(openedPinId, 'dev-new-1');

    // 5. Desktop-to-desktop pairing keeps QR strictly optional & collapsed inside <details>
    const qrDetails = walk(container).find(el => el.attributes.id === 'binding-qr-optional');
    assert.ok(qrDetails && qrDetails.tag === 'details', 'QR must live inside optional <details id="binding-qr-optional">');
    assert.equal(Object.prototype.hasOwnProperty.call(qrDetails.attributes, 'open'), false, 'QR <details> must be collapsed by default');
    controller.close();

    // 4. Inline Child PIN modal markup is present in parent-app/index.html with re-auth fallback & child login card
    const parentHtml = await fs.readFile(path.join(root, 'parent-app/index.html'), 'utf8');
    for (const id of ['pin-modal-backdrop', 'pin-modal-reauth', 'pin-modal-form', 'pin-modal-child-card']) {
        assert.ok(parentHtml.includes(`id="${id}"`), `Missing #${id} in parent-app/index.html`);
    }

    // 6. Completion levels & multi-child / multi-device isolation
    const childADevices = [{id: 'a1', last_seen: 1700001000, latest_policy_version: 2, has_pin: true}];
    const childBDevices = [
        {id: 'b1', last_seen: null, latest_policy_version: null, has_pin: false},
        {id: 'b2', last_seen: 1700001000, latest_policy_version: 1, has_pin: false},
    ];
    const stateA = computeOnboardingSteps({
        childrenCount: 2, devices: childADevices, selectedDevice: childADevices[0], policyPublished: true,
    });
    assert.equal(stateA.levels.coreProtection.complete, true);
    assert.equal(stateA.levels.childPortal.complete, true);
    assert.equal(stateA.levels.browserExtension.complete, false);
    assert.equal(stateA.fullProductComplete, false);

    // Switching to Child B's first device (enrolled, awaiting initial policy) must not inherit Child A's state
    const stateB1 = computeOnboardingSteps({
        childrenCount: 2, devices: childBDevices, selectedDevice: childBDevices[0], policyPublished: false,
    });
    assert.equal(stateB1.deviceId, 'b1');
    assert.equal(stateB1.awaitingInitialPolicy, true);
    assert.equal(stateB1.levels.coreProtection.complete, false);
    assert.equal(stateB1.levels.childPortal.complete, false);
    assert.equal(stateB1.levels.browserExtension.status, 'needs_pin');

    // Switching to Child B's second device (core protection complete, PIN still missing)
    const stateB2 = computeOnboardingSteps({
        childrenCount: 2, devices: childBDevices, selectedDevice: childBDevices[1], policyPublished: true,
    });
    assert.equal(stateB2.deviceId, 'b2');
    assert.equal(stateB2.requiredComplete, true);
    assert.equal(stateB2.levels.coreProtection.complete, true);
    assert.equal(stateB2.levels.childPortal.complete, false);
    assert.equal(stateB2.complete, false);

    // Clean initial install (0 children, 0 devices) starts honestly at 0/5 completed
    const emptyState = computeOnboardingSteps({childrenCount: 0, devices: [], selectedDevice: null, policyPublished: false});
    assert.equal(emptyState.completedCount, 0);
    assert.equal(emptyState.nextIndex, 0);
    assert.equal(emptyState.requiredComplete, false);
    assert.equal(emptyState.awaitingInitialPolicy, false);

    // Unpaired placeholder devices (enrolled: false, last_seen: null, no policy) must NOT mark pairing done
    const placeholderDev = {id: 'placeholder-1', last_seen: null, latest_policy_version: null, has_pin: false, enrolled: false};
    const placeholderState = computeOnboardingSteps({
        childrenCount: 1, devices: [placeholderDev], selectedDevice: placeholderDev, policyPublished: false,
    });
    assert.equal(placeholderState.completedCount, 1);
    assert.equal(placeholderState.nextIndex, 1);
    assert.equal(placeholderState.steps[1].done, false);
    assert.equal(placeholderState.awaitingInitialPolicy, false);
});

test('Phase 8A D1 & D3: LAN remote Child URL resolution avoids localhost and connectExtensionBridge explains rejection causes', async () => {
    const {extractValidatedRemoteOrigin, buildRemoteChildPortalUrl} = await moduleAt('parent-app/device-status.js');
    const {connectExtensionBridge} = await moduleAt('child-app/extension-connect.js');

    // D1: Parent opened via https://localhost:8008 must generate LAN-accessible Child link from server/binding-info.
    const lanOrigin = extractValidatedRemoteOrigin({
        primary_origin: 'https://192.168.50.25:8008',
        child_url: 'https://192.168.50.25:8008/child/',
        kids_url: 'https://192.168.50.25:8008/kids/',
    });
    assert.equal(lanOrigin, 'https://192.168.50.25:8008');
    assert.equal(
        buildRemoteChildPortalUrl('dev-123', lanOrigin, 'https://localhost:8008'),
        'https://192.168.50.25:8008/child/?device_id=dev-123',
    );

    // Rejects non-HTTPS / malformed origins and falls back safely.
    assert.equal(extractValidatedRemoteOrigin({primary_origin: 'http://evil.example', kids_url: 'javascript:alert(1)'}), '');
    assert.equal(
        buildRemoteChildPortalUrl('dev-123', '', 'https://localhost:8008'),
        'https://localhost:8008/child/?device_id=dev-123',
    );

    // D3: Distinct actionable Vietnamese diagnostics for origin_mismatch, network_or_tls_error, auth_rejected.
    const runReject = async (reason, trustedOrigin = '') => {
        const dataset = {mmtDashboard: 'child'};
        const statuses = [];
        const doc = {documentElement: {dataset}};
        const win = {
            dispatchEvent: evt => {
                if (evt.type === 'mmt-web-ping') dataset.mmtWebBridge = 'ready';
                if (evt.type === 'mmt-web-connect') {
                    dataset.mmtWebTrackingReason = reason;
                    if (trustedOrigin) dataset.mmtWebTrackingTrustedOrigin = trustedOrigin;
                    dataset.mmtWebTracking = 'rejected';
                }
            },
        };
        const api = {call: async () => ({extension_token: 'a'.repeat(43)})};
        const res = await connectExtensionBridge({
            api, doc, win,
            setStatus: (text, state) => statuses.push({text, state}),
            pingTimeoutMs: 100, connectTimeoutMs: 150, pollIntervalMs: 10,
        });
        return {res, status: statuses.at(-1)};
    };

    const mismatch = await runReject('origin_mismatch', 'https://192.168.64.1:8008');
    assert.deepEqual(mismatch.res, {connected: false, reason: 'origin_mismatch', trustedOrigin: 'https://192.168.64.1:8008'});
    assert.match(mismatch.status.text, /192\.168\.64\.1:8008/);
    assert.match(mismatch.status.text, /Đổi địa chỉ máy chủ đã lưu/);

    const tlsErr = await runReject('network_or_tls_error');
    assert.deepEqual(tlsErr.res, {connected: false, reason: 'network_or_tls_error'});
    assert.match(tlsErr.status.text, /chứng chỉ HTTPS/i);

    const authErr = await runReject('auth_rejected');
    assert.deepEqual(authErr.res, {connected: false, reason: 'auth_rejected'});
    assert.match(authErr.status.text, /mã PIN/i);
});

test('Phase 8B.1: completed pairing collapses instructions, PIN modal has success controls, Child login/ext guide markup & silent probe work', async () => {
    dom();
    const {BindingViewController} = await moduleAt('parent-app/binding-wizard.js');
    const {probeExtensionBridge} = await moduleAt('child-app/extension-connect.js');

    const walk = el => [el, ...(el?.childNodes || []).flatMap(c => (c instanceof Element ? walk(c) : []))];

    // 1. Pairing completion collapses Step 1 & Step 2 inside <details id="binding-completed-steps"> and removes polling footer
    const container = new Element('section');
    const controller = new BindingViewController(container, {
        api: {
            call: async (route, body, method) => {
                if (route === 'server/binding-info') {
                    return {
                        kids_url: 'https://192.168.50.25:8008/kids/',
                        server_api_url: 'https://192.168.50.25:8008/api/v1',
                        trust_configured: true,
                        certificate_fingerprint: 'aa:bb:cc:dd:ee:ff:00:11:22:33:44:55:66:77:88:99:aa:bb:cc:dd:ee:ff:00:11:22:33:44:55:66:77:88:99',
                    };
                }
                if (route.endsWith('/pairing')) return {code: 'ABCD1234', expires_in: 600};
                if (route.endsWith('/policy') && !method) {
                    return {published: false, policy: {policy_version: 1, device_id: 'dev-p8b', daily_quotas: {}, weekly_schedule: '1'.repeat(336), app_rules: [], domain_rules: [], category_rules: [], nt6_allowlist: {}, safesearch: []}};
                }
                if (route.endsWith('/policy') && method === 'PUT') return {ok: true};
                return {};
            },
        },
        onClose: () => {},
        onOpenPin: () => {},
        onMessage: () => {},
        pollIntervalMs: 0,
    });
    await controller.open({childId: 'c1', childName: 'Bé Minh', existingDeviceIds: []});
    // Before pairing completes, completed disclosure must NOT exist
    assert.equal(walk(container).some(el => el.attributes.id === 'binding-completed-steps'), false);

    // Simulate device enrollment + initial policy publish
    controller.updateDevices([{id: 'dev-p8b', name: 'Máy bàn của con', last_seen: 1700000100, latest_policy_version: 1}]);
    const completedDetails = walk(container).find(el => el.attributes.id === 'binding-completed-steps');
    assert.ok(completedDetails && completedDetails.tag === 'details', 'Completed pairing steps must collapse into <details id="binding-completed-steps">');
    assert.equal(Object.prototype.hasOwnProperty.call(completedDetails.attributes, 'open'), false);
    assert.equal(walk(container).some(el => el.attributes.id === 'binding-check-status'), false, 'Polling check button must hide once completed');
    assert.match(container.textContent, /Đặt mã PIN cho Góc của con/);
    controller.close();

    // 2. Parent PIN modal dedicated success state & single-device readonly container exist
    const parentHtml = await fs.readFile(path.join(root, 'parent-app/index.html'), 'utf8');
    for (const id of ['pin-modal-device-readonly', 'pin-modal-done', 'pin-modal-edit-again', 'pin-modal-success-title']) {
        assert.ok(parentHtml.includes(`id="${id}"`), `Missing #${id} in parent-app/index.html`);
    }

    // 3. Child login hides UUID behind pre-identified bar & Child Home has Chrome/Edge guided extension drawer (and v1.html matches index.html)
    const childIndex = await fs.readFile(path.join(root, 'child-app/index.html'), 'utf8');
    const childV1 = await fs.readFile(path.join(root, 'child-app/v1.html'), 'utf8');
    assert.equal(childIndex, childV1, 'child-app/index.html and child-app/v1.html must stay synchronized');
    for (const id of ['device-id-ready-bar', 'toggle-device-id', 'child-ext-card', 'child-ext-guide-drawer', 'child-ext-steps-edge', 'child-ext-steps-chrome']) {
        assert.ok(childIndex.includes(`id="${id}"`), `Missing #${id} in child-app/index.html`);
    }
    assert.match(childIndex, /Quên mã PIN/);

    // 4. Silent bridge probe returns ready / stale / unconfirmed without minting tokens
    const runProbe = async (reply) => {
        const dataset = {};
        const doc = {documentElement: {dataset}};
        const win = {dispatchEvent: evt => { if (evt.type === 'mmt-web-ping' && reply) dataset.mmtWebBridge = reply; }};
        return probeExtensionBridge({doc, win, pingTimeoutMs: 40, pollIntervalMs: 10});
    };
    assert.equal(await runProbe('ready'), 'ready');
    assert.equal(await runProbe('stale'), 'stale');
    assert.equal(await runProbe(null), 'unconfirmed');
});

test('Phase 3 (MT-04, MT-06, UX-08): Parent blocked report separates browser vs DNS blocks, shows sync time and renamed app aliases', async () => {
    dom();
    const {renderActivityReports} = await moduleAt('parent-app/parent-views.js');
    const container = new Element('div');
    const recentTs = Math.floor(Date.now() / 1000) - 5;
    renderActivityReports(container, {
        subtab: 'blocked',
        deviceLabel: 'Máy tính Windows',
        devices: [{id: 'd1', last_seen: recentTs}],
        selectedDevice: {id: 'd1', last_seen: recentTs},
        requests: [],
        report: {
            timezone: 'Asia/Ho_Chi_Minh',
            start: '2026-12-28',
            days: 1,
            has_telemetry: true,
            last_synced_at: recentTs,
            blocked_attempts: 9,
            blocked_web_navigations_total: 1,
            blocked_dns_requests_total: 2,
            raw_blocked_dns_requests_total: 349,
            daily: [{
                day: '2026-12-28',
                overall_seconds: 600,
                app_seconds: 300,
                domain_seconds: 300,
                blocked_apps: 7,
                blocked_domains: 2,
                blocked_web_navigations: 1,
                blocked_dns_requests: 2,
                raw_blocked_dns_requests: 349,
                has_telemetry: true,
            }],
            weekly: [{week_start: '2026-12-28', overall_seconds: 600, blocked_apps: 7, blocked_domains: 2, has_telemetry: true}],
            top_apps: [],
            top_domains: [],
            category_seconds: {},
            blocked_apps_top: [
                {subject: 'putty.exe', count: 7, sha256: 'a'.repeat(64), observed_subjects: ['putty.exe', 'test-app.exe']},
            ],
            blocked_domains_top: [
                {subject: 'example.com', count: 1},
                {subject: 'wikipedia.org', count: 1},
            ],
            blocked_navigations_top: [{subject: 'example.com', count: 1}],
            blocked_dns_top: [
                {subject: 'example.com', count: 1},
                {subject: 'wikipedia.org', count: 1},
            ],
        },
    });
    const text = container.textContent;
    assert.match(text, /Đồng bộ gần nhất:/);
    assert.match(text, /Điều hướng trình duyệt bị chặn/);
    assert.match(text, /Yêu cầu DNS bị chặn/);
    assert.match(text, /349 truy vấn thô/);
    assert.match(text, /PuTTY/);
    assert.match(text, /putty\.exe · cũng chạy dưới tên: test-app\.exe/);
});

test('Phase 4A Workstream 1 (UX-07): PolicyEditor creates SHA-256 app rules directly from discovered device inventory without manual hash entry', async () => {
    const elements = dom();
    const {PolicyEditor} = await moduleAt('parent-app/policy-editor.js');
    const form = {elements: Object.fromEntries(['weekday', 'weekend', 'key_id', 'schools'].map(name => [name, {value: ''}]))};
    const editor = new PolicyEditor(form);
    const cats = ['education', 'entertainment', 'social', 'games', 'age_inappropriate', 'unclassified'];
    editor.load({
        published: true,
        policy: {
            policy_id: 'p1', parent_id: 'p', child_id: 'c', device_id: 'd1', policy_version: 1,
            key_id: 'k1', timezone: 'Asia/Ho_Chi_Minh',
            daily_quotas: {weekday_seconds: 5400, weekend_seconds: 7200},
            weekly_schedule: '1'.repeat(336), app_rules: [], app_group_rules: [], domain_rules: [],
            category_rules: cats.map(category => ({category, action: 'allow', daily_limit_seconds: null})),
            nt6_allowlist: {school_portals: ['moet.gov.vn'], hotline_domain: 'tongdai111.vn', os_emergency: true},
            safesearch: [],
        },
    });
    const shaPutty = 'a'.repeat(64);
    editor.setDeviceAppInventory({
        loaded: true, loading: false, online: true, updated_at: Math.floor(Date.now() / 1000),
        apps: [
            {
                process_name: 'putty.exe', sha256: shaPutty, display_name: 'PuTTY SSH Client',
                source: 'installed', available: true, status: 'newly_detected', rule_status: 'unconfigured',
            },
        ],
    });
    const strip = elements.get('#detected-apps-strip');
    assert.equal(strip.hidden, false);
    assert.match(strip.textContent, /PuTTY SSH Client/);
    const walk = el => [el, ...el.childNodes.flatMap(n => n instanceof Element ? walk(n) : [])];
    const blockBtn = walk(strip).find(el => el.tag === 'button' && el.textContent === 'Chặn');
    assert.ok(blockBtn, 'Discovered app card must provide 1-click Chặn button');
    blockBtn.onclick();
    const rules = editor.groups.app();
    assert.equal(rules.length, 1);
    assert.equal(rules[0].process_name, 'putty.exe');
    assert.equal(rules[0].sha256, shaPutty);
    assert.equal(rules[0].action, 'block');
    assert.equal(editor.validateBeforePublish().ok, true);
});

test('Phase 4A Workstream 3 (UX-05): structured website appeals submit domain context and pre-fill parent review', async () => {
    dom();
    const {submitChildRequest} = await moduleAt('child-app/request-submit.js');
    const calls = [];
    let cleared = false;
    const api = {
        async call(path, body) {
            calls.push({path, body});
            return {request_id: 'r-ux05', status: 'pending', domain: body.domain};
        },
    };
    const reasonInput = {value: ''};
    const submitButton = {disabled: false};
    const feedbackEl = new Element('p');
    const reauthButton = {hidden: true};
    const res = await submitChildRequest({
        api,
        childId: 'child-1',
        form: {reset() {}},
        reasonInput,
        submitButton,
        feedbackEl,
        reauthButton,
        setStatus() {},
        refresh: async () => {},
        requestContext: {targetType: 'domain', domain: 'Wikipedia.ORG.', blockKind: 'blocked'},
        onSubmitted: () => { cleared = true; },
    });
    assert.equal(res.submitted, true);
    assert.equal(cleared, true);
    assert.equal(calls.length, 1);
    assert.equal(calls[0].body.target_type, 'domain');
    assert.equal(calls[0].body.domain, 'wikipedia.org');
    assert.equal(calls[0].body.block_kind, 'blocked');
    assert.match(calls[0].body.reason, /wikipedia\.org/);

    const {renderUnifiedRequestsInbox} = await moduleAt('parent-app/parent-views.js');
    const holder = new Element('div');
    let submittedReview = null;
    renderUnifiedRequestsInbox(holder, {
        requests: [{
            request_id: 'r-ux05',
            status: 'pending',
            reason: 'Con cần tra cứu bài học.',
            domain: 'wikipedia.org',
            target_type: 'domain',
            block_kind: 'blocked',
            created_at: 1700000000,
        }],
        filter: 'pending',
        childName: 'Minh',
        devices: [{id: 'd1', name: 'PC'}],
        selectedDeviceId: 'd1',
        onSubmitReview: payload => { submittedReview = payload; },
    });
    const walk = el => [el, ...el.childNodes.flatMap(n => n instanceof Element ? walk(n) : [])];
    const all = walk(holder);
    assert.match(holder.textContent, /Trang web: wikipedia\.org/);
    // Structured website request uses contextual buttons with read-only target binding (no generic dropdown or manual domain re-entry)
    assert.equal(all.some(el => el.tag === 'select' && el.attributes?.['aria-label'] === 'Chọn cách xử lý yêu cầu'), false);
    assert.equal(all.some(el => el.tag === 'input' && el.attributes?.['aria-label'] === 'Tên miền được duyệt'), false);
    const allowBtn = all.find(el => el.tag === 'button' && el.attributes?.['data-review-action'] === 'allow_domain');
    const denyBtn = all.find(el => el.tag === 'button' && el.attributes?.['data-review-action'] === 'deny');
    assert.ok(allowBtn && allowBtn.textContent === 'Cho phép trang web');
    assert.ok(denyBtn && denyBtn.textContent === 'Từ chối');
    const feedbackInput = all.find(el => el.tag === 'input' && el.attributes?.['aria-label'] === 'Phản hồi gửi con');
    feedbackInput.value = 'Đồng ý mở cho con học';
    allowBtn.onclick();
    assert.equal(submittedReview.action, 'allow_domain');
    assert.equal(submittedReview.domain, 'wikipedia.org');
});

test('Phase 4A Workstream 3 (UX-06): detectDomainRuleConflicts warns clearly on overlapping subdomain overrides, redundancies, and duplicates', async () => {
    const elements = dom();
    const {PolicyEditor, detectDomainRuleConflicts} = await moduleAt('parent-app/policy-editor.js');
    const conflicts = detectDomainRuleConflicts([
        {domain: 'wikipedia.org', action: 'block', daily_limit_seconds: null},
        {domain: 'www.wikipedia.org', action: 'allow', daily_limit_seconds: null},
        {domain: 'youtube.com', action: 'block', daily_limit_seconds: null},
        {domain: 'm.youtube.com', action: 'block', daily_limit_seconds: null},
        {domain: 'reddit.com', action: 'block', daily_limit_seconds: null},
        {domain: 'reddit.com', action: 'allow', daily_limit_seconds: null},
    ]);
    assert.equal(conflicts.length, 3);
    assert.ok(conflicts.some(c => c.kind === 'override' && /www\.wikipedia\.org/.test(c.message) && /wikipedia\.org/.test(c.message)));
    assert.ok(conflicts.some(c => c.kind === 'redundant' && /m\.youtube\.com/.test(c.message)));
    assert.ok(conflicts.some(c => c.kind === 'duplicate' && /reddit\.com/.test(c.message)));

    const form = {elements: Object.fromEntries(['weekday', 'weekend', 'key_id', 'schools'].map(name => [name, {value: ''}]))};
    const editor = new PolicyEditor(form);
    const cats = ['education', 'entertainment', 'social', 'games', 'age_inappropriate', 'unclassified'];
    editor.load({
        published: true,
        policy: {
            policy_id: 'p1', parent_id: 'p', child_id: 'c', device_id: 'd1', policy_version: 1,
            key_id: 'k1', timezone: 'Asia/Ho_Chi_Minh',
            daily_quotas: {weekday_seconds: 5400, weekend_seconds: 7200},
            weekly_schedule: '1'.repeat(336), app_rules: [], app_group_rules: [],
            domain_rules: [
                {domain: 'wikipedia.org', category: 'education', action: 'block', daily_limit_seconds: null},
                {domain: 'www.wikipedia.org', category: 'education', action: 'allow', daily_limit_seconds: null},
            ],
            category_rules: cats.map(category => ({category, action: 'allow', daily_limit_seconds: null})),
            nt6_allowlist: {school_portals: ['moet.gov.vn'], hotline_domain: 'tongdai111.vn', os_emergency: true},
            safesearch: [],
        },
    });
    const domainHolder = elements.get('#domain-rules');
    assert.match(domainHolder.textContent, /quy tắc tên miền chồng chéo/i);
    assert.match(domainHolder.textContent, /www\.wikipedia\.org/);
});

test('Phase 4B UI/UX refinement: friendly timezone, noise filtering, app disambiguation, and progressive disclosure', async () => {
    const elements = dom();
    const {formatFriendlyTimezone, isInventoryNoiseApp} = await moduleAt('parent-app/policy-editor.js');
    const {isSystemOrInternalApp, renderActivityReports} = await moduleAt('parent-app/parent-views.js');

    assert.equal(formatFriendlyTimezone('Asia/Ho_Chi_Minh'), 'Giờ Việt Nam (UTC+7)');
    assert.equal(isInventoryNoiseApp({process_name: 'IEDIAGCMD.EXE'}), true);
    assert.equal(isInventoryNoiseApp({process_name: 'TabTip.exe'}), true);
    assert.equal(isInventoryNoiseApp({process_name: 'qemu-ga.exe'}), true);
    assert.equal(isInventoryNoiseApp({process_name: 'msedge.exe'}), false);
    assert.equal(isInventoryNoiseApp({process_name: 'Code.exe'}), false);
    assert.equal(isSystemOrInternalApp('OGK-Agent.exe'), true);
    assert.equal(isSystemOrInternalApp('Code.exe'), false);

    // Duplicate Microsoft Edge (legacy unhashed vs verified SHA-256) disambiguates honestly and separates OGK-Agent.exe
    const holder = new Element('div');
    renderActivityReports(holder, {
        subtab: 'apps',
        report: {
            days: 7, start: '2026-12-22', has_telemetry: true,
            daily: [{day: '2026-12-28', overall_seconds: 1800, app_seconds: 1800, domain_seconds: 0, blocked_apps: 0, blocked_domains: 0, has_telemetry: true}],
            weekly: [{week_start: '2026-12-28', overall_seconds: 1800, has_telemetry: true}],
            top_apps: [
                {subject: 'msedge.exe', duration_sec: 1200},
                {subject: 'msedge.exe', duration_sec: 900, sha256: 'a1b2c3d4' + '0'.repeat(56)},
                {subject: 'OGK-Agent.exe', duration_sec: 300, sha256: 'f6a7b8c9' + '0'.repeat(56)},
            ],
            top_domains: [], category_seconds: {},
        },
        requests: [],
    });
    assert.match(holder.textContent, /Bản cũ · chưa xác minh/);
    assert.match(holder.textContent, /ID a1b2c3d4/);
    assert.match(holder.textContent, /Ứng dụng hệ thống & nền \(1\)/);
});

test('Phase 4B.1 UI/UX final polish: human durations, Windows Terminal, concrete audit diffs, honest bars, and compact disclosures', async () => {
    dom();
    const {
        describeAuditEntry,
        formatDurationHuman,
        formatMinutesCompact,
        friendlyAppName,
    } = await moduleAt('backend/app/assets/v1-reports.js');
    const {renderActivityReports} = await moduleAt('parent-app/parent-views.js');

    // 1. Consistent Vietnamese human duration formatting & rounding
    assert.equal(formatMinutesCompact(3 * 3600 + 10 * 60), '3 giờ 10 phút');
    assert.equal(formatMinutesCompact(3600), '1 giờ');
    assert.equal(formatMinutesCompact(45 * 60), '45 phút');
    assert.equal(formatMinutesCompact(20), '< 1 phút');
    assert.equal(formatMinutesCompact(35), '1 phút');
    assert.equal(formatMinutesCompact(0), '0 phút');
    assert.equal(formatDurationHuman(90), '2 phút');
    assert.equal(formatDurationHuman(35, {showSecondsUnderMinute: true}), '35 giây');

    // 2. Friendly app display names (including camelCase / Windows Terminal)
    assert.equal(friendlyAppName('WindowsTerminal.exe'), 'Windows Terminal');
    assert.equal(friendlyAppName('wt.exe'), 'Windows Terminal');

    // 3. Concrete audit diffs from stored before/after policies + honest fallback when missing
    const appBlockAudit = describeAuditEntry({
        action: 'policy_changed',
        before: {
            policy: {
                policy_version: 19,
                daily_quotas: {weekday_seconds: 7200, weekend_seconds: 10800},
                weekly_schedule: '1'.repeat(336),
                app_rules: [],
                domain_rules: [],
                category_rules: [],
                app_group_rules: [],
                nt6_allowlist: {school_portals: []},
            },
        },
        after: {
            policy: {
                policy_version: 20,
                daily_quotas: {weekday_seconds: 7200, weekend_seconds: 10800},
                weekly_schedule: '1'.repeat(336),
                app_rules: [{process_name: 'putty.exe', sha256: 'a'.repeat(64), action: 'block'}],
                domain_rules: [],
                category_rules: [],
                app_group_rules: [],
                nt6_allowlist: {school_portals: []},
            },
        },
    });
    assert.equal(appBlockAudit.title, 'Chặn ứng dụng PuTTY');
    assert.equal(appBlockAudit.version, 20);
    assert.equal(appBlockAudit.prevVersion, 19);
    assert.equal(appBlockAudit.items.some(c => c.label === 'Ứng dụng PuTTY' && c.after === 'Chặn'), true);

    const quotaAndDomainAudit = describeAuditEntry({
        action: 'policy_changed',
        before: {
            policy: {
                policy_version: 20,
                daily_quotas: {weekday_seconds: 7200, weekend_seconds: 10800},
                weekly_schedule: '1'.repeat(336),
                app_rules: [],
                domain_rules: [{domain: 'wikipedia.org', action: 'block'}],
                category_rules: [],
                app_group_rules: [],
                nt6_allowlist: {school_portals: []},
            },
        },
        after: {
            policy: {
                policy_version: 21,
                daily_quotas: {weekday_seconds: 12000, weekend_seconds: 10800},
                weekly_schedule: '0'.repeat(48) + '1'.repeat(288),
                app_rules: [],
                domain_rules: [{domain: 'wikipedia.org', action: 'allow'}],
                category_rules: [],
                app_group_rules: [],
                nt6_allowlist: {school_portals: []},
            },
        },
    });
    assert.match(quotaAndDomainAudit.title, /Đổi giới hạn ngày thường: 120 phút → 200 phút/);
    assert.equal(quotaAndDomainAudit.items.some(c => c.label === 'Trang web wikipedia.org' && c.before === 'Chặn' && c.after === 'Cho phép'), true);
    assert.equal(quotaAndDomainAudit.items.some(c => c.label === 'Lịch sử dụng (Thứ 2)' && /giờ\/tuần/.test(c.after)), true);

    // Non-repetitive request_reviewed audit title (never "Đã từ chối yêu cầu · Từ chối yêu cầu")
    const deniedReqAudit = describeAuditEntry({
        action: 'request_reviewed',
        before: {request_status: 'pending'},
        after: {request_status: 'denied', command_action: 'deny'},
    });
    assert.equal(deniedReqAudit.title, 'Đã từ chối yêu cầu');
    assert.equal(deniedReqAudit.items.length, 0);

    // Single-change audit omits duplicate before/after box; multi-change collapses into expandable detail
    const {renderAuditHistory, renderUnifiedRequestsInbox} = await moduleAt('parent-app/parent-views.js');
    const singleAuditEl = new Element('div');
    renderAuditHistory(singleAuditEl, [{
        ts: '2026-12-28T16:45:00Z',
        actor: {role: 'parent'},
        source_ip: '192.168.64.3',
        action: 'policy_changed',
        before: {policy: {policy_version: 1, daily_quotas: {weekday_seconds: 12000, weekend_seconds: 7200}, weekly_schedule: '1'.repeat(336), app_rules: [], domain_rules: [], category_rules: [], app_group_rules: [], nt6_allowlist: {school_portals: []}}},
        after: {policy: {policy_version: 2, daily_quotas: {weekday_seconds: 24000, weekend_seconds: 7200}, weekly_schedule: '1'.repeat(336), app_rules: [], domain_rules: [], category_rules: [], app_group_rules: [], nt6_allowlist: {school_portals: []}}},
    }], {childName: 'b'});
    const walkAudit = el => [el, ...el.childNodes.flatMap(n => n instanceof Element ? walkAudit(n) : [])];
    assert.match(singleAuditEl.textContent, /Đổi giới hạn ngày thường: 200 phút → 400 phút/);
    assert.equal(walkAudit(singleAuditEl).some(el => (el.attributes?.class || '').includes('audit-changes-list')), false, 'Single self-evident audit change must not repeat a second before/after box');

    // Newest-first Child Request ordering in "all" filter (pending prioritized, then newest decided first)
    const reqHolder = new Element('div');
    renderUnifiedRequestsInbox(reqHolder, {
        filter: 'all',
        childName: 'b',
        requests: [
            {request_id: 'r1', status: 'approved', reason: 'Oldest 10:42', created_at: '2026-12-28T03:42:00Z', decided_at: '2026-12-28T03:44:00Z'},
            {request_id: 'r2', status: 'approved', reason: 'Middle 10:52', created_at: '2026-12-28T03:52:00Z', decided_at: '2026-12-28T03:52:00Z'},
            {request_id: 'r3', status: 'denied', reason: 'Newest 23:46', created_at: '2026-12-28T16:46:00Z', decided_at: '2026-12-28T16:47:00Z'},
            {request_id: 'r4', status: 'pending', reason: 'Pending 09:00', created_at: '2026-12-28T02:00:00Z'},
        ],
        onSubmitReview: () => {},
    });
    const renderedMsgs = walkAudit(reqHolder)
        .filter(el => (el.attributes?.class || '').includes('inbox-child-message'))
        .map(el => el.textContent);
    assert.deepEqual(renderedMsgs, ['Pending 09:00', 'Newest 23:46', 'Middle 10:52', 'Oldest 10:42']);

    // Honest generic fallback when historical audit lacks before/after policy detail
    const legacyAudit = describeAuditEntry({
        action: 'policy_changed',
        before: null,
        after: {policy_version: 5},
    });
    assert.equal(legacyAudit.title, 'Cập nhật quy tắc sử dụng');
    assert.equal(legacyAudit.items.length, 0);

    // 4. Activity reports: PuTTY suite normalization, compact chevron disclosure, honest share bar width, websites heading, no decorative category rank numbers
    const walk = el => [el, ...el.childNodes.flatMap(n => n instanceof Element ? walk(n) : [])];
    const appsHolder = new Element('div');
    renderActivityReports(appsHolder, {
        subtab: 'apps',
        report: {
            days: 7, start: '2026-12-22', has_telemetry: true,
            daily: [{day: '2026-12-28', overall_seconds: 3000, app_seconds: 3000, domain_seconds: 0, blocked_apps: 0, blocked_domains: 0, has_telemetry: true}],
            weekly: [{week_start: '2026-12-28', overall_seconds: 3000, has_telemetry: true}],
            top_apps: [
                {subject: 'putty.exe', display_name: 'PuTTY suite', duration_sec: 1000, sha256: 'b'.repeat(64)},
                {subject: 'msedge.exe', duration_sec: 1000},
                {subject: 'msedge.exe', duration_sec: 1000, sha256: 'c'.repeat(64)},
            ],
            top_domains: [], category_seconds: {},
        },
        requests: [],
    });
    const appNodes = walk(appsHolder);
    const rankNames = appNodes.filter(el => el.attributes?.class === 'rank-name').map(el => el.textContent);
    assert.deepEqual(rankNames, ['PuTTY', 'Microsoft Edge', 'Microsoft Edge']);
    const firstBar = appNodes.find(el => (el.attributes?.class || '').includes('rank-fill'));
    assert.equal(firstBar.style.width, '33%', 'Share bar must reflect true share (33%), not stretch max item to 100%');
    assert.equal(appNodes.some(el => el.tag === 'details' && el.attributes?.class === 'rank-inline-disclosure'), true);
    assert.match(appsHolder.textContent, /\(dữ liệu cũ\)/);

    const webHolder = new Element('div');
    renderActivityReports(webHolder, {
        subtab: 'domains',
        report: {
            days: 7, start: '2026-12-22', has_telemetry: true,
            daily: [{day: '2026-12-28', overall_seconds: 1800, app_seconds: 0, domain_seconds: 1800, blocked_apps: 0, blocked_domains: 0, has_telemetry: true}],
            weekly: [{week_start: '2026-12-28', overall_seconds: 1800, has_telemetry: true}],
            top_apps: [],
            top_domains: [{subject: 'wikipedia.org', duration_sec: 1200, category: 'education'}],
            category_seconds: {education: 1200, games: 600},
        },
        requests: [],
    });
    assert.match(webHolder.textContent, /Thời gian trên trang web/);
    const catSection = walk(webHolder).find(el => el.tag === 'section' && el.textContent.includes('Theo nhóm nội dung'));
    assert.ok(catSection, 'Expected content-category breakdown card');
    assert.equal(walk(catSection).some(el => (el.attributes?.class || '').includes('rank-num')), false, 'Content categories must not display decorative rank numbers');

    // 5. Parent HTML copy cleanup: no redundant Unlock subtitle, consolidated PIN modal with Hủy button,
    //    removed domain precedence subtitle & content-category scope accordion
    const parentHtml = await fs.readFile(path.join(root, 'parent-app/index.html'), 'utf8');
    assert.equal(parentHtml.includes('Gỡ khóa thủ công</span>'), false, 'Unlock button must not show redundant subtitle');
    assert.ok(parentHtml.includes('id="pin-modal-device-meta"'), 'PIN modal must consolidate device metadata');
    assert.ok(parentHtml.includes('id="pin-modal-cancel" class="btn-secondary">Hủy</button>'), 'PIN modal cancel button must use Hủy');
    assert.equal(parentHtml.includes('Áp dụng cho tên miền chính và tên miền con; quy tắc cụ thể hơn được ưu tiên.'), false);
    assert.equal(parentHtml.includes('Phạm vi phân loại của từng nhóm nội dung'), false);

    // 6. Phase 4B.1 final corrections: removed report descriptions, inline app chevron, standardized toggle, contextual request UI
    assert.equal(appsHolder.textContent.includes('Tỷ trọng tính trên tổng'), false);
    assert.equal(webHolder.textContent.includes('Tỷ trọng trên'), false);

    // Blocked report: browser-only primary count, no "Gộp trình duyệt & DNS" or long DNS paragraph, DNS details collapsed
    const blkHolder = new Element('div');
    renderActivityReports(blkHolder, {
        subtab: 'blocked',
        deviceLabel: 'Máy tính của b',
        report: {
            days: 7, start: '2026-12-23', has_telemetry: true, has_browser_telemetry: true,
            blocked_attempts: 3, blocked_web_navigations_total: 1, blocked_dns_requests_total: 12, raw_blocked_dns_requests_total: 90,
            daily: [{day: '2026-12-28', overall_seconds: 600, app_seconds: 300, domain_seconds: 300, blocked_apps: 2, blocked_domains: 1, blocked_web_navigations: 1, blocked_dns_requests: 12, raw_blocked_dns_requests: 90, has_telemetry: true}],
            weekly: [{week_start: '2026-12-28', overall_seconds: 600, has_telemetry: true}],
            top_apps: [], top_domains: [], category_seconds: {},
            blocked_apps_top: [{subject: 'putty.exe', count: 2}],
            blocked_domains_top: [{subject: 'example.com', count: 1}],
            blocked_navigations_top: [{subject: 'example.com', count: 1}],
            blocked_dns_top: [{subject: 'wikipedia.org', count: 12}],
        },
        requests: [],
    });
    assert.equal(blkHolder.textContent.includes('Gộp trình duyệt & DNS'), false);
    assert.equal(blkHolder.textContent.includes('Lượt chặn trang web bao gồm'), false);
    assert.equal(blkHolder.textContent.includes('Máy tính của b'), false);
    assert.match(blkHolder.textContent, /3 lượt/);
    assert.match(blkHolder.textContent, /90 truy vấn thô/);

    // PolicyEditor: inline chevron inside .rules-identity-head (not .rules-cell-actions) & standardized system-app toggle
    const elements2 = dom();
    const {PolicyEditor} = await moduleAt('parent-app/policy-editor.js');
    const form2 = {elements: Object.fromEntries(['weekday', 'weekend', 'key_id', 'schools'].map(name => [name, {value: ''}]))};
    const editor2 = new PolicyEditor(form2);
    const cats2 = ['education', 'entertainment', 'social', 'games', 'age_inappropriate', 'unclassified'];
    editor2.load({
        published: true,
        policy: {
            policy_id: 'p2', parent_id: 'p', child_id: 'c', device_id: 'd1', policy_version: 1,
            key_id: 'k1', timezone: 'Asia/Ho_Chi_Minh',
            daily_quotas: {weekday_seconds: 5400, weekend_seconds: 7200},
            weekly_schedule: '1'.repeat(336),
            app_rules: [{process_name: 'putty.exe', sha256: 'a'.repeat(64), action: 'block', group: 'other'}],
            app_group_rules: [], domain_rules: [],
            category_rules: cats2.map(category => ({category, action: 'allow', daily_limit_seconds: null})),
            nt6_allowlist: {school_portals: ['moet.gov.vn'], hotline_domain: 'tongdai111.vn', os_emergency: true},
            safesearch: [],
        },
    });
    const appRulesEl = elements2.get('#app-rules');
    const appRuleNodes = walk(appRulesEl);
    const idHead = appRuleNodes.find(el => (el.attributes?.class || '').includes('rules-identity-head'));
    const opsCol = appRuleNodes.find(el => (el.attributes?.class || '').includes('rules-cell-actions'));
    assert.ok(idHead && walk(idHead).some(el => (el.attributes?.class || '').includes('btn-chevron-inline')), 'Disclosure chevron must sit adjacent to app name');
    assert.equal(walk(opsCol).some(el => (el.attributes?.class || '').includes('btn-chevron-inline')), false, 'Actions column must stay dedicated to actions like Delete');

    editor2.setDeviceAppInventory({
        loaded: true, loading: false, online: true, updated_at: Math.floor(Date.now() / 1000),
        apps: [
            {process_name: 'chrome.exe', sha256: 'c'.repeat(64), display_name: 'Google Chrome', source: 'installed', available: true},
            {process_name: 'TabTip.exe', sha256: 'd'.repeat(64), display_name: 'Touch Keyboard', source: 'installed', available: true},
        ],
    });
    const invStrip = elements2.get('#detected-apps-strip');
    assert.match(invStrip.textContent, /Hiện ứng dụng hệ thống & nền \(1\)/);
    const toggleBtn = walk(invStrip).find(el => el.tag === 'button' && /Hiện ứng dụng hệ thống & nền/.test(el.textContent));
    toggleBtn.onclick();
    assert.match(invStrip.textContent, /Ẩn ứng dụng hệ thống & nền/);

    // Contextual request UI: no generic dropdown, no "Khi xác nhận", distinct actions per request kind
    const ctxHolder = new Element('div');
    const calls = [];
    renderUnifiedRequestsInbox(ctxHolder, {
        filter: 'pending',
        childName: 'b',
        requests: [
            {request_id: 'r-time', status: 'pending', request_kind: 'time', reason: 'Xin thêm giờ', created_at: 1700000030},
            {request_id: 'r-unlock', status: 'pending', request_kind: 'unlock', reason: 'Xin mở khóa', created_at: 1700000020},
            {request_id: 'r-app', status: 'pending', request_kind: 'app', target_type: 'app', subject: 'putty.exe', app_process_name: 'putty.exe', app_sha256: 'a'.repeat(64), app_display_name: 'PuTTY', reason: 'Xin mở PuTTY', created_at: 1700000010},
            {request_id: 'r-leg', status: 'pending', request_kind: 'legacy_website', reason: 'Con nghĩ trang này bị chặn nhầm: facebook.com', created_at: 1700000000},
        ],
        onSubmitReview: p => calls.push(p),
    });
    const ctxNodes = walk(ctxHolder);
    assert.equal(ctxHolder.textContent.includes('Khi xác nhận'), false);
    assert.equal(ctxNodes.some(el => el.tag === 'select' && el.attributes?.['aria-label'] === 'Chọn cách xử lý yêu cầu'), false);
    assert.ok(ctxNodes.some(el => el.tag === 'button' && el.textContent === 'Tặng thêm 15 phút'));
    assert.ok(ctxNodes.some(el => el.tag === 'button' && el.textContent === 'Mở khóa máy'));
    const appAllowBtn = ctxNodes.find(el => el.tag === 'button' && el.textContent === 'Cho phép ứng dụng');
    assert.ok(appAllowBtn);
    appAllowBtn.onclick();
    assert.equal(calls[0].action, 'allow_app');
    assert.equal(calls[0].processName, 'putty.exe');
    assert.equal(calls[0].sha256, 'a'.repeat(64));
    // Legacy website request requires explicit confirmation (never silently pre-fills facebook.com)
    const legacyDomainInput = ctxNodes.find(el => el.tag === 'input' && el.attributes?.['aria-label'] === 'Tên miền được duyệt');
    assert.ok(legacyDomainInput && legacyDomainInput.value === '', 'Legacy request must not silently guess domain into input');
});

test('Phase 4B.2 Child Web UI consistency: login, hero, extension, schedule, reports, structured requests, rules, and audit history', async () => {
    dom();
    const fs = require('node:fs/promises');
    const walk = el => [el, ...el.childNodes.flatMap(n => n instanceof Element ? walk(n) : [])];

    // 1. Child Login & HTML markup checks (index.html === v1.html)
    const childHtml = await fs.readFile(path.join(root, 'child-app/index.html'), 'utf8');
    const childV1Html = await fs.readFile(path.join(root, 'child-app/v1.html'), 'utf8');
    assert.equal(childHtml, childV1Html);
    assert.match(childHtml, /<h2>Đăng nhập<\/h2>/);
    assert.equal(childHtml.includes('Chào em! Đăng nhập nhé'), false);
    assert.match(childHtml, /Đã điền mã thiết bị/);
    assert.match(childHtml, /Đổi thiết bị/);
    assert.match(childHtml, /Quên mã PIN\? Nhờ bố mẹ đặt lại nhé\./);
    assert.equal(childHtml.includes('Gửi lời nhắn xin bố mẹ thêm thời gian'), false);
    assert.equal(childHtml.includes('Nhờ bố mẹ mở trang web học tập bị chặn'), false);
    assert.match(childHtml, /Lời nhắn của con/);
    assert.equal(childHtml.includes('Lời nhắn của em'), false);
    assert.equal(childHtml.includes('Lịch sử sử dụng của em'), false);
    assert.match(childHtml, /id="child-ext-status"/);
    assert.match(childHtml, /id="request-appeal-fields"/);

    const {
        renderHomeHero,
        renderTodayScheduleCard,
        renderHomeRecentUpdates,
        renderMyUsage,
        renderMyRequestsHistory,
        renderMyRules,
        formatChildAuditItem,
        sortRequestsNewestFirst,
    } = await moduleAt('child-app/child-views.js');
    const {normalizeDomainInput, submitChildRequest} = await moduleAt('child-app/request-submit.js');

    // 2. Home hero: human duration, 2 equal cards (no "Mức đã dùng"), simplified badges
    const hero = new Element('section');
    renderHomeHero(hero, {
        report: {
            timezone: 'Asia/Ho_Chi_Minh',
            today_quota: {
                remaining_seconds: 6 * 3600 + 21 * 60,
                used_seconds: 19 * 60,
                effective_limit_seconds: 6 * 3600 + 40 * 60,
                grant_seconds: 0,
                weekly_schedule: '1'.repeat(336),
                has_telemetry: true,
            },
        },
        devices: [{id: 'd1', last_seen: Date.now() / 1000}],
        policy: {timezone: 'Asia/Ho_Chi_Minh', weekly_schedule: '1'.repeat(336)},
    });
    assert.match(hero.textContent, /6 giờ 21 phút/);
    assert.match(hero.textContent, /6 giờ 40 phút/);
    assert.match(hero.textContent, /19 phút/);
    assert.match(hero.textContent, /Máy tính hoạt động/);
    assert.match(hero.textContent, /Trong giờ được phép/);
    assert.equal(hero.textContent.includes('Mức đã dùng'), false);
    assert.equal(walk(hero).filter(n => n.attributes?.class === 'child-metric-tile').length, 2);

    // 3. Today's schedule: preserves allowed segments and renders separate current-time pin
    const sched = new Element('section');
    renderTodayScheduleCard(sched, {
        report: {timezone: 'Asia/Ho_Chi_Minh', today_quota: {weekly_schedule: '1'.repeat(336)}},
        policy: {timezone: 'Asia/Ho_Chi_Minh', weekly_schedule: '1'.repeat(336)},
    });
    const schedNodes = walk(sched);
    assert.equal(schedNodes.filter(n => (n.attributes?.class || '').includes('child-slot allowed')).length, 48);
    assert.equal(schedNodes.some(n => (n.attributes?.class || '').includes('child-now-pin')), true);
    assert.match(sched.textContent, /Khung giờ được phép: 00:00 – 24:00/);

    // 4. Recent updates & Request history: newest-first, target chips, truthful child statuses
    const reqList = [
        {request_id: 'r1', status: 'approved', reason: 'Old approved', created_at: 1700000100, feedback: 'oke con'},
        {request_id: 'r2', status: 'answered', reason: 'Middle reply', created_at: 1700000200, feedback: 'Để bố mẹ xem nhé'},
        {request_id: 'r3', status: 'denied', domain: 'facebook.com', target_type: 'domain', reason: 'Newest denied', created_at: 1700000300, feedback: 'Không được'},
        {request_id: 'r4', status: 'pending', target_type: 'app', app_process_name: 'putty.exe', app_display_name: 'PuTTY', reason: 'Pending app', created_at: 1700000400},
    ];
    assert.deepEqual(sortRequestsNewestFirst(reqList).map(r => r.request_id), ['r4', 'r3', 'r2', 'r1']);
    const homeRecent = new Element('section');
    renderHomeRecentUpdates(homeRecent, {requests: reqList, onSeeAll: () => {}});
    assert.match(homeRecent.textContent, /Yêu cầu gần đây/);
    assert.equal(homeRecent.textContent.includes('Phản hồi & Yêu cầu gần đây'), false);
    assert.match(homeRecent.textContent, /Ứng dụng: PuTTY/);
    assert.match(homeRecent.textContent, /Trang web: facebook\.com/);
    assert.match(homeRecent.textContent, /Bố mẹ đã phản hồi/);

    const fullHist = new Element('div');
    renderMyRequestsHistory(fullHist, reqList);
    const renderedReasons = walk(fullHist).filter(n => n.attributes?.class === 'child-req-text').map(n => n.textContent);
    assert.deepEqual(renderedReasons, ['Pending app', 'Newest denied', 'Middle reply', 'Old approved']);

    // 5. Usage reports: 7-day hides weekly totals, 28-day shows weekly totals; apps filter system/background & disambiguate legacy
    const baseUsageReport = {
        days: 7,
        has_telemetry: true,
        today_quota: {used_seconds: 1200, has_telemetry: true},
        daily: [
            {day: '2026-12-23', overall_seconds: 0, has_telemetry: false},
            {day: '2026-12-28', overall_seconds: 12480, has_telemetry: true},
            {day: '2026-12-29', overall_seconds: 1200, has_telemetry: true},
        ],
        weekly: [
            {week_start: '2026-12-21', overall_seconds: 0},
            {week_start: '2026-12-28', overall_seconds: 13680},
        ],
        top_apps: [
            {subject: 'msedge.exe', duration_sec: 3420},
            {subject: 'msedge.exe', duration_sec: 2460, sha256: 'a'.repeat(64)},
            {subject: 'WindowsTerminal.exe', duration_sec: 420, sha256: 'b'.repeat(64)},
            {subject: 'ogk-agent.exe', duration_sec: 2160, sha256: 'c'.repeat(64)},
            {subject: 'explorer.exe', duration_sec: 1440},
            {subject: 'SearchHost.exe', duration_sec: 300},
        ],
        top_domains: [{subject: 'example.com', duration_sec: 360}],
    };
    const usage7 = new Element('div');
    renderMyUsage(usage7, baseUsageReport);
    assert.match(usage7.textContent, /Thời gian sử dụng/);
    assert.equal(usage7.textContent.includes('Hôm nay em đã dùng gì'), false);
    assert.equal(usage7.textContent.includes('Tổng theo tuần'), false, '7-day view should not display redundant weekly aggregation');
    assert.match(usage7.textContent, /3 giờ 48 phút/);
    assert.match(usage7.textContent, /Ứng dụng dùng nhiều nhất/);
    assert.match(usage7.textContent, /Windows Terminal/);
    assert.match(usage7.textContent, /\(dữ liệu cũ\)/);
    assert.match(usage7.textContent, /Ứng dụng hệ thống & nền \(3\)/);
    assert.match(usage7.textContent, /Thời gian trên trang web/);
    assert.equal(usage7.textContent.includes('Top 10 ứng dụng em dùng nhiều'), false);
    assert.equal(usage7.textContent.includes('Top 10 trang web em truy cập nhiều'), false);
    assert.match(usage7.textContent, /Quyền riêng tư của con/);
    const usage7Nodes = walk(usage7);
    const webFill = usage7Nodes.find(n => (n.attributes?.class || '').includes('rank-fill tone-amber'));
    assert.ok(webFill, 'Website bars must use amber tone matching Parent Dashboard');

    const usage28 = new Element('div');
    renderMyUsage(usage28, {...baseUsageReport, days: 28});
    assert.match(usage28.textContent, /Tổng theo tuần/, '28-day view preserves weekly totals');

    // 6. Structured request submission helpers (time, domain normalization, app)
    assert.equal(normalizeDomainInput('https://Vi.Wikipedia.ORG/wiki/Test?x=1'), 'vi.wikipedia.org');
    assert.equal(normalizeDomainInput('192.168.1.10'), '');
    assert.equal(normalizeDomainInput('not a domain'), '');
    const sent = [];
    const mockApi = {async call(p, body) { sent.push({p, body}); return {request_id: 'req-new', status: 'pending'}; }};
    const timeRes = await submitChildRequest({
        api: mockApi, childId: 'c1', form: {reset() {}}, reasonInput: {value: 'Xin thêm 15 phút làm bài'},
        submitButton: {disabled: false}, feedbackEl: new Element('p'), reauthButton: {hidden: true},
        setStatus() {}, refresh: async () => {}, requestContext: {targetType: 'time'},
    });
    assert.equal(timeRes.submitted, true);
    assert.equal(sent[0].body.target_type, 'time');

    const appRes = await submitChildRequest({
        api: mockApi, childId: 'c1', form: {reset() {}}, reasonInput: {value: ''},
        submitButton: {disabled: false}, feedbackEl: new Element('p'), reauthButton: {hidden: true},
        setStatus() {}, refresh: async () => {},
        requestContext: {targetType: 'app', processName: 'putty.exe', displayName: 'PuTTY'},
    });
    assert.equal(appRes.submitted, true);
    assert.equal(sent[1].body.target_type, 'app');
    assert.equal(sent[1].body.process_name, 'putty.exe');
    assert.match(sent[1].body.reason, /PuTTY/);

    // 7. Rules & Child-friendly Audit History
    const rulesEl = new Element('div');
    renderMyRules(rulesEl, {
        policyEnvelope: {
            published: true,
            policy: {
                policy_version: 21,
                timezone: 'Asia/Ho_Chi_Minh',
                daily_quotas: {weekday_seconds: 24000, weekend_seconds: 7200},
                weekly_schedule: '1'.repeat(336),
                nt6_allowlist: {school_portals: ['moet.gov.vn'], hotline_domain: 'tongdai111.vn'},
                app_group_rules: [],
                category_rules: [
                    {category: 'education', action: 'allow', daily_limit_seconds: null},
                    {category: 'entertainment', action: 'allow', daily_limit_seconds: 1800},
                    {category: 'age_inappropriate', action: 'block', daily_limit_seconds: null},
                    {category: 'unclassified', action: 'allow', daily_limit_seconds: null},
                ],
                app_rules: [{process_name: 'putty.exe', action: 'block'}],
                domain_rules: [{domain: 'wikipedia.org', action: 'allow', daily_limit_seconds: 1800}],
            },
        },
        audit: [
            {
                ts: '2026-12-28T16:45:00Z', actor: {role: 'parent'}, action: 'policy_changed',
                before: {policy: {policy_version: 20, daily_quotas: {weekday_seconds: 12000, weekend_seconds: 7200}, weekly_schedule: '1'.repeat(336), app_rules: [], domain_rules: [], category_rules: [], app_group_rules: [], nt6_allowlist: {school_portals: []}}},
                after: {policy: {policy_version: 21, daily_quotas: {weekday_seconds: 24000, weekend_seconds: 7200}, weekly_schedule: '1'.repeat(336), app_rules: [], domain_rules: [], category_rules: [], app_group_rules: [], nt6_allowlist: {school_portals: []}}},
            },
            {
                ts: '2026-12-28T16:46:00Z', actor: {role: 'parent'}, action: 'policy_changed',
                before: {policy: {policy_version: 19, daily_quotas: {weekday_seconds: 12000, weekend_seconds: 7200}, weekly_schedule: '1'.repeat(336), app_rules: [{process_name: 'putty.exe', sha256: 'a'.repeat(64), action: 'allow'}], domain_rules: [], category_rules: [], app_group_rules: [], nt6_allowlist: {school_portals: []}}},
                after: {policy: {policy_version: 20, daily_quotas: {weekday_seconds: 12000, weekend_seconds: 7200}, weekly_schedule: '1'.repeat(336), app_rules: [{process_name: 'putty.exe', sha256: 'a'.repeat(64), action: 'block'}], domain_rules: [], category_rules: [], app_group_rules: [], nt6_allowlist: {school_portals: []}}},
            },
            {
                ts: '2026-12-28T16:47:00Z', actor: {role: 'parent'}, action: 'request_reviewed',
                before: {request_status: 'pending'}, after: {request_status: 'denied', command_action: 'deny'},
            },
            {
                ts: '2026-12-28T16:58:00Z', actor: {role: 'parent'}, action: 'pairing_created',
            },
        ],
    });
    assert.equal(rulesEl.textContent.includes('Giới hạn giúp em cân bằng'), false);
    assert.match(rulesEl.textContent, /6 giờ 40 phút \/ ngày/);
    assert.match(rulesEl.textContent, /Ứng dụng & Trang web/);
    assert.equal(rulesEl.textContent.includes('Giải trí phù hợp'), false);
    assert.equal(rulesEl.textContent.includes('Trang web khác'), false);
    assert.equal(rulesEl.textContent.includes('Nội dung không phù hợp lứa tuổi'), false);
    assert.match(rulesEl.textContent, /Chưa phân loại/);
    assert.match(rulesEl.textContent, /Không phù hợp lứa tuổi/);
    assert.match(rulesEl.textContent, /Thay đổi giới hạn ngày thường/);
    assert.match(rulesEl.textContent, /3 giờ 20 phút → 6 giờ 40 phút/);
    assert.match(rulesEl.textContent, /Chặn ứng dụng PuTTY/);
    assert.match(rulesEl.textContent, /Được phép → Đang chặn/);
    assert.equal(rulesEl.textContent.includes('phiên bản 20'), false);
    assert.equal(rulesEl.textContent.includes('Từ chối yêu cầu'), false);
    assert.equal(rulesEl.textContent.includes('2 quy tắc → 2 quy tắc'), false);
    assert.equal(rulesEl.textContent.includes('ẩn để bảo mật'), false);

    // Honest legacy audit fallback without fabricating before/after
    const legacyFormatted = formatChildAuditItem({action: 'policy_changed', before: null, after: {policy_version: 4}});
    assert.equal(legacyFormatted.title, 'Cập nhật quy tắc sử dụng');
    assert.deepEqual(legacyFormatted.lines, []);
});

test('Phase 5A Step 2 (P5-P1-04 & P5-P2-07): honest site_limit/schedule inbox actions and per-day browser telemetry display', async () => {
    const {
        classifyRequestKind,
        renderUnifiedRequestsInbox,
        renderActivityReports,
    } = await moduleAt('parent-app/parent-views.js');
    const walk = root => {
        const out = [root];
        for (const child of root.childNodes || []) {
            if (child && typeof child === 'object') out.push(...walk(child));
        }
        return out;
    };

    // 1. P5-P1-04: site_limit (expired) and schedule (curfew) expose only honest reply/deny actions
    assert.equal(classifyRequestKind('Xin thêm giờ', {request_kind: 'site_limit', block_kind: 'expired', domain: 'youtube.com'}).workflowKind, 'site_limit');
    assert.equal(classifyRequestKind('Ngoài giờ', {request_kind: 'schedule', block_kind: 'curfew'}).workflowKind, 'schedule');

    const inbox = new Element('div');
    renderUnifiedRequestsInbox(inbox, {
        filter: 'pending',
        childName: 'Bé An',
        devices: [{id: 'd1', name: 'PC'}],
        requests: [
            {
                request_id: 'req-exp',
                status: 'pending',
                device_id: 'd1',
                request_kind: 'site_limit',
                block_kind: 'expired',
                target_type: 'domain',
                domain: 'youtube.com',
                reason: 'Cho con thêm thời gian xem YouTube',
                created_at: 1700000500,
            },
            {
                request_id: 'req-curf',
                status: 'pending',
                device_id: 'd1',
                request_kind: 'schedule',
                block_kind: 'curfew',
                reason: 'Cho con dùng thêm ngoài lịch',
                created_at: 1700000400,
            },
        ],
        onSubmitReview: () => {},
    });
    const actions = walk(inbox)
        .filter(n => n.attributes?.['data-review-action'])
        .map(n => n.attributes['data-review-action']);
    assert.deepEqual(actions, ['reply', 'deny', 'reply', 'deny']);
    assert.match(inbox.textContent, /Trang web:/);
    assert.match(inbox.textContent, /youtube\.com/);
    assert.match(inbox.textContent, /Hết giờ trang web/);
    assert.match(inbox.textContent, /Ngoài giờ cho phép/);

    // 2. P5-P2-07: per-day has_browser_telemetry renders '—' on days without browser telemetry and '0' on days with it
    const reportEl = new Element('div');
    renderActivityReports(reportEl, {
        subtab: 'usage',
        report: {
            days: 2,
            start: '2026-06-19',
            has_telemetry: true,
            has_browser_telemetry: true,
            daily: [
                {
                    day: '2026-06-19',
                    overall_seconds: 1200,
                    app_seconds: 1200,
                    domain_seconds: 0,
                    blocked_apps: 0,
                    blocked_web_navigations: 0,
                    has_telemetry: true,
                    has_browser_telemetry: false,
                },
                {
                    day: '2026-06-20',
                    overall_seconds: 1800,
                    app_seconds: 1200,
                    domain_seconds: 600,
                    blocked_apps: 0,
                    blocked_web_navigations: 0,
                    has_telemetry: true,
                    has_browser_telemetry: true,
                },
            ],
            weekly: [],
        },
    });
    const trs = walk(reportEl).filter(n => n.tag === 'tr').slice(1); // skip header
    // Reversed order: 2026-06-20 first (has browser telemetry -> '0'), 2026-06-19 second (no browser telemetry -> '—')
    const day20Cells = trs[0].childNodes.map(td => td.textContent);
    const day19Cells = trs[1].childNodes.map(td => td.textContent);
    assert.equal(day20Cells[5], '0');
    assert.equal(day19Cells[5], '—');
});

test('Phase 5A Step 3 (P5-P1-08 & P5-P2-06): ProcessName parity, error tab routing, overview request ordering, inventory isolation & state guards', async () => {
    dom();
    const {PolicyEditor, PROCESS_NAME_RE} = await moduleAt('parent-app/policy-editor.js');
    const {renderOverview, renderActivityReports, renderUnifiedRequestsInbox} = await moduleAt('parent-app/parent-views.js');
    const {renderMyUsage} = await moduleAt('child-app/child-views.js');

    // 1. P5-P1-08: PROCESS_NAME_RE matches backend ProcessName contract (spaces, +, (), digits, _, -, .)
    for (const validProc of ['Notepad++.exe', 'My App (x64).exe', 'Sublime Text.exe', '7zFM.exe', 'app_v1.2-beta.EXE', 'a.exe']) {
        assert.equal(PROCESS_NAME_RE.test(validProc), true, `Expected valid process name: ${validProc}`);
    }
    for (const badProc of ['C:\\Program Files\\app.exe', '../evil.exe', 'dir/app.exe', '.hidden.exe', '-dash.exe', 'app.bat', `${'a'.repeat(124)}.exe`, '']) {
        assert.equal(PROCESS_NAME_RE.test(badProc), false, `Expected invalid process name: ${badProc}`);
    }

    // PolicyEditor.validateBeforePublish accepts valid Windows .exe names (both manual & inventory) and rejects paths
    const form = {elements: Object.fromEntries(['weekday', 'weekend', 'key_id', 'schools'].map(n => [n, {value: ''}]))};
    const editor = new PolicyEditor(form);
    const categories = ['education', 'entertainment', 'social', 'games', 'age_inappropriate', 'unclassified'];
    const basePolicy = {
        policy_id: 'old', parent_id: 'parent', child_id: 'child', device_id: 'device', policy_version: 1,
        key_id: 'lab', timezone: 'Asia/Ho_Chi_Minh', daily_quotas: {weekday_seconds: 3600, weekend_seconds: 7200},
        weekly_schedule: '1'.repeat(336),
        app_rules: [
            {process_name: 'Notepad++.exe', sha256: 'a'.repeat(64), action: 'allow', daily_limit_seconds: null},
            {process_name: 'My App (x64).exe', sha256: 'b'.repeat(64), action: 'block', daily_limit_seconds: null},
        ],
        app_group_rules: [],
        domain_rules: [],
        category_rules: categories.map(category => ({category, action: 'allow', daily_limit_seconds: null})),
        nt6_allowlist: {school_portals: ['moet.gov.vn'], hotline_domain: 'tongdai111.vn', os_emergency: true},
        safesearch: [],
    };
    editor.load({published: true, policy: basePolicy});
    assert.deepEqual(editor.validateBeforePublish(), {ok: true});

    // Rejects path-like executable name
    editor.load({
        published: true,
        policy: {
            ...basePolicy,
            app_rules: [{process_name: 'C:\\Windows\\notepad.exe', sha256: 'a'.repeat(64), action: 'block', daily_limit_seconds: null}],
        },
    });
    const badPathRes = editor.validateBeforePublish();
    assert.equal(badPathRes.ok, false);
    assert.equal(badPathRes.tab, 'apps-web');
    assert.equal(badPathRes.subtab, 'apps');

    // 2. P5-P2-06: app_group validation routes to 'screen-time' and category validation routes to 'apps-web'/'categories'
    editor.load({
        published: true,
        policy: {
            ...basePolicy,
            app_group_rules: [
                {group: 'games', daily_limit_seconds: 1800},
                {group: 'games', daily_limit_seconds: 3600},
            ],
        },
    });
    const dupGroupRes = editor.validateBeforePublish();
    assert.equal(dupGroupRes.ok, false);
    assert.equal(dupGroupRes.tab, 'screen-time');
    assert.equal(dupGroupRes.subtab, undefined);

    editor.load({
        published: true,
        policy: {
            ...basePolicy,
            category_rules: categories.map(category => ({
                category,
                action: 'allow',
                daily_limit_seconds: category === 'games' ? 999999 : null,
            })),
        },
    });
    const badCatRes = editor.validateBeforePublish();
    assert.equal(badCatRes.ok, false);
    assert.equal(badCatRes.tab, 'apps-web');
    assert.equal(badCatRes.subtab, 'categories');

    // 3. P5-P2-06: Parent Overview renders pending requests NEWEST-FIRST (not reversed oldest-first)
    const reqCard = new Element('div');
    const quotaCards = new Element('div');
    renderOverview({
        onboardingEl: new Element('div'),
        offlineBannerEl: new Element('div'),
        activeContentEl: new Element('div'),
        quickControlsEl: new Element('div'),
        contextSubEl: new Element('div'),
        quotaCardsEl: quotaCards,
        policyPillEl: new Element('div'),
        chartCardEl: new Element('div'),
        appsCardEl: new Element('div'),
        requestsCardEl: reqCard,
        childrenCount: 1,
        childName: 'An',
        devices: [{id: 'd1', name: 'PC', last_seen: Date.now() / 1000}],
        report: {days: 7, has_telemetry: true, has_browser_telemetry: false, blocked_attempts: 2, daily: [], top_apps: []},
        requests: [
            {request_id: 'r-newest', status: 'pending', reason: 'Yêu cầu mới nhất', created_at: 1700003000},
            {request_id: 'r-mid', status: 'pending', reason: 'Yêu cầu ở giữa', created_at: 1700002000},
            {request_id: 'r-old', status: 'pending', reason: 'Yêu cầu cũ hơn', created_at: 1700001000},
            {request_id: 'r-oldest', status: 'pending', reason: 'Yêu cầu cũ nhất', created_at: 1700000000},
        ],
        selectedDevice: {id: 'd1', name: 'PC', last_seen: Date.now() / 1000},
        policyEnvelope: {published: true, policy: basePolicy},
    });
    const walk = n => [n, ...(n.childNodes || []).flatMap(c => typeof c === 'string' ? [] : walk(c))];
    const overviewTexts = walk(reqCard)
        .filter(n => n.attributes?.class === 'compact-list-text')
        .map(n => n.textContent);
    assert.deepEqual(overviewTexts, ['Yêu cầu mới nhất', 'Yêu cầu ở giữa', 'Yêu cầu cũ hơn']);
    assert.match(quotaCards.textContent, /Chưa có dữ liệu chặn từ trình duyệt/);

    // 4. P5-P2-06: Inbox isolates deviceApps to matching selectedDeviceId (never leaks Device A's hash onto Device B's request)
    const inboxOtherDev = new Element('div');
    renderUnifiedRequestsInbox(inboxOtherDev, {
        filter: 'pending',
        selectedDeviceId: 'dev-A',
        devices: [{id: 'dev-A', name: 'Máy A'}, {id: 'dev-B', name: 'Máy B'}],
        deviceApps: [{process_name: 'game.exe', sha256: 'a'.repeat(64), display_name: 'Game A'}],
        requests: [{
            request_id: 'req-dev-b',
            status: 'pending',
            device_id: 'dev-B',
            request_kind: 'app',
            target_type: 'app',
            app_process_name: 'game.exe',
            reason: 'Mở game trên Máy B',
            created_at: 1700004000,
        }],
        onSubmitReview: () => {},
    });
    assert.doesNotMatch(inboxOtherDev.textContent, /Đã xác minh · ID aaaaaaaa/);

    const inboxSameDev = new Element('div');
    renderUnifiedRequestsInbox(inboxSameDev, {
        filter: 'pending',
        selectedDeviceId: 'dev-A',
        devices: [{id: 'dev-A', name: 'Máy A'}],
        deviceApps: [{process_name: 'game.exe', sha256: 'a'.repeat(64), display_name: 'Game A'}],
        requests: [{
            request_id: 'req-dev-a',
            status: 'pending',
            device_id: 'dev-A',
            request_kind: 'app',
            target_type: 'app',
            app_process_name: 'game.exe',
            reason: 'Mở game trên Máy A',
            created_at: 1700004000,
        }],
        onSubmitReview: () => {},
    });
    assert.match(inboxSameDev.textContent, /Đã xác minh · ID aaaaaaaa/);

    // 5. Step 2 Web check: Top-10 user apps preserved alongside system apps & 0 vs unavailable browser telemetry
    const mixedApps = [
        ...Array.from({length: 10}, (_, i) => ({subject: `userapp${i + 1}.exe`, duration_sec: 1000 - i * 10})),
        {subject: 'explorer.exe', duration_sec: 5000},
        {subject: 'shellexperiencehost.exe', duration_sec: 4000},
    ];
    const appsReportEl = new Element('div');
    renderActivityReports(appsReportEl, {
        subtab: 'apps',
        report: {days: 7, start: '2026-06-14', has_telemetry: true, has_browser_telemetry: true, daily: [], top_apps: mixedApps},
    });
    const primaryRankNames = walk(appsReportEl)
        .filter(n => n.attributes?.class === 'rank-name')
        .map(n => n.textContent);
    assert.ok(primaryRankNames.includes('Userapp10'), '10th user app must remain visible');
    assert.match(appsReportEl.textContent, /Ứng dụng hệ thống & nền \(2\)/);

    const domainsUnavailableEl = new Element('div');
    renderActivityReports(domainsUnavailableEl, {
        subtab: 'domains',
        report: {days: 7, start: '2026-06-14', has_telemetry: true, has_browser_telemetry: false, daily: [], top_domains: [], category_seconds: {}},
    });
    assert.match(domainsUnavailableEl.textContent, /cần bật tiện ích trình duyệt/);

    const domainsZeroEl = new Element('div');
    renderActivityReports(domainsZeroEl, {
        subtab: 'domains',
        report: {days: 7, start: '2026-06-14', has_telemetry: true, has_browser_telemetry: true, daily: [], top_domains: [], category_seconds: {}},
    });
    assert.match(domainsZeroEl.textContent, /Không có thời lượng duyệt web nào/);

    const childUsageEl = new Element('div');
    renderMyUsage(childUsageEl, {
        days: 7,
        has_telemetry: true,
        has_browser_telemetry: false,
        daily: [{day: '2026-06-20', overall_seconds: 600, has_telemetry: true}],
        top_apps: mixedApps,
        top_domains: [],
    }, [{id: 'd1', last_seen: Date.now() / 1000}]);
    assert.match(childUsageEl.textContent, /Userapp10/);
    assert.match(childUsageEl.textContent, /cần kết nối tiện ích trình duyệt/);

    // 6. P5-P2-06 script.js & child-app/v1.js state-management invariants
    const parentScript = await fs.readFile(path.join(root, 'parent-app/script.js'), 'utf8');
    assert.match(parentScript, /function isPolicyNavigationButton\(button\)/);
    assert.match(parentScript, /button\.getAttribute\?\.\('role'\) === 'tab'/);
    assert.match(parentScript, /Boolean\(button\.dataset\?\.scheduleMode\)/);
    assert.match(parentScript, /let policyGeneration = 0;\s*let commandsGeneration = 0;\s*let deviceAppsGeneration = 0;/);
    assert.match(parentScript, /function resetDeviceScopedState\(\)/);
    assert.match(parentScript, /function resetParentSessionWorkspace\(/);
    assert.match(parentScript, /seq !== deviceAppsGeneration \|\| selectedChild !== child\.value \|\| id !== device\.value/);
    assert.match(parentScript, /seq !== policyGeneration \|\| selectedChild !== child\.value \|\| id !== device\.value/);
    assert.match(parentScript, /seq !== commandsGeneration \|\| selectedChild !== child\.value \|\| selected !== device\.value/);
    assert.match(parentScript, /if \(latestRequests\.length && !hasActiveRequestDraft\(requestControlsEl\)\) \{\s*renderRequestsInboxView\(\);/);

    const childScript = await fs.readFile(path.join(root, 'child-app/v1.js'), 'utf8');
    assert.match(childScript, /latestBlockedDomains = \[\];\s*latestBlockedApps = \[\];/);
});

test('Phase 5A Step 3.1: Vietnamese date/time parsing, household timezone, 90-day report boundaries, schedule exception validation, unified disclosures, and expandable audit rows', async () => {
    dom();
    const dt = await moduleAt('backend/app/assets/vi-datetime.js');
    const {renderAuditHistory, renderOverview} = await moduleAt('parent-app/parent-views.js');

    // 1. Strict dd/mm/yyyy parsing (never swapped to mm/dd/yyyy)
    const june5 = dt.parseViDate('05/06/2026');
    assert.equal(june5.ok, true);
    assert.equal(june5.iso, '2026-06-05');
    assert.equal(june5.day, 5);
    assert.equal(june5.month, 6);

    const june13 = dt.parseViDate('13/06/2026');
    assert.equal(june13.ok, true);
    assert.equal(june13.iso, '2026-06-13');

    // Invalid calendar dates & leap-year checks
    assert.equal(dt.parseViDate('31/02/2026').ok, false);
    assert.equal(dt.parseViDate('29/02/2025').ok, false);
    assert.equal(dt.parseViDate('29/02/2026').ok, false);
    assert.equal(dt.parseViDate('29/02/2100').ok, false);
    assert.equal(dt.parseViDate('29/02/2024').ok, true);
    assert.equal(dt.parseViDate('29/02/2024').iso, '2024-02-29');
    assert.equal(dt.parseViDate('29/02/2028').ok, true);
    assert.equal(dt.parseViDate('31/04/2026').ok, false);
    assert.equal(dt.parseViDate('05/06').ok, false); // incomplete typing

    // Month & year rollover
    assert.equal(dt.addDaysIso('2026-01-31', 1), '2026-02-01');
    assert.equal(dt.addDaysIso('2026-12-31', 1), '2027-01-01');
    assert.equal(dt.addDaysIso('2026-01-01', -1), '2025-12-31');
    assert.equal(dt.addDaysIso('2026-03-01', -1), '2026-02-28');
    assert.equal(dt.addDaysIso('2024-03-01', -1), '2024-02-29');

    // 2. Household timezone vs UTC / browser timezone (fixed instant: 2026-12-28T20:30:00Z = 29/12/2026 03:30 in Asia/Ho_Chi_Minh, 28/12/2026 15:30 in America/New_York)
    const fixedInstant = new Date('2026-12-28T20:30:00Z');
    assert.equal(dt.getTodayInTimeZone('Asia/Ho_Chi_Minh', fixedInstant), '2026-12-29');
    assert.equal(dt.getTodayInTimeZone('America/New_York', fixedInstant), '2026-12-28');
    assert.equal(dt.getTodayInTimeZone('UTC', fixedInstant), '2026-12-28');

    // Strictly 24-hour dd/mm/yyyy, HH:mm across both locales (never AM/PM)
    assert.equal(dt.formatDateTimeInTimeZone(fixedInstant.toISOString(), 'Asia/Ho_Chi_Minh'), '29/12/2026, 03:30');
    assert.equal(dt.formatDateTimeInTimeZone(fixedInstant.toISOString(), 'America/New_York'), '28/12/2026, 15:30');
    assert.doesNotMatch(dt.formatDateTimeInTimeZone(fixedInstant.toISOString(), 'America/New_York'), /AM|PM/i);

    // 24-hour time parser rejects AM/PM & invalid hours
    assert.equal(dt.parseViTime24('21:30').ok, true);
    assert.equal(dt.parseViTime24('00:00').ok, true);
    assert.equal(dt.parseViTime24('23:59').ok, true);
    assert.equal(dt.parseViTime24('24:00').ok, false);
    assert.equal(dt.parseViTime24('09:30 PM').ok, false);
    assert.equal(dt.parseViTime24('12:60').ok, false);

    // 3. Report custom range 90-day boundary validation (today = 2026-12-29; earliest = 2026-10-01)
    const todayIso = '2026-12-29';
    assert.equal(dt.addDaysIso(todayIso, -89), '2026-10-01');
    // 7-day range: valid 01/10/2026 .. 23/12/2026
    assert.equal(dt.validateReportCustomRange({startText: '01/10/2026', days: 7, todayIso}).ok, true);
    assert.equal(dt.validateReportCustomRange({startText: '23/12/2026', days: 7, todayIso}).ok, true);
    assert.equal(dt.validateReportCustomRange({startText: '30/09/2026', days: 7, todayIso}).ok, false);
    assert.equal(dt.validateReportCustomRange({startText: '24/12/2026', days: 7, todayIso}).ok, false);
    assert.equal(dt.validateReportCustomRange({startText: '29/12/2026', days: 7, todayIso}).ok, false);
    // 28-day range: valid 01/10/2026 .. 02/12/2026
    assert.equal(dt.validateReportCustomRange({startText: '01/10/2026', days: 28, todayIso}).ok, true);
    assert.equal(dt.validateReportCustomRange({startText: '02/12/2026', days: 28, todayIso}).ok, true);
    assert.equal(dt.validateReportCustomRange({startText: '03/12/2026', days: 28, todayIso}).ok, false);
    // 90-day custom disallowed (only preset)
    assert.equal(dt.validateReportCustomRange({startText: '01/10/2026', days: 90, todayIso}).ok, false);

    // 4. Schedule exception timezone-accurate ISO conversion & future/7-day validation
    const nowFixed = new Date('2026-12-29T10:00:00Z'); // 17:00 in Asia/Ho_Chi_Minh
    const validExc = dt.validateScheduleException({
        dateText: '29/12/2026',
        timeText: '21:30',
        timeZone: 'Asia/Ho_Chi_Minh',
        now: nowFixed,
    });
    assert.equal(validExc.ok, true);
    assert.equal(validExc.expiresAtIso, '2026-12-29T14:30:00.000Z'); // 21:30 UTC+7 = 14:30Z

    // Different timezone (America/New_York UTC-5 in winter): 29/12/2026 12:00 EST = 17:00Z
    const nyExc = dt.validateScheduleException({
        dateText: '29/12/2026',
        timeText: '12:00',
        timeZone: 'America/New_York',
        now: nowFixed,
    });
    assert.equal(nyExc.ok, true);
    assert.equal(nyExc.expiresAtIso, '2026-12-29T17:00:00.000Z');

    // Past & >7-day rejected
    assert.equal(dt.validateScheduleException({dateText: '29/12/2026', timeText: '16:59', timeZone: 'Asia/Ho_Chi_Minh', now: nowFixed}).ok, false);
    assert.equal(dt.validateScheduleException({dateText: '29/12/2026', timeText: '17:00', timeZone: 'Asia/Ho_Chi_Minh', now: nowFixed}).ok, false);
    assert.equal(dt.validateScheduleException({dateText: '05/01/2027', timeText: '17:00', timeZone: 'Asia/Ho_Chi_Minh', now: nowFixed}).ok, true);
    assert.equal(dt.validateScheduleException({dateText: '05/01/2027', timeText: '17:01', timeZone: 'Asia/Ho_Chi_Minh', now: nowFixed}).ok, false);

    // 5. Expandable audit rows: no repeated "Chi tiết kỹ thuật" in collapsed summary, chevron only when expandable, preserves open state across background refresh
    const auditBox = new Element('div');
    auditBox.dataset = {};
    const sampleAudit = [
        {
            id: 'aud-1',
            ts: '2026-12-29T10:00:00Z',
            action: 'policy_changed',
            actor: {role: 'parent'},
            source_ip: '192.168.64.1',
            before: {policy_version: 1, weekday_seconds: 3600},
            after: {policy_version: 2, weekday_seconds: 5400, device_id: 'dev-1'},
        },
    ];
    renderAuditHistory(auditBox, sampleAudit, {childName: 'An', devices: [{id: 'dev-1', name: 'PC'}], timeZone: 'Asia/Ho_Chi_Minh'});
    const walk = n => [n, ...(n.childNodes || []).flatMap(c => typeof c === 'string' ? [] : walk(c))];
    const detailsEls = walk(auditBox).filter(n => n.tag === 'details');
    assert.equal(detailsEls.length, 1);
    const summaryEl = detailsEls[0].childNodes.find(n => n.tag === 'summary');
    assert.doesNotMatch(summaryEl.textContent, /Chi tiết kỹ thuật/, 'collapsed summary must not repeat Chi tiết kỹ thuật');
    assert.ok(walk(summaryEl).some(n => n.attributes?.class === 'audit-row-chevron'));
    assert.match(summaryEl.textContent, /29\/12\/2026, 17:00/);
    const bodyEl = detailsEls[0].childNodes.find(n => n.attributes?.class === 'audit-row-body');
    assert.match(bodyEl.textContent, /Chi tiết kỹ thuật/);
    assert.match(bodyEl.textContent, /192\.168\.64\.1/);

    // Simulate user expanding row, then background re-render in same context -> open state preserved
    detailsEls[0].open = true;
    auditBox.querySelectorAll = () => detailsEls;
    renderAuditHistory(auditBox, sampleAudit, {childName: 'An', devices: [{id: 'dev-1', name: 'PC'}], timeZone: 'Asia/Ho_Chi_Minh'});
    const reRendered = walk(auditBox).filter(n => n.tag === 'details');
    assert.equal(reRendered[0].attributes.open, '');

    // Switching context (different child or filter) resets open state
    auditBox.querySelectorAll = () => reRendered;
    reRendered[0].open = true;
    renderAuditHistory(auditBox, sampleAudit, {childName: 'Minh', devices: [{id: 'dev-1', name: 'PC'}], timeZone: 'Asia/Ho_Chi_Minh'});
    const afterSwitch = walk(auditBox).filter(n => n.tag === 'details');
    assert.equal(afterSwitch[0].attributes.open, undefined);

    // 6. Overview shows active applied schedule exception concisely when provided
    const quotaCards = new Element('div');
    renderOverview({
        onboardingEl: new Element('div'),
        offlineBannerEl: new Element('div'),
        activeContentEl: new Element('div'),
        quickControlsEl: new Element('div'),
        contextSubEl: new Element('div'),
        quotaCardsEl: quotaCards,
        policyPillEl: new Element('div'),
        chartCardEl: new Element('div'),
        appsCardEl: new Element('div'),
        requestsCardEl: new Element('div'),
        childrenCount: 1,
        childName: 'An',
        devices: [{id: 'd1', name: 'PC', last_seen: Date.now() / 1000}],
        report: {days: 7, has_telemetry: true, daily: [], top_apps: []},
        requests: [],
        selectedDevice: {id: 'd1', name: 'PC', last_seen: Date.now() / 1000},
        policyEnvelope: {published: true, policy: {policy_version: 1}},
        activeScheduleExceptionUntil: '2026-12-29T14:30:00Z',
        timeZone: 'Asia/Ho_Chi_Minh',
    });
    assert.match(quotaCards.textContent, /Ngoài lịch đến 29\/12\/2026, 21:30/);

    // 7. HTML, CSS & script invariants for Step 3.1
    const parentHtml = await fs.readFile(path.join(root, 'parent-app/index.html'), 'utf8');
    assert.doesNotMatch(parentHtml, /type="date"|type="datetime-local"/, 'Parent Web must not use locale-dependent native date/datetime-local inputs');
    assert.doesNotMatch(parentHtml, /Con cũng có thể xem lịch sử này trong Góc của con\./);
    assert.match(parentHtml, /id="open-exception-modal-btn"/);
    assert.match(parentHtml, /id="exception-modal-backdrop"/);
    assert.match(parentHtml, /Giới hạn thời gian mỗi ngày vẫn áp dụng\./);
    assert.match(parentHtml, /<option value="custom">Tùy chỉnh<\/option>/);
    assert.match(parentHtml, /id="apply-report-custom-btn"/);

    const parentCss = await fs.readFile(path.join(root, 'backend/app/assets/v1.css'), 'utf8');
    assert.match(parentCss, /\.quick-actions-grid\s*\{\s*display:\s*grid;\s*grid-template-columns:\s*repeat\(4,/);
    assert.match(parentCss, /\.rule-details\s*>\s*summary\s*\{[^}]*color:\s*var\(--ink-muted\);/);
    assert.match(parentCss, /\.tech-details\s+summary\s*\{[^}]*color:\s*var\(--ink-muted\);/);

    const parentScript = await fs.readFile(path.join(root, 'parent-app/script.js'), 'utf8');
    assert.match(parentScript, /if \(exceptionSubmitting\) return;/);
    assert.match(parentScript, /if \(status\?\.getAttribute\('data-state'\) === 'error'\)/);
    assert.match(parentScript, /const activeReport = lastFilteredReportError \? null : \(latestFilteredReport \|\| latestReport\);/);
});






