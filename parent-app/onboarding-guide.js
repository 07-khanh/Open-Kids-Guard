import {node} from '/assets/v1-api.js';

export function formatCommandState(row) {
    if (!row) return '';
    return row.error_code ? `${row.status} (${row.error_code})` : String(row.status || '');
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
            hint: 'Bấm "Create pairing code (10 minutes)", sau đó chạy OGK-Agent.exe setup trên máy con sau khi đối chiếu SHA-256 chứng chỉ.',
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
    const heading = node('h2', summary.complete
        ? 'Thiết lập gia đình đã hoàn tất · Household setup complete'
        : 'Hướng dẫn thiết lập nhanh · Guided household setup');
    const list = node('ol', undefined, {class: 'onboarding-steps'});
    for (const step of summary.steps) {
        const item = node('li', undefined, {'data-step-state': step.state});
        const badge = step.state === 'done' ? '[Xong] ' : (step.state === 'current' ? '[Tiếp theo] ' : '[Chờ] ');
        item.append(node('strong', badge + step.label));
        if (step.state === 'current') {
            item.append(node('p', step.hint, {class: 'muted'}));
        }
        list.append(item);
    }
    container.append(heading, list);
    return summary;
}
