import {node} from '/assets/v1-api.js';
import {OGK_TERMS} from '/assets/ogk-terminology.js';

export function formatCommandState(row) {
    if (!row) return '';
    return row.error_code ? `${row.status} (${row.error_code})` : String(row.status || '');
}

const COMMAND_LABELS = OGK_TERMS.commands.actions;

export function formatCommandAction(action) {
    return COMMAND_LABELS[action] || String(action || '');
}

const STATE_LABELS = {
    pending: [OGK_TERMS.commands.states.pending, 'badge-pending'],
    applied: [OGK_TERMS.commands.states.applied, 'badge-applied'],
    expired: [OGK_TERMS.commands.states.expired, 'badge-expired'],
    failed: [OGK_TERMS.commands.states.failed, 'badge-failed'],
};

const ERROR_HINTS = OGK_TERMS.commands.errorHints;

export function renderCommandBadge(row) {
    const [label, cls] = STATE_LABELS[row?.status] || [String(row?.status || ''), 'badge-neutral'];
    const errHint = row?.error_code ? ` — ${ERROR_HINTS[row.error_code] || row.error_code}` : '';
    return node('span', `${label}${errHint}`, {class: `badge ${cls}`});
}

export function computeOnboardingSteps({
    childrenCount = 0,
    devices = [],
    selectedDevice = null,
    policyPublished = false,
    hasPin = null,
} = {}) {
    const hasChild = childrenCount > 0;
    const hasDevice = devices.length > 0;
    const hasConnected = Boolean(selectedDevice && selectedDevice.last_seen);
    const hasPolicy = Boolean(selectedDevice && policyPublished);
    const pinConfigured = hasPin !== null ? Boolean(hasPin) : Boolean(selectedDevice?.has_pin);
    const steps = [
        {
            id: 'child',
            label: 'Tạo hoặc chọn hồ sơ cho con',
            done: hasChild,
            hint: 'Tạo hồ sơ riêng cho từng bé để áp dụng giới hạn và theo dõi báo cáo độc lập.',
            actionLabel: 'Tạo hồ sơ trẻ',
        },
        {
            id: 'pair',
            label: 'Kết nối máy tính của con',
            done: hasDevice && hasConnected,
            partial: hasDevice && !hasConnected,
            hint: hasDevice
                ? 'Thiết bị đã được ghép đôi nhưng chưa gửi tín hiệu đầu tiên. Hãy mở ứng dụng OpenGuard Kids trên máy tính của con để hoàn tất kết nối.'
                : 'Cài đặt ứng dụng trên máy tính Windows của con và nhập mã kết nối 8 ký tự.',
            actionLabel: hasDevice ? 'Mở hướng dẫn ghép đôi' : 'Kết nối thiết bị ngay',
        },
        {
            id: 'configure',
            label: 'Thiết lập thời gian sử dụng và lọc nội dung',
            done: hasPolicy,
            hint: 'Kiểm tra giới hạn ngày thường, cuối tuần, lịch hàng tuần và danh sách ứng dụng, trang web phù hợp với lứa tuổi của con.',
            actionLabel: 'Cấu hình thời gian & quy tắc',
        },
        {
            id: 'apply',
            label: 'Áp dụng quy tắc ban đầu',
            done: hasPolicy,
            hint: 'Nhấn "Lưu & áp dụng" ở mục Thời gian sử dụng để kích hoạt bảo vệ trên thiết bị của con.',
            actionLabel: 'Mở trang Thời gian sử dụng',
        },
        {
            id: 'pin',
            label: 'Thiết lập mã PIN cho Góc của con',
            done: pinConfigured,
            optional: true,
            hint: 'Giúp con tự xem thời gian còn lại, báo cáo cá nhân và gửi yêu cầu xin thêm giờ hoặc báo chặn nhầm.',
            actionLabel: 'Đặt mã PIN ngay',
        },
    ];
    const nextIndex = steps.findIndex(step => !step.done);
    const completedCount = steps.filter(s => s.done).length;
    const requiredComplete = hasChild && hasDevice && hasPolicy && hasConnected;
    return {
        complete: nextIndex === -1,
        requiredComplete,
        completedCount,
        totalCount: steps.length,
        nextIndex,
        steps: steps.map((step, index) => ({
            ...step,
            state: step.done ? 'done' : (index === nextIndex ? 'current' : 'pending'),
        })),
    };
}

