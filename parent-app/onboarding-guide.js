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
    extensionConnected = false,
} = {}) {
    const childDevices = Array.isArray(devices) ? devices : [];
    const activeDevice = selectedDevice && (!childDevices.length || childDevices.some(d => d.id === selectedDevice.id))
        ? selectedDevice
        : (childDevices[0] || null);
    const hasChild = childrenCount > 0;
    const isDeviceEnrolled = Boolean(
        activeDevice
        && (activeDevice.enrolled !== false
            || Boolean(activeDevice.last_seen)
            || activeDevice.latest_policy_version != null),
    );
    const hasDevice = childDevices.length > 0 && isDeviceEnrolled;
    const hasConnected = Boolean(isDeviceEnrolled && activeDevice.last_seen);
    const hasPolicy = Boolean(isDeviceEnrolled && (policyPublished || activeDevice.latest_policy_version != null));
    const pinConfigured = hasPin !== null ? Boolean(hasPin) : Boolean(activeDevice?.has_pin);
    const extReady = Boolean(extensionConnected);

    // Enrolled device waiting for initial policy v1 (recoverable state if parent closed/refreshed browser)
    const awaitingInitialPolicy = Boolean(hasDevice && !hasPolicy);
    // Policy published, waiting for child service first heartbeat
    const awaitingFirstContact = Boolean(hasDevice && hasPolicy && !hasConnected);

    const steps = [
        {
            id: 'child',
            label: 'Tạo hoặc chọn hồ sơ cho con',
            done: hasChild,
            required: true,
            tier: 'core',
            hint: 'Tạo hồ sơ riêng cho từng bé để áp dụng giới hạn và theo dõi báo cáo độc lập.',
            actionLabel: 'Tạo hồ sơ trẻ',
        },
        {
            id: 'pair',
            label: 'Kết nối máy tính của con',
            done: hasDevice && (hasConnected || awaitingInitialPolicy),
            partial: awaitingFirstContact,
            required: true,
            tier: 'core',
            hint: awaitingFirstContact
                ? 'Thiết bị đã có quy tắc ban đầu nhưng chưa gửi tín hiệu đầu tiên. Hãy kiểm tra ứng dụng OpenGuard Kids đang chạy trên máy tính của con, hoặc ghép đôi lại nếu cài đặt bị gián đoạn.'
                : 'Cài đặt ứng dụng trên máy tính Windows của con và nhập mã kết nối 8 ký tự.',
            actionLabel: awaitingFirstContact ? 'Ghép đôi lại thiết bị' : 'Kết nối thiết bị ngay',
        },
        {
            id: 'configure',
            label: 'Thiết lập thời gian sử dụng và lọc nội dung',
            done: hasPolicy,
            partial: awaitingInitialPolicy,
            required: true,
            tier: 'core',
            hint: awaitingInitialPolicy
                ? 'Máy tính của con đã ghép đôi và đang chờ bộ quy tắc đầu tiên để hoàn tất cài đặt. Áp dụng nhanh mẫu khuyến nghị hoặc tùy chỉnh ngay.'
                : 'Kiểm tra giới hạn ngày thường, cuối tuần, lịch hàng tuần và danh sách ứng dụng, trang web phù hợp với lứa tuổi của con.',
            actionLabel: awaitingInitialPolicy ? 'Áp dụng quy tắc ban đầu ngay' : 'Cấu hình thời gian & quy tắc',
        },
        {
            id: 'apply',
            label: 'Áp dụng quy tắc ban đầu',
            done: hasPolicy,
            required: true,
            tier: 'core',
            hint: 'Nhấn "Lưu & áp dụng" ở mục Thời gian sử dụng để kích hoạt bảo vệ trên thiết bị của con.',
            actionLabel: 'Mở trang Thời gian sử dụng',
        },
        {
            id: 'pin',
            label: 'Thiết lập mã PIN cho Góc của con',
            done: pinConfigured,
            required: false,
            optional: true,
            tier: 'child_portal',
            prerequisiteLabel: 'Bắt buộc cho Góc của con & Tiện ích trình duyệt',
            hint: 'Không bắt buộc để bộ lọc cốt lõi hoạt động, nhưng bắt buộc để con đăng nhập Góc của con, gửi yêu cầu xin thêm giờ và kết nối tiện ích trình duyệt.',
            actionLabel: 'Đặt mã PIN ngay',
        },
    ];
    const nextIndex = steps.findIndex(step => !step.done);
    const completedCount = steps.filter(s => s.done).length;
    const requiredSteps = steps.filter(s => s.required);
    const requiredCompletedCount = requiredSteps.filter(s => s.done).length;
    const requiredComplete = hasChild && hasDevice && hasPolicy && hasConnected;
    const childPortalReady = requiredComplete && pinConfigured;
    const levels = {
        coreProtection: {
            label: 'Bảo vệ cốt lõi',
            complete: requiredComplete,
            status: requiredComplete ? 'done' : (hasDevice ? 'in_progress' : 'pending'),
        },
        childPortal: {
            label: 'Góc của con (Mã PIN)',
            complete: childPortalReady,
            prerequisiteMet: hasDevice,
            status: childPortalReady ? 'done' : (pinConfigured ? 'in_progress' : (hasDevice ? 'pending' : 'blocked')),
        },
        browserExtension: {
            label: 'Tiện ích trình duyệt',
            complete: extReady,
            prerequisiteMet: pinConfigured,
            status: extReady ? 'done' : (pinConfigured ? 'optional_ready' : 'needs_pin'),
        },
    };
    return {
        complete: nextIndex === -1,
        fullProductComplete: requiredComplete && pinConfigured && extReady,
        requiredComplete,
        childPortalReady,
        extensionConnected: extReady,
        awaitingInitialPolicy,
        awaitingFirstContact,
        completedCount,
        totalCount: steps.length,
        requiredCompletedCount,
        requiredTotalCount: requiredSteps.length,
        nextIndex,
        deviceId: activeDevice?.id || null,
        levels,
        steps: steps.map((step, index) => ({
            ...step,
            state: step.done ? 'done' : (index === nextIndex ? 'current' : 'pending'),
        })),
    };
}

