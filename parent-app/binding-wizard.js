import {node} from '/assets/v1-api.js';
import {renderQrSvg} from '/assets/qr-svg.js';

export function formatPairingCode(code) {
    const cleaned = String(code || '').trim().toUpperCase().replace(/[^A-Z0-9]/g, '');
    if (cleaned.length === 8) return `${cleaned.slice(0, 4)} ${cleaned.slice(4)}`;
    return cleaned;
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
    constructor(container, {api, onClose, onCheckStatus, onOpenPolicy, onMessage}) {
        this.container = container;
        this.api = api;
        this.onClose = onClose;
        this.onCheckStatus = onCheckStatus;
        this.onOpenPolicy = onOpenPolicy;
        this.onMessage = onMessage || (() => {});
        this.active = false;
        this.state = null;
        this._timer = null;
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

    async open({childId, childName, mode = 'new', repairDeviceId = null, repairBaselineSeen = null, baselineIds = [], existingPairing = null}) {
        this._clearTimer();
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
            this.onMessage('Đã tạo mã ghép đôi mới (hiệu lực 10 phút).', 'success');
        } catch (error) {
            this.onMessage(error.message, 'error');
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
            this._clearTimer();
            this.render();
            this.onMessage('Thiết bị của con đã ghép đôi thành công!', 'success');
            return true;
        }
        return false;
    }

    close() {
        this._clearTimer();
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
        const {childName, mode, info, code, boundDevice, error} = this.state;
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

        // Bound success state banner (when detected)
        if (boundDevice) {
            const successBox = node('div', undefined, {class: 'binding-success', role: 'status'});
            const shortId = String(boundDevice.id).slice(0, 8);
            successBox.append(
                node('h3', `✓ Đã ghép đôi thành công: Máy ${shortId}…`),
                node('p', 'Bước tiếp theo: phát hành Chính sách v1 (hạn mức & lịch tuần) để dịch vụ OGK-Agent hoàn tất khởi tạo, và đặt mã PIN cho cổng minh bạch của con.'),
            );
            const actions = node('div', undefined, {class: 'binding-success-actions'});
            const policyBtn = node('button', 'Phát hành Chính sách v1 ngay', {type: 'button'});
            policyBtn.onclick = () => this.onOpenPolicy?.(boundDevice.id);
            const pinLink = node('a', 'Đặt mã PIN cho thiết bị này', {
                href: `v1-auth.html?device_id=${encodeURIComponent(boundDevice.id)}`,
                class: 'nav-link',
            });
            const doneBtn = node('button', 'Quay lại Tổng quan', {type: 'button', class: 'btn-secondary'});
            doneBtn.onclick = () => this.onClose?.();
            actions.append(policyBtn, pinLink, doneBtn);
            successBox.append(actions);
            card.append(successBox);
        }

        // STEP 1: Download OGK-Agent & verify initial TLS trust
        const step1 = node('section', undefined, {class: 'binding-step', 'aria-label': 'Bước 1: Tải OGK-Agent và đối chiếu tin cậy'});
        const step1Head = node('div', undefined, {class: 'binding-step-head'});
        step1Head.append(
            node('span', '1', {class: 'step-badge', 'aria-hidden': 'true'}),
            node('p', 'Quét mã QR hoặc mở liên kết LAN trên máy con để tải OGK-Agent', {class: 'binding-step-title'}),
        );
        step1.append(step1Head);

        const kidsUrl = info?.kids_url || '/kids/';
        const qrFrame = node('div', undefined, {class: 'binding-qr-frame'});
        if (!info) {
            qrFrame.append(node('div', undefined, {class: 'skeleton', style: 'width:150px;height:150px;border-radius:10px;'}));
        } else {
            try {
                qrFrame.append(renderQrSvg(kidsUrl, {label: `Mã QR mở trang cài đặt ${kidsUrl}`}));
            } catch {
                qrFrame.append(node('p', 'Mở liên kết LAN bên dưới trên trình duyệt máy con.', {class: 'muted'}));
            }
        }
        step1.append(qrFrame);

        const urlRow = node('div', undefined, {class: 'binding-url-pill'});
        const urlLink = node('a', kidsUrl, {href: kidsUrl, target: '_blank', rel: 'noopener', class: 'binding-url-text'});
        const copyUrlBtn = node('button', 'Sao chép liên kết', {type: 'button', class: 'btn-secondary binding-copy-btn'});
        copyUrlBtn.onclick = () => copyText(kidsUrl, ok => {
            this.onMessage(ok ? `Đã sao chép liên kết cài đặt LAN: ${kidsUrl}` : `Mở liên kết trên máy con: ${kidsUrl}`, ok ? 'success' : 'info');
        });
        urlRow.append(urlLink, copyUrlBtn);
        step1.append(urlRow);

        // Out-of-band TLS fingerprint + Installer SHA-256 verification strip
        const verifyBox = node('div', undefined, {class: 'binding-verify'});
        if (info?.trust_configured && info.certificate_fingerprint) {
            const fpRow = node('div', undefined, {class: 'binding-verify-row'});
            const fpText = node('div', undefined, {class: 'binding-verify-value'});
            fpText.append(
                node('span', 'Vân tay chứng chỉ TLS (SHA-256)', {class: 'binding-verify-label'}),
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
        card.append(step1);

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
        card.append(step2);

        // Footer: Check binding status
        const footer = node('div', undefined, {class: 'binding-footer'});
        const checkBtn = node('button', 'Kiểm tra trạng thái ghép đôi', {
            type: 'button',
            id: 'binding-check-status',
            class: 'binding-check-link',
        });
        const statusHint = node('p',
            boundDevice ? 'Đã kết nối thiết bị mới.' : '',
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

        shell.append(nav, card);
        this.container.replaceChildren(shell);
    }
}
