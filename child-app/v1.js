import {API, node} from '/assets/v1-api.js';
import {loadTransparency, transparencySignature} from '/assets/v1-reports.js';
import {submitChildRequest} from './request-submit.js';
import {connectExtensionBridge} from './extension-connect.js';

const api = new API(), statusText = document.querySelector('#status');
const loginForm = document.querySelector('#login');
const loginSubmit = loginForm.querySelector('button[type="submit"], button:not([type="button"])');
const scriptWarning = document.querySelector('#script-warning');
const headerActions = document.querySelector('#child-header-actions');
const heroCards = document.querySelector('#child-hero-cards');
const requestForm = document.querySelector('#request');
const reasonInput = requestForm.elements.reason;
const requestSubmit = requestForm.querySelector('button[type="submit"], button:not([type="button"])');
const requestFeedback = document.querySelector('#request-feedback');
const reauthButton = document.querySelector('#reauth');
let child, generation = 0, polling = false, lastTransparencySig = '';

const setStatus = (text, state = 'info') => {
    statusText.textContent = text;
    statusText.setAttribute('data-state', state);
};
const run = async action => { try { await action(); } catch (error) { setStatus(error.message, 'error'); } };

const fmtMins = seconds => {
    const total = Math.max(0, Math.round(seconds || 0));
    const hrs = Math.floor(total / 3600);
    const mins = Math.floor((total % 3600) / 60);
    return hrs > 0 ? `${hrs} giờ ${mins} phút` : `${Math.round(total / 60)} phút`;
};

function describeNextBreak(weeklySchedule, tzName) {
    if (!weeklySchedule || weeklySchedule.length !== 336) return {title: 'Chưa có lịch', detail: 'Bố mẹ chưa thiết lập khung giờ tuần.'};
    try {
        const parts = new Intl.DateTimeFormat('en-US', {
            timeZone: tzName || 'Asia/Ho_Chi_Minh',
            weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
        }).formatToParts(new Date());
        const wdMap = {Mon: 0, Tue: 1, Wed: 2, Thu: 3, Fri: 4, Sat: 5, Sun: 6};
        const day = wdMap[parts.find(p => p.type === 'weekday')?.value] ?? 0;
        const hour = Number(parts.find(p => p.type === 'hour')?.value ?? 0);
        const minute = Number(parts.find(p => p.type === 'minute')?.value ?? 0);
        const currentSlot = day * 48 + hour * 2 + (minute >= 30 ? 1 : 0);
        const fmtSlot = slot => {
            const hh = slot % 48;
            return `${String(Math.floor(hh / 2)).padStart(2, '0')}:${hh % 2 ? '30' : '00'}`;
        };
        if (weeklySchedule[currentSlot] === '0') {
            for (let offset = 1; offset <= 48; offset++) {
                const idx = (currentSlot + offset) % 336;
                if (weeklySchedule[idx] === '1') {
                    return {title: 'Đang trong giờ nghỉ', detail: `Khung giờ được phép tiếp theo bắt đầu lúc ${fmtSlot(idx)}.`};
                }
            }
            return {title: 'Đang trong giờ nghỉ', detail: 'Máy đang tạm khóa theo lịch tuần của bố mẹ.'};
        }
        for (let offset = 1; offset <= 48; offset++) {
            const idx = (currentSlot + offset) % 336;
            if (weeklySchedule[idx] === '0') {
                const sameDay = Math.floor(idx / 48) === day;
                return {
                    title: `Nghỉ lúc ${fmtSlot(idx)}${sameDay ? ' hôm nay' : ' ngày mai'}`,
                    detail: 'Hệ thống sẽ nhắc trước 1 phút để em kịp lưu bài.',
                };
            }
        }
        return {title: 'Không có giờ nghỉ sắp tới', detail: 'Khung giờ hôm nay đang mở trong tổng hạn mức ngày.'};
    } catch {
        return {title: 'Theo lịch gia đình', detail: `Múi giờ ${tzName || 'Asia/Ho_Chi_Minh'}`};
    }
}

