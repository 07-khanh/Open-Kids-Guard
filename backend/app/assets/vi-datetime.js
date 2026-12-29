/**
 * Locale-independent Vietnamese date (dd/mm/yyyy) & 24-hour time (HH:mm) helpers
 * and lightweight offline calendar / 24h time pickers.
 *
 * Guarantees identical dd/mm/yyyy and 24h HH:mm rendering/parsing even when the
 * OS or browser locale is en-US, while keeping API payloads in yyyy-mm-dd / ISO 8601
 * and respecting the household IANA timezone.
 */

export const DEFAULT_HOUSEHOLD_TZ = 'Asia/Ho_Chi_Minh';

const WEEKDAY_HEADERS = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN'];

export function isLeapYear(year) {
    return (year % 4 === 0 && year % 100 !== 0) || (year % 400 === 0);
}

export function daysInMonth(year, month) {
    if (month === 2) return isLeapYear(year) ? 29 : 28;
    if ([4, 6, 9, 11].includes(month)) return 30;
    return 31;
}

function pad2(n) {
    return String(n).padStart(2, '0');
}

export function formatIsoToViDate(isoDate) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(isoDate || '').trim());
    if (!m) return '';
    return `${m[3]}/${m[2]}/${m[1]}`;
}

export function parseViDate(raw) {
    const text = String(raw || '').trim();
    if (!text) {
        return {ok: false, reason: 'empty', message: 'Hãy nhập ngày theo định dạng dd/mm/yyyy.'};
    }
    const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(text);
    if (!m) {
        return {ok: false, reason: 'format', message: 'Ngày cần nhập đúng định dạng dd/mm/yyyy (ví dụ: 05/06/2026).'};
    }
    const day = Number(m[1]);
    const month = Number(m[2]);
    const year = Number(m[3]);
    if (year < 1970 || year > 2100 || month < 1 || month > 12) {
        return {ok: false, reason: 'invalid_date', message: `Ngày "${text}" không tồn tại.`};
    }
    const maxDay = daysInMonth(year, month);
    if (day < 1 || day > maxDay) {
        return {ok: false, reason: 'invalid_date', message: `Ngày "${text}" không tồn tại.`};
    }
    const iso = `${year}-${pad2(month)}-${pad2(day)}`;
    const formatted = `${pad2(day)}/${pad2(month)}/${year}`;
    return {ok: true, year, month, day, iso, formatted};
}

export function parseViTime24(raw) {
    const text = String(raw || '').trim();
    if (!text) {
        return {ok: false, reason: 'empty', message: 'Hãy nhập giờ theo định dạng 24 giờ HH:mm (ví dụ: 21:30).'};
    }
    const m = /^(\d{1,2}):(\d{2})$/.exec(text);
    if (!m) {
        return {ok: false, reason: 'format', message: 'Giờ cần nhập theo định dạng 24 giờ HH:mm (ví dụ: 21:30).'};
    }
    const hour = Number(m[1]);
    const minute = Number(m[2]);
    if (hour < 0 || hour > 23 || minute < 0 || minute > 59) {
        return {ok: false, reason: 'invalid_time', message: `Giờ "${text}" không hợp lệ (00:00 – 23:59).`};
    }
    return {ok: true, hour, minute, formatted: `${pad2(hour)}:${pad2(minute)}`};
}

export function addDaysIso(isoDate, deltaDays) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(isoDate || '').trim());
    if (!m) return '';
    const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]) + Math.trunc(Number(deltaDays) || 0)));
    return `${d.getUTCFullYear()}-${pad2(d.getUTCMonth() + 1)}-${pad2(d.getUTCDate())}`;
}

