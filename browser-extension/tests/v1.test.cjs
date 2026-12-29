const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const extDir = path.join(__dirname, '..');
const policyEvalSource = readFileSync(path.join(extDir, 'policy_eval.js'), 'utf8');
const workerSource = readFileSync(path.join(extDir, 'worker.js'), 'utf8');

function samplePolicy(overrides = {}) {
    return {
        device_id: 'fixture',
        policy_id: '00000000-0000-4000-8000-000000000001',
        policy_version: 1,
        policy_hash: 'hash-v1',
        expires_at: '2099-01-01T00:00:00Z',
        server_host: 'lab.example',
        exempt_domains: ['tongdai111.vn', 'moet.gov.vn', 'bocongan.gov.vn', 'school.example'],
        doh_domains: ['dns.google'],
        domain_rules: [
            {domain: 'example.com', action: 'block', category: 'unclassified', reason: 'Bị chặn theo nhóm tuổi/quy tắc', author: 'Phụ huynh'},
            {domain: 'ok.example.com', action: 'allow', category: 'education', reason: 'Được phép', author: 'Phụ huynh'},
            {domain: 'tongdai111.vn', action: 'block', category: 'unclassified', reason: 'Bị chặn theo nhóm tuổi/quy tắc', author: 'Phụ huynh'},
            {domain: '111.vn', action: 'block', category: 'unclassified', reason: 'Bị chặn theo nhóm tuổi/quy tắc', author: 'Phụ huynh'},
            {domain: 'vietsi.net', action: 'block', category: 'unclassified', reason: 'Bị chặn theo nhóm tuổi/quy tắc', author: 'Phụ huynh'},
        ],
        category_entries: [
            {domain: 'games.example', action: 'ask', category: 'games', reason: 'Cần phụ huynh cho phép', author: 'Phụ huynh'},
        ],
        unclassified_action: 'allow',
        ...overrides,
    };
}

function browser(userAgent = 'Chrome/100', initialPolicy = samplePolicy(), {initialLocal = {}, initialManaged = {}, initialTabs = null} = {}) {
    const handlers = {}, storage = {}, local = structuredClone(initialLocal), managed = structuredClone(initialManaged), calls = [], ruleUpdates = [], tabUpdates = [], badges = [], injected = [], alarmsCreated = [];
    let status = 200;
    let networkError = false;
    let currentPolicy = initialPolicy;
    let dynamicRules = [{id: 1000}, {id: 9000}];
    let nowMs = Date.parse('2026-12-01T12:00:00Z');
    let openTabs = initialTabs ? structuredClone(initialTabs) : [{id: 1, url: 'https://news.example.org/private?q=secret', active: true}];
    let nextTimerId = 1;
    const intervals = new Map();
    let rejectNonNullPulseOnce = false;
    const ui = {focused: true, activity: 'active'};
    const event = name => ({addListener: callback => {handlers[name] = callback;}});
    const context = vm.createContext({
        URL, URLSearchParams, AbortSignal, console, navigator: {userAgent},
        setInterval: (fn, ms) => {
            const id = nextTimerId++;
            intervals.set(id, {fn, ms});
            return id;
        },
        clearInterval: id => {intervals.delete(id);},
        Date: Object.assign(function (...args) { return args.length ? new Date(...args) : new Date(nowMs); }, {
            now: () => nowMs,
            parse: Date.parse,
        }),
        fetch: async (url, options) => {
            calls.push({url, options});
            if (url.endsWith('/adult-rules.json')) {
                return {
                    ok: true,
                    status: 200,
                    headers: {get: () => null},
                    json: async () => [],
                };
            }
            if (networkError) throw new Error('network down');
            const headers = new Map();
            if (currentPolicy?.policy_version != null) headers.set('x-mmt-policy-version', String(currentPolicy.policy_version));
            if (currentPolicy?.policy_hash) headers.set('x-mmt-policy-hash', currentPolicy.policy_hash);
            if (url.endsWith('/api/v1/extension/pulse') && rejectNonNullPulseOnce) {
                const parsed = JSON.parse(options?.body || '{}');
                if (parsed.domain !== null) {
                    rejectNonNullPulseOnce = false;
                    return {
                        ok: false,
                        status: 422,
                        headers: {get: key => headers.get(key.toLowerCase()) || null},
                        json: async () => ({detail: 'invalid domain'}),
                    };
                }
            }
            if (url.endsWith('/api/v1/extension/policy')) {
                return {
                    ok: status === 200,
                    status,
                    headers: {get: key => headers.get(key.toLowerCase()) || null},
                    json: async () => structuredClone(currentPolicy),
                };
            }
            return {
                ok: status === 200,
                status,
                headers: {get: key => headers.get(key.toLowerCase()) || null},
                json: async () => ({device_id: 'fixture', policy_version: currentPolicy?.policy_version ?? null}),
            };
        },
        chrome: {
            runtime: {
                getURL: file => 'chrome-extension://fixture/' + file,
                onMessage: event('message'), onInstalled: event('installed'), onStartup: event('startup'),
            },
            action: {
                setBadgeText: async v => badges.push(v),
                setBadgeBackgroundColor: async () => {},
                setTitle: async () => {},
            },
            alarms: {
                _items: {},
                get: async name => null,
                create: async (name, info) => { alarmsCreated.push({name, info}); },
                onAlarm: event('alarm'),
            },
            storage: {
                managed: {
                    get: async keys => {
                        if (typeof keys === 'string') return {[keys]: structuredClone(managed[keys])};
                        return structuredClone(managed);
                    },
                },
                local: {
                    get: async keys => {
                        if (typeof keys === 'string') return {[keys]: structuredClone(local[keys])};
                        if (Array.isArray(keys)) {
                            const out = {};
                            for (const k of keys) out[k] = structuredClone(local[k]);
                            return out;
                        }
                        return structuredClone(local);
                    },
                    set: async value => Object.assign(local, structuredClone(value)),
                    remove: async key => { delete local[key]; },
                },
                session: {
                    get: async key => ({[key]: structuredClone(storage[key])}),
                    set: async value => Object.assign(storage, structuredClone(value)),
                    remove: async key => {delete storage[key];},
                },
            },
            declarativeNetRequest: {
                getDynamicRules: async () => structuredClone(dynamicRules),
                updateDynamicRules: async value => {
                    ruleUpdates.push(structuredClone(value));
                    const remove = new Set(value.removeRuleIds || []);
                    dynamicRules = dynamicRules.filter(rule => !remove.has(rule.id)).concat(structuredClone(value.addRules || []));
                },
                updateEnabledRulesets: async value => ruleUpdates.push(structuredClone(value)),
            },
            tabs: {
                query: async filter => {
                    if (filter?.active) return openTabs.filter(t => t.active);
                    return openTabs.map(t => ({...t}));
                },
                get: async id => openTabs.find(t => t.id === id) || null,
                update: async (id, update) => {
                    tabUpdates.push({id, ...update});
                    const tab = openTabs.find(t => t.id === id);
                    if (tab && update.url) tab.url = update.url;
                },
                onActivated: event('activated'), onCreated: event('created'), onUpdated: event('updated'), onRemoved: event('removed'),
            },
            scripting: {
                executeScript: async spec => {
                    injected.push(structuredClone(spec));
                    return [];
                },
            },
            webNavigation: {
                onCommitted: event('navCommitted'),
                onHistoryStateUpdated: event('navHistory'),
            },
            windows: {getLastFocused: async () => ({id: 1, focused: ui.focused}), onFocusChanged: event('focus')},
            idle: {queryState: async () => ui.activity, setDetectionInterval() {}, onStateChanged: event('idle')},
        },
    });
    vm.runInContext(policyEvalSource, context);
    vm.runInContext(workerSource, context);
    return {
        handlers, calls, storage, local, ruleUpdates, tabUpdates, badges, ui, intervals, injected, alarmsCreated,
        rules: () => dynamicRules,
        setPolicy: value => {currentPolicy = value;},
        setTabs: value => {openTabs = value;},
        setNow: iso => {nowMs = Date.parse(iso);},
        advanceMs: delta => {nowMs += delta;},
        rejectNonNullPulseOnce: () => {rejectNonNullPulseOnce = true;},
        simulateSwIdleReset: () => {
            vm.runInContext('stopV1Keepalive()', context);
        },
        runIntervals: () => {
            for (const entry of [...intervals.values()]) entry.fn();
        },
        setNetworkError: flag => {networkError = flag;},
        status: value => {status = value;},
        settle: () => vm.runInContext('work', context),
        context,
        getStatus: () => new Promise(resolve => handlers.message({type: 'get-status'}, {}, resolve)),
        blockedPage: (kind, host) => new Promise(resolve => handlers.message(
            {type: 'blocked-page', kind, host},
            {url: `chrome-extension://fixture/blocked.html?kind=${kind}&host=${host}`},
            resolve,
        )),
        connect: (origin = 'https://lab.example', pathname = '/child/v1.html', expires_in = 43200) =>
            new Promise(resolve => handlers.message({type: 'connect', protocol: 'v1', origin, token: 'a'.repeat(43), expires_in},
                {url: origin + pathname}, resolve)),
    };
}

