import {node, table, pages} from './v1-api.js';
import {OGK_TERMS} from './ogk-terminology.js';

const minutes = seconds => (seconds / 60).toFixed(1);

export const friendlyDuration = seconds => {
    const total = Math.max(0, Math.round(seconds || 0));
    const hrs = Math.floor(total / 3600);
    const mins = Math.floor((total % 3600) / 60);
    if (total === 0) return '0 phút';
    if (total < 60) return `${total} giây`;
    return hrs > 0 ? (mins > 0 ? `${hrs} giờ ${mins} phút` : `${hrs} giờ`) : `${mins} phút`;
};

export function formatMinutesCompact(seconds) {
    const raw = Math.max(0, Number(seconds) || 0);
    if (raw === 0) return '0 phút';
    const mins = Math.round(raw / 60);
    if (mins === 0) return '< 1 phút';
    const hrs = Math.floor(mins / 60);
    const rem = mins % 60;
    if (hrs > 0) return rem > 0 ? `${hrs} giờ ${rem} phút` : `${hrs} giờ`;
    return `${mins} phút`;
}

export function formatDurationHuman(seconds, {showSecondsUnderMinute = false} = {}) {
    const raw = Math.max(0, Number(seconds) || 0);
    if (raw === 0) return '0 phút';
    if (showSecondsUnderMinute && raw < 60) return `${Math.round(raw)} giây`;
    return formatMinutesCompact(raw);
}

export function formatViDate(isoDay) {
    if (!isoDay) return '—';
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(isoDay));
    if (m) return `${m[3]}/${m[2]}/${m[1]}`;
    return String(isoDay);
}

export function reportStartBounds(days, todayIso) {
    const rangeDays = Math.max(1, Math.min(90, Math.round(Number(days) || 7)));
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(todayIso || ''));
    const baseUtc = m
        ? new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])))
        : new Date(Date.UTC(new Date().getUTCFullYear(), new Date().getUTCMonth(), new Date().getUTCDate()));
    const shift = deltaDays => {
        const d = new Date(baseUtc.getTime() + deltaDays * 86400000);
        return d.toISOString().slice(0, 10);
    };
    return {
        min: shift(-89),
        max: shift(-(rangeDays - 1)),
    };
}

export function formatViShortDate(isoDay) {
    if (!isoDay) return '—';
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(isoDay));
    if (m) return `${m[3]}/${m[2]}`;
    return String(isoDay);
}

export function formatViDateTime(value) {
    if (!value) return OGK_TERMS.dataStates.notRecorded;
    try {
        const d = new Date(typeof value === 'number' ? value * 1000 : value);
        if (Number.isNaN(d.getTime())) return OGK_TERMS.dataStates.notRecorded;
        const dd = String(d.getDate()).padStart(2, '0');
        const mm = String(d.getMonth() + 1).padStart(2, '0');
        const yyyy = d.getFullYear();
        const hh = String(d.getHours()).padStart(2, '0');
        const min = String(d.getMinutes()).padStart(2, '0');
        return `${dd}/${mm}/${yyyy}, ${hh}:${min}`;
    } catch {
        return OGK_TERMS.dataStates.notRecorded;
    }
}

const KNOWN_APPS = {
    'chrome.exe': 'Google Chrome',
    'msedge.exe': 'Microsoft Edge',
    'firefox.exe': 'Mozilla Firefox',
    'brave.exe': 'Brave Browser',
    'coccoc.exe': 'Cốc Cốc',
    'winword.exe': 'Microsoft Word',
    'excel.exe': 'Microsoft Excel',
    'powerpnt.exe': 'Microsoft PowerPoint',
    'onenote.exe': 'Microsoft OneNote',
    'notepad.exe': 'Notepad',
    'mspaint.exe': 'Paint',
    'calc.exe': 'Máy tính',
    'calculatorapp.exe': 'Máy tính',
    'scratch.exe': 'Scratch',
    'robloxplayerbeta.exe': 'Roblox',
    'robloxstudio.exe': 'Roblox Studio',
    'minecraft.exe': 'Minecraft',
    'minecraftlauncher.exe': 'Minecraft',
    'discord.exe': 'Discord',
    'zalo.exe': 'Zalo',
    'zoom.exe': 'Zoom',
    'teams.exe': 'Microsoft Teams',
    'ms-teams.exe': 'Microsoft Teams',
    'code.exe': 'Visual Studio Code',
    'steam.exe': 'Steam',
    'vlc.exe': 'VLC Media Player',
    'spotify.exe': 'Spotify',
    'telegram.exe': 'Telegram',
    'putty.exe': 'PuTTY',
    'puttygen.exe': 'PuTTYgen',
    'pageant.exe': 'Pageant',
    'psftp.exe': 'PuTTY SFTP',
    'windowsterminal.exe': 'Windows Terminal',
    'wt.exe': 'Windows Terminal',
    'snippingtool.exe': 'Snipping Tool',
    'screenclippinghost.exe': 'Snipping Tool',
    'photos.exe': 'Microsoft Photos',
    'explorer.exe': 'File Explorer',
    'taskmgr.exe': 'Task Manager',
    'ogk-agent.exe': 'OpenGuard Kids Agent',
    'ogk-server.exe': 'OpenGuard Kids Server',
};

