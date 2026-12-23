const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const root = path.resolve(__dirname, '..');
const apiURL = pathToFileURL(path.join(root, 'backend/app/assets/v1-api.js')).href;
const qrURL = pathToFileURL(path.join(root, 'backend/app/assets/qr-svg.js')).href;
async function moduleAt(relative) {
    let code = await fs.readFile(path.join(root, relative), 'utf8');
    code = code
        .replaceAll("'/assets/v1-api.js'", JSON.stringify(apiURL))
        .replaceAll("'./v1-api.js'", JSON.stringify(apiURL))
        .replaceAll("'/assets/qr-svg.js'", JSON.stringify(qrURL));
    return import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));
}
class Element {
    constructor(tag) { this.tag = tag; this.childNodes = []; this.attributes = {}; this.value = ''; this.checked = false; this._text = ''; }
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
    for (const text of ['Top 10 ứng dụng','Top 10 trang web','lesson.exe','pbskids.org','Nhật ký thay đổi quy tắc',hostile]) assert.ok(holder.textContent.includes(text),text);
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
    assert.match(firstStatus, /Thiết bị đang chọn liên hệ lần cuối:/);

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
    assert.match(select.childNodes[1].textContent, /chưa có tín hiệu/);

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
    assert.match(h1.feedbackEl.textContent, /Nothing was sent/);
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
    assert.match(h3.feedbackEl.textContent, /Delivery is uncertain/);
    assert.match(h3.feedbackEl.textContent, /avoid duplicates/);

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
    assert.match(h4.feedbackEl.textContent, /WAS saved/);
    assert.match(h4.feedbackEl.textContent, /avoid duplicates/);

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
    assert.match(e1.statuses.at(-1).text, /Reload this page/i);

    // 2. Missing bridge (extension disabled/uninstalled) -> does NOT mint token, shows explicit enable + reload instruction.
    const e2 = makeEnv(() => {});
    const r2 = await connectExtensionBridge({...e2, pingTimeoutMs: 40, connectTimeoutMs: 60, pollIntervalMs: 10});
    assert.deepEqual(r2, {connected: false, reason: 'no_bridge'});
    assert.equal(e2.minted.length, 0);
    assert.match(e2.statuses.at(-1).text, /reload this page/i);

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
    assert.match(e4.statuses.at(-1).text, /rejected/i);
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
    assert.match(holder.textContent, /Guided household setup/);

    const step3 = computeOnboardingSteps({childrenCount: 1, devices: [{id: 'd1', last_seen: null}], selectedDevice: {id: 'd1', last_seen: null}, policyPublished: false});
    assert.equal(step3.nextIndex, 2);

    const complete = renderOnboardingGuide(holder, {childrenCount: 1, devices: [{id: 'd1', last_seen: 1700000100}], selectedDevice: {id: 'd1', last_seen: 1700000100}, policyPublished: true});
    assert.equal(complete.complete, true);
    assert.match(holder.textContent, /Household setup complete/);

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
    assert.match(label, /11111111/);
    assert.equal(label.includes('11111111-1111-4111-8111-111111111111'), false);

    const pendingBadge = renderCommandBadge({status: 'pending'});
    assert.match(pendingBadge.textContent, /Đang chờ máy con/);
    assert.match(pendingBadge.attributes.class, /badge-pending/);
    const appliedBadge = renderCommandBadge({status: 'applied'});
    assert.match(appliedBadge.textContent, /Đã áp dụng/);
    const failedBadge = renderCommandBadge({status: 'failed', error_code: 'tray_unavailable'});
    assert.match(failedBadge.textContent, /Thất bại/);
    assert.match(failedBadge.textContent, /Biểu tượng khay/);

    const container = new Element('div');
    renderOnboardingGuide(container, {
        childrenCount: 1,
        devices: [{id: 'd1', last_seen: 980}],
        selectedDevice: {id: 'd1', last_seen: 980},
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
    assert.match(container.textContent, /Đã ghép đôi thành công/);
    assert.match(container.textContent, /new-dev-/);

    const backBtn = allNodes(container).find(el => el.attributes.id === 'binding-back');
    assert.ok(backBtn);
    backBtn.onclick();
    assert.equal(closed, 1);
    assert.equal(controller.active, false);
    assert.equal(openedPolicy, null);
});