export function getNowPartsInTimeZone(tzName = DEFAULT_HOUSEHOLD_TZ, now = new Date()) {
    const tz = tzName || DEFAULT_HOUSEHOLD_TZ;
    const instant = now instanceof Date ? now : new Date(now);
    try {
        const parts = new Intl.DateTimeFormat('en-US', {
            timeZone: tz,
            year: 'numeric',
            month: '2-digit',
            day: '2-digit',
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit',
            hourCycle: 'h23',
        }).formatToParts(instant);
        const pick = type => Number(parts.find(p => p.type === type)?.value ?? 0);
        const year = pick('year');
        const month = pick('month');
        const day = pick('day');
        const hour = pick('hour') % 24;
        const minute = pick('minute');
        const second = pick('second');
        const isoDate = `${year}-${pad2(month)}-${pad2(day)}`;
        return {
            year, month, day, hour, minute, second,
            isoDate,
            viDate: `${pad2(day)}/${pad2(month)}/${year}`,
            time24: `${pad2(hour)}:${pad2(minute)}`,
        };
    } catch {
        const shifted = new Date(instant.getTime() + 7 * 3600 * 1000);
        const year = shifted.getUTCFullYear();
        const month = shifted.getUTCMonth() + 1;
        const day = shifted.getUTCDate();
        const hour = shifted.getUTCHours();
        const minute = shifted.getUTCMinutes();
        const second = shifted.getUTCSeconds();
        const isoDate = `${year}-${pad2(month)}-${pad2(day)}`;
        return {
            year, month, day, hour, minute, second,
            isoDate,
            viDate: `${pad2(day)}/${pad2(month)}/${year}`,
            time24: `${pad2(hour)}:${pad2(minute)}`,
        };
    }
}

export function getTodayInTimeZone(tzName = DEFAULT_HOUSEHOLD_TZ, now = new Date()) {
    return getNowPartsInTimeZone(tzName, now).isoDate;
}

export function formatDateTimeInTimeZone(value, tzName = DEFAULT_HOUSEHOLD_TZ) {
    if (value == null || value === '') return '';
    try {
        const d = new Date(typeof value === 'number' ? (value > 1e12 ? value : value * 1000) : value);
        if (Number.isNaN(d.getTime())) return '';
        const p = getNowPartsInTimeZone(tzName, d);
        return `${p.viDate}, ${p.time24}`;
    } catch {
        return '';
    }
}

/**
 * Convert a wall-clock date (yyyy-mm-dd) + 24h time (HH:mm) in household IANA timezone
 * into an exact UTC ISO-8601 timestamp, independent of the browser's local timezone.
 */
export function zonedDateTimeToIso(isoDate, time24, tzName = DEFAULT_HOUSEHOLD_TZ) {
    const dm = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(isoDate || '').trim());
    const tm = /^(\d{2}):(\d{2})$/.exec(String(time24 || '').trim());
    if (!dm || !tm) return '';
    const year = Number(dm[1]), month = Number(dm[2]), day = Number(dm[3]);
    const hour = Number(tm[1]), minute = Number(tm[2]);
    const desiredAsUtc = Date.UTC(year, month - 1, day, hour, minute, 0, 0);

    // Iterative offset convergence (handles fixed offsets and DST transitions cleanly).
    let guessMs = desiredAsUtc;
    for (let i = 0; i < 4; i++) {
        const seen = getNowPartsInTimeZone(tzName, new Date(guessMs));
        const seenAsUtc = Date.UTC(seen.year, seen.month - 1, seen.day, seen.hour, seen.minute, seen.second, 0);
        const diff = desiredAsUtc - seenAsUtc;
        if (diff === 0) break;
        guessMs += diff;
    }
    return new Date(guessMs).toISOString();
}

export function validateReportCustomRange({startText, days, todayIso}) {
    const rangeDays = Math.round(Number(days) || 0);
    if (![7, 28].includes(rangeDays)) {
        return {ok: false, message: 'Khoảng thời gian tùy chỉnh chỉ hỗ trợ 7 ngày hoặc 28 ngày.'};
    }
    const todayValid = /^(\d{4})-(\d{2})-(\d{2})$/.test(String(todayIso || ''));
    if (!todayValid) {
        return {ok: false, message: 'Chưa xác định được ngày hiện tại từ máy chủ.'};
    }
    const parsed = parseViDate(startText);
    if (!parsed.ok) {
        return {ok: false, message: parsed.message};
    }
    const minIso = addDaysIso(todayIso, -89);
    const maxIso = addDaysIso(todayIso, -(rangeDays - 1));
    const endIso = addDaysIso(parsed.iso, rangeDays - 1);
    if (parsed.iso < minIso || parsed.iso > maxIso || endIso > todayIso) {
        return {
            ok: false,
            minIso,
            maxIso,
            message: `Với khoảng ${rangeDays} ngày, ngày bắt đầu phải từ ${formatIsoToViDate(minIso)} đến ${formatIsoToViDate(maxIso)}.`,
        };
    }
    return {
        ok: true,
        startIso: parsed.iso,
        endIso,
        days: rangeDays,
        minIso,
        maxIso,
        formattedStart: parsed.formatted,
    };
}

