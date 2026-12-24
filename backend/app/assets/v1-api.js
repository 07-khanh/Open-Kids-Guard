// One same-origin API helper; session/CSRF secrets stay in memory.
// Never silently retry write requests (POST/PUT/PATCH/DELETE), which risks duplicates.
export class APIError extends Error {
    constructor(message, {status = null, detail = null, kind = 'http'} = {}) {
        super(message);
        this.name = 'APIError';
        this.status = status;
        this.detail = detail;
        this.kind = kind;
    }
}
export function isStaleSessionError(error) {
    return error?.kind === 'session' || error?.kind === 'csrf';
}
export function formatAPIError(status, detail) {
    let raw = null;
    if (typeof detail === 'string' && detail.trim()) {
        raw = detail.trim();
    } else if (Array.isArray(detail) && detail.length) {
        const parts = detail.slice(0, 3).map(entry => {
            if (typeof entry === 'string') return entry;
            if (!entry || typeof entry !== 'object') return '';
            const loc = Array.isArray(entry.loc)
                ? entry.loc.filter(p => p !== 'body').join('.')
                : '';
            const msg = typeof entry.msg === 'string' ? entry.msg.trim() : '';
            return loc && msg ? `${loc}: ${msg}` : (msg || loc);
        }).filter(Boolean);
        if (parts.length) raw = parts.join('; ');
    }
    if (status === 401) {
        return {
            kind: 'session',
            message: `401: ${raw || 'Phiên đăng nhập đã hết hạn'} — chưa có dữ liệu nào được gửi đi. Vui lòng đăng nhập lại trong thẻ này.`,
        };
    }
    if (status === 403 && raw && /(csrf|session required|child session|parent required)/i.test(raw)) {
        return {
            kind: 'csrf',
            message: `403: ${raw} — phiên làm việc của thẻ này đã cũ (do thẻ khác vừa đăng nhập hoặc đăng xuất). Chưa có dữ liệu nào được gửi đi; vui lòng đăng nhập lại.`,
        };
    }
    if (status === 403) {
        return {
            kind: 'forbidden',
            message: `403: ${raw || 'Bạn không có quyền thực hiện thao tác này.'}`,
        };
    }
    if (status === 422) {
        return {
            kind: 'validation',
            message: `422: ${raw || 'Vui lòng kiểm tra lại thông tin đã nhập và thử lại.'}`,
        };
    }
    if (status >= 500) {
        return {
            kind: 'server',
            message: `${status}: ${raw || 'Lỗi máy chủ'}. Trạng thái gửi chưa xác định — hãy làm mới dữ liệu trước khi thử lại để tránh trùng lặp.`,
        };
    }
    return {
        kind: 'http',
        message: `${status}: ${raw || 'Không thể hoàn tất yêu cầu. Hãy kiểm tra lại thông tin hoặc đăng nhập lại.'}`,
    };
}
export class API {
    constructor() { this.csrf = null; }
    async call(path, body, method = body === undefined ? 'GET' : 'POST') {
        let response;
        try {
            response = await fetch('/api/v1/' + path, {
                method, credentials: 'same-origin', headers: {'Content-Type': 'application/json',
                    ...(this.csrf ? {'X-CSRF-Token': this.csrf} : {})},
                body: body === undefined ? undefined : JSON.stringify(body)
            });
        } catch (cause) {
            throw new APIError(
                'Lỗi kết nối: không thể liên hệ máy chủ gia đình. Trạng thái gửi chưa xác định — hãy làm mới dữ liệu trước khi thử lại để tránh trùng lặp.',
                {status: null, detail: cause?.message || 'network_error', kind: 'network'}
            );
        }
        if (!response.ok) {
            let detail = null;
            try { detail = (await response.json()).detail ?? null; } catch {}
            const formatted = formatAPIError(response.status, detail);
            throw new APIError(formatted.message, {status: response.status, detail, kind: formatted.kind});
        }
        return response.status === 204 ? null : response.json();
    }
    async login(path, values) { const result = await this.call(path, values); this.csrf = result.csrf_token; }
    async logout() {
        try {
            if (this.csrf) await this.call('auth/logout', {});
        } catch (err) {
            if (!isStaleSessionError(err)) throw err;
        } finally {
            this.csrf = null;
        }
    }
}
export const node = (tag, text, attributes = {}) => {
    const value = document.createElement(tag);
    if (text !== undefined) value.textContent = text;
    for (const [key, item] of Object.entries(attributes)) value.setAttribute(key, item);
    return value;
};
export function table(headers, rows) {
    const value = node('table'), head = node('tr');
    headers.forEach(label => head.append(node('th', label)));
    const thead = node('thead'); thead.append(head); value.append(thead);
    const body = node('tbody');
    rows.forEach(row => { const tr = node('tr'); row.forEach(cell => {
        const td = node('td'); td.append(cell instanceof Node ? cell : document.createTextNode(String(cell ?? '—'))); tr.append(td);
    }); body.append(tr); });
    value.append(body); return value;
}
export async function pages(api, path) {
    const result = [];
    for (let offset = 0; ; offset += 100) {
        const rows = await api.call(`${path}?offset=${offset}`);
        result.push(...rows); if (rows.length < 100) return result;
    }
}
