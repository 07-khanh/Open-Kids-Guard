const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const fsp = require('node:fs/promises');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const {spawn} = require('node:child_process');

const root = path.resolve(__dirname, '..');
const SYNTHETIC_DEVICE_ID = '00000000-0000-4000-8000-000000000099';
const SYNTHETIC_CHILD_ID = '00000000-0000-4000-8000-000000000088';
const SYNTHETIC_PIN = '654321';

function findBrowserTargets() {
    const envOverride = (process.env.OGK_TEST_BROWSER || '').trim();
    if (envOverride) {
        return fs.existsSync(envOverride) ? [{label: path.basename(envOverride), executable: envOverride}] : [];
    }
    const groups = process.platform === 'darwin'
        ? [
            {label: 'Chrome', paths: ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/Applications/Chromium.app/Contents/MacOS/Chromium']},
            {label: 'Edge', paths: ['/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge']},
        ]
        : process.platform === 'win32'
            ? [
                {
                    label: 'Edge',
                    paths: [
                        path.join(process.env['PROGRAMFILES(X86)'] || 'C:\\Program Files (x86)', 'Microsoft\\Edge\\Application\\msedge.exe'),
                        path.join(process.env.PROGRAMFILES || 'C:\\Program Files', 'Microsoft\\Edge\\Application\\msedge.exe'),
                    ],
                },
                {
                    label: 'Chrome',
                    paths: [
                        path.join(process.env.PROGRAMFILES || 'C:\\Program Files', 'Google\\Chrome\\Application\\chrome.exe'),
                        path.join(process.env['PROGRAMFILES(X86)'] || 'C:\\Program Files (x86)', 'Google\\Chrome\\Application\\chrome.exe'),
                    ],
                },
            ]
            : [
                {label: 'Chrome', paths: ['/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser']},
                {label: 'Edge', paths: ['/usr/bin/microsoft-edge']},
            ];
    const found = [];
    for (const group of groups) {
        const exe = group.paths.find(p => p && fs.existsSync(p));
        if (exe) found.push({label: group.label, executable: exe});
    }
    return found;
}

function resolveDashboardImport(fromFile, specifier) {
    if (specifier.startsWith('/assets/')) {
        return path.join(root, 'backend/app/assets', specifier.slice('/assets/'.length));
    }
    if (specifier.startsWith('./') || specifier.startsWith('../')) {
        return path.resolve(path.dirname(fromFile), specifier);
    }
    throw new Error(`Unsupported import specifier ${specifier} in ${fromFile}`);
}

function exportedNames(source) {
    const names = new Set();
    for (const m of source.matchAll(/\bexport\s+(?:async\s+)?(?:function|class|const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)/g)) {
        names.add(m[1]);
    }
    for (const m of source.matchAll(/\bexport\s*\{([^}]+)\}/g)) {
        for (const item of m[1].split(',')) {
            const parts = item.trim().split(/\s+as\s+/);
            const name = (parts[1] || parts[0] || '').trim();
            if (name) names.add(name);
        }
    }
    return names;
}

test('all dashboard ES module imports resolve to real exported symbols on disk', async () => {
    const jsFiles = [
        'child-app/v1.js',
        'child-app/child-views.js',
        'child-app/request-submit.js',
        'child-app/extension-connect.js',
        'parent-app/script.js',
        'parent-app/parent-views.js',
        'parent-app/v1-auth.js',
        'parent-app/policy-editor.js',
        'parent-app/device-status.js',
        'parent-app/lifecycle.js',
        'parent-app/binding-wizard.js',
        'parent-app/onboarding-guide.js',
        'backend/app/assets/v1-api.js',
        'backend/app/assets/v1-reports.js',
        'backend/app/assets/vi-datetime.js',
        'backend/app/assets/ogk-terminology.js',
        'backend/app/assets/qr-svg.js',
    ];
    for (const rel of jsFiles) {
        const full = path.join(root, rel);
        const source = await fsp.readFile(full, 'utf8');
        for (const match of source.matchAll(/\bimport\s*\{([^}]+)\}\s*from\s*['"]([^'"]+)['"]/g)) {
            const target = resolveDashboardImport(full, match[2]);
            assert.ok(fs.existsSync(target), `${rel} imports missing module ${match[2]} (${target})`);
            const targetExports = exportedNames(await fsp.readFile(target, 'utf8'));
            for (const item of match[1].split(',')) {
                const imported = item.trim().split(/\s+as\s+/)[0].trim();
                if (!imported) continue;
                assert.ok(
                    targetExports.has(imported),
                    `${rel} imports missing export '${imported}' from ${match[2]}`
                );
            }
        }
    }
});