export function friendlyAppName(processName) {
    const raw = String(processName || '').trim();
    if (!raw) return 'Ứng dụng';
    const lower = raw.toLowerCase();
    if (KNOWN_APPS[lower]) return KNOWN_APPS[lower];
    const base = raw
        .replace(/\.exe$/i, '')
        .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
        .replace(/([A-Z]+)([A-Z][a-z])/g, '$1 $2')
        .replace(/[_-]+/g, ' ')
        .replace(/\s+/g, ' ')
        .trim();
    if (!base) return raw;
    return base.charAt(0).toUpperCase() + base.slice(1);
}

export function normalizeFriendlyAppLabel(displayName, processName) {
    const rawDisp = String(displayName || '').trim();
    const procLower = String(processName || '').trim().toLowerCase();
    if (procLower === 'putty.exe' && /^putty\s+suite$/i.test(rawDisp)) return 'PuTTY';
    if (rawDisp) return rawDisp;
    return friendlyAppName(processName);
}

export const SYSTEM_OR_INTERNAL_APPS = new Set([
    'ogk-agent.exe',
    'ogk-server.exe',
    'mmt-agent.exe',
    'explorer.exe',
    'searchhost.exe',
    'shellexperiencehost.exe',
    'startmenuexperiencehost.exe',
    'applicationframehost.exe',
    'lockapp.exe',
    'logonui.exe',
    'systemsettings.exe',
    'textinputhost.exe',
    'taskmgr.exe',
    'dwm.exe',
    'sihost.exe',
    'runtimebroker.exe',
    'backgroundtaskhost.exe',
    'tabtip.exe',
    'tabtip32.exe',
    'iediagcmd.exe',
    'qemu-ga.exe',
    'vdagent.exe',
    'vdservice.exe',
    'spice-webdavd.exe',
    'blnsvr.exe',
]);

export function isSystemOrInternalApp(subject) {
    const raw = String(subject || '').trim().toLowerCase();
    if (!raw) return false;
    return SYSTEM_OR_INTERNAL_APPS.has(raw) || raw.endsWith('desktopextension.exe');
}

export function normalizeReportAppLabel(item) {
    return normalizeFriendlyAppLabel(item?.display_name, item?.subject);
}

export function buildAppDisambiguationInfo(items) {
    const byLabel = new Map();
    for (const item of items || []) {
        const label = normalizeReportAppLabel(item).trim().toLowerCase();
        if (!label) continue;
        if (!byLabel.has(label)) byLabel.set(label, []);
        byLabel.get(label).push(item);
    }
    const map = new Map();
    for (const group of byLabel.values()) {
        if (group.length <= 1) continue;
        let verifiedIndex = 0;
        for (const item of group) {
            if (!item?.sha256) {
                map.set(item, {subtle: 'dữ liệu cũ', tech: 'Bản cũ · chưa xác minh'});
            } else {
                verifiedIndex += 1;
                const shortId = String(item.sha256).slice(0, 8);
                map.set(item, {
                    subtle: group.filter(g => g?.sha256).length > 1 ? `bản #${verifiedIndex}` : '',
                    tech: `Đã xác minh · ID ${shortId}`,
                });
            }
        }
    }
    return map;
}

const CATEGORY_LABELS = OGK_TERMS.categories;

const GROUP_LABELS = OGK_TERMS.appGroups;

const RULE_ACTION_LABELS = OGK_TERMS.ruleActions;

const REQUEST_STATUS = {
    pending: [OGK_TERMS.requests.statuses.pending, 'badge-pending'],
    approved: [OGK_TERMS.requests.statuses.approved, 'badge-approved'],
    denied: [OGK_TERMS.requests.statuses.denied, 'badge-denied'],
    answered: [OGK_TERMS.requests.statuses.answered, 'badge-answered'],
};

const ROLE_LABELS = OGK_TERMS.audit.roles;

export const ACTION_LABELS = OGK_TERMS.audit.actions;

const CMD_NAMES = OGK_TERMS.commands.actions;

const DAY_NAMES = ['Thứ 2', 'Thứ 3', 'Thứ 4', 'Thứ 5', 'Thứ 6', 'Thứ 7', 'Chủ nhật'];

function countAllowedHours(schedule) {
    if (!schedule || schedule.length !== 336) return null;
    let on = 0;
    for (let i = 0; i < 336; i++) if (schedule[i] === '1') on++;
    return on * 0.5;
}

function diffScheduleDays(oldSched, newSched) {
    if (!newSched || newSched.length !== 336) return [];
    if (!oldSched || oldSched.length !== 336) return DAY_NAMES;
    const changed = [];
    for (let d = 0; d < 7; d++) {
        if (oldSched.slice(d * 48, (d + 1) * 48) !== newSched.slice(d * 48, (d + 1) * 48)) {
            changed.push(DAY_NAMES[d]);
        }
    }
    return changed;
}