test('manifest permissions stay minimal and persisted v1Session stores only scoped 12h extension state', async () => {
    const manifest = JSON.parse(readFileSync(path.join(extDir, 'manifest.json'), 'utf8'));
    assert.deepEqual([...manifest.permissions].sort(), [
        'alarms', 'declarativeNetRequest', 'idle', 'scripting', 'storage', 'tabs', 'webNavigation',
    ]);
    const app = browser();
    assert.equal((await app.connect()).connected, true);
    assert.equal(app.storage.tracking.token, 'a'.repeat(43));
    assert.equal(app.local.v1Session.token, 'a'.repeat(43));
    assert.equal(app.local.v1Session.origin, 'https://lab.example');
    assert.equal(typeof app.local.v1Session.token_expires_at, 'number');
    assert.equal('refresh_token' in app.local.v1Session, false);
    assert.equal('pin' in app.local.v1Session, false);
});

test('v1 credentials connect only from the HTTPS child PIN page and install priority-tiered rules', async () => {
    const app = browser();
    assert.equal((await app.connect('http://lab.example')).connected, false);
    assert.equal((await app.connect('https://lab.example', '/parent/')).connected, false);
    assert.equal(app.calls.length, 0);
    assert.equal((await app.connect()).connected, true);
    assert.equal(app.local.protocol, 'v1');
    assert.equal(app.storage.tracking.protocol, 'v1');
    assert.equal(app.local.v1Status.state, 'connected');
    assert.equal(app.local.v1Status.cached_page_protection, true);
    // Legacy rule 1000 removed, unrelated rule 9000 preserved, no static adult ruleset required.
    assert(app.rules().some(r => r.id === 9000));
    assert(!app.rules().some(r => r.id === 1000));
    // Immediate post-connect pulse informs server of active navigation enforcement right away.
    const connectPulse = app.calls.find(c => c.url.endsWith('/api/v1/extension/pulse'));
    assert(connectPulse);
    assert.deepEqual(JSON.parse(connectPulse.options.body), {
        domain: 'news.example.org', browser: 'chrome.exe', navigation_enforcing: true, policy_version: 1,
    });
    // NT6 emergency exemptions have priority 1000 allow (higher than conflicting tongdai111.vn block at 502);
    // mistaken 111.vn and redirect vietsi.net are NOT exempted.
    const exemptAllow = app.rules().find(r => r.action?.type === 'allow' && r.priority === 1000);
    assert(exemptAllow.condition.requestDomains.includes('tongdai111.vn'));
    assert(!exemptAllow.condition.requestDomains.includes('111.vn'));
    assert(!exemptAllow.condition.requestDomains.includes('vietsi.net'));
    assert(exemptAllow.condition.requestDomains.includes('school.example'));
    assert(exemptAllow.condition.requestDomains.includes('lab.example'));
    // Specific subdomain allow beats parent domain block.
    const subAllow = app.rules().find(r => r.action?.type === 'allow' && r.condition.requestDomains?.includes('ok.example.com'));
    const parentBlock = app.rules().find(r => r.action?.type === 'redirect' && r.condition.requestDomains?.includes('example.com'));
    assert(subAllow && parentBlock && subAllow.priority > parentBlock.priority);
    assert.equal(parentBlock.action.redirect.regexSubstitution, 'chrome-extension://fixture/blocked.html?kind=blocked&host=\\1&v=1');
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

test('v1 Edge observations clear on blur and lock and never suppress fallback notices when unfocused', async () => {
    const app = browser('Chrome/100 Edg/100');
    await app.connect();
    // Opening a New Tab (edge://newtab) still signals active enforcement for focused Edge without fake domain.
    app.setTabs([{id: 2, url: 'edge://newtab/', active: true}]);
    app.handlers.created({id: 2});
    await app.settle();
    assert.deepEqual(JSON.parse(app.calls.at(-1).options.body), {
        domain: null, browser: 'msedge.exe', navigation_enforcing: true, policy_version: 1,
    });
    // Blur (e.g. unprotected InPrivate window focused) MUST report navigation_enforcing: false so companion fallback fires.
    app.ui.focused = false;
    app.handlers.focus();
    await app.settle();
    assert.deepEqual(JSON.parse(app.calls.at(-1).options.body), {
        domain: null, browser: 'msedge.exe', navigation_enforcing: false,
    });
    app.ui.focused = true;
    app.ui.activity = 'locked';
    app.handlers.idle();
    await app.settle();
    assert.deepEqual(JSON.parse(app.calls.at(-1).options.body), {
        domain: null, browser: 'msedge.exe', navigation_enforcing: false,
    });
});

test('v1 blocks BFCache back/forward, existing open tabs, and live policy updates while preserving exemptions', async () => {
    const app = browser('Chrome/100', samplePolicy({domain_rules: []}));
    app.setTabs([
        {id: 1, url: 'https://news.example.org/', active: true},
        {id: 2, url: 'https://example.com/cached-article?token=secret', active: false},
        {id: 3, url: 'https://tongdai111.vn/help', active: false},
    ]);
    await app.connect();
    assert.equal(app.tabUpdates.length, 0);

    // 1. Parent publishes v2 blocking example.com (and conflicting block on tongdai111.vn).
    app.setPolicy(samplePolicy({policy_version: 2, policy_hash: 'hash-v2'}));
    app.handlers.alarm({name: 'mmt-web-usage'});
    await app.settle();

    // Background existing tab 2 is swept and redirected without leaking URL path/query; tongdai111.vn stays untouched.
    assert.deepEqual(app.tabUpdates, [
        {id: 2, url: 'chrome-extension://fixture/blocked.html?kind=blocked&host=example.com&v=2'},
    ]);
    // Post-sync pulse immediately advertises updated policy_version=2 so agent matches without stale-version popups.
    const v2Pulse = app.calls.filter(c => c.url.endsWith('/api/v1/extension/pulse')).at(-1);
    assert.equal(JSON.parse(v2Pulse.options.body).policy_version, 2);

    // 2. Back/Forward BFCache restore on frameId 0 is immediately intercepted; subframe is ignored.
    app.tabUpdates.length = 0;
    app.handlers.navCommitted({tabId: 1, frameId: 2, url: 'https://example.com/embed', transitionType: 'auto_subframe'});
    app.handlers.navCommitted({tabId: 3, frameId: 0, url: 'https://tongdai111.vn/emergency', transitionType: 'back_forward'});
    app.handlers.navCommitted({tabId: 1, frameId: 0, url: 'https://example.com/from-bfcache', transitionType: 'back_forward'});
    await app.settle();
    assert.deepEqual(app.tabUpdates, [
        {id: 1, url: 'chrome-extension://fixture/blocked.html?kind=blocked&host=example.com&v=2'},
    ]);

    // 3. Parent publishes v3 unblocking example.com -> DNR block removed, navigation allowed.
    app.tabUpdates.length = 0;
    app.setPolicy(samplePolicy({policy_version: 3, policy_hash: 'hash-v3', domain_rules: []}));
    app.handlers.alarm({name: 'mmt-web-usage'});
    await app.settle();
    assert(!app.rules().some(r => r.condition?.requestDomains?.includes('example.com')));
    const blockedCtx = await app.blockedPage('blocked', 'example.com');
    assert.equal(blockedCtx.still_blocked, false);
    app.handlers.navCommitted({tabId: 1, frameId: 0, url: 'https://example.com/unblocked', transitionType: 'typed'});
    await app.settle();
    assert.equal(app.tabUpdates.length, 0);
});

test('full browser restart, policy expiry, 401 revocation, and offline outage report honest status', async () => {
    const app = browser();
    await app.connect();
    assert.equal((await app.getStatus()).state, 'connected');

    // Network outage during active session -> offline_cached while policy valid, honest status.
    app.setNetworkError(true);
    app.handlers.alarm({name: 'mmt-web-usage'});
    await app.settle();
    const offlineState = await app.getStatus();
    assert.equal(offlineState.state, 'offline_cached');
    assert.equal(offlineState.reason, 'network_outage');
    assert.equal(offlineState.cached_page_protection, true);
    assert(app.rules().some(r => r.condition?.requestDomains?.includes('example.com')));

    // Policy expires while offline -> fail-open, DNR rules cleared, status expired.
    app.setNow('2099-01-02T00:00:00Z');
    app.handlers.alarm({name: 'mmt-web-usage'});
    await app.settle();
    const expiredState = await app.getStatus();
    assert.equal(expiredState.state, 'expired');
    assert.equal(expiredState.cached_page_protection, false);
    assert(!app.rules().some(r => r.id >= 10000));

    // Reconnect on valid time, then simulate full browser restart (chrome.storage.session cleared).
    // With MT-08 persisted 12h v1Session, valid token automatically reconnects & syncs without PIN re-entry.
    app.setNetworkError(false);
    app.setNow('2026-12-01T12:00:00Z');
    await app.connect();
    assert(app.rules().some(r => r.id >= 10000));
    delete app.storage.tracking;
    delete app.storage.installedV1Rules;
    app.handlers.startup();
    await app.settle();
    const restarted = await app.getStatus();
    assert.equal(restarted.state, 'connected');
    assert.equal(restarted.cached_page_protection, true);
    assert.equal(restarted.last_origin, 'https://lab.example');
    assert(app.rules().some(r => r.id >= 10000));

    // Simulate token revocation (401) -> both session and persisted v1Session cleared, rules removed, no legacy calls.
    app.status(401);
    app.handlers.alarm({name: 'mmt-web-usage'});
    await app.settle();
    assert.equal(app.storage.tracking, undefined);
    assert.equal(app.local.v1Session, undefined);
    assert(!app.rules().some(r => r.id >= 10000));
    const revoked = await app.getStatus();
    assert.equal(revoked.state, 'disconnected');
    assert.equal(revoked.reason, 'revoked_or_expired_token');
    assert(app.calls.every(call => call.url.includes('/api/v1/extension/')));
});

test('v1 connect from IPv4 LAN child portal never sends IP literal as domain and restarts keepalive on New Tab', async () => {
    const app = browser('Chrome/100 Edg/100', samplePolicy({server_host: '192.168.1.10'}));
    app.setTabs([{id: 1, url: 'https://192.168.1.10:8008/child/', active: true}]);
    assert.equal((await app.connect('https://192.168.1.10:8008', '/child/')).connected, true);

    // Immediate post-connect pulse must send domain: null (never "192.168.1.10", which causes HTTP 422).
    const connectPulse = app.calls.filter(c => c.url.endsWith('/api/v1/extension/pulse')).at(-1);
    assert(connectPulse);
    assert.deepEqual(JSON.parse(connectPulse.options.body), {
        domain: null, browser: 'msedge.exe', navigation_enforcing: true, policy_version: 1,
    });
    assert.equal(app.intervals.size, 1);

    // Simulate MV3 service worker suspension clearing setInterval, then wake on New Tab activation.
    app.simulateSwIdleReset();
    assert.equal(app.intervals.size, 0);
    app.setTabs([{id: 2, url: 'edge://newtab/', active: true}]);
    app.handlers.activated({tabId: 2});
    await app.settle();
    assert.equal(app.intervals.size, 1);

    // Keepalive keeps refreshing enforcement status on edge://newtab once min-gap passes.
    const beforeKeepalive = app.calls.filter(c => c.url.endsWith('/api/v1/extension/pulse')).length;
    app.advanceMs(4500);
    app.runIntervals();
    await app.settle();
    const afterKeepalive = app.calls.filter(c => c.url.endsWith('/api/v1/extension/pulse'));
    assert.equal(afterKeepalive.length, beforeKeepalive + 1);
    assert.deepEqual(JSON.parse(afterKeepalive.at(-1).options.body), {
        domain: null, browser: 'msedge.exe', navigation_enforcing: true, policy_version: 1,
    });

    // Defense-in-depth: an unexpected 422 on a non-null domain retries once with domain: null.
    app.setTabs([{id: 3, url: 'https://news.example.org/page', active: true}]);
    app.rejectNonNullPulseOnce();
    app.handlers.activated({tabId: 3});
    await app.settle();
    const lastTwo = app.calls.filter(c => c.url.endsWith('/api/v1/extension/pulse')).slice(-2);
    assert.equal(JSON.parse(lastTwo[0].options.body).domain, 'news.example.org');
    assert.deepEqual(JSON.parse(lastTwo[1].options.body), {
        domain: null, browser: 'msedge.exe', navigation_enforcing: true, policy_version: 1,
    });
});

test('disable/re-enable re-injects connect.js only into open HTTPS /child/ tabs and connect.js handles stale contexts safely', async () => {
    // 1. Worker wake (simulating disable -> re-enable where onInstalled/onStartup do not fire)
    //    reconciles disconnected state and re-injects connect.js ONLY into HTTPS /child/ tabs.
    const app = browser('Chrome/100 Edg/100', samplePolicy(), {
        initialLocal: {protocol: 'v1', v1Status: {state: 'connected', last_origin: 'https://192.168.1.10:8008'}},
        initialTabs: [
            {id: 10, url: 'https://192.168.1.10:8008/child/', active: false},
            {id: 11, url: 'http://192.168.1.10:8008/child/', active: false},
            {id: 12, url: 'https://192.168.1.10:8008/parent/', active: false},
            {id: 13, url: 'https://news.example.org/', active: true},
        ],
    });
    await app.settle();
    assert.equal((await app.getStatus()).state, 'disconnected');
    assert.deepEqual(app.injected, [{target: {tabId: 10}, files: ['connect.js']}]);

    // Switching to an already-open HTTPS /child/ tab also reattaches connect.js; ping responds alive.
    app.injected.length = 0;
    app.handlers.activated({tabId: 10});
    await app.settle();
    assert.deepEqual(app.injected, [{target: {tabId: 10}, files: ['connect.js']}]);
    const pingResp = await new Promise(resolve => app.handlers.message({type: 'ping'}, {}, resolve));
    assert.equal(pingResp.alive, true);

    // 2. Test connect.js directly with stale world (from before disable) + newly injected live world.
    const connectSource = readFileSync(path.join(extDir, 'connect.js'), 'utf8');
    const dataset = {mmtDashboard: 'child'};
    const listeners = new Map();
    const sharedWindow = {
        addEventListener: (name, fn) => {
            if (!listeners.has(name)) listeners.set(name, []);
            listeners.get(name).push(fn);
        },
        dispatch: async (name, detail) => {
            for (const fn of listeners.get(name) || []) await fn({detail});
        },
    };
    const sharedDocument = {documentElement: {dataset}};
    const sharedLocation = {origin: 'https://192.168.1.10:8008', protocol: 'https:', hostname: '192.168.1.10'};

    // World #1: stale invalidated extension runtime (chrome.runtime.id undefined).
    vm.runInContext(connectSource, vm.createContext({
        window: sharedWindow, document: sharedDocument, location: sharedLocation,
        chrome: {runtime: {id: undefined, sendMessage: async () => { throw new Error('Extension context invalidated.'); }}},
    }));
    await sharedWindow.dispatch('mmt-web-ping');
    assert.equal(dataset.mmtWebBridge, 'stale');

    // World #2: freshly re-injected live connect.js alongside stale World #1.
    let connectResult = {connected: true};
    vm.runInContext(connectSource, vm.createContext({
        window: sharedWindow, document: sharedDocument, location: sharedLocation,
        chrome: {
            runtime: {
                id: 'live-ext-id',
                sendMessage: async msg => msg.type === 'ping' ? {alive: true} : connectResult,
            },
        },
    }));
    delete dataset.mmtWebBridge;
    await sharedWindow.dispatch('mmt-web-ping');
    assert.equal(dataset.mmtWebBridge, 'ready');

    // Live connect succeeds and stale World #1 does NOT clobber "connected".
    delete dataset.mmtWebTracking;
    await sharedWindow.dispatch('mmt-web-connect', {token: 'a'.repeat(43), protocol: 'v1'});
    assert.equal(dataset.mmtWebTracking, 'connected');

    // Rejected connect sets "rejected" (never silently reports "connected").
    connectResult = {connected: false};
    delete dataset.mmtWebTracking;
    await sharedWindow.dispatch('mmt-web-connect', {token: 'bad', protocol: 'v1'});
    assert.equal(dataset.mmtWebTracking, 'rejected');
});

test('F-P0-04: extension rejects untrusted public/HTTP origins and blocks cross-origin hijacking', async () => {
    // 1. Fresh unbound extension rejects public internet origins, public IPs, and non-loopback HTTP.
    const fresh = browser('Chrome/100', samplePolicy({server_host: '192.168.1.10'}));
    const initialRules = fresh.rules();
    for (const badOrigin of ['https://attacker.com', 'https://phish.org:8443', 'https://203.0.113.10:8008']) {
        assert.equal((await fresh.connect(badOrigin, '/child/')).connected, false, `Must reject ${badOrigin}`);
    }
    // Non-loopback legacy HTTP connect must also be rejected on fresh install.
    const legacyToken = 'ab123456-cd12-34ef-5678-abcdefabcdef.1680000000.' + 'a'.repeat(64);
    for (const badHttp of ['http://attacker.com', 'http://192.168.1.99:8008']) {
        const res = await new Promise(resolve => fresh.handlers.message(
            {type: 'connect', origin: badHttp, token: legacyToken},
            {url: badHttp + '/child/'},
            resolve,
        ));
        assert.equal(res.connected, false, `Must reject legacy ${badHttp}`);
    }
    assert.equal(fresh.calls.length, 0, 'Untrusted origins must never trigger backend fetches');
    assert.deepEqual(fresh.rules(), initialRules, 'Untrusted origins must never clear DNR rules');

    // 2. Enroll legitimately to household LAN origin; then attempt cross-origin hijack from another LAN/lab origin.
    assert.equal((await fresh.connect('https://192.168.1.10:8008', '/child/')).connected, true);
    assert.equal(fresh.local.trustedOrigin, 'https://192.168.1.10:8008');
    const rulesAfterEnroll = fresh.rules();
    assert(rulesAfterEnroll.some(r => r.condition?.requestDomains?.includes('example.com')));

    const callsBeforeHijack = fresh.calls.length;
    for (const rogueOrigin of ['https://192.168.1.99:8008', 'https://lab.example', 'https://attacker.com']) {
        assert.equal((await fresh.connect(rogueOrigin, '/child/')).connected, false, `Must reject rebind to ${rogueOrigin}`);
    }
    assert.equal(fresh.calls.length, callsBeforeHijack, 'Cross-origin rebind must fail before network I/O');
    assert.equal(fresh.storage.tracking.origin, 'https://192.168.1.10:8008');
    assert.deepEqual(fresh.rules(), rulesAfterEnroll, 'Cross-origin rebind must never wipe active DNR rules');

    // 3. Reattach bridge only injects connect.js into the pinned origin, never rogue HTTPS /child/ tabs.
    fresh.injected.length = 0;
    fresh.setTabs([
        {id: 20, url: 'https://192.168.1.10:8008/child/', active: false},
        {id: 21, url: 'https://192.168.1.99:8008/child/', active: false},
        {id: 22, url: 'https://attacker.com/child/', active: false},
    ]);
    delete fresh.storage.tracking;
    fresh.handlers.startup();
    await fresh.settle();
    assert.deepEqual(fresh.injected, [{target: {tabId: 20}, files: ['connect.js']}]);

    // 4. After browser restart (session cleared), rogue origin is still rejected while pinned origin reconnects.
    assert.equal((await fresh.connect('https://192.168.1.99:8008', '/child/')).connected, false);
    assert.equal((await fresh.connect('https://192.168.1.10:8008', '/child/')).connected, true);

    // 5. Web pages cannot reset trustedOrigin; only the extension's own notices.html popup can.
    const webReset = await new Promise(resolve => fresh.handlers.message(
        {type: 'reset-trusted-origin'},
        {url: 'https://192.168.1.10:8008/child/'},
        resolve,
    ));
    assert.equal(webReset?.reset, false);
    assert.equal(fresh.local.trustedOrigin, 'https://192.168.1.10:8008');

    const popupReset = await new Promise(resolve => fresh.handlers.message(
        {type: 'reset-trusted-origin'},
        {url: 'chrome-extension://fixture/notices.html'},
        resolve,
    ));
    assert.equal(popupReset?.reset, true);
    assert.equal(fresh.local.trustedOrigin, null);
    assert.equal((await fresh.connect('https://192.168.1.25:8008', '/child/')).connected, true);
    assert.equal(fresh.local.trustedOrigin, 'https://192.168.1.25:8008');

    // 6. Managed policy serverOrigin is authoritative and cannot be overridden or reset.
    const managedApp = browser('Chrome/100', samplePolicy({server_host: '192.168.1.50'}), {
        initialManaged: {serverOrigin: 'https://192.168.1.50:8008'},
    });
    assert.equal((await managedApp.connect('https://192.168.1.10:8008', '/child/')).connected, false);
    assert.equal((await managedApp.connect('https://192.168.1.50:8008', '/child/')).connected, true);
    const managedReset = await new Promise(resolve => managedApp.handlers.message(
        {type: 'reset-trusted-origin'},
        {url: 'chrome-extension://fixture/notices.html'},
        resolve,
    ));
    assert.equal(managedReset?.reset, false);
    assert.equal(managedReset?.reason, 'managed_origin');
});

test('F-P1-14: notices render item.ts & blocked_app, offline fetch never starves get-status/blocked-page, and device_id propagates', async () => {
    // 1. blocked-page returns device_id and get-status/blocked-page do not block behind a hung network track().
    let releaseHungFetch;
    const app = browser('Chrome/100', samplePolicy({server_host: '192.168.1.10'}));
    assert.equal((await app.connect('https://192.168.1.10:8008', '/child/')).connected, true);

    // Trigger a hung network pulse fetch, then immediately issue get-status and blocked-page.
    const origFetch = app.context.fetch;
    let hungStarted = false;
    app.context.fetch = (url, opts) => {
        if (String(url).includes('/api/v1/extension/pulse')) {
            hungStarted = true;
            return new Promise(resolve => { releaseHungFetch = () => resolve({ok: false, status: 503, headers: new Map()}); });
        }
        return origFetch(url, opts);
    };
    app.handlers.message({type: 'pulse'}, {tab: {active: true}}, () => {});
    await new Promise(r => setImmediate(r));
    assert.equal(hungStarted, true);

    // Both get-status and blocked-page MUST resolve immediately while pulse fetch is still pending!
    const statusPromise = new Promise(resolve => app.handlers.message({type: 'get-status'}, {}, resolve));
    const blockedPromise = new Promise(resolve => app.handlers.message(
        {type: 'blocked-page', kind: 'blocked', host: 'example.com'},
        {url: 'chrome-extension://fixture/blocked.html?kind=blocked&host=example.com'},
        resolve,
    ));
    const raced = await Promise.race([
        Promise.all([statusPromise, blockedPromise]),
        new Promise((_, reject) => setTimeout(() => reject(new Error('get-status / blocked-page starved by hung track()')), 200)),
    ]);
    const [statusRes, blockedRes] = raced;
    assert.equal(statusRes.device_id, 'fixture');
    assert.equal(blockedRes.device_id, 'fixture');
    assert.equal(blockedRes.origin, 'https://192.168.1.10:8008');
    releaseHungFetch?.();

    // 2. notices.js renders item.ts timestamps, distinguishes blocked_app, and adds ?device_id= to reconnect URL.
    const noticesSource = readFileSync(path.join(extDir, 'notices.js'), 'utf8');
    const makeEl = (tag = 'div') => {
        const el = {
            tag, className: '', textContent: '', hidden: false, href: '', children: [],
            append(...items) { this.children.push(...items); },
            replaceChildren(...items) { this.children = [...items]; },
        };
        return el;
    };
    const byId = {
        '#badge': makeEl('span'), '#status': makeEl('p'), '#detail': makeEl('p'),
        '#reconnect': makeEl('a'), '#notices-section': makeEl('section'), '#notices': makeEl('div'),
    };
    const runNotices = async ({statusResp, trackingObj, noticeRows}) => {
        for (const el of Object.values(byId)) { el.children = []; el.textContent = ''; el.hidden = false; el.href = ''; }
        const ctx = vm.createContext({
            URL, Date, Promise, Array, String, Number,
            document: {
                querySelector: sel => byId[sel] || makeEl(),
                createElement: tag => makeEl(tag),
            },
            chrome: {
                runtime: {sendMessage: async () => statusResp},
                storage: {session: {get: async () => ({tracking: trackingObj})}},
            },
            fetch: async () => ({ok: true, json: async () => noticeRows}),
            OGKDesign: {extensionBadges: {}, terminology: {categories: {}, brand: {childPortal: 'Góc của con'}}},
        });
        vm.runInContext(noticesSource, ctx);
        for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r));
    };

    // Disconnected reconnect link includes ?device_id=
    await runNotices({
        statusResp: {state: 'disconnected', reason: 'browser_restarted', last_origin: 'https://192.168.1.10:8008', last_device_id: '11111111-1111-1111-1111-111111111111'},
        trackingObj: null, noticeRows: [],
    });
    assert.match(byId['#reconnect'].href, /device_id=11111111-1111-1111-1111-111111111111/);

    // Connected notices render browser-observed blocked_domain timestamps and exclude desktop blocked_app / DNS rows
    await runNotices({
        statusResp: {state: 'connected', device_id: '11111111-1111-1111-1111-111111111111', expires_at: '2026-12-31T10:00:00Z'},
        trackingObj: {protocol: 'v1', origin: 'https://192.168.1.10:8008', token: 'a'.repeat(43)},
        noticeRows: [
            {delivery_id: 'd-app', ts: '2026-12-24T09:15:00Z', type: 'blocked_app', subject: 'game.exe'},
            {delivery_id: 'd-dns', ts: '2026-12-24T09:18:00Z', type: 'blocked_domain', source: 'dns_filter', subject: 'dns-only.example'},
            {delivery_id: 'd-nav', ts: '2026-12-24T09:20:00Z', type: 'blocked_domain', source: 'browser_navigation', subject: 'game.example'},
        ],
    });
    assert.equal(byId['#notices'].children.length, 1);
    const navRow = byId['#notices'].children[0];
    assert.equal(navRow.children[1].children[0].textContent, 'game.example');
    assert.match(navRow.children[2].textContent, /\d{2}\/\d{2}, \d{2}:\d{2}/, 'notices.js must render item.ts timestamp');
});