function renderCompletionLevels(levels) {
    const strip = node('div', undefined, {class: 'onboarding-levels', 'aria-label': 'Mức độ hoàn tất thiết lập'});
    const items = [
        {
            title: levels.coreProtection.label,
            badge: levels.coreProtection.complete ? 'Hoạt động' : 'Chưa xong',
            cls: levels.coreProtection.complete ? 'badge-applied' : 'badge-pending',
        },
        {
            title: levels.childPortal.label,
            badge: levels.childPortal.complete ? 'Sẵn sàng' : 'Cần mã PIN',
            cls: levels.childPortal.complete ? 'badge-applied' : 'badge-neutral',
        },
        {
            title: levels.browserExtension.label,
            badge: levels.browserExtension.complete
                ? 'Đã kết nối'
                : (levels.browserExtension.prerequisiteMet ? 'Tùy chọn' : 'Cần mã PIN trước'),
            cls: levels.browserExtension.complete ? 'badge-applied' : 'badge-neutral',
        },
    ];
    for (const item of items) {
        const pill = node('div', undefined, {class: 'onboarding-level-pill'});
        pill.append(
            node('span', item.title, {class: 'onboarding-level-name'}),
            node('span', item.badge, {class: `badge ${item.cls}`}),
        );
        strip.append(pill);
    }
    return strip;
}

