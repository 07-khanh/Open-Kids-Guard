const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const source = readFileSync(path.join(__dirname, '../worker.js'), 'utf8');

function browser(userAgent = 'Chrome/100') {
    const handlers = {}, storage = {}, local = {}, calls = [], rules = [];
    let status = 200;
    const ui = {focused: true, activity: 'active'};
    const event = name => ({addListener: callback => {handlers[name] = callback;}});
    const context = vm.createContext({URL, AbortSignal, console, navigator: {userAgent},
        fetch: async (url, options) => {
            calls.push({url, options});
            return {ok: status === 200, status, json: async () => ({device_id: 'fixture', policy_version: 1})};
        },
        chrome: {
            runtime: {getURL: file => 'chrome-extension://fixture/' + file,
                onMessage: event('message'), onInstalled: event('installed'), onStartup: event('startup')},
            alarms: {create: async () => {}, onAlarm: event('alarm')},
            storage: {
                local: {get: async () => local, set: async value => Object.assign(local, value)},
                session: {get: async key => ({[key]: storage[key]}), set: async value => Object.assign(storage, value),
                    remove: async key => {delete storage[key];}}
            },
            declarativeNetRequest: {getDynamicRules: async () => [{id: 1000}, {id: 9000}],
                updateDynamicRules: async value => rules.push(value), updateEnabledRulesets: async value => rules.push(value)},
            tabs: {query: async () => [{id: 1, url: 'https://news.example.org/private?q=secret'}],
                onActivated: event('activated'), onUpdated: event('updated'), onRemoved: event('removed')},
            windows: {getLastFocused: async () => ({id: 1, focused: ui.focused}), onFocusChanged: event('focus')},
            idle: {queryState: async () => ui.activity, setDetectionInterval() {}, onStateChanged: event('idle')}
        }
    });
    vm.runInContext(source, context);
    return {handlers, calls, storage, local, rules, ui, status: value => {status = value;},
        settle: () => vm.runInContext('work', context),
        connect: (origin = 'https://lab.example', pathname = '/child/v1.html') =>
            new Promise(resolve => handlers.message({type: 'connect', protocol: 'v1', origin, token: 'a'.repeat(43)},
                {url: origin + pathname}, resolve))};
}

test('v1 credentials connect only from the HTTPS child PIN page', async () => {
    const app = browser();
    assert.equal((await app.connect('http://lab.example')).connected, false);
    assert.equal((await app.connect('https://lab.example', '/parent/')).connected, false);
    assert.equal(app.calls.length, 0);
    assert.equal((await app.connect()).connected, true);
    assert.equal(app.local.protocol, 'v1');
    assert.equal(app.storage.tracking.protocol, 'v1');
    assert.deepEqual(JSON.parse(JSON.stringify(app.rules)), [
        {removeRuleIds: [1000], addRules: []}, {disableRulesetIds: ['adult']}]);
});

test('the primary child HTML routes support v1 handoff without accepting other pages', async () => {
    for (const pathname of ['/child/', '/child/index.html', '/child/v1.html']) {
        const app = browser();
        assert.equal((await app.connect('https://lab.example', pathname)).connected, true);
        assert.equal(app.storage.tracking.protocol, 'v1');
    }
    for (const pathname of ['/child/other.html', '/child/v1.html/extra', '/parent/', '/']) {
        assert.equal((await browser().connect('https://lab.example', pathname)).connected, false);
    }
});

test('v1 Edge observations clear on blur and lock without submitting time', async () => {
    const app = browser('Chrome/100 Edg/100');
    await app.connect();
    app.handlers.alarm({name: 'mmt-web-usage'});
    await app.settle();
    assert.deepEqual(JSON.parse(app.calls.at(-1).options.body), {domain: 'news.example.org', browser: 'msedge.exe'});
    app.ui.focused = false;
    app.handlers.focus();
    await app.settle();
    assert.deepEqual(JSON.parse(app.calls.at(-1).options.body), {domain: null, browser: 'msedge.exe'});
    app.ui.focused = true;
    app.ui.activity = 'locked';
    app.handlers.idle();
    await app.settle();
    assert.deepEqual(JSON.parse(app.calls.at(-1).options.body), {domain: null, browser: 'msedge.exe'});
});

test('v1 pulses contain only a domain, omit cookies, and cannot invoke legacy collection', async () => {
    const app = browser();
    await app.connect();
    app.handlers.alarm({name: 'mmt-web-usage'});
    await app.settle();
    assert.equal(app.calls.length, 2);
    const {url, options} = app.calls[1];
    assert.equal(url, 'https://lab.example/api/v1/extension/pulse');
    assert.deepEqual(JSON.parse(options.body), {domain: 'news.example.org', browser: 'chrome.exe'});
    assert.equal(options.credentials, 'omit');
    assert.equal(options.headers.Authorization, 'Bearer ' + 'a'.repeat(43));
    app.status(401);
    app.handlers.alarm({name: 'mmt-web-usage'});
    await app.settle();
    assert.equal(app.storage.tracking, undefined);
    app.handlers.startup();
    await app.settle();
    assert.equal(app.local.protocol, 'v1');
    assert(app.calls.every(call => call.url.includes('/api/v1/extension/')));
});