function startTestServer() {
    const state = {
        breakApiModule: false,
        failNextRequestCsrf: false,
        sessionCookie: 'sess-synthetic-token',
        csrfToken: 'csrf-synthetic-token',
        requests: [],
        seenHttp: [],
    };
    const mime = {
        '.html': 'text/html; charset=utf-8',
        '.js': 'text/javascript; charset=utf-8',
        '.css': 'text/css; charset=utf-8',
        '.svg': 'image/svg+xml',
        '.png': 'image/png',
    };
    const server = http.createServer(async (req, res) => {
        const url = new URL(req.url, 'http://127.0.0.1');
        const chunks = [];
        for await (const chunk of req) chunks.push(chunk);
        const rawBody = Buffer.concat(chunks).toString('utf8');
        state.seenHttp.push({
            method: req.method,
            url: req.url,
            pathname: url.pathname,
            search: url.search,
            csrf: req.headers['x-csrf-token'] || null,
            cookie: req.headers.cookie || null,
            body: rawBody,
        });

        const sendJson = (code, payload, extraHeaders = {}) => {
            res.writeHead(code, {
                'Content-Type': 'application/json',
                'Cache-Control': 'no-cache, no-store, must-revalidate',
                ...extraHeaders,
            });
            res.end(JSON.stringify(payload));
        };

        if (url.pathname === '/api/v1/auth/login' && req.method === 'POST') {
            const parsed = JSON.parse(rawBody || '{}');
            if (parsed.username !== 'parent' || parsed.password !== 'synthetic-pass-123') {
                return sendJson(401, {detail: 'Invalid credentials'});
            }
            return sendJson(200, {csrf_token: state.csrfToken, expires_in: 43200}, {
                'Set-Cookie': `mmt_session=${state.sessionCookie}; Path=/api/v1; HttpOnly; SameSite=Lax`,
            });
        }
        if (url.pathname === '/api/v1/auth/child-login' && req.method === 'POST') {
            const parsed = JSON.parse(rawBody || '{}');
            if (parsed.device_id !== SYNTHETIC_DEVICE_ID || parsed.pin !== SYNTHETIC_PIN) {
                return sendJson(401, {detail: 'Invalid PIN'});
            }
            return sendJson(200, {csrf_token: state.csrfToken, expires_in: 43200}, {
                'Set-Cookie': `mmt_session=${state.sessionCookie}; Path=/api/v1; HttpOnly; SameSite=Lax`,
            });
        }
        if (url.pathname.startsWith('/api/v1/')) {
            const hasSession = String(req.headers.cookie || '').includes(`mmt_session=${state.sessionCookie}`);
            if (!hasSession) return sendJson(401, {detail: 'Session required'});
            if (req.method !== 'GET') {
                if (state.failNextRequestCsrf || req.headers['x-csrf-token'] !== state.csrfToken) {
                    state.failNextRequestCsrf = false;
                    return sendJson(403, {detail: 'CSRF verification failed'});
                }
            }
            if (url.pathname === '/api/v1/children' && req.method === 'GET') {
                return sendJson(200, [{id: SYNTHETIC_CHILD_ID, name: 'Test Child'}]);
            }
            if (url.pathname === `/api/v1/children/${SYNTHETIC_CHILD_ID}/devices` && req.method === 'GET') {
                return sendJson(200, [{id: SYNTHETIC_DEVICE_ID, child_id: SYNTHETIC_CHILD_ID, last_seen: Math.floor(Date.now() / 1000) - 10}]);
            }
            if (url.pathname === `/api/v1/devices/${SYNTHETIC_DEVICE_ID}/policy` && req.method === 'GET') {
                const cats = ['education', 'entertainment', 'social', 'games', 'age_inappropriate', 'unclassified'];
                return sendJson(200, {
                    published: true,
                    policy: {
                        policy_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
                        parent_id: '99999999-9999-4999-8999-999999999999',
                        child_id: SYNTHETIC_CHILD_ID,
                        device_id: SYNTHETIC_DEVICE_ID,
                        policy_version: 3,
                        key_id: 'sign-v1',
                        timezone: 'Asia/Ho_Chi_Minh',
                        daily_quotas: {weekday_seconds: 5400, weekend_seconds: 7200},
                        weekly_schedule: '1'.repeat(336),
                        app_rules: [],
                        app_group_rules: [],
                        domain_rules: [],
                        category_rules: cats.map(c => ({category: c, action: 'allow', daily_limit_seconds: null})),
                        nt6_allowlist: {school_portals: ['moet.gov.vn'], hotline_domain: 'tongdai111.vn', os_emergency: true},
                        safesearch: [],
                    },
                });
            }
            if (url.pathname === `/api/v1/devices/${SYNTHETIC_DEVICE_ID}/commands` && req.method === 'GET') {
                return sendJson(200, [
                    {command: {command_id: 'c1', action: 'add_15m', sequence: 1}, status: 'applied', error_code: null},
                    {command: {command_id: 'c2', action: 'lock_now', sequence: 2}, status: 'pending', error_code: null},
                    {command: {command_id: 'c3', action: 'unlock', sequence: 3}, status: 'expired', error_code: null},
                    {command: {command_id: 'c4', action: 'lock_now', sequence: 4}, status: 'failed', error_code: 'tray_unavailable'},
                ]);
            }
            if (url.pathname === `/api/v1/devices/${SYNTHETIC_DEVICE_ID}/commands` && req.method === 'POST') {
                const parsed = JSON.parse(rawBody || '{}');
                return sendJson(200, {
                    command: {command_id: 'c-new', action: parsed.action, sequence: 5},
                    status: 'pending',
                    error_code: null,
                });
            }
            if (url.pathname === '/api/v1/deletions' && req.method === 'GET') {
                return sendJson(200, []);
            }
            if (url.pathname === `/api/v1/children/${SYNTHETIC_CHILD_ID}/reports`) {
                return sendJson(200, {
                    timezone: 'Asia/Ho_Chi_Minh', blocked_attempts: 2,
                    today_quota: {
                        day: '2026-12-22',
                        base_limit_seconds: 5400,
                        grant_seconds: 900,
                        effective_limit_seconds: 6300,
                        used_seconds: 1800,
                        remaining_seconds: 4500,
                        policy_version: 3,
                        weekly_schedule: '1'.repeat(336),
                    },
                    daily: [{day: '2026-12-02', overall_seconds: 60, app_seconds: 30, domain_seconds: 30, blocked_apps: 0, blocked_domains: 0}],
                    weekly: [{week_start: '2026-12-01', overall_seconds: 60}],
                    top_apps: [], top_domains: [], category_seconds: {},
                });
            }
            if (url.pathname === `/api/v1/children/${SYNTHETIC_CHILD_ID}/audit`) {
                return sendJson(200, []);
            }
            if (url.pathname === `/api/v1/children/${SYNTHETIC_CHILD_ID}/requests` && req.method === 'GET') {
                return sendJson(200, state.requests);
            }
            if (url.pathname === `/api/v1/children/${SYNTHETIC_CHILD_ID}/requests` && req.method === 'POST') {
                const parsed = JSON.parse(rawBody || '{}');
                const row = {
                    request_id: `req-${state.requests.length + 1}`,
                    reason: parsed.reason,
                    status: 'pending',
                    feedback: null,
                    created_at: Date.now() / 1000,
                    decided_at: null,
                };
                state.requests.push(row);
                return sendJson(201, row);
            }
            return sendJson(404, {detail: 'Not found'});
        }

        let filePath = null;
        if (url.pathname === '/parent' || url.pathname === '/parent/') {
            filePath = path.join(root, 'parent-app/index.html');
        } else if (url.pathname.startsWith('/parent/')) {
            filePath = path.join(root, 'parent-app', url.pathname.slice('/parent/'.length));
        } else if (url.pathname === '/child' || url.pathname === '/child/') {
            filePath = path.join(root, 'child-app/index.html');
        } else if (url.pathname.startsWith('/child/')) {
            filePath = path.join(root, 'child-app', url.pathname.slice('/child/'.length));
        } else if (url.pathname.startsWith('/assets/')) {
            if (state.breakApiModule && url.pathname === '/assets/v1-api.js') {
                res.writeHead(200, {
                    'Content-Type': 'text/javascript; charset=utf-8',
                    'Cache-Control': 'no-cache, no-store, must-revalidate',
                });
                res.end('export class BrokenAPI {}\n');
                return;
            }
            filePath = path.join(root, 'backend/app/assets', url.pathname.slice('/assets/'.length));
        }
        if (!filePath || !fs.existsSync(filePath) || !fs.statSync(filePath).isFile()) {
            res.writeHead(404);
            res.end('Not found');
            return;
        }
        if (req.method !== 'GET' && req.method !== 'HEAD') {
            res.writeHead(405);
            res.end('Method not allowed');
            return;
        }
        res.writeHead(200, {
            'Content-Type': mime[path.extname(filePath)] || 'application/octet-stream',
            'Cache-Control': 'no-cache, no-store, must-revalidate',
            'Pragma': 'no-cache',
            'Expires': '0',
        });
        res.end(await fsp.readFile(filePath));
    });

    return new Promise((resolve, reject) => {
        server.once('error', reject);
        server.listen(0, '127.0.0.1', () => {
            const addr = server.address();
            resolve({server, port: addr.port, state});
        });
    });
}

