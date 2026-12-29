import {node} from '/assets/v1-api.js';
import {formatViDateTime, friendlyAppName, friendlyDuration, normalizeFriendlyAppLabel} from '/assets/v1-reports.js';
import {OGK_TERMS} from '/assets/ogk-terminology.js';

const categories = ['education', 'entertainment', 'social', 'games', 'age_inappropriate', 'unclassified'];
const appGroups = ['study', 'games', 'entertainment', 'social', 'other'];
const actions = ['allow', 'ask', 'block'];
const DAY_NAMES = ['Thứ 2', 'Thứ 3', 'Thứ 4', 'Thứ 5', 'Thứ 6', 'Thứ 7', 'Chủ nhật'];
const DAY_SHORT = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN'];

const OPTION_LABELS = {
    ...OGK_TERMS.ruleActions,
    ...OGK_TERMS.categories,
    ...OGK_TERMS.appGroups,
};

const CATEGORY_DESCRIPTIONS = {
    education: 'Cổng trường học, thư viện số, nền tảng học trực tuyến và từ điển.',
    entertainment: 'Video thiếu nhi, truyện tranh và nội dung giải trí lành mạnh.',
    social: 'Mạng xã hội và diễn đàn công cộng.',
    games: 'Các trang trò chơi trực tuyến.',
    age_inappropriate: 'Nội dung không phù hợp với lứa tuổi của trẻ.',
    unclassified: 'Trang web chưa thuộc các nhóm trên (mặc định cho phép).',
};

const ACTION_BADGE_MAP = {
    allow: ['Cho phép', 'badge-online'],
    ask: ['Cần xin phép', 'badge-pending'],
    block: ['Đang chặn', 'badge-danger'],
};

export const DEFAULTS_6_11 = {
    education: {action: 'allow', daily_limit_seconds: null},
    entertainment: {action: 'allow', daily_limit_seconds: 1800},
    social: {action: 'ask', daily_limit_seconds: null},
    games: {action: 'ask', daily_limit_seconds: null},
    age_inappropriate: {action: 'block', daily_limit_seconds: null},
    unclassified: {action: 'allow', daily_limit_seconds: null},
};

const FRIENDLY_TIMEZONES = {
    'Asia/Ho_Chi_Minh': 'Giờ Việt Nam (UTC+7)',
    'Asia/Saigon': 'Giờ Việt Nam (UTC+7)',
    'Asia/Bangkok': 'Giờ Đông Dương (UTC+7)',
    'Asia/Singapore': 'Giờ Singapore (UTC+8)',
    'Asia/Tokyo': 'Giờ Nhật Bản (UTC+9)',
    'UTC': 'Giờ UTC (UTC+0)',
    'America/New_York': 'Giờ miền Đông Hoa Kỳ (New York)',
    'America/Los_Angeles': 'Giờ Thái Bình Dương (Los Angeles)',
    'Europe/London': 'Giờ Luân Đôn (Anh)',
};

export function formatFriendlyTimezone(iana) {
    const raw = String(iana || '').trim();
    if (!raw) return 'Giờ Việt Nam (UTC+7)';
    return FRIENDLY_TIMEZONES[raw] || raw;
}

export function formatSlotClock(slotIndex) {
    if (slotIndex === 48) return '24:00';
    const clamped = Math.max(0, Math.min(47, Math.floor(slotIndex)));
    const h = String(Math.floor(clamped / 2)).padStart(2, '0');
    const m = clamped % 2 ? '30' : '00';
    return `${h}:${m}`;
}

export function bitsToIntervals(dayBits) {
    const intervals = [];
    let start = null;
    for (let i = 0; i < 48; i++) {
        const on = dayBits[i] === '1' || dayBits[i] === true;
        if (on && start === null) start = i;
        else if (!on && start !== null) {
            intervals.push({start, end: i});
            start = null;
        }
    }
    if (start !== null) intervals.push({start, end: 48});
    return intervals;
}

export function intervalsToBits(intervals) {
    const bits = Array(48).fill('0');
    for (const seg of intervals || []) {
        const a = Math.max(0, Math.min(48, Number(seg.start) || 0));
        const b = Math.max(0, Math.min(48, Number(seg.end) || 0));
        for (let i = a; i < b; i++) bits[i] = '1';
    }
    return bits.join('');
}

function select(values, selected) {
    const input = node('select');
    values.forEach(value => {
        const label = value ? (OPTION_LABELS[value] || value) : 'Không phân nhóm';
        const option = node('option', label, {value});
        option.selected = value === selected;
        input.append(option);
    });
    input.value = selected ?? '';
    return input;
}

function timeSelect(selectedSlot, {min = 0, max = 48, ariaLabel = 'Giờ'} = {}) {
    const sel = node('select', undefined, {'aria-label': ariaLabel});
    for (let i = min; i <= max; i++) {
        const opt = node('option', formatSlotClock(i), {value: String(i)});
        opt.selected = i === selectedSlot;
        sel.append(opt);
    }
    sel.value = String(selectedSlot);
    return sel;
}

export function schedulePresetBit(preset, index) {
    if (preset === 'all') return true;
    if (preset === 'none') return false;
    const day = Math.floor(index / 48);
    const halfHour = index % 48;
    if (preset === 'daytime') return halfHour >= 14 && halfHour < 42;
    if (preset === 'school') {
        return day < 5 ? (halfHour >= 14 && halfHour < 42) : (halfHour >= 16 && halfHour < 43);
    }
    throw Error(`Mẫu lịch tuần không hợp lệ: ${preset}`);
}

export function detectDomainRuleConflicts(rules) {
    const normalized = (rules || []).map((rule, index) => ({
        index,
        domain: String(rule?.domain || '').trim().toLowerCase().replace(/\.+$/, ''),
        action: String(rule?.action || 'block'),
        daily_limit_seconds: rule?.daily_limit_seconds ?? null,
    })).filter(item => item.domain.length > 0);

    const conflicts = [];
    const seenPairs = new Set();
    const actionLabel = act => OPTION_LABELS[act] || act;

    for (let i = 0; i < normalized.length; i++) {
        for (let j = i + 1; j < normalized.length; j++) {
            const a = normalized[i];
            const b = normalized[j];
            if (a.domain === b.domain) {
                const key = `dup:${a.domain}`;
                if (!seenPairs.has(key)) {
                    seenPairs.add(key);
                    conflicts.push({
                        severity: 'error',
                        kind: 'duplicate',
                        domainA: a.domain,
                        domainB: b.domain,
                        message: `Tên miền "${a.domain}" bị nhập trùng lặp — hãy xóa bớt để tránh nhầm lẫn trước khi lưu.`,
                    });
                }
                continue;
            }
            let parent = null;
            let child = null;
            if (a.domain.endsWith(`.${b.domain}`)) {
                parent = b;
                child = a;
            } else if (b.domain.endsWith(`.${a.domain}`)) {
                parent = a;
                child = b;
            }
            if (!parent || !child) continue;
            const key = `overlap:${parent.domain}>${child.domain}`;
            if (seenPairs.has(key)) continue;
            seenPairs.add(key);

            if (child.action !== parent.action) {
                conflicts.push({
                    severity: 'warning',
                    kind: 'override',
                    parentDomain: parent.domain,
                    parentAction: parent.action,
                    childDomain: child.domain,
                    childAction: child.action,
                    message: `Quy tắc chồng chéo: "${child.domain}" (${actionLabel(child.action)}) nằm trong "${parent.domain}" (${actionLabel(parent.action)}). Hệ thống sẽ ưu tiên "${actionLabel(child.action)}" riêng cho "${child.domain}", còn các địa chỉ khác thuộc "${parent.domain}" vẫn áp dụng "${actionLabel(parent.action)}".`,
                });
            } else if (child.daily_limit_seconds === parent.daily_limit_seconds) {
                conflicts.push({
                    severity: 'info',
                    kind: 'redundant',
                    parentDomain: parent.domain,
                    parentAction: parent.action,
                    childDomain: child.domain,
                    childAction: child.action,
                    message: `Quy tắc trùng phạm vi: "${child.domain}" đã nằm trong quy tắc "${parent.domain}" (cùng chọn "${actionLabel(parent.action)}"). Bạn chỉ cần giữ dòng riêng nếu muốn đặt giới hạn thời gian khác.`,
                });
            }
        }
    }
    return conflicts;
}

