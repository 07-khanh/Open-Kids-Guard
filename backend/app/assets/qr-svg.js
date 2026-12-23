/**
 * Zero-dependency, offline ISO/IEC 18004 QR Code (Versions 1-6, ECC-M, Byte mode)
 * rendered purely via DOM SVG nodes (no innerHTML, no external network calls).
 */

const VERSIONS_M = [
    {version: 1, size: 21, totalData: 16, blocks: 1, dataPerBlock: 16, eccPerBlock: 10, align: []},
    {version: 2, size: 25, totalData: 28, blocks: 1, dataPerBlock: 28, eccPerBlock: 16, align: [6, 18]},
    {version: 3, size: 29, totalData: 44, blocks: 1, dataPerBlock: 44, eccPerBlock: 26, align: [6, 22]},
    {version: 4, size: 33, totalData: 64, blocks: 2, dataPerBlock: 32, eccPerBlock: 18, align: [6, 26]},
    {version: 5, size: 37, totalData: 86, blocks: 2, dataPerBlock: 43, eccPerBlock: 24, align: [6, 30]},
    {version: 6, size: 41, totalData: 108, blocks: 4, dataPerBlock: 27, eccPerBlock: 16, align: [6, 34]},
];

const EXP = new Uint8Array(512);
const LOG = new Uint8Array(256);
{
    let x = 1;
    for (let i = 0; i < 255; i++) {
        EXP[i] = x;
        LOG[x] = i;
        x <<= 1;
        if (x & 0x100) x ^= 0x11d;
    }
    for (let i = 255; i < 512; i++) EXP[i] = EXP[i - 255];
}

function gfMul(a, b) {
    return a === 0 || b === 0 ? 0 : EXP[LOG[a] + LOG[b]];
}

function rsGenerator(degree) {
    let poly = [1];
    for (let i = 0; i < degree; i++) {
        const next = new Array(poly.length + 1).fill(0);
        const factor = EXP[i];
        for (let j = 0; j < poly.length; j++) {
            next[j] ^= poly[j];
            next[j + 1] ^= gfMul(poly[j], factor);
        }
        poly = next;
    }
    return poly;
}

function rsRemainder(data, eccLen) {
    const gen = rsGenerator(eccLen);
    const rem = new Uint8Array(eccLen);
    for (const byte of data) {
        const factor = byte ^ rem[0];
        rem.copyWithin(0, 1);
        rem[eccLen - 1] = 0;
        if (factor !== 0) {
            for (let i = 0; i < eccLen; i++) rem[i] ^= gfMul(gen[i + 1], factor);
        }
    }
    return rem;
}

function encodeBytes(text) {
    if (typeof TextEncoder !== 'undefined') return new TextEncoder().encode(text);
    return Uint8Array.from([...text].map(ch => ch.charCodeAt(0) & 0xff));
}

function selectSpec(byteLength) {
    const spec = VERSIONS_M.find(item => byteLength <= item.totalData - 2);
    if (!spec) throw new RangeError(`QR payload too long (${byteLength} bytes; max 106)`);
    return spec;
}

function buildCodewords(bytes, spec) {
    const bits = [];
    const pushBits = (val, count) => {
        for (let i = count - 1; i >= 0; i--) bits.push((val >>> i) & 1);
    };
    pushBits(0b0100, 4); // Byte mode
    pushBits(bytes.length, 8);
    for (const b of bytes) pushBits(b, 8);
    const totalBits = spec.totalData * 8;
    pushBits(0, Math.min(4, totalBits - bits.length));
    while (bits.length % 8 !== 0) bits.push(0);
    const data = new Uint8Array(spec.totalData);
    for (let i = 0; i < bits.length / 8; i++) {
        let v = 0;
        for (let b = 0; b < 8; b++) v = (v << 1) | bits[i * 8 + b];
        data[i] = v;
    }
    const pads = [0xec, 0x11];
    let padIdx = 0;
    for (let i = bits.length / 8; i < spec.totalData; i++) {
        data[i] = pads[padIdx++ & 1];
    }

    const dataBlocks = [];
    const eccBlocks = [];
    for (let b = 0; b < spec.blocks; b++) {
        const start = b * spec.dataPerBlock;
        const slice = data.subarray(start, start + spec.dataPerBlock);
        dataBlocks.push(slice);
        eccBlocks.push(rsRemainder(slice, spec.eccPerBlock));
    }

    const out = [];
    for (let i = 0; i < spec.dataPerBlock; i++) {
        for (let b = 0; b < spec.blocks; b++) out.push(dataBlocks[b][i]);
    }
    for (let i = 0; i < spec.eccPerBlock; i++) {
        for (let b = 0; b < spec.blocks; b++) out.push(eccBlocks[b][i]);
    }
    return Uint8Array.from(out);
}

