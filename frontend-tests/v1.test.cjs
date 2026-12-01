const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const root = path.resolve(__dirname, '..');
const apiURL = pathToFileURL(path.join(root, 'backend/app/assets/v1-api.js')).href;
async function moduleAt(relative) {
    let code = await fs.readFile(path.join(root, relative), 'utf8');
    code = code.replaceAll("'/assets/v1-api.js'", JSON.stringify(apiURL)).replaceAll("'./v1-api.js'", JSON.stringify(apiURL));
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
    assert.match(holder.textContent, /pending wipe/);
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
        category_rules:categories.map(category => ({category,action:'allow',daily_limit_seconds:null})),nt6_allowlist:{school_portals:['moet.gov.vn']},safesearch:[]}});
    assert.equal(editor.slots.length,336); editor.slots[0].checked = false;
    form.elements.weekday.value = '5'; form.elements.schools.value = 'moet.gov.vn\nschool.example';
    const value = editor.value();
    assert.equal(value.policy_version,5); assert.equal(value.weekly_schedule,'0'+'1'.repeat(335));
    assert.equal(value.device_id,'device'); assert.equal(value.daily_quotas.weekday_seconds,300);
    assert.equal(value.app_rules[0].sha256,'a'.repeat(64)); assert.equal(value.domain_rules[0].daily_limit_seconds,1800);
    assert.equal(new Date(value.expires_at)-new Date(value.issued_at),7*86400000);
    assert.deepEqual(value.nt6_allowlist.school_portals,['moet.gov.vn','school.example']);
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
    for (const text of ['Top 10 applications','Top 10 websites','lesson.exe','pbskids.org','Who changed the rules',hostile]) assert.ok(holder.textContent.includes(text),text);
    const all = value => [value,...value.childNodes.flatMap(item => item instanceof Element ? all(item) : [])];
    assert.ok(!all(holder).some(element => element.tag === 'img'));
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
    assert.match(firstStatus, /Selected device last contact:/);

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
    assert.match(select.childNodes[1].textContent, /no heartbeat yet/);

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