export function renderOnboardingGuide(container, input = {}) {
    if (!container) return null;
    const summary = computeOnboardingSteps(input);
    container.replaceChildren();

    const activeDevice = input.selectedDevice
        || (Array.isArray(input.devices) ? input.devices[0] : null);

    const triggerAction = step => {
        if (step.id === 'child') input.onManageProfiles?.();
        else if (step.id === 'pair') {
            if (summary.awaitingFirstContact && typeof input.onRepairDevice === 'function' && activeDevice) {
                input.onRepairDevice(activeDevice);
            } else {
                input.onStartBinding?.();
            }
        } else if (step.id === 'configure') {
            if (summary.awaitingInitialPolicy && typeof input.onQuickPublishPolicy === 'function' && activeDevice) {
                input.onQuickPublishPolicy(activeDevice.id);
            } else {
                input.onOpenRules?.();
            }
        } else if (step.id === 'apply') input.onOpenRules?.();
        else if (step.id === 'pin') input.onOpenPin?.(activeDevice?.id || '');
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
            titleLine.append(node('span', summary.awaitingInitialPolicy && step.id === 'configure' ? 'Cần hoàn tất' : 'Đang chờ kết nối', {class: 'badge badge-pending'}));
        } else if (step.optional) {
            titleLine.append(node('span', step.prerequisiteLabel || 'Tùy chọn', {class: 'badge badge-neutral'}));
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
        } else if (!step.done && step.id === 'pin' && activeDevice) {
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
        const summaryText = summary.extensionConnected
            ? '✓ Thiết lập ban đầu đã hoàn tất — Bảo vệ cốt lõi, Góc của con & Tiện ích trình duyệt sẵn sàng'
            : '✓ Thiết lập ban đầu đã hoàn tất — Bảo vệ cốt lõi & Góc của con sẵn sàng (Tiện ích trình duyệt tùy chọn)';
        const extEntry = node('p', undefined, {class: 'muted', style: 'margin:8px 0 0;font-size:13px;'});
        extEntry.append(
            'Tiện ích trình duyệt trên Chrome/Edge: ',
            node('a', 'Xem hướng dẫn cài đặt & kết nối (/kids/#extension) →', {href: '/kids/#extension', target: '_blank', rel: 'noopener'}),
        );
        details.append(
            node('summary', summaryText),
            renderCompletionLevels(summary.levels),
            list,
            extEntry,
        );
        container.append(details);
    } else {
        const head = node('div', undefined, {class: 'section-head'});
        const headText = node('div');
        const subtitle = summary.requiredComplete
            ? 'Bảo vệ cốt lõi đã hoạt động! Hãy đặt thêm mã PIN để bật Góc của con và kết nối tiện ích trình duyệt.'
            : `Đã hoàn thành ${summary.completedCount}/${summary.totalCount} bước (${summary.requiredCompletedCount}/${summary.requiredTotalCount} bước bảo vệ cốt lõi). Tiến trình được lưu theo trạng thái thực tế của hệ thống.`;
        headText.append(
            node('h2', 'Hoàn tất thiết lập ban đầu'),
            node('p', subtitle, {class: 'section-sub'}),
        );
        const progressBadge = node('span', `${summary.completedCount}/${summary.totalCount} bước`, {
            class: summary.requiredComplete ? 'badge badge-applied' : 'badge badge-pending',
        });
        head.append(headText, progressBadge);

        const pct = Math.round((summary.completedCount / summary.totalCount) * 100);
        const barTrack = node('div', undefined, {
            class: 'onboarding-progress-track',
            role: 'progressbar',
            'aria-valuenow': String(summary.completedCount),
            'aria-valuemin': '0',
            'aria-valuemax': String(summary.totalCount),
        });
        barTrack.append(node('div', undefined, {
            class: 'onboarding-progress-fill',
            style: `width:${pct}%;`,
        }));

        container.append(head, barTrack, renderCompletionLevels(summary.levels));

        // Resumable recovery callout if a device enrolled but policy v1 was never published
        if (summary.awaitingInitialPolicy && activeDevice) {
            const recovery = node('div', undefined, {class: 'info-callout warn onboarding-recovery-callout', role: 'status'});
            recovery.append(
                node('strong', 'Tiếp tục thiết lập đang dang dở'),
                node('p', 'Thiết bị của con đã ghép đôi thành công nhưng chưa nhận quy tắc bảo vệ đầu tiên. Nhấn áp dụng ngay để máy con hoàn tất cài đặt, hoặc ghép đôi lại nếu trình cài đặt trên máy con đã đóng.'),
            );
            const recActions = node('div', undefined, {class: 'action-bar', style: 'margin-top:8px;margin-bottom:0;'});
            if (typeof input.onQuickPublishPolicy === 'function') {
                const pubBtn = node('button', 'Áp dụng quy tắc mặc định ngay', {type: 'button', id: 'onboarding-quick-publish'});
                pubBtn.onclick = () => input.onQuickPublishPolicy(activeDevice.id);
                recActions.append(pubBtn);
            }
            if (typeof input.onRepairDevice === 'function') {
                const repBtn = node('button', 'Ghép đôi lại thiết bị này', {type: 'button', class: 'btn-secondary', id: 'onboarding-recover-repair'});
                repBtn.onclick = () => input.onRepairDevice(activeDevice);
                recActions.append(repBtn);
            }
            if (recActions.childNodes.length) recovery.append(recActions);
            container.append(recovery);
        }

        container.append(list);

        if (!summary.requiredComplete) {
            const note = node('p', 'Báo cáo hoạt động và biểu đồ thời gian sử dụng sẽ tự động hiển thị sau khi máy tính của con kết nối và bắt đầu sử dụng.', {
                class: 'onboarding-report-note',
            });
            container.append(note);
        }
    }
    return summary;
}
