import {node, table} from '/assets/v1-api.js';
const categories = ['education', 'entertainment', 'social', 'games', 'age_inappropriate', 'unclassified'];
const appGroups = ['study', 'games', 'entertainment', 'social', 'other'];
const actions = ['allow', 'ask', 'block'];
function select(values, selected) { const input = node('select'); values.forEach(value => { const option = node('option', value || '(none)', {value}); option.selected = value === selected; input.append(option); }); input.value = selected ?? ''; return input; }
export function schedulePresetBit(preset, index) {
    if (preset === 'all') return true;
    if (preset === 'none') return false;
    const day = Math.floor(index / 48); // 0=Mon .. 6=Sun
    const halfHour = index % 48; // 0=00:00 .. 47=23:30
    if (preset === 'daytime') return halfHour >= 14 && halfHour < 42; // 07:00 - 21:00
    if (preset === 'school') {
        return day < 5 ? (halfHour >= 14 && halfHour < 42) : (halfHour >= 16 && halfHour < 43);
    }
    throw Error(`Unknown schedule preset: ${preset}`);
}

export class PolicyEditor {
    constructor(form) {
        this.form = form;
        this.groups = {};
        this.dirty = false;
        if (form && typeof form.addEventListener === 'function') {
            form.addEventListener('input', () => this.setDirty(true));
            form.addEventListener('change', () => this.setDirty(true));
        }
    }
    setDirty(flag) {
        this.dirty = Boolean(flag);
        const indicator = document.querySelector('#policy-dirty');
        if (!indicator) return;
        indicator.hidden = !this.dirty;
        indicator.textContent = this.dirty
            ? 'Bạn có thay đổi chính sách chưa lưu (tự động làm mới trạng thái thiết bị sẽ KHÔNG làm mất các chỉnh sửa này).'
            : '';
    }
    applySchedulePreset(preset) {
        if (!this.slots) return;
        this.slots.forEach((input, index) => { input.checked = schedulePresetBit(preset, index); });
        this.setDirty(true);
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
        const redraw = () => {
            const grid = table([...columns.map(key => key === 'daily_limit_seconds' ? 'Daily minutes (blank = unlimited)' : key), ''], rows.map(row => [...columns.map(key => row[key]), row.remove]));
            grid.className = 'rule-table'; holder.replaceChildren(grid);
            if (kind !== 'category') {
                const add = node('button', kind === 'app_group' ? 'Add group budget' : 'Add rule', {type: 'button'});
                add.onclick = () => {
                    append(kind === 'app_group' ? {group: 'games', daily_limit_seconds: 2700} : {action: 'block', category: 'unclassified', group: ''});
                    redraw();
                };
                holder.append(add);
            }
        };
        const append = value => {
            const row = {};
            columns.forEach(key => {
                if (key === 'action') row[key] = select(actions, value[key]);
                else if (key === 'category') row[key] = select(categories, value[key]);
                else if (key === 'group') row[key] = select(kind === 'app' ? ['', ...appGroups] : appGroups, value[key] || (kind === 'app' ? '' : 'games'));
                else row[key] = node('input', undefined, {type: key === 'daily_limit_seconds' ? 'number' : 'text'});
                row[key].setAttribute('aria-label', `${kind} ${key}`);
                if (key === 'daily_limit_seconds') { Object.assign(row[key], {min: '0', max: '1440', step: 'any', value: value[key] == null ? '' : value[key] / 60}); }
                else if (!['action', 'category', 'group'].includes(key)) { row[key].required = true; row[key].value = value[key] || ''; if (key === 'sha256') row[key].pattern = '[a-fA-F0-9]{64}'; }
                if (key === 'category' && kind === 'category') row[key].disabled = true;
            });
            row.remove = kind === 'category' ? node('span', '') : node('button', 'Remove', {type: 'button'});
            row.remove.onclick = () => { rows.splice(rows.indexOf(row), 1); redraw(); }; rows.push(row);
        };
        values.forEach(append); redraw();
        this.groups[kind] = () => rows.map(row => Object.fromEntries(columns.map(key => [
            key,
            key === 'daily_limit_seconds'
                ? (row[key].value === '' ? null : Math.round(Number(row[key].value) * 60))
                : key === 'group' && kind === 'app'
                    ? (row[key].value || null)
                    : row[key].value,
        ])));
    }
    load(result) {
        this.current = result;
        const p = result.policy, form = this.form;
        form.elements.weekday.value = p.daily_quotas.weekday_seconds / 60; form.elements.weekend.value = p.daily_quotas.weekend_seconds / 60;
        form.elements.key_id.value = p.key_id; form.elements.schools.value = p.nt6_allowlist.school_portals.join('\n');
        document.querySelector('#timezone').textContent = p.timezone;
        document.querySelector('#policy-state').textContent = result.published ? `Published version ${p.policy_version}. Saving publishes version ${p.policy_version + 1}.` : 'No published policy. Review these age 6–11 defaults before publishing version 1.';
        this.slots = [...p.weekly_schedule].map((bit, index) => { const input = node('input', undefined, {type: 'checkbox', 'aria-label': `${['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'][Math.floor(index/48)]} ${String(Math.floor(index%48/2)).padStart(2,'0')}:${index%2 ? '30' : '00'}`}); input.checked = bit === '1'; return input; });
        const scheduleEl = document.querySelector('#schedule');
        const grid = table(['Day', ...Array.from({length:48}, (_,i) => `${Math.floor(i/2)}:${i%2?'30':'00'}`)], ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map((day,i) => [day, ...this.slots.slice(i*48,(i+1)*48)]));
        scheduleEl.replaceChildren(grid);
        if (typeof grid.addEventListener === 'function' && typeof window !== 'undefined') {
            let paintValue = null;
            const stopPaint = () => { paintValue = null; };
            grid.addEventListener('pointerdown', event => {
                const input = event.target?.tagName === 'INPUT' ? event.target : event.target?.querySelector?.('input[type="checkbox"]');
                if (!input) return;
                if (event.target !== input) {
                    input.checked = !input.checked;
                    this.setDirty(true);
                }
                paintValue = event.target === input ? !input.checked : input.checked;
            });
            grid.addEventListener('pointerover', event => {
                if (paintValue === null || !(event.buttons & 1)) return;
                const input = event.target?.tagName === 'INPUT' ? event.target : event.target?.querySelector?.('input[type="checkbox"]');
                if (input && input.checked !== paintValue) {
                    input.checked = paintValue;
                    this.setDirty(true);
                }
            });
            window.addEventListener('pointerup', stopPaint, {once: false});
        }
        this.rules('#app-rules', p.app_rules || [], 'app'); this.rules('#app-group-rules', p.app_group_rules || [], 'app_group'); this.rules('#domain-rules', p.domain_rules || [], 'domain'); this.rules('#category-rules', p.category_rules, 'category');
        this.setDirty(false);
    }
    value() {
        if (!this.current) throw Error('Select a device first.');
        const p = structuredClone(this.current.policy), now = new Date();
        p.policy_id = crypto.randomUUID(); p.policy_version += this.current.published ? 1 : 0;
        p.issued_at = now.toISOString(); p.expires_at = new Date(now.getTime() + 7*86400000).toISOString();
        p.key_id = this.form.elements.key_id.value;
        p.daily_quotas = {weekday_seconds: Math.round(this.form.elements.weekday.value * 60), weekend_seconds: Math.round(this.form.elements.weekend.value * 60)};
        p.weekly_schedule = this.slots.map(input => input.checked ? '1' : '0').join('');
        p.nt6_allowlist.school_portals = this.form.elements.schools.value.split(/\s+/).filter(Boolean);
        p.nt6_allowlist.hotline_domain = 'tongdai111.vn';
        p.app_rules = this.groups.app().map(rule => ({...rule, sha256: rule.sha256.toLowerCase()}));
        p.app_group_rules = this.groups.app_group();
        p.domain_rules = this.groups.domain(); p.category_rules = this.groups.category();
        return p;
    }
}
