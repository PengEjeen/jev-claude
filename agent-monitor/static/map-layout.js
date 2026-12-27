// Pure layout functions for the island map: no DOM, no state.
export function hash32(text) {
  let h = 7;
  for (const c of String(text)) h = (Math.imul(h, 31) + c.codePointAt(0)) >>> 0;
  return h;
}

/* Island outline: a superellipse with a wobble that is fixed per project, centred on 0,0. */
export function blob(w, h, seed, n = 96) {
  const s = hash32(seed), ph = [1, 2, 3].map((i) => ((s >> (i * 4)) % 628) / 100), a = w * 0.46, b = h * 0.46;
  return Array.from({length: n}, (_, i) => {
    const t = (i / n) * 2 * Math.PI, c = Math.cos(t), sn = Math.sin(t);
    const r = Math.pow(Math.pow(Math.abs(c) / a, 3) + Math.pow(Math.abs(sn) / b, 3), -1 / 3)
      * (1 + 0.04 * Math.sin(2 * t + ph[0]) + 0.03 * Math.sin(3 * t + ph[1]) + 0.02 * Math.sin(5 * t + ph[2]) + 0.01 * Math.sin(9 * t + ph[0]));
    return [r * c, r * sn];
  });
}
export function smooth(p) {
  const n = p.length, f = (v) => Math.round(v * 10) / 10;
  let d = 'M' + p[0].map(f);
  for (let i = 0; i < n; i++) {
    const a = p[(i - 1 + n) % n], b = p[i], c = p[(i + 1) % n], e = p[(i + 2) % n];
    d += `C${f(b[0] + (c[0] - a[0]) / 6)},${f(b[1] + (c[1] - a[1]) / 6)} ${f(c[0] - (e[0] - b[0]) / 6)},${f(c[1] - (e[1] - b[1]) / 6)} ${c.map(f)}`;
  }
  return d + 'Z';
}
export const scale = (p, a, b = a) => p.map(([x, y]) => [x * a, y * b]);

/* First point where the ray from `o` towards `t` meets the closed outline. */
export function hit(pts, o, t) {
  let best = null;
  const dx = t[0] - o[0], dy = t[1] - o[1];
  pts.forEach((a, i) => {
    const b = pts[(i + 1) % pts.length], ex = b[0] - a[0], ey = b[1] - a[1], den = dx * ey - dy * ex;
    if (!den) return;
    const u = ((a[0] - o[0]) * ey - (a[1] - o[1]) * ex) / den, v = ((a[0] - o[0]) * dy - (a[1] - o[1]) * dx) / den;
    if (u > 0 && v >= 0 && v <= 1 && (!best || u < best.u)) best = {u, p: [o[0] + u * dx, o[1] + u * dy]};
  });
  return best ? best.p : t;
}

/* Text into at most `lines` lines of `maxW`; the last one gets an ellipsis. `measure` returns a width. */
export function fitLines(text, maxW, lines, measure) {
  const out = [];
  let rest = String(text).trim();
  while (rest && out.length < lines) {
    if (measure(rest) <= maxW) { out.push(rest); return out; }
    const chars = [...rest];
    let n = chars.length - 1;
    while (n > 1 && measure(chars.slice(0, n).join('')) > maxW) n--;
    if (out.length === lines - 1) {
      while (n > 1 && measure(chars.slice(0, n).join('') + '…') > maxW) n--;
      out.push(chars.slice(0, n).join('').trimEnd() + '…');
      return out;
    }
    let head = chars.slice(0, n).join('');
    const space = head.lastIndexOf(' ');
    if (space > head.length * 0.4 && chars[n] !== ' ') head = head.slice(0, space);
    out.push(head.trimEnd());
    rest = rest.slice(head.length).trim();
  }
  return out;
}

/* Greedy sub-rows so that overlapping bars of one project stay readable (at most `max`, then they overlap). */
export function lanes(segments, max = 3) {
  const ends = [];
  const placed = segments.map((s) => {
    let i = ends.findIndex((end) => end <= s.from);
    if (i < 0) i = ends.length < max ? ends.length : ends.indexOf(Math.min(...ends));
    ends[i] = s.to;
    return {...s, lane: i};
  });
  return {placed, count: Math.max(1, ends.length)};
}