async function launchHeadlessBrowser(executable, {headlessFlag = '--headless=new'} = {}) {
    const profileDir = await fsp.mkdtemp(path.join(os.tmpdir(), 'ogk-browser-test-'));
    const child = spawn(executable, [
        headlessFlag,
        '--disable-gpu',
        '--no-first-run',
        '--no-default-browser-check',
        '--disable-extensions',
        '--disable-background-networking',
        '--disable-sync',
        '--no-service-autorun',
        '--disable-features=msEdgeSidebarV2,msHubApps,StartupBoost',
        '--remote-debugging-port=0',
        `--user-data-dir=${profileDir}`,
        'about:blank',
    ], {stdio: ['ignore', 'pipe', 'pipe']});

    let stderr = '';
    const wsUrl = await new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error(`Browser startup timed out:\n${stderr}`)), 10_000);
        child.once('exit', code => {
            clearTimeout(timer);
            reject(new Error(`Browser exited early (${code}):\n${stderr}`));
        });
        child.stderr.on('data', chunk => {
            stderr += chunk.toString('utf8');
            const m = stderr.match(/DevTools listening on (ws:\/\/[^\s]+)/);
            if (m) {
                clearTimeout(timer);
                resolve(m[1]);
            }
        });
    });

    const httpBase = wsUrl.replace(/^ws:\/\//, 'http://').replace(/\/devtools\/browser\/.*$/, '');
    const listRes = await fetch(`${httpBase}/json/list`, {headers: {Connection: 'close'}});
    const targets = await listRes.json();
    const pageTarget = targets.find(t => t.type === 'page' && t.webSocketDebuggerUrl);
    if (!pageTarget) throw new Error('No CDP page target found');

    const ws = new WebSocket(pageTarget.webSocketDebuggerUrl);
    await new Promise((resolve, reject) => {
        ws.addEventListener('open', resolve, {once: true});
        ws.addEventListener('error', reject, {once: true});
    });

    let seq = 0;
    const pending = new Map();
    const exceptions = [];
    const listeners = new Map();
    ws.addEventListener('message', event => {
        const msg = JSON.parse(String(event.data));
        if (msg.id && pending.has(msg.id)) {
            const {resolve, reject} = pending.get(msg.id);
            pending.delete(msg.id);
            if (msg.error) reject(new Error(msg.error.message || JSON.stringify(msg.error)));
            else resolve(msg.result);
        } else if (msg.method) {
            if (msg.method === 'Runtime.exceptionThrown') {
                exceptions.push(msg.params?.exceptionDetails?.exception?.description || msg.params?.exceptionDetails?.text || 'exception');
            }
            for (const fn of listeners.get(msg.method) || []) fn(msg.params);
        }
    });

    const send = (method, params = {}) => new Promise((resolve, reject) => {
        const id = ++seq;
        pending.set(id, {resolve, reject});
        ws.send(JSON.stringify({id, method, params}));
    });
    const on = (method, fn) => {
        if (!listeners.has(method)) listeners.set(method, []);
        listeners.get(method).push(fn);
        return () => {
            const list = listeners.get(method);
            if (!list) return;
            const idx = list.indexOf(fn);
            if (idx >= 0) list.splice(idx, 1);
        };
    };
    const evalJs = async expression => {
        const result = await send('Runtime.evaluate', {expression, awaitPromise: true, returnByValue: true});
        if (result.exceptionDetails) {
            throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
        }
        return result.result?.value;
    };
    const waitFor = async (predicateExpr, timeoutMs = 5000) => {
        const deadline = Date.now() + timeoutMs;
        let lastError = null;
        while (Date.now() < deadline) {
            try {
                if (await evalJs(predicateExpr)) return;
                lastError = null;
            } catch (err) {
                // Transient evaluation errors during navigation/DOM replacement are retried until timeout.
                lastError = err;
            }
            await new Promise(r => setTimeout(r, 40));
        }
        const suffix = lastError ? ` (last error: ${lastError.message})` : '';
        throw new Error(`Timed out waiting for: ${predicateExpr}${suffix}`);
    };
    const waitUntil = async (fn, description, timeoutMs = 5000) => {
        const deadline = Date.now() + timeoutMs;
        while (Date.now() < deadline) {
            if (fn()) return;
            await new Promise(r => setTimeout(r, 40));
        }
        throw new Error(`Timed out waiting for: ${description}`);
    };
    const navigateAndWait = async (url, timeoutMs = 5000) => {
        let off = () => {};
        const loaded = new Promise((resolve, reject) => {
            const timer = setTimeout(() => {
                off();
                reject(new Error(`Timed out waiting for Page.loadEventFired on ${url}`));
            }, timeoutMs);
            off = on('Page.loadEventFired', () => {
                clearTimeout(timer);
                off();
                resolve();
            });
        });
        await send('Page.navigate', {url});
        await loaded;
    };

    await send('Page.enable');
    await send('Runtime.enable');

    const close = async () => {
        try { await Promise.race([send('Browser.close'), new Promise(r => setTimeout(r, 500))]); } catch {}
        try { ws.close(); } catch {}
        try {
            if (child.exitCode === null) {
                child.kill('SIGKILL');
                await Promise.race([
                    new Promise(resolve => child.once('exit', resolve)),
                    new Promise(resolve => setTimeout(resolve, 1000)),
                ]);
            }
        } catch {}
        try { child.stdout?.destroy(); } catch {}
        try { child.stderr?.destroy(); } catch {}
        try { child.unref(); } catch {}
        await fsp.rm(profileDir, {recursive: true, force: true}).catch(() => {});
    };
    return {send, on, evalJs, waitFor, waitUntil, navigateAndWait, exceptions, close};
}