const INVENTORY_NOISE_EXECUTABLES = new Set([
    'iediagcmd.exe',
    'iexplore.exe',
    'ie4uinit.exe',
    'ieinstal.exe',
    'tabtip.exe',
    'tabtip32.exe',
    'wab.exe',
    'wabmig.exe',
    'storedesktopextension.exe',
    'mip.exe',
    'migwiz.exe',
    'mshta.exe',
    'qemu-ga.exe',
    'vdagent.exe',
    'vdservice.exe',
    'spice-webdavd.exe',
    'blnsvr.exe',
    'vmtoolsd.exe',
    'vmwaretray.exe',
    'vmwareuser.exe',
    'vboxservice.exe',
    'vboxtray.exe',
    'prl_tools.exe',
    'prl_cc.exe',
    'ogk-agent.exe',
    'ogk-server.exe',
    'mmt-agent.exe',
]);

export function isInventoryNoiseApp(item) {
    const proc = String(item?.process_name || '').trim().toLowerCase();
    if (!proc) return false;
    if (INVENTORY_NOISE_EXECUTABLES.has(proc)) return true;
    if (proc.endsWith('desktopextension.exe') || proc.endsWith('backgroundtaskhost.exe')) return true;
    return false;
}

function appBadgeGlyph(processName) {
    const name = friendlyAppName(processName);
    const letter = name.slice(0, 1).toUpperCase();
    return node('span', letter, {class: 'app-rule-icon', 'aria-hidden': 'true'});
}

export const PROCESS_NAME_RE = /^[A-Za-z0-9_][A-Za-z0-9_. +()-]{0,122}\.exe$/i;

export class PolicyEditor {
    constructor(form) {
        this.form = form;
        this.groups = {};
        this.dirty = false;
        this.selectedMobileDay = 0;
        this._filters = {appSearch: '', appAction: '', appGroup: '', domainSearch: '', domainAction: ''};
        this._redrawers = {};
        this._adders = {};
        this._categoryRows = [];
        this._detectedApps = [];
        this._deviceInventory = {loading: false, loaded: false, updated_at: null, online: false, apps: [], error: ''};
        this._inventorySearch = '';
        this._showNoiseApps = false;
        this._configuringSha = '';
        this._onRefreshInventory = null;
        this._gridCells = [];
        this._dayHourEls = [];
        if (form && typeof form.addEventListener === 'function') {
            form.addEventListener('input', event => {
                if (event.target?.id && ['app-search', 'domain-search', 'inventory-app-search'].includes(event.target.id)) return;
                if (event.target?.name === 'weekday' || event.target?.name === 'weekend') {
                    this.syncQuotaPresetChips();
                }
                this.setDirty(true);
            });
            form.addEventListener('change', event => {
                if (event.target?.id && ['app-action-filter', 'app-group-filter', 'domain-action-filter'].includes(event.target.id)) return;
                this.setDirty(true);
            });
        }
    }

    setDetectedApps(topApps = []) {
        this._detectedApps = Array.isArray(topApps) ? topApps : [];
        this.renderDetectedApps();
    }

    setDeviceAppInventory(state = {}) {
        this._deviceInventory = {
            loading: Boolean(state.loading),
            loaded: Boolean(state.loaded),
            updated_at: state.updated_at ?? null,
            online: Boolean(state.online),
            apps: Array.isArray(state.apps) ? state.apps : [],
            error: state.error || '',
        };
        if (typeof state.onRefresh === 'function') {
            this._onRefreshInventory = state.onRefresh;
        }
        if (this._redrawers.app) this._redrawers.app();
        else this.renderDetectedApps();
    }

    _displayNameForRule(processName, sha256) {
        const sha = String(sha256 || '').trim().toLowerCase();
        if (sha) {
            const found = (this._deviceInventory.apps || []).find(item => String(item.sha256 || '').toLowerCase() === sha);
            if (found?.display_name) return normalizeFriendlyAppLabel(found.display_name, processName);
        }
        return normalizeFriendlyAppLabel('', processName);
    }

    syncQuotaPresetChips() {
        if (typeof document === 'undefined' || typeof document.querySelectorAll !== 'function') return;
        const buttons = document.querySelectorAll('[data-quota-field]');
        if (!buttons || !buttons.length) return;
        buttons.forEach(btn => {
            const fieldName = btn.dataset?.quotaField || btn.getAttribute?.('data-quota-field');
            const targetVal = btn.dataset?.quotaVal || btn.getAttribute?.('data-quota-val');
            const currentVal = String(this.form?.elements?.[fieldName]?.value ?? '').trim();
            const isMatch = currentVal !== '' && currentVal === String(targetVal);
            if (btn.classList) btn.classList.toggle('is-active', isMatch);
            if (typeof btn.setAttribute === 'function') btn.setAttribute('aria-pressed', isMatch ? 'true' : 'false');
        });
    }