test('Phase 8A D2/D3/D5: honest first-install status, stale-origin mismatch & popup reset, TLS/auth errors, and Agent separation', async () => {
    // 1. Fresh install starts as not_connected (NEVER browser_restarted) and preserves it across worker wakes.
    const fresh = browser('Chrome/100 Edg/100', samplePolicy({server_host: '192.168.64.3'}));
    await fresh.handlers.installed();
    await fresh.handlers.startup();
    const freshStatus = await new Promise(resolve => fresh.handlers.message({type: 'get-status'}, {}, resolve));
    assert.equal(freshStatus.state, 'disconnected');
    assert.equal(freshStatus.reason, 'not_connected');
    assert.equal(freshStatus.last_origin, null);
    assert.equal(freshStatus.trusted_origin, null);

    // 2. Stale persisted last_origin (e.g. old server / gateway 192.168.64.1) rejects 192.168.64.3 cleanly with origin_mismatch
    //    and zero network fetch, preserving F-P0-04 origin pinning until explicit popup reset.
    const stale = browser('Chrome/100 Edg/100', samplePolicy({server_host: '192.168.64.3'}), {
        initialLocal: {
            protocol: 'v1',
            v1Status: {state: 'disconnected', reason: 'browser_restarted', last_origin: 'https://192.168.64.1:8008'},
        },
        initialTabs: [{id: 42, url: 'https://192.168.64.3:8008/child/', active: true}],
    });
    const callsBefore = stale.calls.length;
    const mismatch = await stale.connect('https://192.168.64.3:8008', '/child/');
    assert.deepEqual({...mismatch}, {
        connected: false,
        reason: 'origin_mismatch',
        trusted_origin: 'https://192.168.64.1:8008',
    });
    assert.equal(stale.calls.length, callsBefore, 'origin_mismatch must not send token to mismatched origin');

    // Resetting trusted origin from extension popup clears stale origin, re-injects connect.js into new /child/ tab, and allows connecting.
    const resetRes = await new Promise(resolve => stale.handlers.message({type: 'reset-trusted-origin'}, {url: 'chrome-extension://fixture/notices.html'}, resolve));
    assert.deepEqual({...resetRes}, {reset: true});
    assert.equal(stale.local.trustedOrigin, null);
    assert.equal(stale.local.v1Status.reason, 'not_connected');
    assert.ok(stale.injected.some(spec => spec.target.tabId === 42), 'reset must re-attach connect.js to open /child/ tab');
    assert.equal((await stale.connect('https://192.168.64.3:8008', '/child/')).connected, true);

    // 3. Network/TLS failure returns network_or_tls_error and HTTP 401 returns auth_rejected.
    const tlsFail = browser('Chrome/100 Edg/100', samplePolicy({server_host: '192.168.64.3'}));
    tlsFail.setNetworkError(true);
    assert.deepEqual({...(await tlsFail.connect('https://192.168.64.3:8008', '/child/'))}, {
        connected: false,
        reason: 'network_or_tls_error',
    });

    const authFail = browser('Chrome/100 Edg/100', samplePolicy({server_host: '192.168.64.3'}));
    authFail.status(401);
    assert.deepEqual({...(await authFail.connect('https://192.168.64.3:8008', '/child/'))}, {
        connected: false,
        reason: 'auth_rejected',
    });

    // 4. Worker wake preserves revoked_or_expired_token (does not mislabel as browser_restarted).
    const revoked = browser('Chrome/100 Edg/100', samplePolicy({server_host: '192.168.64.3'}), {
        initialLocal: {
            protocol: 'v1',
            everConnected: true,
            trustedOrigin: 'https://192.168.64.3:8008',
            v1Status: {state: 'disconnected', reason: 'revoked_or_expired_token', last_origin: 'https://192.168.64.3:8008'},
        },
    });
    await revoked.handlers.startup();
    const revStatus = await new Promise(resolve => revoked.handlers.message({type: 'get-status'}, {}, resolve));
    assert.equal(revStatus.reason, 'revoked_or_expired_token');

    // 5. notices.js distinguishes first-time not_connected from browser_restarted, exposes reset-origin safely,
    //    hides reset-origin when managed_origin is enforced, and notes core Agent protection separately.
    const noticesSource = readFileSync(path.join(extDir, 'notices.js'), 'utf8');
    const makeEl = (tag = 'div') => ({
        tag, className: '', textContent: '', hidden: false, disabled: false, href: '', children: [], onclick: null,
        append(...items) { this.children.push(...items); },
        replaceChildren(...items) { this.children = [...items]; },
    });
    const runPopup = async (statusResp) => {
        const sent = [];
        const byId = {
            '#badge': makeEl('span'), '#status': makeEl('p'), '#detail': makeEl('p'),
            '#reconnect': makeEl('a'), '#reset-origin': makeEl('button'),
            '#notices-section': makeEl('section'), '#notices': makeEl('div'),
        };
        const ctx = vm.createContext({
            URL, Date, Promise, Array, String, Number,
            document: {querySelector: sel => byId[sel] || makeEl(), createElement: tag => makeEl(tag)},
            chrome: {
                runtime: {
                    sendMessage: async msg => {
                        sent.push(msg);
                        if (msg.type === 'reset-trusted-origin') return {reset: true};
                        return statusResp;
                    },
                },
                storage: {session: {get: async () => ({tracking: null})}},
            },
            fetch: async () => ({ok: true, json: async () => []}),
            OGKDesign: {extensionBadges: {}, terminology: {categories: {}, brand: {childPortal: 'Góc của con'}}},
        });
        vm.runInContext(noticesSource, ctx);
        for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r));
        return {byId, sent};
    };

    // First-time install: never mentions browser restart, hides reconnect & reset buttons, keeps copy concise without Agent technical note.
    const pFresh = await runPopup({state: 'disconnected', reason: 'not_connected', last_origin: null, trusted_origin: null, managed_origin: null});
    assert.doesNotMatch(pFresh.byId['#detail'].textContent, /vừa khởi động lại/i);
    assert.match(pFresh.byId['#detail'].textContent, /địa chỉ HTTPS của máy chủ gia đình/i);
    assert.equal(pFresh.byId['#reconnect'].hidden, true);
    assert.equal(pFresh.byId['#reset-origin'].hidden, true);

    // Stale pinned origin (e.g. 192.168.64.1): shows pinned host on reconnect button AND offers reset-origin button.
    const pStale = await runPopup({
        state: 'disconnected', reason: 'browser_restarted',
        last_origin: 'https://192.168.64.1:8008', trusted_origin: 'https://192.168.64.1:8008', managed_origin: null,
    });
    assert.equal(pStale.byId['#reconnect'].hidden, false);
    assert.match(pStale.byId['#reconnect'].textContent, /192\.168\.64\.1:8008/);
    assert.equal(pStale.byId['#reset-origin'].hidden, false);
    await pStale.byId['#reset-origin'].onclick();
    assert.ok(pStale.sent.some(m => m.type === 'reset-trusted-origin'));

    // Enterprise managed_origin: hides reset-origin button.
    const pManaged = await runPopup({
        state: 'disconnected', reason: 'browser_restarted',
        last_origin: 'https://192.168.64.3:8008', trusted_origin: 'https://192.168.64.3:8008', managed_origin: 'https://192.168.64.3:8008',
    });
    assert.equal(pManaged.byId['#reset-origin'].hidden, true);
});

