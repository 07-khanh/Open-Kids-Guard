import {node} from '/assets/v1-api.js';

export function formatCommandState(row) {
    if (!row) return '';
    return row.error_code ? `${row.status} (${row.error_code})` : String(row.status || '');
}

const COMMAND_LABELS = {
    lock_now: 'Khóa máy ngay',
    unlock: 'Mở khóa thủ công',
    add_15m: 'Thêm 15 phút',
    schedule_exception: 'Ngoại lệ lịch',
    wipe_local_data: 'Xóa dữ liệu máy con',
};

export function formatCommandAction(action) {
    return COMMAND_LABELS[action] || String(action || '');
}

const STATE_LABELS = {
    pending: ['Đang chờ máy con', 'badge-pending'],
    applied: ['Đã áp dụng', 'badge-applied'],
    expired: ['Hết hạn', 'badge-expired'],
    failed: ['Thất bại', 'badge-failed'],
};

const ERROR_HINTS = {
    tray_unavailable: 'Biểu tượng khay chưa hiển thị',
    untrusted_command_time: 'Lệch giờ cục bộ',
    quota_period_mismatch: 'Đã sang ngày mới',
    command_effect_failed: 'Không thực thi được trên máy con',
};

export function renderCommandBadge(row) {
    const [label, cls] = STATE_LABELS[row?.status] || [String(row?.status || ''), 'badge-neutral'];
    const errHint = row?.error_code ? ` — ${ERROR_HINTS[row.error_code] || row.error_code}` : '';
    const span = node('span', `${label}${errHint}`, {class: `badge ${cls}`});
    return span;
}

export function computeOnboardingSteps({childrenCount = 0, devices = [], selectedDevice = null, policyPublished = false} = {}) {
    const hasChild = childrenCount > 0;
    const hasDevice = devices.length > 0;
    const hasPolicy = Boolean(selectedDevice && policyPublished);
    const hasContact = Boolean(selectedDevice && selectedDevice.last_seen);
    const steps = [
        {
            id: 'child',
            label: '1. Tạo hồ sơ trẻ (Add child profile)',
            done: hasChild,
            hint: 'Nhập tên trẻ ở mục "Add child" bên dưới.',
        },
        {
            id: 'pair',
            label: '2. Ghép đôi thiết bị trẻ (Pair child device)',
            done: hasDevice,
            hint: 'Mở màn hình "Ghép đôi 2 bước", tải OGK-Agent từ trang /kids trên máy con, đối chiếu vân tay SHA-256 chứng chỉ và nhập mã ghép đôi 8 ký tự (10 phút).',
        },
        {
            id: 'policy',
            label: '3. Phát hành chính sách v1 (Publish signed policy)',
            done: hasPolicy,
            hint: 'Kiểm tra hạn mức, lịch tuần, cổng trường học và bấm "Publish signed next version".',
        },
        {
            id: 'contact',
            label: '4. Xác nhận kết nối & đặt mã PIN (Confirm heartbeat & set child PIN)',
            done: hasContact,
            hint: 'Khởi động dịch vụ OGKAgentService để thấy thời điểm liên hệ gần nhất, và đặt mã PIN 6–12 số tại "Device PIN settings".',
        },
    ];
    const nextIndex = steps.findIndex(step => !step.done);
    return {
        complete: nextIndex === -1,
        nextIndex,
        steps: steps.map((step, index) => ({
            ...step,
            state: step.done ? 'done' : (index === nextIndex ? 'current' : 'pending'),
        })),
    };
}

export function renderOnboardingGuide(container, input) {
    if (!container) return null;
    const summary = computeOnboardingSteps(input);
    container.replaceChildren();
    const list = node('ol', undefined, {class: 'onboarding-steps'});
    for (const step of summary.steps) {
        const item = node('li', undefined, {'data-step-state': step.state});
        const badge = step.state === 'done' ? '[Xong] ' : (step.state === 'current' ? '[Tiếp theo] ' : '[Chờ] ');
        item.append(node('strong', badge + step.label));
        if (step.state === 'current') {
            item.append(node('p', step.hint, {class: 'muted'}));
            if (step.id === 'pair' && typeof input?.onStartBinding === 'function') {
                const startBtn = node('button', 'Mở màn hình Ghép đôi 2 bước', {type: 'button', class: 'onboarding-action-btn'});
                startBtn.onclick = () => input.onStartBinding();
                item.append(startBtn);
            }
        }
        list.append(item);
    }
    if (summary.complete) {
        const details = node('details', undefined, {class: 'onboarding-complete'});
        details.append(
            node('summary', '✓ Thiết lập gia đình đã hoàn tất · Household setup complete (nhấn để xem lại 4 bước)'),
            list
        );
        container.append(details);
    } else {
        const heading = node('h2', 'Hướng dẫn thiết lập nhanh · Guided household setup');
        container.append(heading, list);
    }
    return summary;
}