function formatRuleEffect(rule) {
    if (!rule) return 'Không có';
    const act = RULE_ACTION_LABELS[rule.action] || rule.action;
    if (rule.action === 'allow' && rule.daily_limit_seconds != null) {
        return `${act} (${formatMinutesCompact(rule.daily_limit_seconds)}/ngày)`;
    }
    return act;
}

function diffPolicyRuleLists(oldList, newList, {keyFn, labelFn, kindNoun}) {
    const oldMap = new Map();
    for (const r of oldList || []) {
        const k = keyFn(r);
        if (k) oldMap.set(k, r);
    }
    const newMap = new Map();
    for (const r of newList || []) {
        const k = keyFn(r);
        if (k) newMap.set(k, r);
    }
    const changes = [];
    const headlines = [];
    for (const [k, next] of newMap.entries()) {
        const prev = oldMap.get(k);
        const target = labelFn(next);
        if (!prev) {
            const act = RULE_ACTION_LABELS[next.action] || next.action;
            const limitNote = next.action === 'allow' && next.daily_limit_seconds != null
                ? ` (${formatMinutesCompact(next.daily_limit_seconds)}/ngày)`
                : '';
            headlines.push(`${act} ${kindNoun} ${target}${limitNote}`);
            changes.push({label: `${kindNoun.charAt(0).toUpperCase() + kindNoun.slice(1)} ${target}`, before: null, after: formatRuleEffect(next)});
        } else if (
            prev.action !== next.action
            || (prev.daily_limit_seconds ?? null) !== (next.daily_limit_seconds ?? null)
            || (prev.group ?? null) !== (next.group ?? null)
            || (prev.category ?? null) !== (next.category ?? null)
        ) {
            const beforeStr = formatRuleEffect(prev);
            const afterStr = formatRuleEffect(next);
            if (beforeStr !== afterStr) {
                headlines.push(`${RULE_ACTION_LABELS[next.action] || next.action} ${kindNoun} ${target}`);
                changes.push({label: `${kindNoun.charAt(0).toUpperCase() + kindNoun.slice(1)} ${target}`, before: beforeStr, after: afterStr});
            } else if ((prev.group ?? null) !== (next.group ?? null)) {
                const oldG = prev.group ? (GROUP_LABELS[prev.group] || prev.group) : 'Không phân nhóm';
                const newG = next.group ? (GROUP_LABELS[next.group] || next.group) : 'Không phân nhóm';
                headlines.push(`Đổi nhóm ${kindNoun} ${target}`);
                changes.push({label: `Nhóm của ${target}`, before: oldG, after: newG});
            } else if ((prev.category ?? null) !== (next.category ?? null)) {
                const oldC = CATEGORY_LABELS[prev.category] || prev.category || '—';
                const newC = CATEGORY_LABELS[next.category] || next.category || '—';
                headlines.push(`Đổi nhóm nội dung ${target}`);
                changes.push({label: `Nhóm nội dung ${target}`, before: oldC, after: newC});
            }
        }
    }
    for (const [k, prev] of oldMap.entries()) {
        if (!newMap.has(k)) {
            const target = labelFn(prev);
            headlines.push(`Xóa quy tắc ${kindNoun} ${target}`);
            changes.push({label: `${kindNoun.charAt(0).toUpperCase() + kindNoun.slice(1)} ${target}`, before: formatRuleEffect(prev), after: 'Đã xóa quy tắc'});
        }
    }
    return {changes, headlines};
}

/**
 * Produce a clean, human-readable structured breakdown of an audit log record.
 * Never exposes secrets, PIN values, or null-filled raw JSON snapshots.
 */