export function validateScheduleException({dateText, timeText, timeZone = DEFAULT_HOUSEHOLD_TZ, now = new Date()}) {
    const parsedDate = parseViDate(dateText);
    if (!parsedDate.ok) {
        return {ok: false, field: 'date', message: parsedDate.message};
    }
    const parsedTime = parseViTime24(timeText);
    if (!parsedTime.ok) {
        return {ok: false, field: 'time', message: parsedTime.message};
    }
    const iso = zonedDateTimeToIso(parsedDate.iso, parsedTime.formatted, timeZone);
    const targetMs = Date.parse(iso);
    const nowMs = (now instanceof Date ? now : new Date(now)).getTime();
    if (!Number.isFinite(targetMs)) {
        return {ok: false, field: 'date', message: 'Thời điểm kết thúc không hợp lệ.'};
    }
    if (targetMs <= nowMs) {
        return {ok: false, field: 'time', message: 'Thời điểm kết thúc phải nằm trong tương lai.'};
    }
    if (targetMs > nowMs + 7 * 86400 * 1000) {
        return {ok: false, field: 'date', message: 'Thời điểm kết thúc không được vượt quá 7 ngày tới.'};
    }
    return {
        ok: true,
        expiresAtIso: iso,
        isoDate: parsedDate.iso,
        viDate: parsedDate.formatted,
        time24: parsedTime.formatted,
        displayLabel: `${parsedDate.formatted}, ${parsedTime.formatted}`,
    };
}

export function defaultExceptionDateTime(timeZone = DEFAULT_HOUSEHOLD_TZ, now = new Date()) {
    const nowMs = (now instanceof Date ? now : new Date(now)).getTime();
    // Default to +60 minutes rounded up to next 5-minute mark so it is always strictly in the future.
    const stepMs = 5 * 60 * 1000;
    const roundedMs = Math.ceil((nowMs + 60 * 60 * 1000) / stepMs) * stepMs;
    const parts = getNowPartsInTimeZone(timeZone, new Date(roundedMs));
    return {
        isoDate: parts.isoDate,
        viDate: parts.viDate,
        time24: parts.time24,
    };
}

/**
 * Lightweight, offline Vietnamese calendar popover attached to a dd/mm/yyyy text input.
 * Zero external dependencies; disables out-of-range dates; supports keyboard navigation.
 */