export function renderOnboardingGuide(container, input = {}) {
    if (!container) return null;
    const summary = computeOnboardingSteps(input);
    container.replaceChildren();

    const triggerAction = step => {
        if (step.id === 'child') input.onManageProfiles?.();
        else if (step.id === 'pair') input.onStartBinding?.();
        else if (step.id === 'configure' || step.id === 'apply') input.onOpenRules?.();
        else if (step.id === 'pin') input.onOpenPin?.();
    };

    const list = node('ol', undefined, {class: 'onboarding-checklist'});
    for (const [idx, step] of summary.steps.entries()) {
        const item = node('li', undefined, {
            class: 'onboarding-row',
            'data-step-state': step.state,
        });
        const icon = node('span', step.done ? '✓' : String(idx + 1), {
            class: `onboarding-step-num${step.done ? ' is-done' : (step.state === 'current' ? ' is-current' : '')}`,
            'aria-hidden': 'true',
        });
        const body = node('div', undefined, {class: 'onboarding-row-body'});
        const titleLine = node('div', undefined, {class: 'onboarding-row-title'});
        titleLine.append(node('strong', step.label));
        if (step.done) {
            titleLine.append(node('span', 'Hoàn tất', {class: 'badge badge-applied'}));
        } else if (step.partial) {
            titleLine.append(node('span', 'Đang chờ kết nối', {class: 'badge badge-pending'}));
        } else if (step.optional) {
            titleLine.append(node('span', 'Khuyến nghị', {class: 'badge badge-neutral'}));
        }
        body.append(titleLine);

        if (step.state === 'current' || step.partial) {
            body.append(node('p', step.hint, {class: 'onboarding-row-hint'}));
        }
        item.append(icon, body);

        if (!step.done && step.state === 'current') {
            const btn = node('button', step.actionLabel, {
                type: 'button',
                class: 'onboarding-action-btn',
            });
            btn.onclick = () => triggerAction(step);
            item.append(btn);
        } else if (!step.done && step.id === 'pin' && input.selectedDevice) {
            const btn = node('button', step.actionLabel, {
                type: 'button',
                class: 'btn-secondary onboarding-action-btn',
            });
            btn.onclick = () => triggerAction(step);
            item.append(btn);
        }
        list.append(item);
    }

    if (summary.complete) {
        const details = node('details', undefined, {class: 'onboarding-complete'});
        details.append(
            node('summary', '✓ Thiết lập ban đầu đã hoàn tất (nhấn để xem lại 5 bước)'),
            list,
        );
        container.append(details);
    } else {
        const head = node('div', undefined, {class: 'section-head'});
        const headText = node('div');
        headText.append(
            node('h2', 'Hoàn tất thiết lập ban đầu'),
            node('p', `Đã hoàn thành ${summary.completedCount}/${summary.totalCount} bước. Thực hiện theo thứ tự để bắt đầu bảo vệ thiết bị của con.`, {class: 'section-sub'}),
        );
        const progressBadge = node('span', `${summary.completedCount}/${summary.totalCount} bước`, {class: 'badge badge-pending'});
        head.append(headText, progressBadge);
        container.append(head, list);

        if (!summary.requiredComplete) {
            const note = node('p', 'Báo cáo hoạt động và biểu đồ thời gian sử dụng sẽ tự động hiển thị sau khi máy tính của con kết nối và bắt đầu sử dụng.', {
                class: 'onboarding-report-note',
            });
            container.append(note);
        }
    }
    return summary;
}