test('MT-02: pulse.js stops its interval cleanly on synchronous and async Extension context invalidated errors', async () => {
    const pulseSource = readFileSync(path.join(extDir, 'pulse.js'), 'utf8');

    const runPulseScenario = ({runtimeId, sendImpl}) => {
        let tick = null;
        let cleared = 0;
        const sent = [];
        const doc = new Proxy({hidden: false}, {
            get(target, key) {
                assert.equal(key, 'hidden', 'pulse.js must only read document.hidden');
                return target[key];
            },
        });
        const runtime = {
            id: runtimeId,
            sendMessage(msg) {
                sent.push(msg);
                return sendImpl(msg);
            },
        };
        vm.runInNewContext(pulseSource, {
            document: doc,
            setInterval(fn) { tick = fn; return 77; },
            clearInterval(id) { assert.equal(id, 77); cleared += 1; },
            chrome: {runtime},
        });
        return {doc, runtime, sent, tick: () => tick(), cleared: () => cleared};
    };

    // 1. Synchronous "Extension context invalidated" throw stops interval with zero uncaught error.
    const syncCase = runPulseScenario({
        runtimeId: 'ext-1',
        sendImpl() { throw new Error('Extension context invalidated.'); },
    });
    assert.doesNotThrow(() => syncCase.tick());
    assert.equal(syncCase.sent.length, 1);
    assert.equal(syncCase.cleared(), 1);

    // 2. Async Promise rejection with "Extension context invalidated" also stops interval cleanly.
    const asyncCase = runPulseScenario({
        runtimeId: 'ext-1',
        sendImpl() { return Promise.reject(new Error('Extension context invalidated.')); },
    });
    assert.doesNotThrow(() => asyncCase.tick());
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(asyncCase.cleared(), 1);

    // 3. Invalidated chrome.runtime.id stops interval before calling sendMessage.
    const noIdCase = runPulseScenario({
        runtimeId: undefined,
        sendImpl() { throw new Error('should not be called'); },
    });
    assert.doesNotThrow(() => noIdCase.tick());
    assert.equal(noIdCase.sent.length, 0);
    assert.equal(noIdCase.cleared(), 1);

    // 4. Hidden tab does not pulse or clear interval; visible valid tab pulses normally.
    const okCase = runPulseScenario({
        runtimeId: 'ext-1',
        sendImpl() { return Promise.resolve({ok: true}); },
    });
    okCase.doc.hidden = true;
    okCase.tick();
    assert.equal(okCase.sent.length, 0);
    assert.equal(okCase.cleared(), 0);
    okCase.doc.hidden = false;
    okCase.tick();
    assert.equal(okCase.sent.length, 1);
    assert.equal(okCase.sent[0].type, 'pulse');
    assert.equal(okCase.cleared(), 0);
});

