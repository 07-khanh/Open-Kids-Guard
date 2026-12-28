import {node} from '/assets/v1-api.js';
import {renderQrSvg} from '/assets/qr-svg.js';

export function formatPairingCode(code) {
    const cleaned = String(code || '').trim().toUpperCase().replace(/[^A-Z0-9]/g, '');
    if (cleaned.length === 8) return `${cleaned.slice(0, 4)} ${cleaned.slice(4)}`;
    return cleaned;
}

/**
 * Format the leading 16 hex characters of a SHA-256 fingerprint into 4 readable
 * groups (e.g. "A1B2 · C3D4 · E5F6 · 7890") as a visual comparison aid alongside
 * — never replacing — the full 64-character SHA-256 certificate fingerprint.
 */
export function formatSafetyCode(fingerprint) {
    const hex = String(fingerprint || '').toUpperCase().replace(/[^0-9A-F]/g, '');
    if (hex.length < 8) return '';
    const slice = hex.slice(0, 16);
    const groups = [];
    for (let i = 0; i < slice.length; i += 4) {
        groups.push(slice.slice(i, i + 4));
    }
    return groups.join(' · ');
}

export function formatCountdown(remainingSeconds) {
    const clamped = Math.max(0, Math.floor(Number(remainingSeconds) || 0));
    const mins = String(Math.floor(clamped / 60)).padStart(2, '0');
    const secs = String(clamped % 60).padStart(2, '0');
    return `${mins}:${secs}`;
}