function renderChildHero(report) {
    if (!heroCards) return;
    heroCards.replaceChildren();
    const q = report?.today_quota;
    if (!q) {
        const latestDay = report?.daily?.length ? report.daily[report.daily.length - 1] : null;
        const card = node('article', undefined, {class: 'summary-card highlight'});
        const body = node('div');
        body.append(
            node('h3', 'Thời gian em đã dùng hôm nay'),
            node('p', fmtMins(latestDay ? latestDay.overall_seconds : 0), {class: 'summary-value'}),
            node('p', 'Bố mẹ chưa đặt hạn mức chi tiết cho thiết bị này.', {class: 'muted'})
        );
        card.append(body);
        heroCards.append(card);
        return;
    }

    const pct = q.effective_limit_seconds > 0
        ? Math.min(100, Math.round((q.used_seconds / q.effective_limit_seconds) * 100))
        : 100;
    const level = pct >= 90 ? 'high' : (pct >= 75 ? 'warn' : 'ok');

    const remCard = node('article', undefined, {class: 'summary-card highlight'});
    const remBody = node('div');
    const grantNote = q.grant_seconds > 0
        ? `Đã gồm +${Math.round(q.grant_seconds / 60)} phút bố mẹ tặng thêm hôm nay!`
        : 'Cảnh báo tự động trước 10, 5 và 1 phút để em lưu bài.';
    remBody.append(
        node('h3', 'Thời gian còn lại hôm nay'),
        node('p', fmtMins(q.remaining_seconds), {class: 'summary-value'}),
        node('p', grantNote, {class: 'muted'})
    );
    const barWrap = node('div', undefined, {class: 'quota-bar-wrap'});
    const bar = node('div', undefined, {class: 'quota-bar', role: 'progressbar', 'aria-valuenow': String(pct), 'aria-valuemin': '0', 'aria-valuemax': '100'});
    const fill = node('div', undefined, {class: 'quota-bar-fill', 'data-level': level});
    fill.style.width = `${pct}%`;
    bar.append(fill);
    barWrap.append(bar);
    remBody.append(barWrap);
    remCard.append(remBody);

    const usedCard = node('article', undefined, {class: 'summary-card'});
    const usedBody = node('div');
    usedBody.append(
        node('h3', 'Hôm nay em đã dùng'),
        node('p', fmtMins(q.used_seconds), {class: 'summary-value'}),
        node('p', `Trên tổng hạn mức ${fmtMins(q.effective_limit_seconds)} (${pct}%)`, {class: 'muted'})
    );
    usedCard.append(usedBody);

    const brk = describeNextBreak(q.weekly_schedule, report.timezone);
    const brkCard = node('article', undefined, {class: 'summary-card'});
    const brkBody = node('div');
    brkBody.append(
        node('h3', 'Lịch nghỉ sắp tới'),
        node('p', brk.title, {class: 'summary-value'}),
        node('p', brk.detail, {class: 'muted'})
    );
    brkCard.append(brkBody);

    heroCards.append(remCard, usedCard, brkCard);
}

function captureLaunchParams() {
    const params = new URLSearchParams(location.search);
    const devId = (params.get('device_id') || '').trim();
    if (/^[0-9a-fA-F-]{36}$/.test(devId)) {
        loginForm.elements.device_id.value = devId;
    }
    const kind = params.get('web_request');
    const host = (params.get('host') || '').trim().toLowerCase().replace(/\.$/, '');
    if (kind || host) {
        const validHost = /^[a-z0-9.-]{1,253}$/.test(host) ? host : '';
        const prefix = kind === 'expired' || kind === 'daily' ? 'Xin thêm giờ' : 'Con nghĩ trang này bị chặn nhầm';
        const prefill = validHost ? `${prefix}: ${validHost} — ` : `${prefix}: `;
        try { sessionStorage.setItem('mmt_pending_appeal', prefill); } catch {}
    }
    if (devId && typeof history !== 'undefined' && typeof history.replaceState === 'function') {
        try { history.replaceState(null, '', location.pathname); } catch {}
    }
}

function applyPendingAppeal() {
    let saved = '';
    try { saved = sessionStorage.getItem('mmt_pending_appeal') || ''; } catch {}
    if (saved) {
        if (!reasonInput.value.trim()) reasonInput.value = saved;
        try { sessionStorage.removeItem('mmt_pending_appeal'); } catch {}
    }
}