    renderDetectedApps() {
        const holder = document.querySelector('#detected-apps-strip');
        if (!holder) return;
        const currentRules = this.groups.app?.() || [];
        const configuredShas = new Set(
            currentRules.map(r => String(r.sha256 || '').trim().toLowerCase()).filter(Boolean),
        );
        const configuredByName = new Map();
        for (const r of currentRules) {
            const key = String(r.process_name || '').trim().toLowerCase();
            if (key) configuredByName.set(key, String(r.sha256 || '').trim().toLowerCase());
        }

        const inv = this._deviceInventory;
        if (inv.loaded || inv.loading || inv.error) {
            holder.hidden = false;
            holder.replaceChildren();
            const metaLine = node('div', undefined, {class: 'picker-status-bar'});
            const syncMeta = inv.loading
                ? 'Đang tải danh sách ứng dụng từ thiết bị…'
                : (inv.error
                    ? `Không thể tải danh sách ứng dụng: ${inv.error}`
                    : (inv.updated_at
                        ? `Cập nhật ${formatViDateTime(inv.updated_at)}${inv.online ? '' : ' · Thiết bị ngoại tuyến'}`
                        : (inv.online
                            ? 'Thiết bị đang đồng bộ danh sách ứng dụng…'
                            : 'Chưa nhận được danh sách ứng dụng từ thiết bị.')));
            metaLine.append(node('span', syncMeta, {class: inv.error ? 'picker-status-error' : 'muted'}));
            holder.append(metaLine);

            const allAvailable = (inv.apps || []).filter(item => item && item.available !== false);
            const primaryItems = allAvailable.filter(item => !isInventoryNoiseApp(item));
            const noiseCount = allAvailable.length - primaryItems.length;
            const pool = this._showNoiseApps ? allAvailable : primaryItems;

            if (!allAvailable.length) {
                if (!inv.loading && !inv.error) {
                    holder.append(node('p', 'Chưa phát hiện ứng dụng nào. Hãy mở ứng dụng trên máy con hoặc nhấn Làm mới.', {class: 'empty-state'}));
                }
                return;
            }

            const searchRow = node('div', undefined, {class: 'picker-search-row'});
            const searchInput = node('input', undefined, {
                id: 'inventory-app-search',
                type: 'search',
                placeholder: 'Tìm theo tên ứng dụng…',
                'aria-label': 'Tìm ứng dụng đã phát hiện trên thiết bị',
                class: 'toolbar-search',
            });
            searchInput.value = this._inventorySearch;
            if (typeof searchInput.addEventListener === 'function') {
                searchInput.addEventListener('input', e => {
                    this._inventorySearch = String(e.target?.value || '').trim().toLowerCase();
                    this.renderDetectedApps();
                    const refocus = document.querySelector('#inventory-app-search');
                    if (refocus && typeof refocus.focus === 'function') {
                        refocus.focus();
                        if (typeof refocus.setSelectionRange === 'function') {
                            const len = refocus.value.length;
                            refocus.setSelectionRange(len, len);
                        }
                    }
                });
            }
            searchRow.append(searchInput);
            if (noiseCount > 0) {
                const sysTerms = OGK_TERMS.systemApps || {
                    showAction: 'Hiện ứng dụng hệ thống & nền',
                    hideAction: 'Ẩn ứng dụng hệ thống & nền',
                };
                const noiseToggle = node('button', this._showNoiseApps ? sysTerms.hideAction : `${sysTerms.showAction} (${noiseCount})`, {
                    type: 'button',
                    class: 'btn-tertiary btn-sm',
                });
                noiseToggle.onclick = () => {
                    this._showNoiseApps = !this._showNoiseApps;
                    this.renderDetectedApps();
                };
                searchRow.append(noiseToggle);
            }
            holder.append(searchRow);

            const q = this._inventorySearch;
            const filtered = pool.filter(item => {
                if (!q) return true;
                const disp = String(item.display_name || friendlyAppName(item.process_name)).toLowerCase();
                const proc = String(item.process_name || '').toLowerCase();
                return disp.includes(q) || proc.includes(q);
            });
            if (!filtered.length) {
                holder.append(node('p', 'Không tìm thấy ứng dụng phù hợp.', {class: 'empty-state'}));
                return;
            }

            // Count display-name collisions so we only reveal identifiers when disambiguation is needed
            const displayCounts = new Map();
            for (const item of filtered) {
                const d = normalizeFriendlyAppLabel(item.display_name, item.process_name).trim().toLowerCase();
                displayCounts.set(d, (displayCounts.get(d) || 0) + 1);
            }

            const listEl = node('div', undefined, {class: 'picker-app-list'});
            for (const item of filtered.slice(0, 40)) {
                const sha = String(item.sha256 || '').toLowerCase();
                const proc = String(item.process_name || '');
                const alreadyConfigured = configuredShas.has(sha);
                const oldShaForName = !alreadyConfigured ? configuredByName.get(proc.toLowerCase()) : null;
                const isChangedHash = Boolean(oldShaForName && oldShaForName !== sha);
                const dispTitle = normalizeFriendlyAppLabel(item.display_name, proc);
                const needsDisambig = Boolean(item.duplicate_name || isChangedHash || (displayCounts.get(dispTitle.trim().toLowerCase()) || 0) > 1);

                const rowWrap = node('div', undefined, {class: `picker-app-item${this._configuringSha === sha ? ' is-configuring' : ''}`});
                const rowMain = node('div', undefined, {class: 'picker-app-row'});
                const identity = node('div', undefined, {class: 'picker-app-identity'});
                const meta = node('div', undefined, {class: 'picker-app-meta'});
                const nameLine = node('div', undefined, {class: 'picker-app-name-line'});
                nameLine.append(node('span', dispTitle, {class: 'picker-app-name', title: dispTitle}));
                if (alreadyConfigured) {
                    nameLine.append(node('span', 'Đã có quy tắc', {class: 'badge badge-applied'}));
                } else if (isChangedHash) {
                    nameLine.append(node('span', 'Phiên bản mới', {class: 'badge badge-warning'}));
                }
                meta.append(nameLine);
                if (needsDisambig) {
                    meta.append(node('span', `${proc} · ID ${sha.slice(0, 8)}`, {class: 'picker-app-disambig'}));
                }
                identity.append(appBadgeGlyph(dispTitle), meta);

                const actionsWrap = node('div', undefined, {class: 'picker-app-actions'});
                if (alreadyConfigured) {
                    actionsWrap.append(node('span', 'Đang áp dụng', {class: 'muted', style: 'font-size:12px;'}));
                } else if (isChangedHash) {
                    const updateBtn = node('button', 'Thêm bản mới', {type: 'button', class: 'btn-secondary btn-sm'});
                    updateBtn.title = 'Tạo quy tắc cho phiên bản ứng dụng mới (giữ nguyên quy tắc bản cũ)';
                    updateBtn.onclick = () => {
                        this._configuringSha = '';
                        this.addRule('app', {process_name: proc, sha256: sha, action: item.existing_rule_action || 'block', group: ''});
                    };
                    actionsWrap.append(updateBtn);
                } else {
                    const blockBtn = node('button', 'Chặn', {type: 'button', class: 'btn-secondary btn-sm'});
                    blockBtn.onclick = () => {
                        this._configuringSha = '';
                        this.addRule('app', {process_name: proc, sha256: sha, action: 'block', group: ''});
                    };
                    const configBtn = node('button', this._configuringSha === sha ? 'Thu gọn' : 'Tùy chỉnh', {
                        type: 'button',
                        class: 'btn-tertiary btn-sm',
                    });
                    configBtn.onclick = () => {
                        this._configuringSha = this._configuringSha === sha ? '' : sha;
                        this.renderDetectedApps();
                    };
                    actionsWrap.append(blockBtn, configBtn);
                }
                rowMain.append(identity, actionsWrap);
                rowWrap.append(rowMain);

                // Inline quick-config drawer when parent picks "Tùy chỉnh"
                if (!alreadyConfigured && !isChangedHash && this._configuringSha === sha) {
                    const cfg = node('div', undefined, {class: 'picker-config-panel'});
                    const cfgGrid = node('div', undefined, {class: 'picker-config-grid'});
                    const actSel = select(actions, 'allow');
                    actSel.setAttribute('aria-label', 'Quy tắc cho ứng dụng');
                    const grpSel = select(['', ...appGroups], '');
                    grpSel.setAttribute('aria-label', 'Nhóm ứng dụng');
                    const limInput = node('input', undefined, {
                        type: 'number', min: '0', max: '1440', step: '1',
                        placeholder: 'Không giới hạn',
                        'aria-label': 'Giới hạn phút mỗi ngày',
                    });
                    const syncCfgLim = () => {
                        const allow = actSel.value === 'allow';
                        limInput.disabled = !allow;
                        limInput.placeholder = allow ? 'Không giới hạn' : '—';
                        if (!allow) limInput.value = '';
                    };
                    if (typeof actSel.addEventListener === 'function') actSel.addEventListener('change', syncCfgLim);
                    syncCfgLim();

                    const actField = node('label', 'Quy tắc'); actField.append(actSel);
                    const grpField = node('label', 'Nhóm ứng dụng'); grpField.append(grpSel);
                    const limField = node('label', 'Giới hạn (phút/ngày)'); limField.append(limInput);
                    cfgGrid.append(actField, grpField, limField);

                    const cfgActions = node('div', undefined, {class: 'picker-config-actions'});
                    const cancelCfg = node('button', 'Hủy', {type: 'button', class: 'btn-secondary btn-sm'});
                    cancelCfg.onclick = () => {
                        this._configuringSha = '';
                        this.renderDetectedApps();
                    };
                    const addConfirm = node('button', 'Thêm quy tắc', {type: 'button', class: 'btn-sm'});
                    addConfirm.onclick = () => {
                        const limitSec = actSel.value === 'allow' && limInput.value !== ''
                            ? Math.round(Number(limInput.value) * 60)
                            : null;
                        this._configuringSha = '';
                        this.addRule('app', {
                            process_name: proc,
                            sha256: sha,
                            action: actSel.value,
                            group: grpSel.value,
                            daily_limit_seconds: limitSec,
                        });
                    };
                    cfgActions.append(cancelCfg, addConfirm);
                    cfg.append(cfgGrid, cfgActions);
                    rowWrap.append(cfg);
                }
                listEl.append(rowWrap);
            }
            holder.append(listEl);
            return;
        }

        // Fallback when only top_apps from reports is supplied
        const configuredNames = new Set(
            currentRules.map(r => String(r.process_name || '').trim().toLowerCase()),
        );
        const candidates = this._detectedApps.filter(
            item => item?.subject && !isInventoryNoiseApp({process_name: item.subject}) && !configuredNames.has(String(item.subject).trim().toLowerCase()),
        );
        if (!candidates.length) {
            holder.hidden = true;
            holder.replaceChildren();
            return;
        }
        holder.hidden = false;
        holder.replaceChildren();
        const listEl = node('div', undefined, {class: 'picker-app-list'});
        for (const item of candidates.slice(0, 12)) {
            const rowMain = node('div', undefined, {class: 'picker-app-row'});
            const identity = node('div', undefined, {class: 'picker-app-identity'});
            const meta = node('div', undefined, {class: 'picker-app-meta'});
            meta.append(
                node('span', item.display_name || friendlyAppName(item.subject), {class: 'picker-app-name'}),
                node('span', friendlyDuration(item.duration_sec), {class: 'muted', style: 'font-size:12px;'}),
            );
            identity.append(appBadgeGlyph(item.subject), meta);
            const btn = node('button', 'Chặn', {type: 'button', class: 'btn-secondary btn-sm'});
            btn.onclick = () => {
                this.addRule('app', {process_name: item.subject, sha256: item.sha256 || '', action: 'block', group: ''});
            };
            rowMain.append(identity, btn);
            listEl.append(rowMain);
        }
        holder.append(listEl);
    }