test('MT-08: browser/OS restart auto-reconnects online, restores offline_cached when server down, and wipes on expiry/revocation/origin mismatch', async () => {
    const app = browser('Chrome/100 Edg/100', samplePolicy({server_host: '192.168.64.3'}));
    assert.equal((await app.connect('https://192.168.64.3:8008', '/child/', 43200)).connected, true);
    const savedLocal = structuredClone(app.local);
    assert.equal(savedLocal.v1Session.origin, 'https://192.168.64.3:8008');

    // 1. Browser / Windows reboot while server is OFFLINE: restores offline_cached + DNR rules automatically,
    //    then resumes connected (ON) automatically when server becomes reachable on next alarm.
    const offlineBoot = browser('Chrome/100 Edg/100', samplePolicy({server_host: '192.168.64.3'}), {
        initialLocal: savedLocal,
    });
    offlineBoot.setNetworkError(true);
    await offlineBoot.settle(); // worker wake runs reconcileV1OnWorkerWake()
    const stOffline = await offlineBoot.getStatus();
    assert.equal(stOffline.state, 'offline_cached');
    assert.equal(stOffline.cached_page_protection, true);
    assert(offlineBoot.rules().some(r => r.condition?.requestDomains?.includes('example.com')),
        'cached DNR rules must be restored offline after restart');
    assert(offlineBoot.alarmsCreated.length >= 1, 'sync alarm must be re-registered on restore');

    // Server comes back online -> alarm resumes sync automatically with updated policy v2.
    offlineBoot.setNetworkError(false);
    offlineBoot.setPolicy(samplePolicy({server_host: '192.168.64.3', policy_version: 2, policy_hash: 'hash-v2'}));
    offlineBoot.advanceMs(35_000);
    offlineBoot.handlers.alarm({name: 'mmt-web-usage'});
    await offlineBoot.settle();
    const stOnline = await offlineBoot.getStatus();
    assert.equal(stOnline.state, 'connected');
    assert.equal(stOnline.policy_version, 2);

    // 2. Restart AFTER 12-hour token TTL elapsed -> wipes v1Session & DNR rules without trusting expired token.
    const expiredTokenBoot = browser('Chrome/100 Edg/100', samplePolicy({server_host: '192.168.64.3'}), {
        initialLocal: savedLocal,
    });
    await expiredTokenBoot.settle();
    delete expiredTokenBoot.storage.tracking;
    expiredTokenBoot.advanceMs(12 * 3600 * 1000 + 60_000);
    expiredTokenBoot.handlers.startup();
    await expiredTokenBoot.settle();
    const stExpired = await expiredTokenBoot.getStatus();
    assert.equal(stExpired.state, 'disconnected');
    assert.equal(stExpired.reason, 'revoked_or_expired_token');
    assert.equal(expiredTokenBoot.local.v1Session, undefined);
    assert(!expiredTokenBoot.rules().some(r => r.id >= 10000));

    // 3. Restart when persisted origin mismatches managedOrigin -> refuses restore and wipes stale v1Session.
    const managedMismatch = browser('Chrome/100 Edg/100', samplePolicy({server_host: '192.168.64.9'}), {
        initialLocal: savedLocal,
        initialManaged: {serverOrigin: 'https://192.168.64.9:8008'},
    });
    await managedMismatch.settle();
    const stManaged = await managedMismatch.getStatus();
    assert.equal(stManaged.state, 'disconnected');
    assert.equal(managedMismatch.local.v1Session, undefined);
    assert.equal(managedMismatch.calls.length, 0, 'must never transmit token to origin violating managedOrigin');
});