captureLaunchParams();

async function refresh({background = false} = {}) {
    if (!child) return;
    const seq = ++generation, holder = node('div');
    const result = await loadTransparency(api, child.id, holder, Number(document.querySelector('#range').value));
    if (seq !== generation || !child) return;
    renderChildHero(result.report);
    const sig = transparencySignature(result);
    if (!background || sig !== lastTransparencySig) {
        lastTransparencySig = sig;
        document.querySelector('#reports').replaceChildren(...holder.childNodes);
    }
}

loginForm.onsubmit = event => {
    event.preventDefault();
    run(async () => {
        const form = event.target;
        setStatus('Đang đăng nhập…', 'info');
        await api.login('auth/child-login', Object.fromEntries(new FormData(form)));
        form.elements.pin.value = '';
        [child] = await api.call('children');
        document.querySelector('#workspace').hidden = false;
        if (headerActions) headerActions.hidden = false;
        form.hidden = true;
        if (requestFeedback) { requestFeedback.textContent = ''; requestFeedback.setAttribute('data-state', 'info'); }
        if (reauthButton) reauthButton.hidden = true;
        applyPendingAppeal();
        await refresh();
        setStatus(`Xin chào ${child.name}! Dưới đây là thời gian sử dụng, yêu cầu và nhật ký quy tắc của em.`, 'success');
    });
};
if (loginSubmit) loginSubmit.disabled = false;
if (scriptWarning) scriptWarning.hidden = true;

document.querySelector('#connect').onclick = () => run(async () => {
    await connectExtensionBridge({api, setStatus});
});

document.querySelector('#preset-time')?.addEventListener('click', () => {
    reasonInput.value = 'Xin thêm giờ: ';
    reasonInput.focus();
});
document.querySelector('#preset-appeal')?.addEventListener('click', () => {
    reasonInput.value = 'Con nghĩ trang này bị chặn nhầm: ';
    reasonInput.focus();
});

reauthButton?.addEventListener('click', () => {
    const draft = reasonInput.value;
    if (draft.trim()) {
        try { sessionStorage.setItem('mmt_pending_appeal', draft); } catch {}
    }
    api.csrf = null;
    child = null;
    generation++;
    document.querySelector('#reports').replaceChildren();
    if (heroCards) heroCards.replaceChildren();
    document.querySelector('#workspace').hidden = true;
    if (headerActions) headerActions.hidden = true;
    document.querySelector('#login').hidden = false;
    reauthButton.hidden = true;
    setStatus('Hãy đăng nhập lại bằng Mã thiết bị và Mã PIN. Lời nhắn nháp của em sẽ được giữ nguyên.', 'info');
});

document.querySelector('#logout').onclick = () => run(async () => {
    await api.logout(); child = null; generation++; lastTransparencySig = '';
    document.querySelector('#reports').replaceChildren();
    if (heroCards) heroCards.replaceChildren();
    requestForm.reset();
    if (requestFeedback) { requestFeedback.textContent = ''; requestFeedback.setAttribute('data-state', 'info'); }
    if (reauthButton) reauthButton.hidden = true;
    document.querySelector('#workspace').hidden = true;
    if (headerActions) headerActions.hidden = true;
    document.querySelector('#login').hidden = false;
    setStatus('Đã đăng xuất. Biểu tượng OGK-Agent vẫn tiếp tục đếm giờ và bảo vệ như bình thường.', 'info');
});

requestForm.onsubmit = event => {
    event.preventDefault();
    submitChildRequest({
        api,
        childId: child?.id || null,
        form: requestForm,
        reasonInput,
        submitButton: requestSubmit,
        feedbackEl: requestFeedback,
        reauthButton,
        setStatus,
        refresh,
    });
};

document.querySelector('#refresh').onclick = () => run(() => refresh({background: false}));
document.querySelector('#range').onchange = () => run(() => refresh({background: false}));

// Periodically refresh reports while visible without discarding any unsaved request draft.
async function pollReports() {
    if (!child || !api.csrf || document.hidden || polling) return;
    polling = true;
    try { await refresh({background: true}); }
    finally { polling = false; }
}
setInterval(() => { run(pollReports); }, 15000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) run(pollReports); });