export function describeAuditEntry(row, {deviceLabelFn = null} = {}) {
    const action = row?.action || '';
    const before = row?.before || null;
    const after = row?.after || null;
    let title = ACTION_LABELS[action] || action;
    const items = [];
    const headlines = [];
    let summary = '';
    let selfEvident = false;
    const version = after?.policy?.policy_version ?? null;
    const prevVersion = before?.policy?.policy_version ?? null;

    if (action === 'policy_changed') {
        const oldPol = before?.policy || null;
        const newPol = after?.policy || null;
        if (newPol) {
            const newWd = Math.round((newPol.daily_quotas?.weekday_seconds || 0) / 60);
            const newWe = Math.round((newPol.daily_quotas?.weekend_seconds || 0) / 60);
            if (!oldPol) {
                title = 'Áp dụng bộ quy tắc ban đầu';
                summary = `Ngày thường ${formatMinutesCompact(newWd * 60)} · Cuối tuần ${formatMinutesCompact(newWe * 60)}`;
                items.push(
                    {label: 'Giới hạn ngày thường (T2–T6)', before: 'Chưa áp dụng', after: `${newWd} phút/ngày`},
                    {label: 'Giới hạn cuối tuần (T7–CN)', before: 'Chưa áp dụng', after: `${newWe} phút/ngày`},
                );
                const hrs = countAllowedHours(newPol.weekly_schedule);
                if (hrs != null) {
                    items.push({label: 'Lịch sử dụng hàng tuần', before: 'Chưa áp dụng', after: `${hrs} giờ mở/tuần`});
                }
            } else {
                const oldWd = Math.round((oldPol.daily_quotas?.weekday_seconds || 0) / 60);
                const oldWe = Math.round((oldPol.daily_quotas?.weekend_seconds || 0) / 60);
                if (oldWd !== newWd) {
                    headlines.push(`Đổi giới hạn ngày thường: ${oldWd} phút → ${newWd} phút`);
                    items.push({label: 'Giới hạn ngày thường', before: `${oldWd} phút`, after: `${newWd} phút`});
                }
                if (oldWe !== newWe) {
                    headlines.push(`Đổi giới hạn cuối tuần: ${oldWe} phút → ${newWe} phút`);
                    items.push({label: 'Giới hạn cuối tuần', before: `${oldWe} phút`, after: `${newWe} phút`});
                }
                const changedDays = diffScheduleDays(oldPol.weekly_schedule, newPol.weekly_schedule);
                if (changedDays.length) {
                    const oldHrs = countAllowedHours(oldPol.weekly_schedule);
                    const newHrs = countAllowedHours(newPol.weekly_schedule);
                    const daysLabel = changedDays.length === 7
                        ? 'cả tuần'
                        : (changedDays.length === 5 && changedDays[0] === 'Thứ 2' && changedDays[4] === 'Thứ 6'
                            ? 'Thứ 2 – Thứ 6'
                            : changedDays.join(', '));
                    headlines.push(`Cập nhật lịch sử dụng (${daysLabel})`);
                    items.push({
                        label: `Lịch sử dụng (${daysLabel})`,
                        before: oldHrs != null ? `${oldHrs} giờ/tuần` : '—',
                        after: newHrs != null ? `${newHrs} giờ/tuần` : '—',
                    });
                }
                if (JSON.stringify(oldPol.app_rules || []) !== JSON.stringify(newPol.app_rules || [])) {
                    const appDiff = diffPolicyRuleLists(oldPol.app_rules, newPol.app_rules, {
                        keyFn: r => String(r?.sha256 || r?.process_name || '').toLowerCase(),
                        labelFn: r => friendlyAppName(r?.process_name),
                        kindNoun: 'ứng dụng',
                    });
                    if (appDiff.changes.length) {
                        headlines.push(...appDiff.headlines);
                        items.push(...appDiff.changes);
                    } else {
                        const oldApps = (oldPol.app_rules || []).length;
                        const newApps = (newPol.app_rules || []).length;
                        headlines.push('Cập nhật quy tắc ứng dụng');
                        if (oldApps !== newApps) {
                            items.push({label: 'Quy tắc ứng dụng', before: `${oldApps} quy tắc`, after: `${newApps} quy tắc`});
                        }
                    }
                }
                if (JSON.stringify(oldPol.app_group_rules || []) !== JSON.stringify(newPol.app_group_rules || [])) {
                    const fmtGroups = list => (list || []).length
                        ? list.map(g => `${GROUP_LABELS[g.group] || g.group}: ${g.daily_limit_seconds == null ? 'Không giới hạn' : `${Math.round(g.daily_limit_seconds / 60)} phút`}`).join(', ')
                        : 'Không có';
                    headlines.push('Cập nhật giới hạn nhóm ứng dụng');
                    items.push({
                        label: 'Giới hạn nhóm ứng dụng',
                        before: fmtGroups(oldPol.app_group_rules),
                        after: fmtGroups(newPol.app_group_rules),
                    });
                }
                if (JSON.stringify(oldPol.domain_rules || []) !== JSON.stringify(newPol.domain_rules || [])) {
                    const domDiff = diffPolicyRuleLists(oldPol.domain_rules, newPol.domain_rules, {
                        keyFn: r => String(r?.domain || '').toLowerCase(),
                        labelFn: r => String(r?.domain || ''),
                        kindNoun: 'trang web',
                    });
                    if (domDiff.changes.length) {
                        headlines.push(...domDiff.headlines);
                        items.push(...domDiff.changes);
                    } else {
                        const oldDoms = (oldPol.domain_rules || []).length;
                        const newDoms = (newPol.domain_rules || []).length;
                        headlines.push('Cập nhật quy tắc trang web');
                        if (oldDoms !== newDoms) {
                            items.push({label: 'Quy tắc trang web', before: `${oldDoms} trang web`, after: `${newDoms} trang web`});
                        }
                    }
                }
                const oldCats = Object.fromEntries((oldPol.category_rules || []).map(c => [c.category, c]));
                for (const c of (newPol.category_rules || [])) {
                    const prev = oldCats[c.category];
                    if (!prev || prev.action !== c.action || prev.daily_limit_seconds !== c.daily_limit_seconds) {
                        const catLabel = CATEGORY_LABELS[c.category] || c.category;
                        headlines.push(`Cập nhật nhóm ${catLabel}: ${formatRuleEffect(c)}`);
                        items.push({
                            label: `Nhóm nội dung ${catLabel}`,
                            before: prev ? formatRuleEffect(prev) : 'Mặc định',
                            after: formatRuleEffect(c),
                        });
                    }
                }
                const oldSchools = (oldPol.nt6_allowlist?.school_portals || []).join(', ');
                const newSchools = (newPol.nt6_allowlist?.school_portals || []).join(', ');
                if (oldSchools !== newSchools) {
                    headlines.push('Cập nhật cổng trường học');
                    items.push({label: 'Cổng trường học luôn mở', before: oldSchools || 'Không có', after: newSchools || 'Không có'});
                }
                if (headlines.length === 1) {
                    title = headlines[0];
                    summary = '';
                    selfEvident = items.length === 1;
                } else if (headlines.length > 1) {
                    title = headlines.slice(0, 2).join(' · ') + (headlines.length > 2 ? ` (+${headlines.length - 2})` : '');
                    summary = '';
                } else {
                    title = 'Áp dụng lại bộ quy tắc';
                    summary = `Ngày thường ${formatMinutesCompact(newWd * 60)} · Cuối tuần ${formatMinutesCompact(newWe * 60)}`;
                }
            }
        } else {
            summary = 'Không lưu chi tiết trước/sau cho bản ghi cũ này.';
        }
    } else if (action === 'override_granted') {
        if (after?.grant_seconds) {
            const mins = Math.round(after.grant_seconds / 60);
            title = `Tặng thêm +${mins} phút hôm nay`;
            summary = '';
            selfEvident = true;
        } else if (after?.schedule_expires_at) {
            const until = formatViDateTime(after.schedule_expires_at);
            title = `Cho phép dùng ngoài lịch đến ${until}`;
            summary = '';
            selfEvident = true;
        }
    } else if (action === 'command_issued') {
        const cmdName = CMD_NAMES[after?.command_action] || after?.command_action || 'Lệnh điều khiển';
        title = `Gửi lệnh: ${cmdName}`;
        summary = '';
        selfEvident = true;
    } else if (action === 'request_reviewed') {
        const nextStatusKey = after?.request_status || '';
        const cmdKey = after?.command_action || '';
        if (nextStatusKey === 'denied' || cmdKey === 'deny') {
            title = 'Đã từ chối yêu cầu';
        } else if (nextStatusKey === 'answered' || cmdKey === 'reply') {
            title = 'Đã phản hồi yêu cầu';
        } else if (nextStatusKey === 'approved') {
            const cmdLabel = cmdKey ? (CMD_NAMES[cmdKey] || '') : '';
            title = cmdLabel ? `Đã duyệt yêu cầu · ${cmdLabel}` : 'Đã duyệt yêu cầu';
        } else {
            const nextSt = REQUEST_STATUS[nextStatusKey]?.[0] || 'Đã xử lý';
            title = `Phản hồi yêu cầu (${nextSt})`;
        }
        summary = '';
        selfEvident = true;
    } else if (action === 'credentials_reset') {
        const targetDev = deviceLabelFn && after?.device_id ? deviceLabelFn(after.device_id) : '';
        title = targetDev ? `Cập nhật mã PIN Góc của con (${targetDev})` : 'Cập nhật mã PIN Góc của con';
        summary = 'Đã thu hồi các phiên Góc của con cũ.';
    } else if (action === 'device_enrolled') {
        title = 'Kết nối thiết bị mới';
        summary = '';
    } else if (action === 'device_revoked') {
        title = 'Gỡ kết nối & thu hồi thiết bị';
        summary = '';
    } else if (action === 'pairing_created') {
        title = 'Tạo mã kết nối thiết bị';
        summary = '';
    } else if (action === 'child_created') {
        title = 'Tạo hồ sơ của con';
        summary = '';
    } else if (action === 'data_deleted') {
        title = 'Xóa dữ liệu hồ sơ của con';
        summary = 'Đã xóa dữ liệu trên máy chủ và gửi lệnh xóa cục bộ tới máy con.';
    } else {
        summary = '';
    }

    return {
        title,
        summary: summary || title,
        items,
        selfEvident,
        version,
        prevVersion,
        actorLabel: ROLE_LABELS[row?.actor?.role] || row?.actor?.role || 'Hệ thống',
        sourceIp: row?.source_ip || '—',
        deviceId: after?.device_id || before?.device_id || after?.policy?.device_id || null,
        timeLabel: formatViDateTime(row?.ts),
    };
}