const BIG = 4;   // more working projects than this are drawn small, like resting ones
const SLOTS = {   // fractions of the big area: [x0, y0, x1, y1]; `hub` sits in the water between them
  1: {hub: null, at: [[0, 0, 1, 1]]},
  2: {hub: [0.515, 0.72], at: [[0, 0, 0.47, 0.96], [0.56, 0.02, 1, 0.9]]},
  3: {hub: [0.58, 0.5], at: [[0, 0.02, 0.52, 0.98], [0.64, 0, 1, 0.47], [0.64, 0.53, 1, 1]]},
  4: {hub: [0.5, 0.5], at: [[0, 0, 0.44, 0.47], [0.56, 0, 1, 0.47], [0, 0.53, 0.44, 1], [0.56, 0.53, 1, 1]]},
};

/* working/resting are keys in display order. Returns the cell of every project, the hub and the needed height. */
export function layout(W, H, working, resting) {
  const big = working.slice(0, BIG), small = [...working.slice(BIG), ...resting];
  const cells = new Map();
  const put = (key, x, y, w, h, isBig) => cells.set(key, {x: x + w / 2, y: y + h / 2, w, h, big: isBig});
  const grid = (keys, x, y, w, cols, ch) => {
    keys.forEach((key, i) => put(key, x + (i % cols) * (w / cols) + 4, y + Math.floor(i / cols) * ch + 4, w / cols - 8, ch - 8, false));
    return y + Math.ceil(keys.length / cols) * ch;
  };
  const narrow = W < 720;
  if (narrow) {
    const compact = H < 380;
    const tall = compact ? [] : big, rest = compact ? [...working, ...resting] : small;
    const lane = tall.length ? 62 : 8, top = 60;
    const cols = Math.max(1, Math.floor((W - 16) / 160));
    const smallH = Math.ceil(rest.length / cols) * 88;
    const h = Math.min(320, Math.max(190, (H - top - smallH - 8) / (tall.length || 1)));
    tall.forEach((key, i) => put(key, 4, top + i * h, W - lane - 4, h - 8, true));
    const end = grid(rest, 6, top + tall.length * h, W - 12, cols, 88);
    return {narrow, cells, hub: [W - 30, 30], r: 18, height: Math.max(H, end + 8)};
  }
  const pad = 14;
  if (!big.length) {
    const n = resting.length;
    if (n <= 4) {
      const at = [[0.08, 0.08, 0.38, 0.44], [0.62, 0.08, 0.92, 0.44], [0.08, 0.56, 0.38, 0.92], [0.62, 0.56, 0.92, 0.92]];
      resting.forEach((key, i) => put(key, at[i][0] * W, at[i][1] * H, (at[i][2] - at[i][0]) * W, (at[i][3] - at[i][1]) * H, false));
      return {narrow, cells, hub: [W / 2, H / 2], r: 30, height: H};
    }
    const room = W - 170, cols = Math.min(Math.max(1, Math.floor(room / 190)), Math.ceil(Math.sqrt(n * 1.6)));
    const ch = Math.max(96, Math.min(200, (H - pad * 2) / Math.ceil(n / cols)));
    const top = Math.max(pad, (H - Math.ceil(n / cols) * ch) / 2);
    const end = grid(resting, pad, top, room - pad, cols, ch);
    return {narrow, cells, hub: [W - 90, H / 2], r: 30, height: Math.max(H, end + pad)};
  }
  const rows = Math.max(1, Math.floor((H - pad * 2) / 84));
  const cols = small.length ? Math.min(Math.ceil(small.length / rows), Math.max(1, Math.floor(W * 0.32 / 140))) : 0;
  const side = cols * Math.min(170, Math.max(140, W * 0.11));
  const gutter = big.length === 1 ? 160 : 0;
  const bw = W - pad * 2 - side - gutter, bh = H - pad * 2;
  const slot = SLOTS[big.length];
  big.forEach((key, i) => {
    const f = slot.at[i];
    put(key, pad + f[0] * bw, pad + f[1] * bh, (f[2] - f[0]) * bw, (f[3] - f[1]) * bh, true);
  });
  let end = 0;
  if (small.length) {
    const ch = Math.max(84, Math.min(130, bh / Math.ceil(small.length / cols)));
    end = grid(small, pad + bw + gutter, pad + Math.max(0, (bh - Math.ceil(small.length / cols) * ch) / 2), side, cols, ch);
  }
  const hub = slot.hub ? [pad + slot.hub[0] * bw, pad + slot.hub[1] * bh] : [pad + bw + gutter / 2, H / 2];
  return {narrow, cells, hub, r: 28, height: Math.max(H, end + pad)};
}