export function attachViDatePicker(inputEl, triggerBtn, {getBounds, onSelect} = {}) {
    if (!inputEl || !triggerBtn || typeof document === 'undefined' || typeof document.createElement !== 'function') {
        return {close() {}, isOpen: () => false};
    }
    const host = inputEl.closest?.('.vi-picker-field') || inputEl.parentElement;
    if (!host) return {close() {}, isOpen: () => false};

    const popover = document.createElement('div');
    popover.className = 'vi-calendar-popover';
    popover.setAttribute('role', 'dialog');
    popover.setAttribute('aria-label', 'Chọn ngày');
    popover.hidden = true;
    host.append(popover);

    let viewYear = 2026;
    let viewMonth = 1;

    const close = ({returnFocus = false} = {}) => {
        if (popover.hidden) return;
        popover.hidden = true;
        triggerBtn.setAttribute('aria-expanded', 'false');
        if (returnFocus) triggerBtn.focus?.();
    };

    const render = () => {
        const bounds = typeof getBounds === 'function' ? (getBounds() || {}) : {};
        const minIso = bounds.minIso || '';
        const maxIso = bounds.maxIso || '';
        const todayIso = bounds.todayIso || '';
        const parsedCurrent = parseViDate(inputEl.value);
        const selectedIso = parsedCurrent.ok ? parsedCurrent.iso : '';

        popover.replaceChildren();

        const head = document.createElement('div');
        head.className = 'vi-cal-head';
        const prevBtn = document.createElement('button');
        prevBtn.type = 'button';
        prevBtn.className = 'vi-cal-nav';
        prevBtn.setAttribute('aria-label', 'Tháng trước');
        prevBtn.textContent = '‹';
        prevBtn.onclick = () => {
            viewMonth -= 1;
            if (viewMonth < 1) { viewMonth = 12; viewYear -= 1; }
            render();
        };

        const title = document.createElement('span');
        title.className = 'vi-cal-title';
        title.textContent = `Tháng ${viewMonth} / ${viewYear}`;

        const nextBtn = document.createElement('button');
        nextBtn.type = 'button';
        nextBtn.className = 'vi-cal-nav';
        nextBtn.setAttribute('aria-label', 'Tháng sau');
        nextBtn.textContent = '›';
        nextBtn.onclick = () => {
            viewMonth += 1;
            if (viewMonth > 12) { viewMonth = 1; viewYear += 1; }
            render();
        };

        head.append(prevBtn, title, nextBtn);
        popover.append(head);

        const weekRow = document.createElement('div');
        weekRow.className = 'vi-cal-weekdays';
        for (const wd of WEEKDAY_HEADERS) {
            const cell = document.createElement('span');
            cell.textContent = wd;
            weekRow.append(cell);
        }
        popover.append(weekRow);

        const grid = document.createElement('div');
        grid.className = 'vi-cal-grid';

        // Monday-first offset: JS getUTCDay() returns 0=Sun..6=Sat -> (d+6)%7 gives 0=Mon..6=Sun
        const firstDow = (new Date(Date.UTC(viewYear, viewMonth - 1, 1)).getUTCDay() + 6) % 7;
        for (let i = 0; i < firstDow; i++) {
            const spacer = document.createElement('span');
            spacer.className = 'vi-cal-spacer';
            grid.append(spacer);
        }

        const totalDays = daysInMonth(viewYear, viewMonth);
        for (let day = 1; day <= totalDays; day++) {
            const iso = `${viewYear}-${pad2(viewMonth)}-${pad2(day)}`;
            const vi = `${pad2(day)}/${pad2(viewMonth)}/${viewYear}`;
            const disabled = Boolean((minIso && iso < minIso) || (maxIso && iso > maxIso));
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'vi-cal-day';
            if (iso === selectedIso) btn.classList.add('is-selected');
            if (iso === todayIso) btn.classList.add('is-today');
            btn.textContent = String(day);
            btn.disabled = disabled;
            btn.setAttribute('aria-label', vi);
            btn.setAttribute('data-iso', iso);
            btn.onclick = () => {
                inputEl.value = vi;
                close({returnFocus: false});
                inputEl.focus?.();
                onSelect?.(vi, iso);
            };
            grid.append(btn);
        }
        popover.append(grid);
    };

    const open = () => {
        const bounds = typeof getBounds === 'function' ? (getBounds() || {}) : {};
        const parsed = parseViDate(inputEl.value);
        const seedIso = (parsed.ok ? parsed.iso : '') || bounds.maxIso || bounds.todayIso || getTodayInTimeZone();
        const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(seedIso);
        if (m) {
            viewYear = Number(m[1]);
            viewMonth = Number(m[2]);
        }
        render();
        popover.hidden = false;
        triggerBtn.setAttribute('aria-expanded', 'true');
        const focusTarget = popover.querySelector('.vi-cal-day.is-selected:not(:disabled)')
            || popover.querySelector('.vi-cal-day:not(:disabled)')
            || popover.querySelector('.vi-cal-nav');
        focusTarget?.focus?.();
    };

    triggerBtn.setAttribute('aria-haspopup', 'dialog');
    triggerBtn.setAttribute('aria-expanded', 'false');
    triggerBtn.addEventListener('click', event => {
        event.preventDefault();
        event.stopPropagation();
        if (popover.hidden) open();
        else close({returnFocus: true});
    });

    popover.addEventListener('keydown', event => {
        if (event.key === 'Escape') {
            event.preventDefault();
            event.stopPropagation();
            close({returnFocus: true});
        }
    });

    document.addEventListener('click', event => {
        if (!popover.hidden && !host.contains(event.target)) {
            close({returnFocus: false});
        }
    });

    return {open, close, isOpen: () => !popover.hidden};
}