function formatBitsFor(mask) {
    // ECC Level M = 00
    const data = (0b00 << 3) | (mask & 7);
    let rem = data << 10;
    for (let i = 14; i >= 10; i--) {
        if ((rem >>> i) & 1) rem ^= 0x537 << (i - 10);
    }
    return ((data << 10) | rem) ^ 0x5412;
}

const MASK_FNS = [
    (r, c) => (r + c) % 2 === 0,
    (r) => r % 2 === 0,
    (_r, c) => c % 3 === 0,
    (r, c) => (r + c) % 3 === 0,
    (r, c) => (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0,
    (r, c) => ((r * c) % 2) + ((r * c) % 3) === 0,
    (r, c) => (((r * c) % 2) + ((r * c) % 3)) % 2 === 0,
    (r, c) => (((r + c) % 2) + ((r * c) % 3)) % 2 === 0,
];

function createBaseMatrix(spec) {
    const n = spec.size;
    const grid = Array.from({length: n}, () => new Int8Array(n));
    const fixed = Array.from({length: n}, () => new Uint8Array(n));

    const setFixed = (r, c, dark) => {
        if (r < 0 || c < 0 || r >= n || c >= n) return;
        grid[r][c] = dark ? 1 : 0;
        fixed[r][c] = 1;
    };

    const drawFinder = (top, left) => {
        for (let dr = -1; dr <= 7; dr++) {
            for (let dc = -1; dc <= 7; dc++) {
                const r = top + dr;
                const c = left + dc;
                if (r < 0 || c < 0 || r >= n || c >= n) continue;
                const inOuter = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
                const onBorder = dr === 0 || dr === 6 || dc === 0 || dc === 6;
                const inCenter = dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4;
                setFixed(r, c, inOuter && (onBorder || inCenter));
            }
        }
    };

    drawFinder(0, 0);
    drawFinder(0, n - 7);
    drawFinder(n - 7, 0);

    for (const r of spec.align) {
        for (const c of spec.align) {
            if (fixed[r][c]) continue;
            for (let dr = -2; dr <= 2; dr++) {
                for (let dc = -2; dc <= 2; dc++) {
                    const dist = Math.max(Math.abs(dr), Math.abs(dc));
                    setFixed(r + dr, c + dc, dist === 0 || dist === 2);
                }
            }
        }
    }

    for (let i = 8; i < n - 8; i++) {
        setFixed(6, i, i % 2 === 0);
        setFixed(i, 6, i % 2 === 0);
    }

    // Reserve format information cells + dark module.
    for (let i = 0; i <= 8; i++) {
        if (i !== 6) {
            setFixed(8, i, false);
            setFixed(i, 8, false);
        }
    }
    for (let i = n - 8; i < n; i++) {
        setFixed(8, i, false);
        setFixed(i, 8, false);
    }
    setFixed(n - 8, 8, true);

    return {grid, fixed};
}

function writeFormat(grid, mask) {
    const n = grid.length;
    const bits = formatBitsFor(mask);
    const bit = pos => (bits >>> pos) & 1;

    const rowCols = [0, 1, 2, 3, 4, 5, 7, 8];
    for (let i = 0; i < rowCols.length; i++) grid[8][rowCols[i]] = bit(14 - i);
    const colRows = [7, 5, 4, 3, 2, 1, 0];
    for (let i = 0; i < colRows.length; i++) grid[colRows[i]][8] = bit(6 - i);

    for (let i = 0; i < 7; i++) grid[n - 1 - i][8] = bit(14 - i);
    for (let i = 0; i < 8; i++) grid[8][n - 8 + i] = bit(7 - i);
}

function placeData(grid, fixed, codewords) {
    const n = grid.length;
    let bitIdx = 0;
    const totalBits = codewords.length * 8;
    let upward = true;

    for (let col = n - 1; col > 0; col -= 2) {
        if (col === 6) col--;
        for (let step = 0; step < n; step++) {
            const row = upward ? n - 1 - step : step;
            for (let dx = 0; dx < 2; dx++) {
                const c = col - dx;
                if (fixed[row][c]) continue;
                const val = bitIdx < totalBits
                    ? (codewords[bitIdx >>> 3] >>> (7 - (bitIdx & 7))) & 1
                    : 0;
                grid[row][c] = val;
                bitIdx++;
            }
        }
        upward = !upward;
    }
}

function penalty(grid) {
    const n = grid.length;
    let score = 0;
    let darkCount = 0;

    for (let r = 0; r < n; r++) {
        let runColor = grid[r][0];
        let runLen = 1;
        for (let c = 0; c < n; c++) {
            if (grid[r][c]) darkCount++;
            if (c > 0) {
                if (grid[r][c] === runColor) {
                    runLen++;
                } else {
                    if (runLen >= 5) score += 3 + (runLen - 5);
                    runColor = grid[r][c];
                    runLen = 1;
                }
            }
        }
        if (runLen >= 5) score += 3 + (runLen - 5);
    }

    for (let c = 0; c < n; c++) {
        let runColor = grid[0][c];
        let runLen = 1;
        for (let r = 1; r < n; r++) {
            if (grid[r][c] === runColor) {
                runLen++;
            } else {
                if (runLen >= 5) score += 3 + (runLen - 5);
                runColor = grid[r][c];
                runLen = 1;
            }
        }
        if (runLen >= 5) score += 3 + (runLen - 5);
    }

    for (let r = 0; r < n - 1; r++) {
        for (let c = 0; c < n - 1; c++) {
            const v = grid[r][c];
            if (v === grid[r][c + 1] && v === grid[r + 1][c] && v === grid[r + 1][c + 1]) score += 3;
        }
    }

    const ratio = Math.abs((darkCount * 100) / (n * n) - 50);
    score += Math.floor(ratio / 5) * 10;
    return score;
}

export function generateQrMatrix(text) {
    const bytes = encodeBytes(String(text || ''));
    const spec = selectSpec(bytes.length);
    const codewords = buildCodewords(bytes, spec);
    const {grid: base, fixed} = createBaseMatrix(spec);
    placeData(base, fixed, codewords);

    let bestGrid = null;
    let bestScore = Infinity;
    let bestMask = 0;

    for (let mask = 0; mask < 8; mask++) {
        const candidate = base.map(row => Int8Array.from(row));
        const fn = MASK_FNS[mask];
        for (let r = 0; r < spec.size; r++) {
            for (let c = 0; c < spec.size; c++) {
                if (!fixed[r][c] && fn(r, c)) candidate[r][c] ^= 1;
            }
        }
        writeFormat(candidate, mask);
        const score = penalty(candidate);
        if (score < bestScore) {
            bestScore = score;
            bestGrid = candidate;
            bestMask = mask;
        }
    }

    return {version: spec.version, size: spec.size, mask: bestMask, matrix: bestGrid};
}

function createSvgElement(tag, attrs = {}) {
    const el = typeof document.createElementNS === 'function'
        ? document.createElementNS('http://www.w3.org/2000/svg', tag)
        : document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    return el;
}

export function renderQrSvg(text, {quietZone = 4, label = 'QR code'} = {}) {
    const {size, matrix} = generateQrMatrix(text);
    const total = size + quietZone * 2;
    const parts = [];
    for (let r = 0; r < size; r++) {
        for (let c = 0; c < size; c++) {
            if (matrix[r][c]) {
                parts.push(`M${c + quietZone} ${r + quietZone}h1v1h-1z`);
            }
        }
    }
    const svg = createSvgElement('svg', {
        viewBox: `0 0 ${total} ${total}`,
        role: 'img',
        'aria-label': label,
        class: 'qr-svg',
        'shape-rendering': 'crispEdges',
    });
    svg.append(
        createSvgElement('rect', {x: 0, y: 0, width: total, height: total, fill: '#ffffff'}),
        createSvgElement('path', {d: parts.join(''), fill: '#132a3e'}),
    );
    return svg;
}
