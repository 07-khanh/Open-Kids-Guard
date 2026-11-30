const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const source = readFileSync(path.join(__dirname, '../worker.js'), 'utf8');

function browser() {
    const handlers = {}, storage = {}, local = {}, calls = [], rules = [];
    let status = 200;
    const event = name => ({addListener: callback => {handlers[name] = callback;}});
    const context = vm.createContext({URL, AbortSignal, console,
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
            tabs: {onActivated: event('activated'), onUpdated: event('updated'), onRemoved: event('removed')},
            windows: {onFocusChanged: event('focus')},
            idle: {setDetectionInterval() {}, onStateChanged: event('idle')}
        }
    });
    vm.runInContext(source, context);
    return {handlers, calls, storage, local, rules, status: value => {status = value;},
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

test('v1 pulses are empty, omit cookies, and cannot invoke legacy collection', async () => {
    const app = browser();
    await app.connect();
    app.handlers.alarm({name: 'mmt-web-usage'});
    await app.settle();
    assert.equal(app.calls.length, 2);
    const {url, options} = app.calls[1];
    assert.equal(url, 'https://lab.example/api/v1/extension/pulse');
    assert.equal(options.body, '{}');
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