test('MT-04 & MT-05: blocked-page reports confirmed navigation block non-blockingly (domain-only, deduplicated)', async () => {
    const app = browser('Chrome/100 Edg/100');
    assert.equal((await app.connect()).connected, true);
    app.calls.length = 0;

    // 1. Opening blocked.html for a blocked host returns context immediately AND reports domain-only block.
    const ctx = await app.blockedPage('blocked', 'sub.example.com');
    assert.equal(ctx.protocol, 'v1');
    assert.equal(ctx.still_blocked, true);
    await app.settle();
    const navCalls = app.calls.filter(c => c.url.endsWith('/api/v1/extension/blocked-navigation'));
    assert.equal(navCalls.length, 1);
    assert.deepEqual(JSON.parse(navCalls[0].options.body), {domain: 'sub.example.com', kind: 'blocked'});

    // 2. Immediate reload of blocked.html within 10s cooldown does NOT send a duplicate report.
    await app.blockedPage('blocked', 'sub.example.com');
    await app.settle();
    assert.equal(app.calls.filter(c => c.url.endsWith('/api/v1/extension/blocked-navigation')).length, 1);

    // 3. Offline network failure never blocks blocked-page resolution.
    app.setNetworkError(true);
    app.advanceMs(15_000);
    const offlineCtx = await app.blockedPage('blocked', 'example.com');
    assert.equal(offlineCtx.protocol, 'v1');
    assert.equal(offlineCtx.still_blocked, true);
});