async function launchSameBrowser(executable) {
    const errors = [];
    for (const headlessFlag of ['--headless=new', '--headless']) {
        try {
            return await launchHeadlessBrowser(executable, {headlessFlag});
        } catch (err) {
            errors.push(`${path.basename(executable)} (${headlessFlag}): ${String(err.message).split('\n')[0]}`);
            if (!/Browser exited early \(0\)/i.test(String(err.message))) {
                break;
            }
        }
    }
    throw new Error(errors.join(' | '));
}

async function runBrowserDashboardVerification(t, browserLabel, browserExe) {
    let srv;
    try {
        srv = await startTestServer();
    } catch (err) {
        if (err && (err.code === 'EPERM' || err.code === 'EACCES')) {
            t.skip(`Loopback socket blocked by environment (${err.code})`);
            return;
        }
        throw err;
    }

    let cdp;
    try {
        cdp = await launchSameBrowser(browserExe);
    } catch (err) {
        srv.server.close();
        if (/EPERM|EACCES|Operation not permitted|sandbox|Browser exited early \(null\)/i.test(String(err.message))) {
            t.skip(`[${browserLabel}] Headless browser launch blocked by environment: ${err.message}`);
            return;
        }
        throw new Error(`[${browserLabel}] Failed to launch headless browser: ${err.message}`);
    }

    try {
        const base = `http://127.0.0.1:${srv.port}`;

        // 1. Happy path: actual /child/ page + actual ES modules load with zero SyntaxErrors,
        //    enable Sign in, authenticate via POST (never GET), and enforce CSRF on request POST.
        await cdp.navigateAndWait(`${base}/child/`);
        await cdp.waitFor('document.querySelector("#login button[type=submit]")?.disabled === false');
        assert.deepEqual(cdp.exceptions, []);
        assert.equal(await cdp.evalJs('document.querySelector("#script-warning")?.hidden'), true);

        await cdp.evalJs(`(() => {
            const form = document.querySelector('#login');
            form.elements.device_id.value = ${JSON.stringify(SYNTHETIC_DEVICE_ID)};
            form.elements.pin.value = ${JSON.stringify(SYNTHETIC_PIN)};
            form.querySelector('button[type="submit"]').click();
        })()`);
        await cdp.waitFor('document.querySelector("#workspace")?.hidden === false');

        assert.equal(await cdp.evalJs('window.location.search'), '');
        assert.equal(await cdp.evalJs('document.querySelector("#login")?.elements.pin.value'), '');
        const loginCalls = srv.state.seenHttp.filter(r => r.pathname === '/api/v1/auth/child-login');
        assert.equal(loginCalls.length, 1);
        assert.equal(loginCalls[0].method, 'POST');
        assert.equal(srv.state.seenHttp.some(r => r.search.includes('pin=') || r.search.includes(SYNTHETIC_PIN)), false);

        // Submit a child request -> single POST carrying valid X-CSRF-Token, reflected in history.
        await cdp.evalJs(`(() => {
            const form = document.querySelector('#request');
            form.elements.reason.value = 'Xin them gio cho bai tap';
            form.querySelector('button[type="submit"]').click();
        })()`);
        await cdp.waitFor('document.querySelector("#request-feedback")?.getAttribute("data-state") === "success"');
        const reqPosts = srv.state.seenHttp.filter(r => r.pathname === `/api/v1/children/${SYNTHETIC_CHILD_ID}/requests` && r.method === 'POST');
        assert.equal(reqPosts.length, 1);
        assert.equal(reqPosts[0].csrf, srv.state.csrfToken);
        assert.match(await cdp.evalJs('document.querySelector("#reports")?.textContent'), /Xin them gio cho bai tap/);

        // Simulate stale CSRF (403) -> single attempt (no retry), draft preserved, red alert + reauth shown.
        srv.state.failNextRequestCsrf = true;
        await cdp.evalJs(`(() => {
            const form = document.querySelector('#request');
            form.elements.reason.value = 'Draft preserved on stale CSRF';
            form.querySelector('button[type="submit"]').click();
        })()`);
        await cdp.waitFor('document.querySelector("#request-feedback")?.getAttribute("data-state") === "error"');
        const reqPostsAfterCsrf = srv.state.seenHttp.filter(r => r.pathname === `/api/v1/children/${SYNTHETIC_CHILD_ID}/requests` && r.method === 'POST');
        assert.equal(reqPostsAfterCsrf.length, 2); // exact single attempt, zero silent retry
        assert.equal(await cdp.evalJs('document.querySelector("#request")?.elements.reason.value'), 'Draft preserved on stale CSRF');
        assert.equal(await cdp.evalJs('document.querySelector("#reauth")?.hidden'), false);
        assert.match(await cdp.evalJs('document.querySelector("#request-feedback")?.textContent'), /403: CSRF verification failed/);

        // 2. Broken module init: serving /assets/v1-api.js without required exports triggers a module error;
        //    Sign in stays disabled, warning stays visible, and click + Enter produce ZERO credential navigation.
        srv.state.breakApiModule = true;
        srv.state.seenHttp.length = 0;
        cdp.exceptions.length = 0;
        await cdp.navigateAndWait(`${base}/child/`);
        await cdp.waitUntil(() => cdp.exceptions.length > 0, 'broken module exception');

        assert.ok(cdp.exceptions.length > 0, 'Expected module SyntaxError when /assets/v1-api.js is missing exports');
        assert.equal(await cdp.evalJs('document.querySelector("#script-warning")?.hidden'), false);
        assert.equal(await cdp.evalJs('document.querySelector("#login button[type=submit]")?.disabled'), true);
        assert.equal(await cdp.evalJs('document.querySelector("#login")?.getAttribute("method")'), 'post');

        const countBeforeAttempt = srv.state.seenHttp.length;
        await cdp.evalJs(`(() => {
            const form = document.querySelector('#login');
            form.elements.device_id.value = ${JSON.stringify(SYNTHETIC_DEVICE_ID)};
            form.elements.pin.value = ${JSON.stringify(SYNTHETIC_PIN)};
            form.elements.pin.focus();
            form.querySelector('button[type="submit"]').click();
        })()`);
        // Also dispatch real Enter keydown/keyup via CDP while focused on PIN input.
        await cdp.send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13});
        await cdp.send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13});
        // Flush macrotasks cleanly without relying on requestAnimationFrame (throttled in headless Chrome).
        await cdp.evalJs('new Promise(r => setTimeout(r, 100))');

        assert.equal(await cdp.evalJs('window.location.search'), '');
        assert.equal(srv.state.seenHttp.length, countBeforeAttempt, 'No navigation or HTTP request should occur when script failed');
        assert.equal(
            srv.state.seenHttp.some(r => r.url.includes(SYNTHETIC_DEVICE_ID) || r.url.includes(SYNTHETIC_PIN) || r.search.includes('pin=')),
            false,
            'Credentials must never appear in any request URL'
        );

        // 3. Step 8 UX verification: ?device_id prefill cleans URL, child hero card renders,
        //    parent dashboard tabs + keyboard nav + command states + 0px horizontal overflow across 375/768/1280/1920px.
        srv.state.breakApiModule = false;
        cdp.exceptions.length = 0;
        await cdp.navigateAndWait(`${base}/child/?device_id=${SYNTHETIC_DEVICE_ID}`);
        await cdp.waitFor('document.querySelector("#login button[type=submit]")?.disabled === false');
        assert.equal(await cdp.evalJs('document.querySelector("#login")?.elements.device_id.value'), SYNTHETIC_DEVICE_ID);
        assert.equal(await cdp.evalJs('window.location.search'), '');
        await cdp.evalJs(`(() => {
            const form = document.querySelector('#login');
            form.elements.pin.value = ${JSON.stringify(SYNTHETIC_PIN)};
            form.querySelector('button[type="submit"]').click();
        })()`);
        await cdp.waitFor('document.querySelector("#workspace")?.hidden === false');
        await cdp.waitFor('(document.querySelector("#child-hero")?.textContent || "").includes("Thời gian còn lại")');
        // Verify child companion has 4 distinct tabs (no admin sidebar) and 0px overflow across tabs/widths.
        assert.equal(await cdp.evalJs('document.querySelectorAll(".sidebar").length'), 0);
        for (const tabName of ['home', 'usage', 'requests', 'rules']) {
            await cdp.evalJs(`document.querySelector('#child-tab-${tabName}')?.click()`);
            await cdp.waitFor(`document.querySelector('#panel-${tabName}')?.hidden === false`);
            for (const width of [360, 390, 768, 1024, 1440]) {
                await cdp.send('Emulation.setDeviceMetricsOverride', {width, height: 900, deviceScaleFactor: 1, mobile: width < 1024});
                const overflow = await cdp.evalJs('document.documentElement.scrollWidth - document.documentElement.clientWidth');
                assert.equal(overflow, 0, `Child dashboard (${tabName}) horizontal overflow at ${width}px: ${overflow}px`);
            }
        }

        await cdp.navigateAndWait(`${base}/parent/`);
        await cdp.waitFor('document.querySelector("#login button[type=submit]")?.disabled === false');
        await cdp.evalJs(`(() => {
            const form = document.querySelector('#login');
            form.elements.username.value = 'parent';
            form.elements.password.value = 'synthetic-pass-123';
            form.querySelector('button[type="submit"]').click();
        })()`);
        await cdp.waitFor('document.querySelector("#workspace")?.hidden === false');
        await cdp.waitFor('(document.querySelector("#quota-overview")?.textContent || "").includes("Đã dùng")');
        // Distinguish applied/pending/expired/failed command badges and honest queued submission wording.
        const cmdText = await cdp.evalJs('document.querySelector("#commands")?.textContent || ""');
        assert.match(cmdText, /Đã áp dụng/);
        assert.match(cmdText, /Đang chờ máy con/);
        assert.match(cmdText, /Hết hạn/);
        assert.match(cmdText, /Thất bại/);
        await cdp.evalJs('document.querySelector("[data-command=lock_now]")?.click()');
        await cdp.waitFor('(document.querySelector("#status")?.textContent || "").includes("xếp hàng chờ máy con")');
        // Keyboard navigation across tabs
        await cdp.evalJs('document.querySelector("[data-tab=overview]")?.focus()');
        await cdp.send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'ArrowRight', code: 'ArrowRight', windowsVirtualKeyCode: 39, nativeVirtualKeyCode: 39});
        await cdp.send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'ArrowRight', code: 'ArrowRight', windowsVirtualKeyCode: 39, nativeVirtualKeyCode: 39});
        await cdp.waitFor('document.querySelector("#panel-reports")?.hidden === false');

        // Verify all 7 parent tabs & 0px horizontal overflow across 360, 390, 768, 1024, and 1440px.
        for (const tabName of ['overview', 'reports', 'screen-time', 'apps-web', 'requests', 'devices', 'audit-privacy']) {
            await cdp.evalJs(`document.querySelector('#tab-${tabName}')?.click()`);
            await cdp.waitFor(`document.querySelector('#panel-${tabName}')?.hidden === false`);
            for (const width of [360, 390, 768, 1024, 1440]) {
                await cdp.send('Emulation.setDeviceMetricsOverride', {width, height: 900, deviceScaleFactor: 1, mobile: width < 1024});
                const overflow = await cdp.evalJs('document.documentElement.scrollWidth - document.documentElement.clientWidth');
                assert.equal(overflow, 0, `Parent dashboard (${tabName}) horizontal overflow at ${width}px: ${overflow}px`);
            }
        }
        // Verify mobile navigation drawer opens and closes cleanly at 360px.
        await cdp.send('Emulation.setDeviceMetricsOverride', {width: 360, height: 800, deviceScaleFactor: 1, mobile: true});
        await cdp.evalJs('document.querySelector("#sidebar-toggle")?.click()');
        await cdp.waitFor('document.querySelector("#app-sidebar")?.classList.contains("is-open") === true');
        await cdp.evalJs('document.querySelector("#sidebar-close")?.click()');
        await cdp.waitFor('document.querySelector("#app-sidebar")?.classList.contains("is-open") === false');
        assert.deepEqual(cdp.exceptions, []);
    } finally {
        await cdp.close();
        srv.server.closeAllConnections?.();
        await new Promise(resolve => srv.server.close(resolve));
    }
}

const installedBrowsers = findBrowserTargets();
if (installedBrowsers.length === 0) {
    test('real browser loads /child/ modules cleanly, logs in via POST with CSRF, and fails closed on broken script', t => {
        t.skip('No Chrome/Edge binary installed on this host');
    });
} else {
    // Verify each installed browser (e.g. Edge and Chrome) independently so a Chrome pass
    // can NEVER mask an Edge failure.
    for (const target of installedBrowsers) {
        test(`real browser [${target.label}] loads /child/ modules cleanly, logs in via POST with CSRF, and fails closed on broken script`, async t => {
            await runBrowserDashboardVerification(t, target.label, target.executable);
        });
    }
}