    addRule(kind, initial = null) {
        this._adders[kind]?.(initial);
    }

    setFilter(key, value) {
        this._filters[key] = String(value || '').trim().toLowerCase();
        if (key.startsWith('app') && this._redrawers.app) this._redrawers.app();
        if (key.startsWith('domain') && this._redrawers.domain) this._redrawers.domain();
    }

    setDirty(flag) {
        this.dirty = Boolean(flag);
        const indicator = document.querySelector('#policy-dirty');
        if (indicator) {
            indicator.hidden = !this.dirty;
            indicator.textContent = this.dirty
                ? 'Bạn có thay đổi chưa được lưu. Nhấn "Lưu & áp dụng" để gửi quy tắc mới xuống thiết bị.'
                : '';
        }
        const stickyBar = document.querySelector('#policy-unsaved-bar');
        if (stickyBar) stickyBar.hidden = !this.dirty;
    }

    _syncScheduleVisuals() {
        if (!this.slots || !this._gridCells.length) return;
        for (let d = 0; d < 7; d++) {
            let onCount = 0;
            for (let s = 0; s < 48; s++) {
                const idx = d * 48 + s;
                const on = Boolean(this.slots[idx]?.checked);
                if (on) onCount++;
                const cell = this._gridCells[idx];
                if (!cell) continue;
                const prevOn = s > 0 ? Boolean(this.slots[idx - 1]?.checked) : false;
                const nextOn = s < 47 ? Boolean(this.slots[idx + 1]?.checked) : false;
                const classes = ['sched-cell'];
                if (s % 2 === 0) classes.push('is-hour-start');
                if (s % 6 === 0) classes.push('is-major-hour');
                if (on) {
                    classes.push('is-allowed');
                    if (!prevOn) classes.push('is-seg-start');
                    if (!nextOn) classes.push('is-seg-end');
                }
                cell.setAttribute('class', classes.join(' '));
                cell.setAttribute('aria-pressed', on ? 'true' : 'false');
            }
            const hrsEl = this._dayHourEls[d];
            if (hrsEl) {
                hrsEl.textContent = onCount === 0 ? 'Khóa' : `${(onCount * 0.5).toFixed(onCount % 2 ? 1 : 0)}g`;
            }
        }
    }

    applySchedulePreset(preset) {
        if (!this.slots) return;
        this.slots.forEach((input, index) => { input.checked = schedulePresetBit(preset, index); });
        this._syncScheduleVisuals();
        this.renderMobileSchedule();
        this.setDirty(true);
    }

    copyDaySchedule(fromDay, targetDays) {
        if (!this.slots || fromDay < 0 || fromDay > 6) return;
        const source = Array.from({length: 48}, (_, i) => this.slots[fromDay * 48 + i].checked);
        for (const day of targetDays) {
            if (day < 0 || day > 6 || day === fromDay) continue;
            for (let i = 0; i < 48; i++) {
                this.slots[day * 48 + i].checked = source[i];
            }
        }
        this._syncScheduleVisuals();
        this.renderMobileSchedule();
        this.setDirty(true);
    }

    setDayIntervals(dayIndex, intervals) {
        if (!this.slots || dayIndex < 0 || dayIndex > 6) return;
        const bits = intervalsToBits(intervals);
        for (let i = 0; i < 48; i++) {
            this.slots[dayIndex * 48 + i].checked = bits[i] === '1';
        }
        this._syncScheduleVisuals();
        this.renderMobileSchedule();
        this.setDirty(true);
    }

    applyDefaultCategories6To11() {
        for (const row of this._categoryRows) {
            const cat = row.category.value;
            const def = DEFAULTS_6_11[cat];
            if (!def) continue;
            row.action.value = def.action;
            row.daily_limit_seconds.value = def.daily_limit_seconds == null ? '' : String(def.daily_limit_seconds / 60);
        }
        if (this._redrawers.category) this._redrawers.category();
        this.setDirty(true);
    }

    renderDesktopSchedule() {
        const scheduleEl = document.querySelector('#schedule');
        if (!scheduleEl || !this.slots) return;
        const hoverHint = document.querySelector('#schedule-hover-hint');
        const defaultHint = 'Nhấn hoặc kéo để chọn giờ · 30 phút/ô';

        const grid = node('div', undefined, {
            class: 'sched-grid',
            role: 'grid',
            'aria-label': 'Lịch sử dụng hàng tuần',
        });

        // Header row with exact percentage-aligned 3-hour markers
        const headRow = node('div', undefined, {class: 'sched-header', role: 'row'});
        headRow.append(node('span', '', {class: 'sched-day-col', role: 'columnheader'}));
        const axisTrack = node('div', undefined, {class: 'sched-axis-track', 'aria-hidden': 'true'});
        for (let h = 0; h <= 24; h += 3) {
            const label = `${String(h).padStart(2, '0')}:00`;
            const mark = node('span', label, {
                class: `sched-axis-mark${h === 0 ? ' is-first' : (h === 24 ? ' is-last' : '')}`,
            });
            mark.style.left = `${(h / 24) * 100}%`;
            axisTrack.append(mark);
        }
        headRow.append(axisTrack, node('span', 'Giờ mở', {class: 'sched-total-head', role: 'columnheader', title: 'Tổng khung giờ được phép dùng trong ngày (khác với giới hạn thời lượng hàng ngày)'}));
        grid.append(headRow);

        this._gridCells = new Array(336);
        this._dayHourEls = new Array(7);

        let paintValue = null;
        const stopPaint = () => {
            if (paintValue !== null) {
                paintValue = null;
                this._syncScheduleVisuals();
                this.renderMobileSchedule();
                if (hoverHint) hoverHint.textContent = defaultHint;
            }
        };
        if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
            if (this._stopPaintHandler) {
                window.removeEventListener('pointerup', this._stopPaintHandler);
            }
            this._stopPaintHandler = stopPaint;
            window.addEventListener('pointerup', stopPaint);
        }

        const setCellState = (idx, value) => {
            if (this.slots[idx].checked === value) return;
            this.slots[idx].checked = value;
            this._syncScheduleVisuals();
            this.setDirty(true);
        };

        for (let d = 0; d < 7; d++) {
            const rowEl = node('div', undefined, {class: 'sched-row', role: 'row'});
            rowEl.append(node('span', DAY_SHORT[d], {
                class: 'sched-day-label',
                role: 'rowheader',
                title: DAY_NAMES[d],
            }));
            const cellsWrap = node('div', undefined, {class: 'sched-cells'});
            for (let s = 0; s < 48; s++) {
                const idx = d * 48 + s;
                const startClock = formatSlotClock(s);
                const endClock = formatSlotClock(s + 1);
                const cell = node('button', '', {
                    type: 'button',
                    class: 'sched-cell',
                    role: 'gridcell',
                    'data-slot-index': String(idx),
                    'aria-label': `${DAY_NAMES[d]} ${startClock} đến ${endClock}`,
                    'aria-pressed': this.slots[idx].checked ? 'true' : 'false',
                    title: `${DAY_NAMES[d]} · ${startClock} – ${endClock}`,
                });
                const updateHint = () => {
                    if (!hoverHint) return;
                    const stateTxt = this.slots[idx].checked ? 'Cho phép' : 'Ngoài giờ';
                    hoverHint.textContent = `${DAY_NAMES[d]} · ${startClock} – ${endClock} · ${stateTxt}`;
                };
                if (typeof cell.addEventListener === 'function') {
                    cell.addEventListener('pointerdown', event => {
                        event.preventDefault();
                        paintValue = !this.slots[idx].checked;
                        setCellState(idx, paintValue);
                        updateHint();
                    });
                    cell.addEventListener('pointerenter', event => {
                        if (paintValue !== null && (event.buttons & 1)) {
                            setCellState(idx, paintValue);
                        }
                        updateHint();
                    });
                    cell.addEventListener('focus', updateHint);
                    cell.addEventListener('keydown', event => {
                        if (event.key === ' ' || event.key === 'Enter') {
                            event.preventDefault();
                            setCellState(idx, !this.slots[idx].checked);
                            this.renderMobileSchedule();
                            updateHint();
                            return;
                        }
                        let nextIdx = null;
                        if (event.key === 'ArrowRight' && s < 47) nextIdx = idx + 1;
                        else if (event.key === 'ArrowLeft' && s > 0) nextIdx = idx - 1;
                        else if (event.key === 'ArrowDown' && d < 6) nextIdx = idx + 48;
                        else if (event.key === 'ArrowUp' && d > 0) nextIdx = idx - 48;
                        if (nextIdx !== null) {
                            event.preventDefault();
                            this._gridCells[nextIdx]?.focus?.();
                        }
                    });
                }
                this._gridCells[idx] = cell;
                cellsWrap.append(cell);
            }
            const totalEl = node('span', '', {class: 'sched-day-total'});
            this._dayHourEls[d] = totalEl;
            rowEl.append(cellsWrap, totalEl);
            grid.append(rowEl);
        }