/**
 * Lightweight, offline 24-hour (HH:mm) time picker popover. Never shows AM/PM.
 */
export function attachViTimePicker(inputEl, triggerBtn, {onSelect} = {}) {
    if (!inputEl || !triggerBtn || typeof document === 'undefined' || typeof document.createElement !== 'function') {
        return {close() {}, isOpen: () => false};
    }
    const host = inputEl.closest?.('.vi-picker-field') || inputEl.parentElement;
    if (!host) return {close() {}, isOpen: () => false};

    const popover = document.createElement('div');
    popover.className = 'vi-time-popover';
    popover.setAttribute('role', 'dialog');
    popover.setAttribute('aria-label', 'Chọn giờ (24 giờ)');
    popover.hidden = true;
    host.append(popover);

    let selHour = 21;
    let selMinute = 0;

    const close = ({returnFocus = false} = {}) => {
        if (popover.hidden) return;
        popover.hidden = true;
        triggerBtn.setAttribute('aria-expanded', 'false');
        if (returnFocus) triggerBtn.focus?.();
    };

    const applySelection = () => {
        const formatted = `${pad2(selHour)}:${pad2(selMinute)}`;
        inputEl.value = formatted;
        onSelect?.(formatted);
    };

    const render = () => {
        popover.replaceChildren();
        const cols = document.createElement('div');
        cols.className = 'vi-time-cols';

        const hourCol = document.createElement('div');
        hourCol.className = 'vi-time-col';
        const hourHead = document.createElement('div');
        hourHead.className = 'vi-time-col-head';
        hourHead.textContent = 'Giờ';
        hourCol.append(hourHead);
        const hourList = document.createElement('div');
        hourList.className = 'vi-time-list';
        for (let h = 0; h < 24; h++) {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = `vi-time-opt${h === selHour ? ' is-selected' : ''}`;
            btn.textContent = pad2(h);
            btn.onclick = () => {
                selHour = h;
                applySelection();
                render();
            };
            hourList.append(btn);
        }
        hourCol.append(hourList);

        const minCol = document.createElement('div');
        minCol.className = 'vi-time-col';
        const minHead = document.createElement('div');
        minHead.className = 'vi-time-col-head';
        minHead.textContent = 'Phút';
        minCol.append(minHead);
        const minList = document.createElement('div');
        minList.className = 'vi-time-list';
        for (let m = 0; m < 60; m += 5) {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = `vi-time-opt${m === selMinute ? ' is-selected' : ''}`;
            btn.textContent = pad2(m);
            btn.onclick = () => {
                selMinute = m;
                applySelection();
                close({returnFocus: false});
                inputEl.focus?.();
            };
            minList.append(btn);
        }
        minCol.append(minList);

        cols.append(hourCol, minCol);
        popover.append(cols);
    };

    const open = () => {
        const parsed = parseViTime24(inputEl.value);
        if (parsed.ok) {
            selHour = parsed.hour;
            selMinute = parsed.minute;
        }
        render();
        popover.hidden = false;
        triggerBtn.setAttribute('aria-expanded', 'true');
        const activeOpt = popover.querySelector('.vi-time-opt.is-selected') || popover.querySelector('.vi-time-opt');
        activeOpt?.scrollIntoView?.({block: 'nearest'});
        activeOpt?.focus?.();
    };

    triggerBtn.setAttribute('aria-haspopup', 'dialog');
    triggerBtn.setAttribute('aria-expanded', 'false');
    triggerBtn.addEventListener('click', event => {
        event.preventDefault();
        event.stopPropagation();
        if (popover.hidden) open();
        else close({returnFocus: true});
    });

    popover.addEventListener('keydown', event => {
        if (event.key === 'Escape') {
            event.preventDefault();
            event.stopPropagation();
            close({returnFocus: true});
        }
    });

    document.addEventListener('click', event => {
        if (!popover.hidden && !host.contains(event.target)) {
            close({returnFocus: false});
        }
    });

    return {open, close, isOpen: () => !popover.hidden};
}
