// One same-origin API helper; session/CSRF secrets stay in memory.
export class API {
    constructor() { this.csrf = null; }
    async call(path, body, method = body === undefined ? 'GET' : 'POST') {
        const response = await fetch('/api/v1/' + path, {
            method, credentials: 'same-origin', headers: {'Content-Type': 'application/json',
                ...(this.csrf ? {'X-CSRF-Token': this.csrf} : {})},
            body: body === undefined ? undefined : JSON.stringify(body)
        });
        if (!response.ok) {
            let detail;
            try { detail = (await response.json()).detail; } catch {}
            throw Error(`${response.status}: ${typeof detail === 'string' ? detail : 'Request failed. Check the fields and sign in again if your session expired.'}`);
        }
        return response.status === 204 ? null : response.json();
    }
    async login(path, values) { const result = await this.call(path, values); this.csrf = result.csrf_token; }
    async logout() { await this.call('auth/logout', {}); this.csrf = null; }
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
