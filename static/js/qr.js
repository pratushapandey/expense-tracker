// Small QR code generator: byte mode, medium error correction, versions 1-20.
// QR.draw(canvas, text) draws a code; it throws if the text is too long.
const QR = (() => {
    const ECC_PER_BLOCK = [0, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26];
    const BLOCKS = [0, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16];

    /* Reed-Solomon error correction over GF(256) */
    const multiply = (x, y) => {
        let z = 0;
        for (let i = 7; i >= 0; i--) {
            z = (z << 1) ^ ((z >>> 7) * 0x11d);
            z ^= ((y >>> i) & 1) * x;
        }
        return z;
    };

    const divisor = degree => {
        const result = new Array(degree).fill(0);
        result[degree - 1] = 1;
        let root = 1;
        for (let i = 0; i < degree; i++) {
            for (let j = 0; j < degree; j++) {
                result[j] = multiply(result[j], root);
                if (j + 1 < degree) result[j] ^= result[j + 1];
            }
            root = multiply(root, 2);
        }
        return result;
    };

    const remainder = (data, div) => {
        const result = div.map(() => 0);
        for (const byte of data) {
            const factor = byte ^ result.shift();
            result.push(0);
            div.forEach((d, i) => { result[i] ^= multiply(d, factor); });
        }
        return result;
    };

    // Data and error correction modules available in a version.
    const rawModules = v => {
        let n = (16 * v + 128) * v + 64;
        if (v >= 2) {
            const align = Math.floor(v / 7) + 2;
            n -= (25 * align - 10) * align - 55;
            if (v >= 7) n -= 36;
        }
        return n;
    };
    const dataBytes = v => Math.floor(rawModules(v) / 8) - ECC_PER_BLOCK[v] * BLOCKS[v];

    const encode = (bytes, v) => {
        const bits = [];
        const push = (value, length) => { for (let i = length - 1; i >= 0; i--) bits.push((value >>> i) & 1); };
        const capacity = dataBytes(v) * 8;
        push(4, 4);
        push(bytes.length, v < 10 ? 8 : 16);
        bytes.forEach(b => push(b, 8));
        push(0, Math.min(4, capacity - bits.length));
        push(0, (8 - (bits.length % 8)) % 8);
        for (let pad = 0xec; bits.length < capacity; pad ^= 0xec ^ 0x11) push(pad, 8);

        const data = [];
        for (let i = 0; i < bits.length; i += 8) data.push(parseInt(bits.slice(i, i + 8).join(''), 2));

        const total = Math.floor(rawModules(v) / 8);
        const shortBlocks = BLOCKS[v] - (total % BLOCKS[v]);
        const shortLength = Math.floor(total / BLOCKS[v]) - ECC_PER_BLOCK[v];
        const div = divisor(ECC_PER_BLOCK[v]);
        const blocks = [];
        for (let i = 0, at = 0; i < BLOCKS[v]; i++) {
            const length = shortLength + (i < shortBlocks ? 0 : 1);
            const chunk = data.slice(at, at + length);
            at += length;
            blocks.push({ chunk, ecc: remainder(chunk, div) });
        }

        const out = [];
        for (let i = 0; i <= shortLength; i++) blocks.forEach(b => { if (i < b.chunk.length) out.push(b.chunk[i]); });
        for (let i = 0; i < ECC_PER_BLOCK[v]; i++) blocks.forEach(b => out.push(b.ecc[i]));
        return out;
    };

    const MASKS = [
        (x, y) => (x + y) % 2, (x, y) => y % 2, x => x % 3, (x, y) => (x + y) % 3,
        (x, y) => (Math.floor(x / 3) + Math.floor(y / 2)) % 2,
        (x, y) => ((x * y) % 2) + ((x * y) % 3),
        (x, y) => (((x * y) % 2) + ((x * y) % 3)) % 2,
        (x, y) => (((x + y) % 2) + ((x * y) % 3)) % 2,
    ];

    const penalty = grid => {
        const size = grid.length;
        let score = 0;
        const scan = line => {
            let run = 1;
            for (let i = 1; i <= size; i++) {
                if (i < size && line[i] === line[i - 1]) { run++; continue; }
                if (run >= 5) score += run - 2;
                run = 1;
            }
            const text = line.map(Number).join('');
            for (let i = 0; i + 11 <= size; i++) {
                const part = text.slice(i, i + 11);
                if (part === '10111010000' || part === '00001011101') score += 40;
            }
        };
        grid.forEach(scan);
        for (let x = 0; x < size; x++) scan(grid.map(row => row[x]));
        for (let y = 0; y + 1 < size; y++) for (let x = 0; x + 1 < size; x++) {
            const c = grid[y][x];
            if (c === grid[y][x + 1] && c === grid[y + 1][x] && c === grid[y + 1][x + 1]) score += 3;
        }
        const dark = grid.flat().filter(Boolean).length;
        return score + Math.floor(Math.abs(dark * 20 - size * size * 10) / (size * size)) * 10;
    };

    const matrix = text => {
        const bytes = [...new TextEncoder().encode(text)];
        let v = 1;
        while (v <= 20 && 4 + (v < 10 ? 8 : 16) + bytes.length * 8 > dataBytes(v) * 8) v++;
        if (v > 20) throw new RangeError('Text is too long for a QR code');

        const size = v * 4 + 17;
        const grid = Array.from({ length: size }, () => new Array(size).fill(false));
        const fixed = Array.from({ length: size }, () => new Array(size).fill(false));
        const set = (x, y, dark) => { grid[y][x] = Boolean(dark); fixed[y][x] = true; };

        for (let i = 0; i < size; i++) { set(6, i, i % 2 === 0); set(i, 6, i % 2 === 0); }
        [[3, 3], [size - 4, 3], [3, size - 4]].forEach(([cx, cy]) => {
            for (let dy = -4; dy <= 4; dy++) for (let dx = -4; dx <= 4; dx++) {
                const x = cx + dx, y = cy + dy, d = Math.max(Math.abs(dx), Math.abs(dy));
                if (x >= 0 && x < size && y >= 0 && y < size) set(x, y, d !== 2 && d !== 4);
            }
        });

        if (v > 1) {
            const count = Math.floor(v / 7) + 2;
            const step = Math.floor((v * 8 + count * 3 + 5) / (count * 4 - 4)) * 2;
            const at = [6];
            for (let pos = size - 7; at.length < count; pos -= step) at.splice(1, 0, pos);
            at.forEach((cx, i) => at.forEach((cy, j) => {
                if ((i === 0 && j === 0) || (i === 0 && j === count - 1) || (i === count - 1 && j === 0)) return;
                for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++)
                    set(cx + dx, cy + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
            }));
        }

        const format = mask => {
            let rem = mask; // medium error correction has format bits 00
            for (let i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >>> 9) * 0x537);
            const bits = ((mask << 10) | rem) ^ 0x5412;
            const bit = i => (bits >>> i) & 1;
            for (let i = 0; i <= 5; i++) set(8, i, bit(i));
            set(8, 7, bit(6)); set(8, 8, bit(7)); set(7, 8, bit(8));
            for (let i = 9; i < 15; i++) set(14 - i, 8, bit(i));
            for (let i = 0; i < 8; i++) set(size - 1 - i, 8, bit(i));
            for (let i = 8; i < 15; i++) set(8, size - 15 + i, bit(i));
            set(8, size - 8, true);
        };
        format(0);

        if (v >= 7) {
            let rem = v;
            for (let i = 0; i < 12; i++) rem = (rem << 1) ^ ((rem >>> 11) * 0x1f25);
            const bits = (v << 12) | rem;
            for (let i = 0; i < 18; i++) {
                const a = size - 11 + (i % 3), b = Math.floor(i / 3);
                set(a, b, (bits >>> i) & 1);
                set(b, a, (bits >>> i) & 1);
            }
        }

        const code = encode(bytes, v);
        let i = 0;
        for (let right = size - 1; right >= 1; right -= 2) {
            if (right === 6) right = 5;
            for (let vert = 0; vert < size; vert++) for (let j = 0; j < 2; j++) {
                const x = right - j;
                const y = ((right + 1) & 2) === 0 ? size - 1 - vert : vert;
                if (!fixed[y][x] && i < code.length * 8) {
                    grid[y][x] = Boolean((code[i >>> 3] >>> (7 - (i & 7))) & 1);
                    i++;
                }
            }
        }

        const applyMask = m => grid.forEach((row, y) => row.forEach((_, x) => {
            if (!fixed[y][x] && MASKS[m](x, y) === 0) row[x] = !row[x];
        }));
        let best = 0, lowest = Infinity;
        for (let m = 0; m < 8; m++) {
            applyMask(m);
            format(m);
            const score = penalty(grid);
            if (score < lowest) { lowest = score; best = m; }
            applyMask(m); // masking twice restores the grid
        }
        applyMask(best);
        format(best);
        return grid;
    };

    const draw = (canvas, text) => {
        const grid = matrix(text);
        const scale = 8, margin = 4;
        canvas.width = canvas.height = (grid.length + margin * 2) * scale;
        const ctx = canvas.getContext('2d');
        ctx.fillStyle = '#fff';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = '#1a1035';
        grid.forEach((row, y) => row.forEach((dark, x) => {
            if (dark) ctx.fillRect((x + margin) * scale, (y + margin) * scale, scale, scale);
        }));
    };

    return { matrix, draw };
})();