        if (typeof grid.addEventListener === 'function') {
            grid.addEventListener('mouseleave', () => {
                if (paintValue === null && hoverHint) hoverHint.textContent = defaultHint;
            });
        }

        scheduleEl.replaceChildren(grid);
        this._syncScheduleVisuals();
    }

    renderMobileSchedule() {
        const holder = document.querySelector('#schedule-mobile');
        if (!holder || !this.slots) return;
        holder.replaceChildren();

        const dayIdx = this.selectedMobileDay;
        const getDayBits = d => Array.from({length: 48}, (_, i) => (this.slots[d * 48 + i].checked ? '1' : '0')).join('');

        const pills = node('div', undefined, {class: 'day-pills', role: 'group', 'aria-label': 'Chọn ngày trong tuần'});
        for (let d = 0; d < 7; d++) {
            const bits = getDayBits(d);
            const onCount = [...bits].filter(b => b === '1').length;
            const hrsText = onCount === 0 ? 'Khóa' : `${(onCount * 0.5).toFixed(onCount % 2 ? 1 : 0)}g`;
            const pill = node('button', undefined, {
                type: 'button',
                class: 'day-pill',
                'aria-pressed': d === dayIdx ? 'true' : 'false',
                'data-day-index': String(d),
            });
            pill.append(node('span', DAY_SHORT[d]), node('span', hrsText, {class: 'day-pill-hours'}));
            pill.onclick = () => {
                this.selectedMobileDay = d;
                this.renderMobileSchedule();
            };
            pills.append(pill);
        }
        holder.append(pills);

        const currentBits = getDayBits(dayIdx);
        const intervals = bitsToIntervals(currentBits);

        holder.append(node('strong', `${DAY_NAMES[dayIdx]} — ${intervals.length ? `${intervals.length} khung giờ cho phép` : 'Khóa cả ngày'}`, {style: 'display:block;font-size:14px;'}));
        const preview = node('div', undefined, {class: 'day-timeline-preview', 'aria-hidden': 'true'});
        for (let i = 0; i < 48; i++) {
            preview.append(node('span', '', {class: `day-timeline-slot${currentBits[i] === '1' ? ' is-on' : ''}`}));
        }
        const axis = node('div', undefined, {class: 'day-timeline-axis'});
        for (const mark of ['00:00', '06:00', '12:00', '18:00', '24:00']) axis.append(node('span', mark));
        holder.append(preview, axis);

        const list = node('div', undefined, {class: 'interval-list'});
        if (!intervals.length) {
            list.append(node('p', 'Ngày này đang khóa hoàn toàn. Nhấn "Thêm khung giờ" để mở thời gian sử dụng.', {class: 'empty-state'}));
        } else {
            intervals.forEach((seg, idx) => {
                const row = node('div', undefined, {class: 'interval-row'});
                const startSel = timeSelect(seg.start, {min: 0, max: 47, ariaLabel: `Giờ bắt đầu khung ${idx + 1}`});
                const endSel = timeSelect(seg.end, {min: 1, max: 48, ariaLabel: `Giờ kết thúc khung ${idx + 1}`});
                const onIntervalChange = () => {
                    const s = Number(startSel.value);
                    let e = Number(endSel.value);
                    if (e <= s) e = Math.min(48, s + 1);
                    const updated = intervals.map((item, i) => (i === idx ? {start: s, end: e} : item));
                    this.setDayIntervals(dayIdx, updated);
                };
                startSel.onchange = onIntervalChange;
                endSel.onchange = onIntervalChange;

                const removeBtn = node('button', 'Xóa', {type: 'button', class: 'btn-danger-ghost btn-sm'});
                removeBtn.onclick = () => {
                    const updated = intervals.filter((_, i) => i !== idx);
                    this.setDayIntervals(dayIdx, updated);
                };
                row.append(
                    node('span', 'Từ', {class: 'interval-label'}),
                    startSel,
                    node('span', 'đến', {class: 'interval-sep'}),
                    endSel,
                    removeBtn,
                );
                list.append(row);
            });
        }
        holder.append(list);

        const actionsBar = node('div', undefined, {class: 'action-bar'});
        const addBtn = node('button', '+ Thêm khung giờ', {type: 'button', class: 'btn-secondary btn-sm'});
        addBtn.onclick = () => {
            let nextStart = 14, nextEnd = 42;
            if (intervals.length) {
                const lastEnd = intervals[intervals.length - 1].end;
                if (lastEnd < 48) {
                    nextStart = Math.min(47, lastEnd + 1);
                    nextEnd = Math.min(48, nextStart + 4);
                } else {
                    nextStart = 0;
                    nextEnd = 2;
                }
            }
            this.setDayIntervals(dayIdx, [...intervals, {start: nextStart, end: nextEnd}]);
        };
        const fullDayBtn = node('button', 'Mở cả ngày', {type: 'button', class: 'btn-tertiary btn-sm'});
        fullDayBtn.onclick = () => this.setDayIntervals(dayIdx, [{start: 0, end: 48}]);
        const lockDayBtn = node('button', 'Khóa cả ngày', {type: 'button', class: 'btn-tertiary btn-sm'});
        lockDayBtn.onclick = () => this.setDayIntervals(dayIdx, []);
        actionsBar.append(addBtn, fullDayBtn, lockDayBtn);
        holder.append(actionsBar);

        const copyBar = node('div', undefined, {class: 'schedule-day-copy-bar'});
        copyBar.append(node('span', `Sao chép ${DAY_NAMES[dayIdx]} sang:`, {class: 'muted'}));
        const copyWeekdays = node('button', 'T2–T6', {type: 'button', class: 'btn-secondary btn-sm'});
        copyWeekdays.onclick = () => this.copyDaySchedule(dayIdx, [0, 1, 2, 3, 4]);
        const copyWeekend = node('button', 'T7–CN', {type: 'button', class: 'btn-secondary btn-sm'});
        copyWeekend.onclick = () => this.copyDaySchedule(dayIdx, [5, 6]);
        const copyAll = node('button', 'Cả tuần', {type: 'button', class: 'btn-secondary btn-sm'});
        copyAll.onclick = () => this.copyDaySchedule(dayIdx, [0, 1, 2, 3, 4, 5, 6]);
        copyBar.append(copyWeekdays, copyWeekend, copyAll);
        holder.append(copyBar);
    }

    renderDesktopCopyBar() {
        const holder = document.querySelector('#schedule-desktop-copy');
        if (!holder) return;
        holder.replaceChildren();
        const fromSel = node('select', undefined, {'aria-label': 'Chọn ngày nguồn để sao chép lịch'});
        DAY_NAMES.forEach((name, idx) => fromSel.append(node('option', name, {value: String(idx)})));
        const btnWeekdays = node('button', 'Sang T2–T6', {type: 'button', class: 'btn-secondary btn-sm'});
        btnWeekdays.onclick = () => this.copyDaySchedule(Number(fromSel.value), [0, 1, 2, 3, 4]);
        const btnWeekend = node('button', 'Sang T7–CN', {type: 'button', class: 'btn-secondary btn-sm'});
        btnWeekend.onclick = () => this.copyDaySchedule(Number(fromSel.value), [5, 6]);
        const btnAll = node('button', 'Sang cả tuần', {type: 'button', class: 'btn-secondary btn-sm'});
        btnAll.onclick = () => this.copyDaySchedule(Number(fromSel.value), [0, 1, 2, 3, 4, 5, 6]);
        holder.append(node('span', 'Sao chép lịch của:', {class: 'muted'}), fromSel, btnWeekdays, btnWeekend, btnAll);
    }

    renderSafeSearch(entries) {
        const holder = document.querySelector('#safesearch-status');
        if (!holder) return;
        holder.replaceChildren();
        const items = entries || [];
        if (!items.length) {
            holder.append(node('p', 'Chưa cấu hình SafeSearch.', {class: 'empty-state-compact'}));
            return;
        }
        const rowList = node('div', undefined, {class: 'safesearch-rows'});
        const techLines = [];
        for (const item of items) {
            const title = item.provider === 'google' ? 'Google SafeSearch' : (item.provider === 'bing' ? 'Bing SafeSearch' : item.provider);
            const row = node('div', undefined, {class: 'safesearch-row'});
            row.append(
                node('span', title, {class: 'safesearch-provider'}),
                node('span', `${(item.query_domains || []).length || 1} tên miền`, {class: 'muted', style: 'font-size:12px;'}),
            );
            rowList.append(row);
            const domainsList = (item.query_domains || []).join(', ');
            techLines.push({title, domainsList, cname: item.cname || ''});
        }
        holder.append(rowList);
        if (techLines.some(t => t.domainsList || t.cname)) {
            const tech = node('details', undefined, {class: 'rule-details', style: 'margin-top:8px;'});
            tech.append(node('summary', 'Chi tiết kỹ thuật'));
            const body = node('div', undefined, {class: 'safesearch-tech-body'});
            body.append(node('p', 'Lọc kết quả tìm kiếm không phù hợp qua DNS khi thiết bị áp dụng quy tắc.', {class: 'muted', style: 'margin:0 0 4px;'}));
            for (const t of techLines) {
                const line = node('div', undefined, {class: 'safesearch-tech-item'});
                line.append(node('strong', `${t.title}: `));
                if (t.domainsList) line.append(document.createTextNode(t.domainsList));
                if (t.cname) {
                    line.append(document.createTextNode(' → '), node('code', t.cname));
                }
                body.append(line);
            }
            tech.append(body);
            holder.append(tech);
        }
    }

    rules(id, values, kind) {
        const holder = document.querySelector(id), rows = [];
        const columns = kind === 'app'
            ? ['process_name', 'sha256', 'group', 'action', 'daily_limit_seconds']
            : kind === 'app_group'
                ? ['group', 'daily_limit_seconds']
                : kind === 'domain'
                    ? ['domain', 'category', 'action', 'daily_limit_seconds']
                    : ['category', 'action', 'daily_limit_seconds'];

        const matchesFilter = row => {
            if (kind === 'app') {
                const q = this._filters.appSearch;
                if (q) {
                    const rawName = row.process_name.value.toLowerCase();
                    const niceName = friendlyAppName(row.process_name.value).toLowerCase();
                    const hashVal = row.sha256.value.toLowerCase();
                    if (!rawName.includes(q) && !niceName.includes(q) && !hashVal.includes(q)) return false;
                }
                if (this._filters.appAction && row.action.value !== this._filters.appAction) return false;
                if (this._filters.appGroup && row.group.value !== this._filters.appGroup) return false;
            }
            if (kind === 'domain') {
                const q = this._filters.domainSearch;
                if (q && !row.domain.value.toLowerCase().includes(q)) return false;
                if (this._filters.domainAction && row.action.value !== this._filters.domainAction) return false;
            }
            return true;
        };

        const syncLimitAvailability = row => {
            if (!row.action) return;
            row.action.setAttribute('data-action', row.action.value || '');
            if (!row.daily_limit_seconds) return;
            const allowsLimit = row.action.value === 'allow';
            row.daily_limit_seconds.disabled = !allowsLimit;
            row.daily_limit_seconds.placeholder = allowsLimit ? 'Không giới hạn' : '—';
            if (!allowsLimit) row.daily_limit_seconds.value = '';
        };

        const renderDomainConflictsBanner = () => {
            if (kind !== 'domain') return;
            const currentRules = rows.map(r => ({
                domain: r.domain.value,
                action: r.action.value,
                daily_limit_seconds: r.action.value === 'allow' && r.daily_limit_seconds.value !== ''
                    ? Math.round(Number(r.daily_limit_seconds.value) * 60)
                    : null,
            }));
            const conflicts = detectDomainRuleConflicts(currentRules);
            let box = holder.querySelector ? holder.querySelector('#domain-rule-conflicts') : null;
            if (!conflicts.length) {
                if (box && typeof box.remove === 'function') box.remove();
                else if (box && box.parentNode) box.parentNode.removeChild(box);
                return;
            }
            if (!box) {
                box = node('div', undefined, {
                    id: 'domain-rule-conflicts',
                    class: 'warning-callout',
                    role: 'status',
                    style: 'margin-bottom:12px;',
                });
                if (holder.firstChild && typeof holder.insertBefore === 'function') {
                    holder.insertBefore(box, holder.firstChild);
                } else {
                    holder.prepend ? holder.prepend(box) : holder.append(box);
                }
            }
            box.replaceChildren();
            box.append(node('strong', `Phát hiện ${conflicts.length} quy tắc tên miền chồng chéo hoặc trùng lặp:`));
            const ul = node('ul', undefined, {style: 'margin:6px 0 0 18px;padding:0;'});
            for (const item of conflicts) {
                ul.append(node('li', item.message, {style: 'margin-top:4px;'}));
            }
            box.append(ul);
        };

        const redraw = () => {
            holder.replaceChildren();
            const visibleRows = rows.filter(matchesFilter);

            if (kind === 'category') {
                const list = node('div', undefined, {class: 'category-table'});
                const head = node('div', undefined, {class: 'category-table-head'});
                head.append(
                    node('span', 'Nhóm nội dung'),
                    node('span', 'Quy tắc'),
                    node('span', 'Giới hạn (phút/ngày)'),
                );
                list.append(head);
                for (const row of visibleRows) {
                    syncLimitAvailability(row);
                    const catKey = row.category.value;
                    const item = node('div', undefined, {class: 'category-table-row'});
                    const info = node('div', undefined, {class: 'category-row-info'});
                    info.append(node('span', OPTION_LABELS[catKey] || catKey, {
                        class: 'category-row-title',
                        title: CATEGORY_DESCRIPTIONS[catKey] || '',
                    }));
                    const limWrap = node('div', undefined, {
                        class: `category-limit-cell${row.action.value === 'allow' ? '' : ' field-disabled'}`,
                    });
                    limWrap.append(row.daily_limit_seconds);
                    item.append(info, row.action, limWrap);
                    list.append(item);
                }
                holder.append(list);
                return;
            }

            if (!visibleRows.length) {
                const emptyText = rows.length
                    ? 'Không có quy tắc nào khớp với bộ lọc.'
                    : (kind === 'app'
                        ? 'Chưa có quy tắc ứng dụng nào.'
                        : kind === 'domain'
                            ? 'Chưa có quy tắc trang web riêng.'
                            : 'Chưa có giới hạn theo nhóm.');
                holder.append(node('p', emptyText, {class: kind === 'app_group' ? 'empty-state-compact' : 'empty-state'}));
            } else if (kind === 'app') {
                // Count display names across rows so identifiers appear only when disambiguation is needed
                const nameFreq = new Map();
                for (const r of rows) {
                    const d = r.process_name.value.trim()
                        ? this._displayNameForRule(r.process_name.value, r.sha256.value).toLowerCase()
                        : '';
                    if (d) nameFreq.set(d, (nameFreq.get(d) || 0) + 1);
                }

                const tableBox = node('div', undefined, {class: 'rules-table rules-table-apps'});
                const head = node('div', undefined, {class: 'rules-table-head'});
                head.append(
                    node('span', 'Ứng dụng'),
                    node('span', 'Quy tắc'),
                    node('span', 'Nhóm'),
                    node('span', 'Giới hạn (phút/ngày)'),
                    node('span', 'Thao tác', {class: 'rules-col-actions'}),
                );
                tableBox.append(head);

                for (const row of visibleRows) {
                    syncLimitAvailability(row);
                    const procVal = row.process_name.value.trim();
                    const shaVal = row.sha256.value.trim();
                    const displayName = procVal ? this._displayNameForRule(procVal, shaVal) : 'Ứng dụng mới';
                    const isIncomplete = !procVal || !shaVal;
                    const needsDisambig = !isIncomplete && (nameFreq.get(displayName.toLowerCase()) || 0) > 1;
                    if (isIncomplete && row._expanded == null) row._expanded = true;

                    const rowGroup = node('div', undefined, {class: `rules-row-group${row._expanded ? ' is-expanded' : ''}`});
                    const tr = node('div', undefined, {class: 'rules-table-row'});

                    const idCell = node('div', undefined, {class: 'rules-cell-identity'});
                    const titleBox = node('div', undefined, {class: 'rules-identity-copy'});
                    const titleLine = node('div', undefined, {class: 'rules-identity-head'});
                    titleLine.append(node('div', displayName, {class: 'rules-item-title', title: displayName}));
                    const detailBtn = node('button', row._expanded ? '▴' : '▾', {
                        type: 'button',
                        class: 'btn-chevron-inline',
                        title: row._expanded ? 'Thu gọn chi tiết kỹ thuật' : 'Xem hoặc sửa tên tệp & SHA-256',
                        'aria-label': row._expanded ? `Thu gọn chi tiết kỹ thuật cho ${displayName}` : `Chi tiết kỹ thuật cho ${displayName}`,
                        'aria-expanded': row._expanded ? 'true' : 'false',
                    });
                    detailBtn.onclick = () => {
                        row._expanded = !row._expanded;
                        redraw();
                    };
                    titleLine.append(detailBtn);
                    titleBox.append(titleLine);
                    if (isIncomplete) {
                        titleBox.append(node('div', 'Cần nhập tên tệp & SHA-256', {class: 'rules-item-warn'}));
                    } else if (needsDisambig) {
                        titleBox.append(node('div', `${procVal} · ID ${shaVal.slice(0, 8)}`, {class: 'rules-item-sub'}));
                    }
                    idCell.append(appBadgeGlyph(displayName), titleBox);

                    const actCell = node('div', undefined, {class: 'rules-cell', 'data-label': 'Quy tắc'});
                    actCell.append(row.action);
                    const grpCell = node('div', undefined, {class: 'rules-cell', 'data-label': 'Nhóm'});
                    grpCell.append(row.group);
                    const limCell = node('div', undefined, {
                        class: `rules-cell${row.action.value === 'allow' ? '' : ' field-disabled'}`,
                        'data-label': 'Giới hạn (phút/ngày)',
                    });
                    limCell.append(row.daily_limit_seconds);

                    const opsCell = node('div', undefined, {class: 'rules-cell-actions'});
                    opsCell.append(row.remove);

                    tr.append(idCell, actCell, grpCell, limCell, opsCell);
                    rowGroup.append(tr);

                    if (row._expanded) {
                        const drawer = node('div', undefined, {class: 'rules-detail-drawer'});
                        const pLbl = node('label', 'Tên tệp thực thi (.exe)');
                        pLbl.append(row.process_name);
                        const hLbl = node('label', 'Mã nhận diện SHA-256 (64 ký tự)');
                        hLbl.append(row.sha256);
                        drawer.append(pLbl, hLbl);
                        rowGroup.append(drawer);
                    }
                    tableBox.append(rowGroup);
                }
                holder.append(tableBox);
            } else if (kind === 'domain') {
                const tableBox = node('div', undefined, {class: 'rules-table rules-table-domains'});
                const head = node('div', undefined, {class: 'rules-table-head'});
                head.append(
                    node('span', 'Tên miền'),
                    node('span', 'Quy tắc'),
                    node('span', 'Nhóm nội dung'),
                    node('span', 'Giới hạn (phút/ngày)'),
                    node('span', 'Thao tác', {class: 'rules-col-actions'}),
                );
                tableBox.append(head);

                for (const row of visibleRows) {
                    syncLimitAvailability(row);
                    const tr = node('div', undefined, {class: 'rules-table-row'});
                    const domCell = node('div', undefined, {class: 'rules-cell', 'data-label': 'Tên miền'});
                    domCell.append(row.domain);
                    const actCell = node('div', undefined, {class: 'rules-cell', 'data-label': 'Quy tắc'});
                    actCell.append(row.action);
                    const catCell = node('div', undefined, {class: 'rules-cell', 'data-label': 'Nhóm nội dung'});
                    catCell.append(row.category);
                    const limCell = node('div', undefined, {
                        class: `rules-cell${row.action.value === 'allow' ? '' : ' field-disabled'}`,
                        'data-label': 'Giới hạn (phút/ngày)',
                    });
                    limCell.append(row.daily_limit_seconds);
                    const opsCell = node('div', undefined, {class: 'rules-cell-actions'});
                    opsCell.append(row.remove);
                    tr.append(domCell, actCell, catCell, limCell, opsCell);
                    tableBox.append(tr);
                }
                holder.append(tableBox);
            } else if (kind === 'app_group') {
                const tableBox = node('div', undefined, {class: 'rules-table rules-table-groups'});
                const head = node('div', undefined, {class: 'rules-table-head'});
                head.append(
                    node('span', 'Nhóm ứng dụng'),
                    node('span', 'Giới hạn (phút/ngày)'),
                    node('span', 'Thao tác', {class: 'rules-col-actions'}),
                );
                tableBox.append(head);
                for (const row of visibleRows) {
                    const tr = node('div', undefined, {class: 'rules-table-row'});
                    const gCell = node('div', undefined, {class: 'rules-cell', 'data-label': 'Nhóm ứng dụng'});
                    gCell.append(row.group);
                    const lCell = node('div', undefined, {class: 'rules-cell', 'data-label': 'Giới hạn (phút/ngày)'});
                    lCell.append(row.daily_limit_seconds);
                    const opsCell = node('div', undefined, {class: 'rules-cell-actions'});
                    opsCell.append(row.remove);
                    tr.append(gCell, lCell, opsCell);
                    tableBox.append(tr);
                }
                holder.append(tableBox);
            }

            if (kind === 'app') this.renderDetectedApps();
            if (kind === 'domain') renderDomainConflictsBanner();
        };

        const append = value => {
            const row = {};
            columns.forEach(key => {
                if (key === 'action') row[key] = select(actions, value[key]);
                else if (key === 'category') row[key] = select(categories, value[key]);
                else if (key === 'group') row[key] = select(kind === 'app' ? ['', ...appGroups] : appGroups, value[key] || (kind === 'app' ? '' : 'games'));
                else row[key] = node('input', undefined, {type: key === 'daily_limit_seconds' ? 'number' : 'text'});
                row[key].setAttribute('aria-label', `${kind} ${key}`);
                if (key === 'daily_limit_seconds') {
                    Object.assign(row[key], {
                        min: '0', max: '1440', step: 'any',
                        placeholder: 'Không giới hạn',
                        value: value[key] == null ? '' : String(value[key] / 60),
                    });
                } else if (!['action', 'category', 'group'].includes(key)) {
                    row[key].required = true;
                    row[key].value = value[key] || '';
                    if (key === 'sha256') {
                        row[key].pattern = '[a-fA-F0-9]{64}';
                        row[key].placeholder = '64 ký tự hex (SHA-256)';
                        row[key].setAttribute('class', 'mono-input');
                    } else if (key === 'process_name') {
                        row[key].placeholder = 'Ví dụ: roblox.exe';
                    } else if (key === 'domain') {
                        row[key].placeholder = 'Ví dụ: youtube.com';
                    }
                }
                if (key === 'category' && kind === 'category') row[key].disabled = true;
            });
            if (row.action && typeof row.action.addEventListener === 'function') {
                row.action.addEventListener('change', () => {
                    const wasFocused = typeof document !== 'undefined' && document.activeElement === row.action;
                    syncLimitAvailability(row);
                    redraw();
                    if (wasFocused && typeof row.action.focus === 'function') row.action.focus();
                });
            }
            if (kind === 'domain' && row.domain && typeof row.domain.addEventListener === 'function') {
                row.domain.addEventListener('input', () => renderDomainConflictsBanner());
            }
            row.remove = kind === 'category' ? node('span', '') : node('button', 'Xóa', {type: 'button', class: 'btn-danger-ghost btn-sm'});
            row.remove.onclick = () => { rows.splice(rows.indexOf(row), 1); this.setDirty(true); redraw(); };
            rows.push(row);
        };

        this._adders[kind] = initial => {
            append(initial || (kind === 'app_group'
                ? {group: 'games', daily_limit_seconds: 2700}
                : {action: 'block', category: 'unclassified', group: ''}));
            this.setDirty(true);
            redraw();
        };

        values.forEach(append);
        if (kind === 'category') this._categoryRows = rows;
        this._redrawers[kind] = redraw;
        redraw();

        this.groups[kind] = () => rows.map(row => Object.fromEntries(columns.map(key => [
            key,
            key === 'daily_limit_seconds'
                ? ((row.action && row.action.value !== 'allow') || row[key].value === '' ? null : Math.round(Number(row[key].value) * 60))
                : key === 'group' && kind === 'app'
                    ? (row[key].value || null)
                    : row[key].value,
        ])));
    }

    load(result) {
        this.current = result;
        const p = result.policy, form = this.form;
        form.elements.weekday.value = p.daily_quotas.weekday_seconds / 60;
        form.elements.weekend.value = p.daily_quotas.weekend_seconds / 60;
        form.elements.key_id.value = p.key_id;
        form.elements.schools.value = p.nt6_allowlist.school_portals.join('\n');
        const tzEl = document.querySelector('#timezone');
        if (tzEl) {
            tzEl.textContent = formatFriendlyTimezone(p.timezone);
            tzEl.title = p.timezone || '';
        }
        const stateText = result.published
            ? (p.issued_at ? `Cập nhật gần nhất ${formatViDateTime(p.issued_at)}` : '')
            : 'Đang dùng cấu hình mặc định 6–11 tuổi (chưa áp dụng)';
        const stateEl = document.querySelector('#policy-state');
        if (stateEl) stateEl.textContent = stateText;
        const stateAppsEl = document.querySelector('#policy-state-apps');
        if (stateAppsEl) stateAppsEl.textContent = stateText;

        this.slots = [...p.weekly_schedule].map((bit, index) => {
            const input = node('input', undefined, {
                type: 'checkbox',
                'aria-label': `${DAY_NAMES[Math.floor(index / 48)]} ${formatSlotClock(index % 48)}`,
            });
            input.checked = bit === '1';
            return input;
        });

        this.renderDesktopSchedule();
        this.renderDesktopCopyBar();
        this.renderMobileSchedule();
        this.renderSafeSearch(p.safesearch || []);

        this.rules('#app-rules', p.app_rules || [], 'app');
        this.rules('#app-group-rules', p.app_group_rules || [], 'app_group');
        this.rules('#domain-rules', p.domain_rules || [], 'domain');
        this.rules('#category-rules', p.category_rules, 'category');
        this.renderDetectedApps();
        this.syncQuotaPresetChips();
        this.setDirty(false);
    }

    validateBeforePublish() {
        const isValidDomain = raw => {
            const d = String(raw || '').trim().toLowerCase().replace(/\.$/, '');
            if (!d || d.length > 253 || !d.includes('.') || /^(?:\d{1,3}\.){3}\d{1,3}$/.test(d)) return false;
            return d.split('.').every(lbl => lbl.length >= 1 && lbl.length <= 63 && /^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/.test(lbl));
        };
        const validLimitSec = val => val === null || (Number.isFinite(val) && val >= 0 && val <= 86400);

        const wd = Number(this.form.elements.weekday.value);
        const we = Number(this.form.elements.weekend.value);
        if (!Number.isFinite(wd) || wd < 0 || wd > 1440) {
            return {ok: false, tab: 'screen-time', message: 'Giới hạn ngày thường phải từ 0 đến 1440 phút.'};
        }
        if (!Number.isFinite(we) || we < 0 || we > 1440) {
            return {ok: false, tab: 'screen-time', message: 'Giới hạn cuối tuần phải từ 0 đến 1440 phút.'};
        }
        const schools = this.form.elements.schools.value.split(/\s+/).map(s => s.trim().toLowerCase()).filter(Boolean);
        if (!schools.length) {
            return {ok: false, tab: 'apps-web', subtab: 'websites', message: 'Cần có ít nhất một tên miền cổng trường học được ưu tiên mở.'};
        }
        for (const portal of schools) {
            if (!isValidDomain(portal)) {
                return {ok: false, tab: 'apps-web', subtab: 'websites', message: `Tên miền cổng trường học "${portal}" không hợp lệ (chỉ nhập tên miền, ví dụ: moet.gov.vn).`};
            }
        }
        for (const rule of this.groups.app?.() || []) {
            const proc = rule.process_name.trim();
            if (!proc) {
                return {ok: false, tab: 'apps-web', subtab: 'apps', message: 'Vui lòng nhập tên tiến trình (.exe) cho mọi quy tắc ứng dụng.'};
            }
            if (!PROCESS_NAME_RE.test(proc)) {
                return {ok: false, tab: 'apps-web', subtab: 'apps', message: `Tên tiến trình "${proc}" phải kết thúc bằng .exe và không chứa đường dẫn (ví dụ: minecraft.exe).`};
            }
            if (!/^[a-fA-F0-9]{64}$/.test(rule.sha256.trim())) {
                return {ok: false, tab: 'apps-web', subtab: 'apps', message: `Mã SHA-256 của "${proc}" cần đủ 64 ký tự hợp lệ (0–9, a–f).`};
            }
            if (!validLimitSec(rule.daily_limit_seconds)) {
                return {ok: false, tab: 'apps-web', subtab: 'apps', message: `Giới hạn thời gian của "${proc}" phải từ 0 đến 1440 phút.`};
            }
        }
        const seenGroups = new Set();
        for (const rule of this.groups.app_group?.() || []) {
            if (seenGroups.has(rule.group)) {
                return {ok: false, tab: 'screen-time', message: `Nhóm ứng dụng "${rule.group}" bị trùng lặp — chỉ giữ một quy tắc cho mỗi nhóm.`};
            }
            seenGroups.add(rule.group);
            if (rule.daily_limit_seconds === null || !validLimitSec(rule.daily_limit_seconds)) {
                return {ok: false, tab: 'screen-time', message: `Giới hạn của nhóm "${rule.group}" phải từ 0 đến 1440 phút.`};
            }
        }
        const seenDomains = new Set();
        for (const rule of this.groups.domain?.() || []) {
            const dom = rule.domain.trim().toLowerCase();
            if (!dom) {
                return {ok: false, tab: 'apps-web', subtab: 'websites', message: 'Vui lòng nhập tên miền cho mọi quy tắc trang web.'};
            }
            if (!isValidDomain(dom)) {
                return {ok: false, tab: 'apps-web', subtab: 'websites', message: `Tên miền "${rule.domain}" không hợp lệ (không gồm https:// hay khoảng trắng).`};
            }
            if (seenDomains.has(dom)) {
                return {ok: false, tab: 'apps-web', subtab: 'websites', message: `Tên miền "${dom}" bị trùng lặp trong danh sách quy tắc trang web.`};
            }
            seenDomains.add(dom);
            if (!validLimitSec(rule.daily_limit_seconds)) {
                return {ok: false, tab: 'apps-web', subtab: 'websites', message: `Giới hạn thời gian của "${dom}" phải từ 0 đến 1440 phút.`};
            }
        }
        for (const rule of this.groups.category?.() || []) {
            if (!validLimitSec(rule.daily_limit_seconds)) {
                return {ok: false, tab: 'apps-web', subtab: 'categories', message: `Giới hạn thời gian cho nhóm nội dung "${rule.category}" phải từ 0 đến 1440 phút.`};
            }
        }
        return {ok: true};
    }

    value() {
        if (!this.current) throw Error('Hãy chọn thiết bị trước.');
        const p = structuredClone(this.current.policy), now = new Date();
        p.policy_id = crypto.randomUUID();
        p.policy_version += this.current.published ? 1 : 0;
        p.issued_at = now.toISOString();
        p.expires_at = new Date(now.getTime() + 7 * 86400000).toISOString();
        p.key_id = this.form.elements.key_id.value;
        p.daily_quotas = {
            weekday_seconds: Math.round(Number(this.form.elements.weekday.value) * 60),
            weekend_seconds: Math.round(Number(this.form.elements.weekend.value) * 60),
        };
        p.weekly_schedule = this.slots.map(input => input.checked ? '1' : '0').join('');
        p.nt6_allowlist.school_portals = [...new Set(
            this.form.elements.schools.value.split(/\s+/).map(s => s.trim().toLowerCase().replace(/\.$/, '')).filter(Boolean)
        )];
        p.nt6_allowlist.hotline_domain = 'tongdai111.vn';
        p.app_rules = this.groups.app().map(rule => ({...rule, sha256: rule.sha256.trim().toLowerCase(), process_name: rule.process_name.trim()}));
        p.app_group_rules = this.groups.app_group();
        p.domain_rules = this.groups.domain().map(rule => ({...rule, domain: rule.domain.trim().toLowerCase().replace(/\.$/, '')}));
        p.category_rules = this.groups.category();
        return p;
    }
}