export function summarizeAuditChange(row) {
    const info = describeAuditEntry(row);
    if (row?.action === 'policy_changed' && row?.after?.policy) {
        const oldPol = row.before?.policy;
        const newPol = row.after.policy;
        const ver = oldPol ? `v${oldPol.policy_version} → v${newPol.policy_version}` : `v${newPol.policy_version}`;
        const wd = Math.round((newPol.daily_quotas?.weekday_seconds || 0) / 60);
        const we = Math.round((newPol.daily_quotas?.weekend_seconds || 0) / 60);
        return `Quy tắc ${ver}: Ngày thường ${wd} phút, Cuối tuần ${we} phút`;
    }
    return info.summary || info.title;
}

/**
 * Clean, responsive inline SVG vertical bar chart with Y-axis, horizontal gridlines,
 * measurement units, honest zero rendering, and interactive tooltips.
 */
function createSvgEl(tag, attrs = {}) {
    const el = typeof document.createElementNS === 'function'
        ? document.createElementNS('http://www.w3.org/2000/svg', tag)
        : document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    return el;
}

function niceAxisMax(rawMax) {
    if (rawMax <= 0) return 10;
    const exp = Math.pow(10, Math.floor(Math.log10(rawMax)));
    const frac = rawMax / exp;
    let nice = 1;
    if (frac <= 1) nice = 1;
    else if (frac <= 1.5) nice = 1.5;
    else if (frac <= 2) nice = 2;
    else if (frac <= 3) nice = 3;
    else if (frac <= 5) nice = 5;
    else nice = 10;
    return Math.ceil(nice * exp);
}

