"use strict";
// Small QR encoder: byte mode, error level L, versions 1-5 (up to 106 characters).
function qrMatrix(text) {
  const data = [...new TextEncoder().encode(text)];
  const DATA = [19, 34, 55, 80, 108], ECC = [7, 10, 15, 20, 26];
  const v = DATA.findIndex(cap => data.length + 2 <= cap);
  if (v < 0) return null;
  const size = 21 + 4 * v;

  // Data bits: mode, length, bytes, terminator, padding.
  const bits = [];
  const put = (value, n) => { while (n--) bits.push(value >> n & 1); };
  put(4, 4); put(data.length, 8); data.forEach(b => put(b, 8)); put(0, 4);
  const words = [];
  for (let i = 0; i < bits.length; i += 8) words.push(parseInt(bits.slice(i, i + 8).join(""), 2));
  for (let pad = 0xEC; words.length < DATA[v]; pad ^= 0xEC ^ 0x11) words.push(pad);

  // Reed-Solomon over GF(256).
  const mul = (a, b) => { let r = 0; for (; b; b >>= 1) { if (b & 1) r ^= a; a = a << 1 ^ (a & 128 ? 0x11D : 0); } return r; };
  let gen = [1];
  for (let i = 0, root = 1; i < ECC[v]; i++, root = mul(root, 2)) {
    const next = [...gen, 0];
    gen.forEach((g, j) => { next[j + 1] ^= mul(g, root); });
    gen = next;
  }
  const rem = [...words, ...Array(ECC[v]).fill(0)];
  for (let i = 0; i < words.length; i++) { const f = rem[i]; gen.forEach((g, j) => { rem[i + j] ^= mul(g, f); }); }
  const all = [...words, ...rem.slice(words.length)];

  // Fixed patterns.
  const m = Array.from({ length: size }, () => Array(size).fill(null));
  const square = (cy, cx, r, dark) => {
    for (let y = -r; y <= r; y++) for (let x = -r; x <= r; x++)
      if (m[cy + y] && cx + x >= 0 && cx + x < size) m[cy + y][cx + x] = dark(Math.max(Math.abs(x), Math.abs(y))) ? 1 : 0;
  };
  for (const [y, x] of [[3, 3], [3, size - 4], [size - 4, 3]]) square(y, x, 4, d => d !== 2 && d !== 4);
  if (v) square(size - 7, size - 7, 2, d => d !== 1);
  for (let i = 8; i < size - 8; i++) m[6][i] = m[i][6] = 1 - i % 2;
  // Format information for level L, mask 0.
  let f = 1 << 3, r = f;
  for (let i = 0; i < 10; i++) r = r << 1 ^ (r >> 9) * 0x537;
  f = (f << 10 | r) ^ 0x5412;
  const bit = i => f >> i & 1;
  for (let i = 0; i < 15; i++) {
    m[i < 6 ? i : i < 8 ? i + 1 : size - 15 + i][8] = bit(i);
    m[8][i < 8 ? size - 1 - i : i < 9 ? 7 : 14 - i] = bit(i);
  }
  m[size - 8][8] = 1;

  // Data, in the usual zigzag, with mask 0.
  let k = 0;
  for (let x = size - 1, up = true; x > 0; x -= 2, up = !up) {
    if (x === 6) x--;
    for (let i = 0; i < size; i++) for (const cx of [x, x - 1]) {
      const y = up ? size - 1 - i : i;
      if (m[y][cx] !== null) continue;
      m[y][cx] = ((all[k >> 3] || 0) >> 7 - (k & 7) & 1) ^ ((y + cx) % 2 === 0 ? 1 : 0);
      k++;
    }
  }
  return m;
}

function qrSvg(text) {
  const m = qrMatrix(text);
  if (!m) return "";
  const n = m.length + 8;
  let d = "";
  m.forEach((row, y) => row.forEach((on, x) => { if (on) d += `M${x + 4} ${y + 4}h1v1h-1z`; }));
  return `<svg viewBox="0 0 ${n} ${n}" shape-rendering="crispEdges" role="img" aria-label="QR code for the invite link"><path fill="#fff" d="M0 0h${n}v${n}H0z"/><path fill="#14211f" d="${d}"/></svg>`;
}