test('Phase 4B.4: compact popup states, browser-only history grouping/dedup, safety strip, portal link, and blocked-page voice', async () => {
    const noticesHtml = readFileSync(path.join(extDir, 'notices.html'), 'utf8');
    const blockedHtml = readFileSync(path.join(extDir, 'blocked.html'), 'utf8');
    const blockedJs = readFileSync(path.join(extDir, 'blocked.js'), 'utf8');
    const noticesSource = readFileSync(path.join(extDir, 'notices.js'), 'utf8');

    // Static HTML/copy checks
    assert.match(noticesHtml, /Trang web bị chặn gần đây/);
    assert.match(noticesHtml, /Trang học tập &amp; an toàn/);
    assert.match(noticesHtml, /Hỗ trợ trẻ em/);
    assert.match(noticesHtml, /Mở Góc của con/);
    assert.equal(noticesHtml.includes('chạy tách biệt với tiện ích này'), false);
    assert.equal(noticesHtml.includes('id="agent-note"'), false);
    assert.match(blockedHtml, /Con có thể xem quy tắc/);
    assert.equal(blockedHtml.includes('Em có thể'), false);
    assert.equal(blockedJs.includes('Em có thể'), false);
    assert.equal(blockedJs.includes('Em đã dùng'), false);

    const makeEl = (tag = 'div') => ({
        tag, className: '', textContent: '', title: '', hidden: false, disabled: false, href: '',
        attrs: {}, children: [], onclick: null,
        setAttribute(k, v) { this.attrs[k] = String(v); },
        append(...items) { this.children.push(...items); },
        appendChild(item) { this.children.push(item); },
        replaceChildren(...items) { this.children = [...items]; },
    });

    const runScenario = async ({statusResp, trackingObj = null, noticeRows = [], fetchStatus = 200, fetchReject = false}) => {
        const fetchedUrls = [];
        const byId = {
            '#status-card': makeEl('section'), '#status-icon': makeEl('span'),
            '#badge': makeEl('div'), '#status': makeEl('p'), '#detail': makeEl('p'),
            '#safety-strip': makeEl('section'), '#reconnect': makeEl('a'), '#popup-footer': makeEl('footer'),
            '#reset-origin': makeEl('button'), '#notices-section': makeEl('section'), '#notices': makeEl('div'),
        };
        const ctx = vm.createContext({
            URL, Date, Promise, Array, String, Number, Set, Map,
            document: {
                querySelector: sel => byId[sel] || makeEl(),
                createElement: tag => makeEl(tag),
                createElementNS: (_ns, tag) => makeEl(tag),
            },
            chrome: {
                runtime: {sendMessage: async () => statusResp},
                storage: {session: {get: async () => ({tracking: trackingObj})}},
            },
            fetch: async url => {
                fetchedUrls.push(String(url));
                if (fetchReject) throw new Error('network down');
                return {ok: fetchStatus >= 200 && fetchStatus < 300, status: fetchStatus, json: async () => noticeRows};
            },
            OGKDesign: {extensionBadges: {}, terminology: {categories: {}, brand: {childPortal: 'Góc của con'}}},
        });
        vm.runInContext(noticesSource, ctx);
        for (let i = 0; i < 8; i++) await new Promise(r => setImmediate(r));
        return {byId, fetchedUrls};
    };

    const farFutureIso = new Date(Date.now() + 5 * 86400 * 1000).toISOString();
    const soonIso = new Date(Date.now() + 3 * 3600 * 1000).toISOString();
    const tracking = {protocol: 'v1', origin: 'https://192.168.64.3:8008', token: 'a'.repeat(43), device_id: '11111111-1111-4111-8111-111111111111'};

    // 1. Normal connected: "Đang bảo vệ" / "Đã đồng bộ quy tắc", no version, no expiry, portal link + safety strip,
    //    distinct same-minute events grouped with ×2, duplicate delivery_id deduplicated, DNS/app excluded.
    const normal = await runScenario({
        statusResp: {state: 'connected', policy_version: 21, expires_at: farFutureIso, trusted_origin: tracking.origin, device_id: tracking.device_id, cached_page_protection: true},
        trackingObj: tracking,
        noticeRows: [
            {delivery_id: 'ev-1', ts: '2026-12-28T17:14:10Z', type: 'blocked_domain', source: 'browser_navigation', subject: 'facebook.com'},
            {delivery_id: 'ev-1', ts: '2026-12-28T17:14:10Z', type: 'blocked_domain', source: 'browser_navigation', subject: 'facebook.com'}, // exact duplicate ID -> dedup
            {delivery_id: 'ev-2', ts: '2026-12-28T17:14:40Z', type: 'blocked_domain', source: 'browser_navigation', subject: 'facebook.com'}, // distinct event in same minute -> count 2
            {delivery_id: 'ev-3', ts: '2026-12-28T17:10:00Z', type: 'blocked_domain', source: 'browser_navigation', subject: 'reddit.com'},
            {delivery_id: 'ev-dns', ts: '2026-12-28T17:15:00Z', type: 'blocked_domain', source: 'dns_filter', subject: 'dns-noise.com'},
            {delivery_id: 'ev-app', ts: '2026-12-28T17:15:05Z', type: 'blocked_app', subject: 'putty.exe'},
        ],
    });
    assert.equal(normal.byId['#badge'].textContent, 'Đang bảo vệ');
    assert.equal(normal.byId['#status'].textContent, 'Đã đồng bộ quy tắc');
    assert.equal(normal.byId['#status-card'].attrs['data-tone'], 'success');
    assert.equal(normal.byId['#detail'].hidden, true, 'Connected normal state must not display permanent expiry note');
    assert.equal(normal.byId['#status'].textContent.includes('v21'), false);
    assert.equal(normal.byId['#safety-strip'].hidden, false);
    assert.equal(normal.byId['#reconnect'].hidden, false);
    assert.equal(normal.byId['#reconnect'].textContent, 'Mở Góc của con');
    assert.equal(normal.byId['#reconnect'].href, 'https://192.168.64.3:8008/child/?device_id=11111111-1111-4111-8111-111111111111');
    assert.equal(normal.fetchedUrls[0], 'https://192.168.64.3:8008/api/v1/extension/notices?source=browser_navigation');
    assert.equal(normal.byId['#notices'].children.length, 2, 'Only facebook.com (grouped ×2) and reddit.com should appear');
    const fbRow = normal.byId['#notices'].children[0];
    assert.equal(fbRow.children[1].children[0].textContent, 'facebook.com');
    assert.equal(fbRow.children[1].children[1].textContent, '×2', 'Two distinct events for same domain must show ×2 count');
    assert.equal(normal.byId['#notices'].children[1].children[1].children[0].textContent, 'reddit.com');

    // 2. Expiring soon (<24h) shows offline expiry note even when connected
    const expiringSoon = await runScenario({
        statusResp: {state: 'connected', expires_at: soonIso, trusted_origin: tracking.origin, device_id: tracking.device_id, cached_page_protection: true},
        trackingObj: tracking,
        noticeRows: [],
    });
    assert.equal(expiringSoon.byId['#detail'].hidden, false);
    assert.match(expiringSoon.byId['#detail'].textContent, /Hiệu lực ngoại tuyến đến/);
    assert.match(expiringSoon.byId['#notices'].children[0].textContent, /Chưa có trang web nào bị chặn/);

    // 3. Awaiting policy / syncing
    const syncing = await runScenario({
        statusResp: {state: 'awaiting_policy', trusted_origin: tracking.origin, device_id: tracking.device_id},
        trackingObj: tracking,
    });
    assert.equal(syncing.byId['#badge'].textContent, 'Đang đồng bộ');
    assert.equal(syncing.byId['#status-card'].attrs['data-tone'], 'primary');

    // 4. Offline cached protection
    const offline = await runScenario({
        statusResp: {state: 'offline_cached', expires_at: farFutureIso, trusted_origin: tracking.origin, device_id: tracking.device_id, cached_page_protection: true},
        trackingObj: tracking,
    });
    assert.equal(offline.byId['#badge'].textContent, 'Bảo vệ ngoại tuyến');
    assert.equal(offline.byId['#status-card'].attrs['data-tone'], 'warning');
    assert.match(offline.byId['#status'].textContent, /Hiệu lực đến/);
    assert.equal(offline.byId['#notices-section'].hidden, false);

    // 5. Expired offline policy -> "Cần kiểm tra"
    const expired = await runScenario({
        statusResp: {state: 'expired', trusted_origin: tracking.origin, device_id: tracking.device_id},
    });
    assert.equal(expired.byId['#badge'].textContent, 'Cần kiểm tra');
    assert.equal(expired.byId['#status-card'].attrs['data-tone'], 'warning');

    // 6. Auth error (401 on notices fetch) -> "Cần kiểm tra"
    const auth401 = await runScenario({
        statusResp: {state: 'connected', expires_at: farFutureIso, trusted_origin: tracking.origin, device_id: tracking.device_id, cached_page_protection: true},
        trackingObj: tracking,
        fetchStatus: 401,
    });
    assert.equal(auth401.byId['#badge'].textContent, 'Cần kiểm tra');
    assert.equal(auth401.byId['#status-card'].attrs['data-tone'], 'danger');
});