export function buildSvgBarChart(rows, {
    valueFn,
    labelFn,
    tooltipFn,
    missingFn = null,
    tone = 'primary',
    unit = 'phút',
    ariaLabel = 'Biểu đồ',
    height = 200,
    viewWidth = 560,
} = {}) {
    const wrap = node('div', undefined, {class: 'svg-chart-wrap'});
    const list = Array.isArray(rows) ? rows : [];
    const values = list.map(r => Math.max(0, Number(valueFn(r)) || 0));
    const maxData = Math.max(0, ...values);
    const yMax = maxData > 0 ? niceAxisMax(maxData) : (unit === 'phút' ? 60 : 4);
    const ticks = [0, Math.round(yMax / 2), yMax];

    const vw = Math.max(420, Number(viewWidth) || 560);
    const vh = height;
    const padLeft = 42;
    const padRight = 14;
    const padTop = 34;
    const padBottom = 28;
    const plotW = vw - padLeft - padRight;
    const plotH = vh - padTop - padBottom;

    const svg = createSvgEl('svg', {
        viewBox: `0 0 ${vw} ${vh}`,
        class: 'svg-bar-chart',
        role: 'img',
        'aria-label': ariaLabel,
    });

    // Unit caption at top-left
    const unitText = createSvgEl('text', {x: padLeft - 6, y: 14, 'text-anchor': 'end', class: 'svg-chart-unit'});
    unitText.textContent = unit;
    svg.append(unitText);

    // Horizontal grid lines & Y-axis ticks
    for (const t of ticks) {
        const y = padTop + plotH - (t / yMax) * plotH;
        svg.append(createSvgEl('line', {
            x1: padLeft, y1: y.toFixed(1), x2: vw - padRight, y2: y.toFixed(1),
            class: t === 0 ? 'svg-chart-baseline' : 'svg-chart-grid',
        }));
        const lbl = createSvgEl('text', {
            x: padLeft - 8, y: (y + 3.5).toFixed(1), 'text-anchor': 'end', class: 'svg-chart-ylabel',
        });
        lbl.textContent = String(t);
        svg.append(lbl);
    }

    const tooltip = node('div', '', {class: 'svg-chart-tooltip', hidden: ''});
    const fillClass = tone === 'danger' ? 'svg-bar-rect tone-danger' : (tone === 'amber' ? 'svg-bar-rect tone-amber' : 'svg-bar-rect');
    const step = list.length > 0 ? plotW / list.length : plotW;
    const barW = Math.min(34, Math.max(10, step * 0.48));

    list.forEach((row, idx) => {
        const val = values[idx];
        const isMissing = missingFn ? Boolean(missingFn(row)) : (row?.has_telemetry === false && val === 0);
        const cx = padLeft + step * idx + step / 2;
        const barH = val > 0 ? Math.max(3, (val / yMax) * plotH) : 0;
        const x = cx - barW / 2;
        const y = padTop + plotH - barH;
        const tipText = tooltipFn ? tooltipFn(row, val) : `${labelFn(row)}: ${isMissing ? 'Chưa có dữ liệu' : `${val} ${unit}`}`;

        const g = createSvgEl('g', {class: 'svg-bar-group', tabindex: '0', 'aria-label': tipText});
        g.append(createSvgEl('rect', {
            x: (padLeft + step * idx).toFixed(1),
            y: padTop,
            width: step.toFixed(1),
            height: plotH,
            class: 'svg-bar-hit',
        }));
        if (barH > 0) {
            const rect = createSvgEl('rect', {
                x: x.toFixed(1), y: y.toFixed(1), width: barW.toFixed(1), height: barH.toFixed(1),
                rx: 4, ry: 4, class: fillClass,
            });
            g.append(rect);
            if (list.length <= 10) {
                const vTxt = createSvgEl('text', {
                    x: cx.toFixed(1), y: Math.max(16, y - 6).toFixed(1),
                    'text-anchor': 'middle', class: 'svg-chart-val',
                });
                vTxt.textContent = String(val);
                g.append(vTxt);
            }
        } else if (isMissing) {
            // Visually distinguish missing telemetry from a genuine measured value of 0
            const dash = createSvgEl('line', {
                x1: (cx - 6).toFixed(1), y1: (padTop + plotH - 4).toFixed(1),
                x2: (cx + 6).toFixed(1), y2: (padTop + plotH - 4).toFixed(1),
                class: 'svg-chart-missing-mark',
            });
            g.append(dash);
        } else if (list.length <= 10) {
            const zeroDot = createSvgEl('circle', {
                cx: cx.toFixed(1), cy: (padTop + plotH - 2.5).toFixed(1), r: '2.2',
                class: 'svg-chart-zero-dot',
            });
            g.append(zeroDot);
        }
        const titleEl = createSvgEl('title');
        titleEl.textContent = tipText;
        g.append(titleEl);

        const showTip = () => {
            tooltip.textContent = tipText;
            tooltip.hidden = false;
            const leftPct = Math.min(82, Math.max(18, (cx / vw) * 100));
            tooltip.style.left = `${leftPct}%`;
        };
        const hideTip = () => { tooltip.hidden = true; };
        if (typeof g.addEventListener === 'function') {
            g.addEventListener('mouseenter', showTip);
            g.addEventListener('mouseleave', hideTip);
            g.addEventListener('focus', showTip);
            g.addEventListener('blur', hideTip);
        }
        svg.append(g);

        const showLabel = list.length <= 10 || idx === 0 || idx === list.length - 1 || idx % 2 === 0;
        if (showLabel) {
            const xLbl = createSvgEl('text', {
                x: cx.toFixed(1), y: (vh - 8).toFixed(1), 'text-anchor': 'middle', class: 'svg-chart-xlabel',
            });
            xLbl.textContent = labelFn(row);
            svg.append(xLbl);
        }
    });

    wrap.append(svg, tooltip);
    return wrap;
}