export function formatFileSize(bytes) {
    const n = Number(bytes) || 0;
    if (n <= 0) return '';
    if (n >= 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`;
    if (n >= 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${n} B`;
}

export const INITIAL_POLICY_PRESETS = [
    {
        id: 'primary_6_11',
        label: 'Tiểu học (6–11 tuổi) — Khuyến nghị',
        summary: '90 phút ngày thường · 120 phút cuối tuần · Chặn nội dung không phù hợp, bật tìm kiếm an toàn và giữ mở cổng trường học & tổng đài 111.',
        weekday_seconds: 5400,
        weekend_seconds: 7200,
    },
    {
        id: 'middle_12_15',
        label: 'THCS (12–15 tuổi)',
        summary: '120 phút ngày thường · 180 phút cuối tuần · Cân bằng học tập và giải trí, giữ mở cổng trường học & tổng đài 111.',
        weekday_seconds: 7200,
        weekend_seconds: 10800,
    },
];

export function buildInitialPolicyPayload(templatePolicy, presetId = 'primary_6_11') {
    const preset = INITIAL_POLICY_PRESETS.find(p => p.id === presetId) || INITIAL_POLICY_PRESETS[0];
    const p = structuredClone(templatePolicy);
    const now = new Date();
    p.policy_id = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : p.policy_id;
    p.policy_version = 1;
    p.issued_at = now.toISOString();
    p.expires_at = new Date(now.getTime() + 7 * 86400000).toISOString();
    p.daily_quotas = {
        weekday_seconds: preset.weekday_seconds,
        weekend_seconds: preset.weekend_seconds,
    };
    return p;
}

/**
 * Determine whether a binding flow completed by comparing current child devices
 * against the pre-binding snapshot.
 *
 * - In 'new' mode: any device ID not present in baselineIds means a new device enrolled.
 * - In 'repair' mode: the target device now has a newer last_seen timestamp than before
 *   re-pairing (or became freshly active after being revoked/re-paired).
 */
export function detectBindingCompletion({
    mode = 'new',
    baselineIds = [],
    repairDeviceId = null,
    repairBaselineSeen = null,
    devices = [],
} = {}) {
    const rows = Array.isArray(devices) ? devices : [];
    if (mode === 'repair' && repairDeviceId) {
        const match = rows.find(row => row.id === repairDeviceId);
        if (match && match.last_seen && (repairBaselineSeen == null || match.last_seen > repairBaselineSeen)) {
            return {bound: true, device: match};
        }
        return {bound: false, device: null};
    }
    const known = new Set(baselineIds);
    const added = rows.find(row => row && row.id && !known.has(row.id));
    if (added) return {bound: true, device: added};
    return {bound: false, device: null};
}

function copyText(text, onResult) {
    if (typeof navigator !== 'undefined' && navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        return navigator.clipboard.writeText(text).then(
            () => onResult(true),
            () => onResult(false),
        );
    }
    onResult(false);
    return Promise.resolve();
}

export class BindingViewController {
    constructor(container, {
        api,
        onClose,
        onCheckStatus,
        onOpenPolicy,
        onOpenPin,
        onPolicyPublished,
        onMessage,
        pollIntervalMs = 3000,
    }) {
        this.container = container;
        this.api = api;
        this.onClose = onClose;
        this.onCheckStatus = onCheckStatus;
        this.onOpenPolicy = onOpenPolicy;
        this.onOpenPin = onOpenPin;
        this.onPolicyPublished = onPolicyPublished;
        this.onMessage = onMessage || (() => {});
        this.pollIntervalMs = Number(pollIntervalMs) || 0;
        this.active = false;
        this.state = null;
        this._timer = null;
        this._pollTimer = null;
        this._pollInFlight = false;
        this._countdownEl = null;
        this._codeEl = null;
        this._regenBtn = null;
        this._statusWrap = null;
    }

    _clearTimer() {
        if (this._timer !== null) {
            clearInterval(this._timer);
            this._timer = null;
        }
    }

    _clearPoll() {
        if (this._pollTimer !== null) {
            clearInterval(this._pollTimer);
            this._pollTimer = null;
        }
        this._pollInFlight = false;
    }

    _startPoll() {
        this._clearPoll();
        if (!this.active || !this.state || this.state.boundDevice || !this.onCheckStatus || this.pollIntervalMs <= 0) {
            return;
        }
        this._pollTimer = setInterval(() => {
            if (!this.active || !this.state || this.state.boundDevice || this._pollInFlight) return;
            if (typeof document !== 'undefined' && document.hidden) return;
            this._pollInFlight = true;
            Promise.resolve(this.onCheckStatus())
                .then(devices => {
                    if (this.active) this.updateDevices(devices || []);
                })
                .catch(() => {})
                .finally(() => {
                    this._pollInFlight = false;
                });
        }, this.pollIntervalMs);
        if (typeof this._pollTimer?.unref === 'function') this._pollTimer.unref();
    }

    async open({childId, childName, mode = 'new', repairDeviceId = null, repairBaselineSeen = null, baselineIds = [], existingPairing = null}) {
        this._clearTimer();
        this._clearPoll();
        this.active = true;
        this.state = {
            childId,
            childName: childName || 'Hồ sơ trẻ',
            mode,
            repairDeviceId,
            repairBaselineSeen,
            baselineIds: [...baselineIds],
            info: null,
            code: existingPairing?.code || '',
            expiresAt: existingPairing ? Date.now() + (Number(existingPairing.expires_in) || 600) * 1000 : 0,
            boundDevice: null,
            policyTemplate: null,
            policyPreset: INITIAL_POLICY_PRESETS[0].id,
            policyPublished: false,
            publishingPolicy: false,
            policyError: '',
            checking: false,
            error: '',
        };
        this.render();

        const [infoResult, pairingResult] = await Promise.allSettled([
            this.api.call('server/binding-info'),
            existingPairing
                ? Promise.resolve(existingPairing)
                : this.api.call(
                    mode === 'repair' && repairDeviceId
                        ? `devices/${encodeURIComponent(repairDeviceId)}/pairing`
                        : `children/${encodeURIComponent(childId)}/pairing`,
                    {},
                ),
        ]);

        if (!this.active) return null;

        if (infoResult.status === 'fulfilled') {
            this.state.info = infoResult.value;
        } else {
            const fallbackOrigin = typeof location !== 'undefined' && location.origin ? location.origin : '';
            this.state.info = {
                kids_url: fallbackOrigin ? `${fallbackOrigin}/kids/` : '/kids/',
                server_api_url: fallbackOrigin ? `${fallbackOrigin}/api/v1` : '/api/v1',
                trust_configured: false,
                installer_available: false,
            };
        }

        if (pairingResult.status === 'fulfilled') {
            this.state.code = pairingResult.value.code;
            this.state.expiresAt = Date.now() + (Number(pairingResult.value.expires_in) || 600) * 1000;
            this.state.error = '';
        } else {
            this.state.error = pairingResult.reason?.message || 'Không thể tạo mã ghép đôi.';
        }

        this.render();
        this._startTimer();
        this._startPoll();
        return pairingResult.status === 'fulfilled' ? pairingResult.value : null;
    }

    async regenerateCode() {
        if (!this.active || !this.state) return;
        const {childId, mode, repairDeviceId} = this.state;
        const route = mode === 'repair' && repairDeviceId
            ? `devices/${encodeURIComponent(repairDeviceId)}/pairing`
            : `children/${encodeURIComponent(childId)}/pairing`;
        try {
            const result = await this.api.call(route, {});
            if (!this.active) return;
            this.state.code = result.code;
            this.state.expiresAt = Date.now() + (Number(result.expires_in) || 600) * 1000;
            this.state.error = '';
            this.render();
            this._startTimer();
            this._startPoll();
            this.onMessage('Đã tạo mã ghép đôi mới (hiệu lực 10 phút).', 'success');
        } catch (error) {
            this.onMessage(error.message, 'error');
        }
    }

    async _loadPolicyTemplate(deviceId) {
        if (!this.active || !this.state || !deviceId) return;
        try {
            const res = await this.api.call(`devices/${encodeURIComponent(deviceId)}/policy`);
            if (!this.active || !this.state || this.state.boundDevice?.id !== deviceId) return;
            this.state.policyTemplate = res?.policy || null;
            this.state.policyPublished = Boolean(res?.published);
            this.state.policyError = '';
            this.render();
        } catch (error) {
            if (!this.active || !this.state) return;
            this.state.policyError = error?.message || 'Không tải được mẫu quy tắc ban đầu.';
            this.render();
        }
    }

    async publishInitialPolicy() {
        if (!this.active || !this.state || !this.state.boundDevice || this.state.publishingPolicy) return false;
        const devId = this.state.boundDevice.id;
        this.state.publishingPolicy = true;
        this.state.policyError = '';
        this.render();
        try {
            let template = this.state.policyTemplate;
            if (!template) {
                const res = await this.api.call(`devices/${encodeURIComponent(devId)}/policy`);
                if (res?.published) {
                    this.state.policyPublished = true;
                    this.state.publishingPolicy = false;
                    this.render();
                    await this.onPolicyPublished?.(devId);
                    return true;
                }
                template = res?.policy;
            }
            if (!template) throw new Error('Không thể khởi tạo mẫu quy tắc ban đầu.');
            const payload = buildInitialPolicyPayload(template, this.state.policyPreset);
            await this.api.call(`devices/${encodeURIComponent(devId)}/policy`, payload, 'PUT');
            if (!this.active || !this.state) return true;
            this.state.policyPublished = true;
            this.state.publishingPolicy = false;
            this.state.policyError = '';
            this.render();
            this.onMessage('Đã áp dụng quy tắc bảo vệ ban đầu! Máy tính của con sẽ hoàn tất cài đặt trong giây lát.', 'success');
            await this.onPolicyPublished?.(devId);
            return true;
        } catch (error) {
            if (!this.active || !this.state) return false;
            this.state.publishingPolicy = false;
            this.state.policyError = error?.message || 'Không thể áp dụng quy tắc ban đầu.';
            this.onMessage(this.state.policyError, 'error');
            this.render();
            return false;
        }
    }

    updateDevices(devices) {
        if (!this.active || !this.state || this.state.boundDevice) return false;
        const outcome = detectBindingCompletion({
            mode: this.state.mode,
            baselineIds: this.state.baselineIds,
            repairDeviceId: this.state.repairDeviceId,
            repairBaselineSeen: this.state.repairBaselineSeen,
            devices,
        });
        if (outcome.bound) {
            this.state.boundDevice = outcome.device;
            this.state.policyPublished = outcome.device.latest_policy_version != null;
            this._clearTimer();
            this._clearPoll();
            this.render();
            if (!this.state.policyPublished) {
                this.onMessage('Máy tính của con đã ghép đôi! Hãy xác nhận áp dụng quy tắc ban đầu để hoàn tất.', 'success');
                this._loadPolicyTemplate(outcome.device.id);
            } else {
                this.onMessage('Thiết bị của con đã ghép đôi thành công!', 'success');
            }
            return true;
        }
        return false;
    }

    close() {
        this._clearTimer();
        this._clearPoll();
        this.active = false;
        this.state = null;
        this._countdownEl = null;
        this._codeEl = null;
        this._regenBtn = null;
        this._statusWrap = null;
        this.container.replaceChildren();
    }

    _startTimer() {
        this._clearTimer();
        if (!this.state || !this.state.expiresAt || this.state.boundDevice) return;
        this._updateCountdown();
        this._timer = setInterval(() => this._updateCountdown(), 1000);
        if (typeof this._timer?.unref === 'function') this._timer.unref();
    }

    _updateCountdown() {
        if (!this.state || !this._countdownEl) return;
        const remaining = Math.ceil((this.state.expiresAt - Date.now()) / 1000);
        if (remaining > 0) {
            this._countdownEl.textContent = `Còn ${formatCountdown(remaining)} · Mã dùng một lần`;
            this._countdownEl.setAttribute('data-expired', 'false');
        } else {
            this._countdownEl.textContent = 'Mã ghép đôi đã hết hạn.';
            this._countdownEl.setAttribute('data-expired', 'true');
            if (this._codeEl) this._codeEl.setAttribute('data-expired', 'true');
            if (this._regenBtn) this._regenBtn.className = 'binding-regen-btn';
            this._clearTimer();
        }
    }

    render() {
        if (!this.state) {
            this.container.replaceChildren();
            return;
        }
        const {
            childName, mode, info, code, boundDevice, error,
            policyPublished, publishingPolicy, policyError, policyPreset,
        } = this.state;
        const shell = node('div', undefined, {class: 'binding-shell'});

        // Top navigation bar: Back button + focused context pill
        const nav = node('div', undefined, {class: 'binding-nav'});
        const backBtn = node('button', '← Quay lại Bảng điều khiển', {
            type: 'button',
            id: 'binding-back',
            class: 'btn-secondary binding-back-btn',
        });
        backBtn.onclick = () => this.onClose?.();
        const who = node('span', `Hồ sơ: ${childName}`, {class: 'badge badge-neutral'});
        nav.append(backBtn, who);

        // Main centered card
        const card = node('article', undefined, {class: 'binding-card'});
        const title = mode === 'repair'
            ? 'Ghép đôi lại thiết bị'
            : 'Ghép đôi 2 bước';
        card.append(node('h2', title, {class: 'binding-title'}));
        if (mode === 'repair') {
            card.append(node('p', 'Phiên cũ đã được thu hồi. Hoàn tất 2 bước để kết nối lại.', {class: 'binding-subtitle'}));
        }

        // Bound state banner: either immediate Initial Policy Confirmation OR Complete
        if (boundDevice) {
            const successBox = node('div', undefined, {
                class: policyPublished ? 'binding-success' : 'binding-success binding-policy-confirm',
                role: 'status',
            });

            if (!policyPublished) {
                successBox.append(
                    node('h3', `✓ Đã kết nối thành công thiết bị của ${childName}`),
                    node('p', 'Máy tính của con đang chờ bộ quy tắc đầu tiên để hoàn tất thiết lập. Chọn mẫu phù hợp rồi xác nhận áp dụng ngay:'),
                );

                const presetWrap = node('div', undefined, {class: 'binding-preset-list'});
                for (const preset of INITIAL_POLICY_PRESETS) {
                    const labelEl = node('label', undefined, {
                        class: `binding-preset-item${policyPreset === preset.id ? ' is-selected' : ''}`,
                    });
                    const radio = node('input', undefined, {
                        type: 'radio',
                        name: 'binding-initial-preset',
                        value: preset.id,
                    });
                    radio.checked = policyPreset === preset.id;
                    radio.onchange = () => {
                        if (!this.state) return;
                        this.state.policyPreset = preset.id;
                        this.render();
                    };
                    const copy = node('div', undefined, {class: 'binding-preset-copy'});
                    copy.append(
                        node('strong', preset.label),
                        node('span', preset.summary, {class: 'muted'}),
                    );
                    labelEl.append(radio, copy);
                    presetWrap.append(labelEl);
                }
                successBox.append(presetWrap);

                if (policyError) {
                    successBox.append(node('p', policyError, {class: 'form-feedback', 'data-state': 'error', role: 'alert'}));
                }

                const actions = node('div', undefined, {class: 'binding-success-actions'});
                const publishBtn = node('button',
                    publishingPolicy ? 'Đang áp dụng quy tắc…' : 'Xác nhận & áp dụng quy tắc bảo vệ',
                    {type: 'button', id: 'binding-publish-initial'},
                );
                publishBtn.disabled = publishingPolicy;
                publishBtn.onclick = () => this.publishInitialPolicy();

                const customizeBtn = node('button', 'Tùy chỉnh chi tiết trước', {
                    type: 'button',
                    id: 'binding-customize-policy',
                    class: 'btn-secondary',
                });
                customizeBtn.onclick = () => this.onOpenPolicy?.(boundDevice.id);

                actions.append(publishBtn, customizeBtn);
                successBox.append(actions);
            } else {
                const devShort = boundDevice.name ? `${boundDevice.name} (${String(boundDevice.id || '').slice(0, 8)}…)` : `Thiết bị (${String(boundDevice.id || '').slice(0, 8)}…)`;
                successBox.append(
                    node('h3', `✓ Đã hoàn tất ghép đôi & bảo vệ cốt lõi cho ${childName}`),
                    node('p', `${devShort} đã nhận bộ quy tắc bảo vệ ban đầu và sẵn sàng hoạt động. Bước tiếp theo khuyên dùng: đặt mã PIN để mở Góc của con và kết nối Tiện ích Trình duyệt.`),
                );
                const actions = node('div', undefined, {class: 'binding-success-actions'});
                if (typeof this.onOpenPin === 'function') {
                    const pinBtn = node('button', 'Đặt mã PIN cho Góc của con', {
                        type: 'button',
                        id: 'binding-open-pin',
                    });
                    pinBtn.onclick = () => this.onOpenPin(boundDevice.id);
                    actions.append(pinBtn);
                } else {
                    const pinLink = node('a', 'Đặt mã PIN cho thiết bị này', {
                        href: `v1-auth.html?device_id=${encodeURIComponent(boundDevice.id)}`,
                        class: 'nav-link',
                    });
                    actions.append(pinLink);
                }
                const policyBtn = node('button', 'Xem & chỉnh quy tắc', {type: 'button', class: 'btn-secondary'});
                policyBtn.onclick = () => this.onOpenPolicy?.(boundDevice.id);
                const doneBtn = node('button', 'Quay lại Tổng quan', {type: 'button', class: 'btn-secondary'});
                doneBtn.onclick = () => this.onClose?.();
                actions.append(policyBtn, doneBtn);
                successBox.append(actions);
                const extHintUrl = info?.kids_url ? `${info.kids_url.replace(/\/+$/, '')}/#extension` : '/kids/#extension';
                const extNote = node('p', undefined, {class: 'muted', style: 'margin:10px 0 0;font-size:13px;'});
                extNote.append(
                    'Muốn bật bảo vệ trình duyệt trên Chrome/Edge? ',
                    node('a', 'Xem hướng dẫn cài đặt Tiện ích Trình duyệt →', {href: extHintUrl, target: '_blank', rel: 'noopener'}),
                );
                successBox.append(extNote);
            }
            card.append(successBox);
        }

        // Collapse completed pairing/install instructions once device is paired and initial policy is published
        const pairingFinished = Boolean(boundDevice && policyPublished);
        let stepsHost = card;
        if (pairingFinished) {
            const completedDisclosure = node('details', undefined, {
                class: 'tech-details binding-completed-review',
                id: 'binding-completed-steps',
            });
            completedDisclosure.append(node('summary', 'Xem lại hướng dẫn tải cài đặt & thông tin ghép đôi đã hoàn tất'));
            card.append(completedDisclosure);
            stepsHost = completedDisclosure;
        }

        // STEP 1: Desktop-to-desktop LAN download & out-of-band TLS trust verification
        const step1 = node('section', undefined, {class: 'binding-step', 'aria-label': 'Bước 1: Mở trang tải OGK-Agent trên máy tính của con và đối chiếu chứng chỉ'});
        const step1Head = node('div', undefined, {class: 'binding-step-head'});
        step1Head.append(
            node('span', '1', {class: 'step-badge', 'aria-hidden': 'true'}),
            node('p', 'Mở liên kết LAN dưới đây trên máy tính Windows của con để tải OGK-Agent', {class: 'binding-step-title'}),
        );
        step1.append(step1Head);

        const kidsUrl = info?.kids_url || '/kids/';
        step1.append(node(
            'p',
            'Không cần điện thoại hay quét mã: sao chép hoặc gõ địa chỉ bên dưới vào trình duyệt trên máy tính của con, tải bộ cài và gói tin cậy rồi đối chiếu mã chứng chỉ.',
            {class: 'binding-step-desc'},
        ));

        const urlRow = node('div', undefined, {class: 'binding-url-pill'});
        const urlLink = node('a', kidsUrl, {href: kidsUrl, target: '_blank', rel: 'noopener', class: 'binding-url-text'});
        const copyUrlBtn = node('button', 'Sao chép liên kết', {type: 'button', class: 'binding-copy-btn'});
        copyUrlBtn.onclick = () => copyText(kidsUrl, ok => {
            this.onMessage(ok ? `Đã sao chép liên kết cài đặt LAN: ${kidsUrl}` : `Mở liên kết trên máy con: ${kidsUrl}`, ok ? 'success' : 'info');
        });
        urlRow.append(urlLink, copyUrlBtn);
        step1.append(urlRow);

        // Out-of-band TLS fingerprint (grouped Safety Code + full SHA-256) + Installer SHA-256
        const verifyBox = node('div', undefined, {class: 'binding-verify'});
        if (info?.trust_configured && info.certificate_fingerprint) {
            const safetyCode = formatSafetyCode(info.certificate_fingerprint);
            if (safetyCode) {
                const safetyRow = node('div', undefined, {class: 'binding-verify-row'});
                const safetyText = node('div', undefined, {class: 'binding-verify-value'});
                safetyText.append(
                    node('span', 'Mã đối chiếu nhanh (16 ký tự đầu — dùng kèm vân tay đầy đủ bên dưới)', {class: 'binding-verify-label'}),
                    node('code', safetyCode, {class: 'binding-safety-code', id: 'binding-safety-code'}),
                );
                safetyRow.append(safetyText);
                verifyBox.append(safetyRow);
            }

            const fpRow = node('div', undefined, {class: 'binding-verify-row'});
            const fpText = node('div', undefined, {class: 'binding-verify-value'});
            fpText.append(
                node('span', 'Vân tay chứng chỉ TLS đầy đủ (SHA-256)', {class: 'binding-verify-label'}),
                node('code', info.certificate_fingerprint, {class: 'binding-hash'}),
            );
            const copyFp = node('button', 'Sao chép', {type: 'button', class: 'btn-secondary binding-mini-btn'});
            copyFp.onclick = () => copyText(info.certificate_fingerprint, ok => {
                this.onMessage(ok ? 'Đã sao chép vân tay SHA-256 chứng chỉ.' : 'Sao chép thủ công vân tay SHA-256 ở trên.', ok ? 'success' : 'info');
            });
            fpRow.append(fpText, copyFp);
            verifyBox.append(fpRow);
        } else {
            verifyBox.append(node('p', info?.trust_error
                ? `Lỗi gói tin cậy: ${info.trust_error}`
                : 'Chưa cấu hình chứng chỉ TLS.', {class: 'muted'}));
        }

        if (info?.installer_available && info.installer_sha256) {
            const instRow = node('div', undefined, {class: 'binding-verify-row'});
            const instText = node('div', undefined, {class: 'binding-verify-value'});
            const sizePart = formatFileSize(info.installer_size_bytes);
            instText.append(
                node('span', `SHA-256 ${info.installer_filename}${sizePart ? ` (${sizePart})` : ''}`, {class: 'binding-verify-label'}),
                node('code', info.installer_sha256, {class: 'binding-hash'}),
            );
            const copyInst = node('button', 'Sao chép', {type: 'button', class: 'btn-secondary binding-mini-btn'});
            copyInst.onclick = () => copyText(info.installer_sha256, ok => {
                this.onMessage(ok ? 'Đã sao chép SHA-256 bộ cài.' : 'Sao chép thủ công SHA-256 ở trên.', ok ? 'success' : 'info');
            });
            instRow.append(instText, copyInst);
            verifyBox.append(instRow);
        }
        step1.append(verifyBox);

        // Optional collapsed secondary QR convenience (never primary for desktop-to-desktop flow)
        const qrDetails = node('details', undefined, {class: 'tech-details binding-qr-optional', id: 'binding-qr-optional'});
        qrDetails.append(node('summary', 'Tùy chọn: Hiện mã QR để mở nhanh liên kết'));
        const qrFrame = node('div', undefined, {class: 'binding-qr-frame'});
        if (!info) {
            qrFrame.append(node('div', undefined, {class: 'skeleton', style: 'width:140px;height:140px;border-radius:10px;'}));
        } else {
            try {
                qrFrame.append(renderQrSvg(kidsUrl, {label: `Mã QR mở trang cài đặt ${kidsUrl}`}));
            } catch {
                qrFrame.append(node('p', 'Mở liên kết LAN ở trên trên trình duyệt máy con.', {class: 'muted'}));
            }
        }
        qrDetails.append(qrFrame);
        step1.append(qrDetails);
        stepsHost.append(step1);

        // STEP 2: One-time 10-minute binding code
        const step2 = node('section', undefined, {class: 'binding-step', 'aria-label': 'Bước 2: Nhập mã ghép đôi trên máy con'});
        const step2Head = node('div', undefined, {class: 'binding-step-head'});
        step2Head.append(
            node('span', '2', {class: 'step-badge', 'aria-hidden': 'true'}),
            node('p', 'Mở OGK-Agent trên máy con và nhập mã ghép đôi', {class: 'binding-step-title'}),
        );
        step2.append(step2Head);

        if (error) {
            step2.append(node('p', error, {class: 'form-feedback', 'data-state': 'error', role: 'alert'}));
        } else if (!code) {
            step2.append(node('div', undefined, {class: 'skeleton', style: 'width:220px;height:52px;margin:10px auto;'}));
        } else {
            const codeWrap = node('div', undefined, {class: 'binding-code-wrap'});
            const codeEl = node('p', formatPairingCode(code), {class: 'binding-code', id: 'binding-code-value'});
            this._codeEl = codeEl;
            const copyCodeBtn = node('button', 'Sao chép mã', {type: 'button', class: 'btn-secondary binding-copy-btn'});
            copyCodeBtn.onclick = () => copyText(code, ok => {
                this.onMessage(ok ? 'Đã sao chép mã ghép đôi 8 ký tự.' : 'Nhập trực tiếp mã ghép đôi hiển thị trên màn hình.', ok ? 'success' : 'info');
            });
            codeWrap.append(codeEl, copyCodeBtn);
            step2.append(codeWrap);

            const remaining = Math.ceil((this.state.expiresAt - Date.now()) / 1000);
            const countdown = node('p',
                remaining > 0
                    ? `Còn ${formatCountdown(remaining)} · Mã dùng một lần`
                    : 'Mã ghép đôi đã hết hạn.',
                {class: 'binding-countdown', id: 'binding-countdown', 'data-expired': remaining > 0 ? 'false' : 'true'},
            );
            this._countdownEl = countdown;
            step2.append(countdown);
        }

        const regenWrap = node('div', undefined, {class: 'binding-regen-wrap'});
        const regenBtn = node('button', 'Tạo mã mới', {
            type: 'button',
            id: 'binding-regenerate',
            class: 'btn-secondary binding-regen-btn',
        });
        regenBtn.onclick = () => this.regenerateCode();
        this._regenBtn = regenBtn;
        regenWrap.append(regenBtn);
        step2.append(regenWrap);
        stepsHost.append(step2);

        // Footer: Live auto-polling indicator + manual Check binding status (hidden once pairing & policy are complete)
        if (!pairingFinished) {
            const footer = node('div', undefined, {class: 'binding-footer'});
            const checkBtn = node('button', 'Kiểm tra trạng thái ghép đôi ngay', {
                type: 'button',
                id: 'binding-check-status',
                class: 'binding-check-link',
            });
            const statusHint = node('p',
                boundDevice
                    ? 'Đã kết nối thiết bị mới — đang chờ bạn xác nhận quy tắc ban đầu ở trên.'
                    : (this.pollIntervalMs > 0 ? 'Đang tự động kiểm tra kết nối từ máy con mỗi 3 giây…' : ''),
                {class: 'muted binding-status-hint', role: 'status', 'aria-live': 'polite'},
            );
            this._statusWrap = statusHint;
            checkBtn.onclick = async () => {
                if (!this.active) return;
                checkBtn.disabled = true;
                statusHint.textContent = 'Đang kiểm tra kết nối từ máy con…';
                try {
                    const devices = await this.onCheckStatus?.();
                    const found = this.updateDevices(devices || []);
                    if (!found && this.active && this._statusWrap) {
                        this._statusWrap.textContent = 'Chưa thấy thiết bị mới. Đảm bảo máy con đã hoàn tất OGK-Agent Setup và thử lại.';
                    }
                } catch (err) {
                    if (this.active && this._statusWrap) {
                        this._statusWrap.textContent = err.message || 'Không kiểm tra được trạng thái thiết bị.';
                    }
                } finally {
                    checkBtn.disabled = false;
                }
            };
            footer.append(checkBtn, statusHint);
            card.append(footer);
        }

        shell.append(nav, card);
        this.container.replaceChildren(shell);
    }
}