test('P5-P1-03: policy_eval allows classified EDUCATION domains and NT6 exemptions when UNCLASSIFIED is block/ask', () => {
    const sandbox = {URL, URLSearchParams, Date, Map, Set, Math};
    vm.runInNewContext(policyEvalSource, sandbox);
    const api = sandbox.MMTPolicyEval;

    const snapshot = samplePolicy({
        unclassified_action: 'block',
        exempt_domains: ['bocongan.gov.vn', 'moet.gov.vn', 'school.example', 'tongdai111.vn'],
        domain_rules: [
            {domain: 'facebook.com', action: 'allow', category: 'social', include_subdomains: true},
            {domain: 'gaming.facebook.com', action: 'block', category: 'games', include_subdomains: true},
            {domain: 'tongdai111.vn', action: 'block', category: 'unclassified', include_subdomains: true},
        ],
        category_entries: [
            {domain: 'khanacademy.org', action: 'allow', category: 'education'},
            {domain: 'wikipedia.org', action: 'allow', category: 'education'},
            {domain: 'sub.khanacademy.org', action: 'block', category: 'games'},
        ],
    });

    // evaluateNavigationDecision parity
    assert.equal(api.evaluateNavigationDecision('https://khanacademy.org/math', snapshot).blocked, false);
    assert.equal(api.evaluateNavigationDecision('https://vi.wikipedia.org/wiki/Test', snapshot).blocked, false);
    assert.equal(api.evaluateNavigationDecision('https://sub.khanacademy.org/', snapshot).blocked, true);
    assert.equal(api.evaluateNavigationDecision('https://unknown-site.example/', snapshot).blocked, true);
    assert.equal(api.evaluateNavigationDecision('https://facebook.com/', snapshot).blocked, false);
    assert.equal(api.evaluateNavigationDecision('https://gaming.facebook.com/', snapshot).blocked, true);
    assert.equal(api.evaluateNavigationDecision('https://tongdai111.vn/', snapshot).blocked, false);

    // DNR priority tiers: allow category rule (>100) outranks UNCLASSIFIED catch-all (50),
    // and subdomain category block (103) outranks apex allow (102).
    const rules = api.buildV1DnrRules(snapshot, 'chrome-extension://ext/blocked.html');
    const unclassRule = rules.find(r => r.priority === api.UNCLASSIFIED_PRIORITY);
    const eduAllow = rules.find(r => r.action.type === 'allow' && r.condition.requestDomains?.includes('khanacademy.org'));
    const subBlock = rules.find(r => r.action.type === 'redirect' && r.condition.requestDomains?.includes('sub.khanacademy.org'));
    assert.ok(unclassRule);
    assert.ok(eduAllow && eduAllow.priority > unclassRule.priority);
    assert.ok(subBlock && subBlock.priority > eduAllow.priority);
});

test('P5-P2-02: expired policy keeps valid credential for auto-resync, never claims active protection, and wipes revoked/expired credentials', async () => {
    const shortLivedPolicy = samplePolicy({
        server_host: '192.168.64.3',
        policy_version: 1,
        policy_hash: 'hash-v1',
        expires_at: '2026-12-01T14:00:00Z', // expires in 2h while 12h credential stays valid until 2026-12-02T00:00:00Z
    });
    const app = browser('Chrome/100 Edg/100', shortLivedPolicy);
    assert.equal((await app.connect('https://192.168.64.3:8008', '/child/', 43200)).connected, true);
    assert.equal((await app.getStatus()).state, 'connected');
    assert.equal((await app.getStatus()).cached_page_protection, true);
    const savedLocal = structuredClone(app.local);

    // 1. Policy expires (T+3h) while 12h credential is still valid AND server is OFFLINE across worker wake/startup:
    //    MUST preserve v1Session token, clear DNR rules, report state="expired" (NEVER "disconnected" or "connected").
    const offlineExpired = browser('Chrome/100 Edg/100', shortLivedPolicy, {initialLocal: savedLocal});
    offlineExpired.setNetworkError(true);
    offlineExpired.setNow('2026-12-01T15:00:00Z');
    offlineExpired.handlers.startup();
    await offlineExpired.settle();
    const stOfflineExp = await offlineExpired.getStatus();
    assert.equal(stOfflineExp.state, 'expired');
    assert.equal(stOfflineExp.reason, 'policy_expired');
    assert.equal(stOfflineExp.cached_page_protection, false);
    assert.ok(offlineExpired.local.v1Session?.token, 'valid 12h credential must NOT be wiped just because cached policy expired');
    assert(!offlineExpired.rules().some(r => r.id >= 10000), 'DNR rules must be cleared when policy expired');

    // 2. Server comes back online STILL returning expired policy -> stays "expired", navigation_enforcing=false, keeps valid token.
    offlineExpired.setNetworkError(false);
    offlineExpired.advanceMs(35_000);
    offlineExpired.handlers.alarm({name: 'mmt-web-usage'});
    await offlineExpired.settle();
    const stStillExp = await offlineExpired.getStatus();
    assert.equal(stStillExp.state, 'expired');
    assert.equal(stStillExp.cached_page_protection, false);
    assert.ok(offlineExpired.local.v1Session?.token);
    const expPulses = offlineExpired.calls.filter(c => c.url.endsWith('/api/v1/extension/pulse'));
    assert.ok(expPulses.length > 0);
    assert.equal(JSON.parse(expPulses.at(-1).options.body).navigation_enforcing, false);

    // 3. Parent publishes a fresh unexpired policy v2 -> next alarm auto-resyncs to "connected" WITHOUT re-pairing.
    offlineExpired.setPolicy(samplePolicy({
        server_host: '192.168.64.3',
        policy_version: 2,
        policy_hash: 'hash-v2',
        expires_at: '2026-12-08T15:00:00Z',
    }));
    offlineExpired.advanceMs(35_000);
    offlineExpired.handlers.alarm({name: 'mmt-web-usage'});
    await offlineExpired.settle();
    const stRecovered = await offlineExpired.getStatus();
    assert.equal(stRecovered.state, 'connected');
    assert.equal(stRecovered.policy_version, 2);
    assert.equal(stRecovered.cached_page_protection, true);
    assert(offlineExpired.rules().some(r => r.condition?.requestDomains?.includes('example.com')));

    // 4. Policy expired + credential REVOKED (HTTP 401) -> immediately wipes v1Session & DNR and marks disconnected.
    const revokedExpired = browser('Chrome/100 Edg/100', shortLivedPolicy, {initialLocal: savedLocal});
    revokedExpired.setNow('2026-12-01T15:00:00Z');
    revokedExpired.status(401);
    revokedExpired.handlers.startup();
    await revokedExpired.settle();
    const stRevoked = await revokedExpired.getStatus();
    assert.equal(stRevoked.state, 'disconnected');
    assert.equal(stRevoked.reason, 'revoked_or_expired_token');
    assert.equal(revokedExpired.local.v1Session, undefined);
    assert(!revokedExpired.rules().some(r => r.id >= 10000));

    // 5. Policy expired + 12h credential ALSO expired (T+13h) on restart -> wipes v1Session without making network calls.
    const bothExpired = browser('Chrome/100 Edg/100', shortLivedPolicy, {initialLocal: savedLocal});
    bothExpired.setNow('2026-12-02T01:00:00Z');
    bothExpired.handlers.startup();
    await bothExpired.settle();
    const stBoth = await bothExpired.getStatus();
    assert.equal(stBoth.state, 'disconnected');
    assert.equal(stBoth.reason, 'revoked_or_expired_token');
    assert.equal(bothExpired.local.v1Session, undefined);
    assert.equal(bothExpired.calls.filter(c => c.url.includes('/api/v1/')).length, 0);

    // 6. Persisted expired v1Status without v1Session is preserved as "expired" (not overwritten to "disconnected").
    const persistedExpiredOnly = browser('Chrome/100 Edg/100', shortLivedPolicy, {
        initialLocal: {
            protocol: 'v1',
            everConnected: true,
            trustedOrigin: 'https://192.168.64.3:8008',
            v1Status: {state: 'expired', reason: 'policy_expired', last_origin: 'https://192.168.64.3:8008'},
        },
    });
    persistedExpiredOnly.handlers.startup();
    await persistedExpiredOnly.settle();
    const stPreserved = await persistedExpiredOnly.getStatus();
    assert.equal(stPreserved.state, 'expired');
    assert.equal(stPreserved.reason, 'policy_expired');
    assert.equal(stPreserved.cached_page_protection, false);
});