function svgIcon(kind) {
    if (typeof document.createElementNS !== 'function') return null;
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('width', '26');
    svg.setAttribute('height', '26');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('class', 'summary-icon');
    const path = document.createElementNS(ns, 'path');
    path.setAttribute('fill', 'none');
    path.setAttribute('stroke', 'currentColor');
    path.setAttribute('stroke-width', '2');
    path.setAttribute('stroke-linecap', 'round');
    path.setAttribute('stroke-linejoin', 'round');
    if (kind === 'clock') {
        path.setAttribute('d', 'M12 6v6l4 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z');
    } else if (kind === 'shield') {
        path.setAttribute('d', 'M12 3l7 4v5c0 5-3.5 8-7 9-3.5-1-7-4-7-9V7l7-4z');
    } else {
        path.setAttribute('d', 'M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z');
    }
    svg.appendChild(path);
    return svg;
}

function summaryCard(kind, title, value, detail) {
    const card = node('article', undefined, {class: 'summary-card'});
    const icon = svgIcon(kind);
    if (icon) card.append(icon);
    const body = node('div');
    body.append(node('h3', title), node('p', value, {class: 'summary-value'}), node('p', detail, {class: 'muted'}));
    card.append(body);
    return card;
}

export function transparencySignature({report, audit, requests}) {
    const daily = (report?.daily || []).map(row => `${row.day}:${row.overall_seconds}:${row.app_seconds}:${row.domain_seconds}:${row.blocked_apps}:${row.blocked_domains}:${row.has_telemetry ? 1 : 0}`).join(',');
    const reqs = (requests || []).map(row => `${row.request_id}:${row.status}:${row.decided_at || ''}`).join(',');
    const audits = (audit || []).length;
    const q = report?.today_quota;
    const quotaKey = q ? `${q.effective_limit_seconds}:${q.used_seconds}:${q.grant_seconds}:${q.policy_version}:${q.has_telemetry ? 1 : 0}` : '';
    return `${report?.timezone || ''}|${report?.has_telemetry ? 1 : 0}|${report?.blocked_attempts || 0}|${quotaKey}|${daily}|${reqs}|${audits}`;
}

export async function loadTransparency(api, childId, container, days = 7) {
    const path = `children/${encodeURIComponent(childId)}`;
    const [report, audit, requests] = await Promise.all([
        api.call(`${path}/reports?days=${days}`), pages(api, `${path}/audit`), pages(api, `${path}/requests`)
    ]);
    container.replaceChildren();
    const latestDay = report.daily && report.daily.length ? report.daily[report.daily.length - 1] : null;
    const todaySeconds = report.today_quota ? report.today_quota.used_seconds : (latestDay ? latestDay.overall_seconds : 0);
    const pendingCount = requests.filter(row => row.status === 'pending').length;

    const cards = node('div', undefined, {class: 'summary-cards'});
    cards.append(
        summaryCard('clock', 'Hôm nay', friendlyDuration(todaySeconds), latestDay ? `Ngày ${formatViDate(latestDay.day)}` : report.timezone),
        summaryCard('shield', 'Lần bị chặn', String(report.blocked_attempts), report.timezone),
        summaryCard('chat', 'Yêu cầu', `${requests.length}`, `${pendingCount} đang chờ`)
    );

    container.append(
        node('h2', 'Hôm nay và tuần này'),
        cards
    );

    const charts = node('div', undefined, {class: 'charts'});
    for (const [key, label] of [['daily', 'Biểu đồ theo ngày (phút)'], ['weekly', 'Biểu đồ theo tuần (phút)']]) {
        const section = node('section');
        section.append(node('h3', label));
        const max = Math.max(1, ...report[key].map(row => row.overall_seconds));
        report[key].forEach(row => {
            const line = node('div', undefined, {class: 'bar-row'});
            const bar = node('meter', undefined, {min: '0', max: String(max), value: String(row.overall_seconds)});
            const dayText = formatViDate(row.day || row.week_start);
            bar.setAttribute('aria-label', `${dayText}: ${minutes(row.overall_seconds)} phút`);
            line.append(node('span', dayText), bar, node('span', `${minutes(row.overall_seconds)} phút`));
            section.append(line);
        });
        charts.append(section);
    }
    container.append(charts);

    container.append(
        node('h3', 'Chi tiết theo ngày'),
        table(
            ['Ngày', 'Tổng (phút)', 'Ứng dụng (phút)', 'Trang web (phút)', 'Chặn ứng dụng', 'Chặn trang web'],
            report.daily.map(row => [formatViDate(row.day), minutes(row.overall_seconds), minutes(row.app_seconds), minutes(row.domain_seconds), String(row.blocked_apps), String(row.blocked_web_navigations ?? row.blocked_domains ?? 0)])
        )
    );

    for (const [key, label, emptyMsg] of [
        ['top_apps', 'Top 10 ứng dụng', 'Chưa có dữ liệu sử dụng ứng dụng trong khoảng thời gian này.'],
        ['top_domains', 'Top 10 trang web', 'Chưa có dữ liệu truy cập trang web trong khoảng thời gian này.'],
    ]) {
        container.append(node('h3', label));
        if (report[key] && report[key].length) {
            container.append(table(['Tên', 'Thời lượng (phút)'], report[key].map(row => [row.subject, minutes(row.duration_sec)])));
        } else {
            container.append(node('p', emptyMsg, {class: 'empty-state'}));
        }
    }

    container.append(node('h3', 'Nhóm nội dung trang web'));
    const catEntries = Object.entries(report.category_seconds || {});
    if (catEntries.length) {
        container.append(table(['Nhóm', 'Thời lượng (phút)'], catEntries.map(([key, value]) => [CATEGORY_LABELS[key] || key, minutes(value)])));
    } else {
        container.append(node('p', 'Chưa có dữ liệu phân loại trang web trong khoảng thời gian này.', {class: 'empty-state'}));
    }

    container.append(node('h3', 'Yêu cầu của con và phản hồi của phụ huynh'));
    if (requests.length) {
        container.append(table(
            ['Thời gian gửi', 'Nội dung yêu cầu', 'Trạng thái', 'Phản hồi của phụ huynh', 'Thời điểm trả lời'],
            requests.map(row => {
                const [statusLabel, badgeCls] = REQUEST_STATUS[row.status] || [row.status, 'badge-neutral'];
                return [
                    formatViDateTime(row.created_at),
                    row.reason,
                    node('span', statusLabel, {class: `badge ${badgeCls}`}),
                    row.feedback || 'Đang chờ phụ huynh phản hồi',
                    formatViDateTime(row.decided_at),
                ];
            })
        ));
    } else {
        container.append(node('p', 'Chưa có yêu cầu nào được gửi.', {class: 'empty-state'}));
    }

    container.append(node('h3', 'Lịch sử thay đổi quy tắc'));
    if (audit.length) {
        const recentAudit = [...audit].reverse();
        container.append(table(
            ['Thời điểm', 'Người thực hiện', 'Thao tác', 'Nội dung thay đổi'],
            recentAudit.map(row => {
                const actorRole = ROLE_LABELS[row.actor?.role] || row.actor?.role || 'Hệ thống';
                const actionLabel = ACTION_LABELS[row.action] || row.action;
                const summary = summarizeAuditChange(row);
                return [formatViDateTime(row.ts), actorRole, actionLabel, summary];
            })
        ));
    } else {
        container.append(node('p', 'Chưa có thay đổi quy tắc nào được ghi nhận.', {class: 'empty-state'}));
    }
    return {report, audit, requests};
}
