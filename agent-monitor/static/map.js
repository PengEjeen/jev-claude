// The island map and the 3-hour strip. Islands are keyed: an update only redraws what changed, so nothing
// jumps, loses focus or restarts its animation.
import {reconcile, setText, setAttr, setHidden, setClass, whenChanged, h} from './dom.js';
import {S, controlActive} from './core.js';
import {pairingOf} from './shell.js';
import {projectView, minutesText, ago, kindName, mergeSlivers, assignColours, COLOURS, HISTORY_SPAN} from './map-data.js';
import {hash32, blob, smooth, scale, hit, fitLines, lanes, layout} from './map-layout.js';

const $ = (id) => document.getElementById(id);
const NS = 'http://www.w3.org/2000/svg';
const still = matchMedia('(prefers-reduced-motion: reduce)');
still.addEventListener('change', () => (still.matches ? $('map').pauseAnimations() : $('map').unpauseAnimations()));   // CSS cannot stop animateMotion
const GPT_TEXT = {linked: 'ChatGPT 연결됨', waiting: 'ChatGPT 답변 기다림', none: 'ChatGPT 연결 안 됨', unknown: 'ChatGPT 상태 알 수 없음'};
const ICON = {edit: 'M-6,6L-5,2L4,-7L7,-4L-2,5Z', run: 'M-4,-6L6,0L-4,6Z', read: 'M0,-4C-2,-6 -5,-6 -7,-5L-7,5C-5,4 -2,4 0,6C2,4 5,4 7,5L7,-5C5,-6 2,-6 0,-4L0,6', web: 'M0,-6A6,6 0 1 0 0.1,-6M-6,0L6,0M0,-6C-4,-2 -4,2 0,6C4,2 4,-2 0,-6', delegate: 'M-6,0L4,0M0,-5L5,0L0,5'};

let order = {sig: '', working: [], resting: []};
const colours = new Map();   // project path -> colour slot, for as long as the page is open
const colourClass = (key) => 'c' + (colours.get(key) ?? hash32(key) % COLOURS);

function el(tag, attrs, parent, text) {
  const node = document.createElementNS(NS, tag);
  for (const k in attrs) node.setAttribute(k, attrs[k]);
  if (text !== undefined) node.textContent = text;
  if (parent) parent.appendChild(node);
  return node;
}
const canvas = document.createElement('canvas').getContext('2d');
let family = '';
function measure(size, weight) {
  family = family || getComputedStyle($('map')).fontFamily;
  return (text) => { canvas.font = `${weight} ${size}px ${family}`; return canvas.measureText(text).width; };
}
// Centred (or start-anchored) wrapped text; returns the y below the last line.
function words(parent, cls, text, x, y, size, maxW, lines, weight = 800, anchor = 'middle') {
  const rows = fitLines(text, maxW, lines, measure(size, weight));
  rows.forEach((row, i) => el('text', {class: cls, x, y: y + i * size * 1.15, 'text-anchor': anchor, 'font-size': size}, parent, row));
  return y + rows.length * size * 1.15;
}
// CSS animations restart when a node is replaced; a negative delay keeps them in phase with the clock.
function phase(node, period, offset = 0) {
  node.style.animationDelay = -((performance.now() / 1000 + offset) % period) + 's';
  return node;
}

export function gptOf(view) {
  if (!controlActive()) return 'unknown';
  const project = S.model.byPath.get(view.key);
  const pairing = project && view.registered ? pairingOf(project) : null;
  if (!pairing?.session) return 'none';
  if (S.ctl.jobs.some((j) => j.session_id === pairing.session.id && ['waiting', 'sending', 'sent', 'registered'].includes(j.status) && !j.reply)) return 'waiting';
  return S.ctl.bridgeOnline && (pairing.matched || pairing.visible) ? 'linked' : 'none';
}

/* ---------------------------------------------------------------- one island */
function face(parent, x, y, r, lead, index) {
  if (lead) phase(el('circle', {class: 'pulse', cx: x, cy: y, r}, parent), 2.4);
  const bob = phase(el('g', {class: 'bob'}, parent), 3.2, index * 0.5);
  el('circle', {class: 'body', cx: x, cy: y, r}, bob);
  for (const k of [-1, 1]) el('ellipse', {class: 'eye', cx: x + r * 0.12 + k * r * 0.3, cy: y - r * 0.05, rx: r * 0.12, ry: r * 0.2}, bob);
}

function plate(parent, file, x, y, w, h_, size) {
  const g = el('g', {class: file.now ? 'file now' : 'file'}, parent);
  el('title', {}, g, `${file.name} · ${kindName(file.kind)}`);
  el('rect', {class: 'plate', x, y: y - h_ / 2, width: w, height: h_, rx: h_ * 0.34}, g);
  el('path', {class: 'ic', d: ICON[file.kind] || ICON.read, transform: `translate(${x + size * 1.15} ${y}) scale(${size / 16})`}, g);
  el('text', {class: 'fl', x: x + size * 2.1, y: y + size * 0.36, 'font-size': size}, g, fitLines(file.name, w - size * 2.6, 1, measure(size, 650))[0]);
  return g;
}

// Who is here and what they are touching. Sizes follow the room (maxW x maxH); the block is drawn from y=0 down,
// centred on x=0, and its size is returned so the island can be fitted to it.
function crew(g, view, maxW, maxH) {
  const nameU = (f) => measure(100, 650)(f.name) / 100 + 3.4;   // chip width in text sizes
  const fileU = Math.min(15, Math.max(0, ...view.files.slice(0, 5).map(nameU)));
  const hasKids = view.agents.length > 1;
  const needW = view.files.length ? (hasKids ? 17 : 9) + fileU : (hasKids ? 16 : 6);
  const wide = view.files.length > 0 && maxW >= needW * 13 && maxH >= 90;
  const people = view.agents.slice(0, 4);
  const nFiles = view.files.slice(0, wide ? 5 : 3).length;
  const needH = wide ? Math.max(5.4, nFiles * 3.1, (Math.min(4, people.length) - 1) * 6) : 6 + nFiles * 2.5;
  const size = Math.floor(Math.max(13, Math.min(28, maxW / (wide ? needW : Math.max(needW - 9, people.length * 6)), maxH / needH)));
  const r = Math.round(size * 1.3);
  const ph = size * 2.1;
  const person = (a, x, y, i, count, above) => {
    const q = el('g', {}, g);
    el('title', {}, q, a.name + ' · ' + a.full);
    face(q, x, y, a.lead ? r : r - 3, i === 0, i);
    const extra = view.agents.length - count;
    words(q, 'who', a.name + (extra && i === count - 1 ? ' +' + extra : ''), x, above ? y - r - 6 : y + r * 1.4 + size, size, size * 6, 1, 700);
  };
  if (wide) {
    // lead on the left, helpers in the middle, files on the right, joined by paths
    const files = view.files.slice(0, Math.max(1, Math.min(5, Math.floor(maxH / (ph * 1.35)))));
    const shown = people.slice(0, Math.max(1, Math.min(4, 1 + Math.floor(maxH / (size * 5.6)))));
    const kids = shown.slice(1);
    const fw = Math.min(maxW * 0.56, maxW - (hasKids ? 17 : 9) * size, size * 20, Math.max(...files.map((f) => nameU(f) * size)));
    const span = Math.min(maxW, fw + (kids.length ? 19 : 12) * size);
    const xl = -span / 2 + size * 3, xf = span / 2 - fw;
    const xc = kids.length ? (xl + xf) / 2 : 0;
    const gap = files.length > 1 ? Math.min(ph * 1.7, (maxH - ph) / (files.length - 1)) : 0;
    const step = Math.min(r * 2.8 + size * 2.4, maxH / Math.max(1, kids.length));
    const half = Math.max(((files.length - 1) * gap + ph) / 2, kids.length ? ((kids.length - 1) * step) / 2 + r + size * 1.4 : 0, r * 1.4 + size * 1.3);
    const mid = half;
    const fy = (i) => mid + (i - (files.length - 1) / 2) * gap;
    const pos = new Map(shown.map((a, i) => [a.id, i === 0 ? [xl, mid, r] : [xc, mid + (i - 1 - (kids.length - 1) / 2) * step, r - 3]]));
    const path = (x, y, xx, yy) => `M${x},${y}C${(x + xx) / 2},${y} ${(x + xx) / 2},${yy} ${xx},${yy}`;
    for (const a of kids) { const [x, y, rr] = pos.get(a.id); el('path', {class: 'link', d: path(xl + r, mid, x - rr, y)}, g); }
    // files in the same top-to-bottom order as their owners, so paths cross as little as possible
    const ownerY = (file) => (pos.get(file.owner) || pos.values().next().value)?.[1] || 0;
    files.sort((a, b) => ownerY(a) - ownerY(b));
    files.forEach((file, i) => {
      if (!pos.size) return;
      const [x, y, rr] = pos.get(file.owner) || pos.get(shown[0].id);
      const d = path(x + rr + 5, y, xf - 4, fy(i));
      el('path', {class: file.now ? 'way now' : 'way', d}, g);
      if (file.now && !still.matches) {
        for (let j = 0; j < 3; j++) el('animateMotion', {dur: '3s', repeatCount: 'indefinite', path: d, begin: -j + 's'}, el('circle', {class: 'dot', r: size / 6}, g));
      }
    });
    files.forEach((file, i) => plate(g, file, xf, fy(i), fw, ph, size));
    // a helper above the lead is named above its face, so the lead's paths do not cross the name
    shown.forEach((a, i) => person(a, ...pos.get(a.id).slice(0, 2), i, shown.length, pos.get(a.id)[1] < mid - 1));
    return {w: span, h: half * 2};
  }
  // a row of faces over the files
  const shown = people.slice(0, Math.max(1, Math.min(4, Math.floor(maxW / (size * 5.2)))));
  const n = shown.length;
  const step = Math.min(size * 7, maxW / Math.max(1, n));
  shown.forEach((a, i) => person(a, (i - (n - 1) / 2) * step, r, i, n));
  const faces = n ? r + r * 1.4 + size * 1.3 : 0;
  const top = faces + (n ? 6 : 0);
  const files = view.files.slice(0, Math.max(0, Math.min(3, Math.floor((maxH - top + 4) / (ph + 4)))));
  const fw = Math.min(maxW, Math.max(0, ...files.map((f) => nameU(f) * size)));
  files.forEach((file, i) => plate(g, file, -fw / 2, top + ph / 2 + i * (ph + 4), fw, ph, size));
  return {w: Math.max(fw, (n - 1) * step + size * 6), h: files.length ? top + files.length * (ph + 4) - 4 : faces};
}

// The island itself: water rim, beach, cliff, meadow and the lighter highland.
function ground(g, pts, w, ht) {
  const small = Math.min(w, ht);
  const depth = Math.max(4, Math.min(12, small * 0.035)), e = Math.max(3, Math.min(14, small * 0.04));
  const grow = (px) => smooth(scale(pts, 1 + (2 * px) / w, 1 + (2 * px) / ht));
  const down = `translate(0 ${depth})`;
  const base = el('g', {class: 'base'});
  el('path', {class: 'sh1', d: grow(e * 1.8), transform: down}, base);
  el('path', {class: 'sand', d: grow(e * 0.7), transform: down}, base);
  el('path', {class: 'cliff', d: smooth(pts), transform: down}, base);
  const lift = el('g', {class: 'lift'});
  el('path', {class: 'ground', d: smooth(pts)}, lift);
  el('path', {class: 'top', d: smooth(scale(pts, 0.84, 0.82)), transform: `translate(0 ${-ht * 0.02})`, 'aria-hidden': 'true'}, lift);
  el('path', {class: 'halo', d: grow(e * 0.7 + 3), transform: down}, base);
  g.append(base, lift);
  return lift;
}

// Draws the island centred on 0,0. A working island is only as big as what it has to show (never above its cell).
// Returns the node that shows the minutes, the outline and the size.
function drawIsland(g, view, cell, floor) {
  if (!cell.big) {
    const {w, h: ht} = cell;
    const pts = blob(w, ht, view.key);
    const t = ground(g, pts, w, ht);
    const size = Math.max(13, Math.min(17, w / 11));
    const lines = view.working && ht > 100 ? 1 : 2;
    const nameRows = fitLines(view.label, w * 0.76, ht > 96 ? lines : 1, measure(size, 800));
    const total = nameRows.length + (view.working && ht > 100 ? 1 : 0) + 1;
    let y = -((total - 1) * size * 1.15) / 2 + size * 0.3 - (ht > 96 ? 0 : 2);
    for (const row of nameRows) { el('text', {class: 'nm', x: 0, y, 'text-anchor': 'middle', 'font-size': size}, t, row); y += size * 1.15; }
    if (view.working && ht > 100) y = words(t, 'mt', view.task, 0, y, 13, w * 0.76, 1, 700);
    const meta = el('text', {class: 'mt', x: 0, y, 'text-anchor': 'middle', 'font-size': 13}, t);
    // no pulse ring here: it would reach past the island and keep changing its box
    if (view.working) face(t, -w * 0.36, -ht * 0.3, 7, false, 0);
    return {meta, mark: t, pts, w, h: ht, deco: t};
  }
  const iw = cell.w * 0.82, ih = cell.h * 0.8;
  const size = Math.max(19, Math.min(46, iw / 11, ih * 0.13)), sub = Math.max(14, Math.min(22, size * 0.55));
  const content = el('g', {class: 'content'});
  const head = el('text', {class: 'pn', x: 0, y: sub, 'text-anchor': 'middle', 'font-size': sub}, content);
  el('tspan', {}, head, fitLines(view.label, iw * 0.55, 1, measure(sub, 700))[0]);
  const meta = el('tspan', {}, head);
  const titleEnd = words(content, 'task', view.task, 0, sub + size * 1.15, size, iw * 0.94, cell.h > 300 ? 2 : 1) - size * 0.55;
  const inner = el('g', {}, content);
  const block = crew(inner, view, iw, ih - titleEnd);
  inner.setAttribute('transform', `translate(0 ${titleEnd})`);
  const textW = Math.max(measure(size, 800)(view.task), measure(sub, 700)(view.label) + sub * 5);
  const contentH = titleEnd + block.h, contentW = Math.max(block.w, Math.min(iw, textW));
  const h_ = Math.min(cell.h, Math.max(floor?.h || 0, contentH / 0.66, 210));
  const w = Math.min(cell.w, Math.max(floor?.w || 0, contentW / 0.7, h_ * 1.05, 300));
  const pts = blob(w, h_, view.key);
  const t = ground(g, pts, w, h_);
  content.setAttribute('transform', `translate(0 ${-contentH / 2})`);
  t.append(content);
  return {meta, mark: null, pts, w, h: h_, deco: t};
}

// Little woods on whatever ground is free of text, faces and chips; drawn behind them. Needs the island in the page.
function plant(g) {
  const {deco, pts, w, h: ht, mark} = g.__refs;
  const big = !mark;
  if (!big && Math.min(w, ht) <= 110) return;
  const taken = [...g.querySelectorAll('text, .plate, .body, .way, .link')].map((n) => {
    const b = n.getBBox(), m = n.closest('.content');
    const dy = m ? m.transform.baseVal.consolidate()?.matrix.f || 0 : 0;
    const inner = m && n.closest('.content > g[transform]');
    const dy2 = inner ? inner.transform.baseVal.consolidate().matrix.f : 0;
    return {x0: b.x - 8, y0: b.y + dy + dy2 - 8, x1: b.x + b.width + 8, y1: b.y + b.height + dy + dy2 + 8};
  });
  const inside = (x, y) => pts.reduce((n, a, i) => {
    const b = pts[(i + 1) % pts.length];
    return (a[1] > y) !== (b[1] > y) && x < a[0] + ((y - a[1]) / (b[1] - a[1])) * (b[0] - a[0]) ? !n : n;
  }, false);
  const k = Math.max(0.8, Math.min(1.8, Math.min(w, ht) / 260));
  const woods = el('g', {class: 'trees', 'aria-hidden': 'true'});
  let planted = 0;
  for (const [fx, fy] of [[-0.24, 0.33], [0.26, 0.3], [0, 0.37], [-0.34, 0.05], [0.34, -0.06], [-0.27, -0.27], [0.27, -0.29], [0, -0.3]]) {
    const cx = fx * w, cy = fy * ht;
    const box = {x0: cx - 26 * k, y0: cy - 26 * k, x1: cx + 26 * k, y1: cy + 3 * k};
    const clear = [[box.x0, box.y0], [box.x1, box.y0], [box.x0, box.y1], [box.x1, box.y1]].every(([x, y]) => inside(x / 0.9, y / 0.9))
      && !taken.some((o) => box.x0 < o.x1 && box.x1 > o.x0 && box.y0 < o.y1 && box.y1 > o.y0);
    if (!clear) continue;
    for (const [dx, dy, z] of [[-16, 0, 0.9], [0, -3, 1.3], [17, 1, 0.8]]) {
      const x = cx + dx * k, y = cy + dy * k, s = z * k;
      el('path', {class: 'tree', d: `M${x},${y - 20 * s}L${x + 8 * s},${y - 4 * s}L${x + 2 * s},${y - 4 * s}L${x + 2 * s},${y}L${x - 2 * s},${y}L${x - 2 * s},${y - 4 * s}L${x - 8 * s},${y - 4 * s}Z`}, woods);
    }
    taken.push(box);
    if (++planted === (big ? 3 : 1)) break;
  }
  deco.querySelector(':scope > .top').after(woods);
}

/* small islands get a mark instead of a path to the hub */
function miniMark(parent, gpt, w, ht) {
  if (gpt !== 'linked' && gpt !== 'waiting') return;
  const g = el('g', {class: 'mini', transform: `translate(${w * 0.3} ${-ht * 0.3})`}, parent);
  el('circle', {class: 'dock', r: 11}, g);
  if (gpt === 'linked') el('path', {class: 'mini-bridge', d: 'M-7,3Q0,-7 7,3M-7,5L7,5'}, g);
  else el('path', {class: 'boat', d: 'M-7,2L7,2L4,6L-4,6ZM0,-7L0,0L6,0Z'}, g);
}

function updateIsland(g, view, cell, open, now) {
  const gpt = gptOf(view);
  const colour = colourClass(view.key);
  const parts = [view.label, view.task, view.working, view.working ? view.agents.map((a) => [a.id, a.name, a.child]) : [], view.working ? view.files.slice(0, 6).map((f) => [f.name, f.kind, f.now, f.owner]) : []];
  const size = [Math.round(cell.w), Math.round(cell.h), cell.big];
  whenChanged(g, 'art', [parts, size, gpt, still.matches], () => {
    // within one cell an island only grows, so a file coming and going does not make it breathe
    const floor = g.__cell === size.join() ? g.__refs : null;
    g.__cell = size.join();
    g.textContent = '';
    g.__title = el('title', {}, g);
    g.__refs = drawIsland(g, view, cell, floor);
    g.__pts = g.__refs.pts;
    if (g.__refs.mark) miniMark(g.__refs.mark, gpt, cell.w, cell.h);
    g.__bare = true;
  });
  const time = view.working ? minutesText(view.since, now) : ago(view.last, now);
  const {meta, mark} = g.__refs;
  setText(meta, mark ? time : time ? ' · ' + time : '');
  setText(g.__title, [...new Set([view.label, view.working ? view.full || view.task : '쉬는 중', time])].filter(Boolean).join(' · '));
  setAttr(g, 'class', `land ${colour} ${view.working ? 'on' : 'off'}${open ? ' sel' : ''}`);
  setAttr(g, 'data-slug', view.slug);
  setAttr(g, 'data-project', view.slug);
  setAttr(g, 'data-state', view.working ? 'running' : 'idle');
  setAttr(g, 'aria-current', open ? 'true' : null);
  const said = new Set([view.label, view.working ? '작업 중' : '쉬는 중', view.working ? view.full || view.task : '', view.working && view.files[0] ? view.files[0].name : '', time, GPT_TEXT[gpt], '열기']);
  setAttr(g, 'aria-label', [...said].filter(Boolean).join(', '));
  g.style.transform = `translate(${cell.x}px, ${cell.y}px)`;
  return gpt;
}

/* ---------------------------------------------------------------- the way to ChatGPT */
function drawWay(g, st, cell, pts, gpt, index) {
  g.textContent = '';
  if (gpt !== 'linked' && gpt !== 'waiting') return;
  const [hx, hy] = st.hub;
  let d, end, mid, length;
  if (st.narrow) {
    end = [cell.x + hit(pts, [cell.w, 0], [0, 0])[0], cell.y];
    d = `M${hx},${hy + st.r + 2}L${hx},${cell.y - 12}Q${hx},${cell.y} ${hx - 12},${cell.y}L${end[0]},${end[1]}`;
    mid = [(hx + end[0]) / 2 - 2, end[1] - 4];
  } else {
    const local = hit(pts, [hx - cell.x, hy - cell.y], [0, 0]);
    end = [local[0] + cell.x, local[1] + cell.y];
    const far = Math.hypot(end[0] - hx, end[1] - hy) || 1;
    const sx = hx + ((end[0] - hx) * (st.r + 2)) / far, sy = hy + ((end[1] - hy) * (st.r + 2)) / far;
    length = Math.hypot(end[0] - sx, end[1] - sy) || 1;
    const bend = 0.08 * length * (index % 2 ? 1 : -1);
    const cx = (sx + end[0]) / 2 - ((end[1] - sy) / length) * bend, cy = (sy + end[1]) / 2 + ((end[0] - sx) / length) * bend;
    d = `M${sx},${sy}Q${cx},${cy} ${end[0]},${end[1]}`;
    mid = [(sx + 2 * cx + end[0]) / 4, (sy + 2 * cy + end[1]) / 4];
  }
  if (gpt === 'linked') { el('path', {class: 'gp case', d}, g); el('path', {class: 'gp deck', d}, g); }
  else el('path', {class: 'gp waiting', d}, g);
  el('circle', {class: 'dock', cx: end[0], cy: end[1], r: 7}, g);
  if (gpt !== 'waiting') return;
  const boat = el('g', {class: 'ferry'}, g);
  const k = st.narrow ? 0.75 : 1.1;
  const art = el('g', {transform: `scale(${k})`}, boat);
  el('path', {class: 'sail', d: 'M0,-18L0,-4L11,-4Z'}, art);
  el('path', {class: 'boat', d: 'M-13,-3L14,-3L8,7L-8,7Z'}, art);
  // it sails only where it stays clear of the hub and of the landing ring
  const clear = st.narrow ? 1 : 30 / length;
  if (still.matches || clear >= 0.45) boat.setAttribute('transform', `translate(${mid[0]} ${mid[1]})`);
  else el('animateMotion', {dur: '7s', repeatCount: 'indefinite', path: d, keyPoints: `${clear};${1 - clear};${clear}`, keyTimes: '0;.5;1', calcMode: 'linear'}, boat);
}

function drawHub(g, st, unknown) {
  g.textContent = '';
  const [x, y] = st.hub, r = st.r;
  el('title', {}, g, unknown ? GPT_TEXT.unknown : 'ChatGPT');
  el('circle', {class: unknown ? 'hub unknown' : 'hub', cx: x, cy: y, r}, g);
  if (unknown) el('text', {class: 'hq', x, y: y + r * 0.35, 'text-anchor': 'middle', 'font-size': r}, g, '?');
  else el('polygon', {class: 'hubin', points: [0, 1, 2, 3, 4, 5].map((k) => `${x + r * 0.48 * Math.cos((k * Math.PI) / 3 + Math.PI / 6)},${y + r * 0.48 * Math.sin((k * Math.PI) / 3 + Math.PI / 6)}`).join(' ')}, g);
  if (st.narrow) el('text', {class: 'hl', x: x - r - 8, y: y + 5, 'text-anchor': 'end', 'font-size': 14}, g, 'ChatGPT');
  else el('text', {class: 'hl', x, y: y + r + 19, 'text-anchor': 'middle', 'font-size': 15}, g, 'ChatGPT');
}

/* ---------------------------------------------------------------- 3-hour strip */
function drawBars(track, v, now) {
  const px = track.clientWidth || 1;
  const span = (pixels) => (HISTORY_SPAN * pixels) / px;
  const {placed, count} = lanes(mergeSlivers(v.history, span(40), span(24)), 2);
  const at = (t) => (t - (now - HISTORY_SPAN)) / HISTORY_SPAN;
  const need = (text) => measure(13, 600)(text) + 18;
  setAttr(track, 'aria-label', v.label + ' 최근 3시간: ' + placed.map((s) => s.title).join(', '));
  track.style.setProperty('--lanes', count);
  reconcile(track, placed, (s) => s.from + '|' + s.title + '|' + s.lane,
    () => h('span', {class: 'bar', testid: 'timeline-bar'}),
    (bar, s) => {
      const width = (s.to - s.from) / HISTORY_SPAN;
      bar.style.left = `min(${at(s.from) * 100}%, 100% - 8px)`;
      bar.style.width = width * 100 + '%';
      bar.style.setProperty('--lane', s.lane);
      setClass(bar, 'now', s.now);
      setAttr(bar, 'title', s.title);
      setText(bar, width * px >= need(s.task) ? s.task : '');
    });
  // the latest bar is always named: inside it, else in the free water to its left
  let side = track.querySelector(':scope > .side');
  if (!side) side = track.appendChild(h('span', {class: 'side', testid: 'timeline-label', 'aria-hidden': 'true'}));
  const last = placed.reduce((a, b) => (!a || b.to >= a.to ? b : a), null);
  let free = 0;
  if (last && (last.to - last.from) / HISTORY_SPAN * px < need(last.task)) {
    const prev = Math.max(now - HISTORY_SPAN, ...placed.filter((s) => s !== last && s.lane === last.lane).map((s) => s.to));
    free = Math.min(at(last.from) * px, px - 8) - at(prev) * px;
  }
  const show = Boolean(last) && free >= need(last.task);
  setHidden(side, !show);
  if (show) {
    setText(side, last.task);
    side.style.right = `max(${(1 - at(last.from)) * 100}%, 8px)`;
    side.style.setProperty('--lane', last.lane);
  }
}

function drawTimeline(views, now) {
  const rows = views.filter((v) => v.history.length);
  const list = $('rows');
  setHidden(list, !rows.length);
  const drawn = reconcile(list, rows, (v) => v.key,
    () => h('div', {class: 'tl', testid: 'timeline-row'}, h('span', {class: 'tl-name'}), h('div', {class: 'trk', role: 'img'})),
    (row, v) => {
      setAttr(row, 'class', 'tl ' + colourClass(v.key) + (v.working ? '' : ' off'));
      setText(row.firstChild, v.label);
      setAttr(row.firstChild, 'title', v.label);
    });
  drawn.forEach((row, i) => drawBars(row.lastChild, rows[i], now));
}

/* ---------------------------------------------------------------- map */
export function renderMap(openSlug) {
  const wrap = $('mapwrap'), svg = $('map');
  const W = wrap.clientWidth, H = wrap.clientHeight;
  const now = Date.now() / 1000;
  const views = S.model.projects.map((p) => projectView(p, now));
  const byKey = new Map(views.map((v) => [v.key, v]));
  // positions are only re-decided when the set of working (or known) projects changes
  const sig = JSON.stringify([views.filter((v) => v.working).map((v) => v.key).sort(), views.map((v) => v.key).sort()]);
  if (order.sig !== sig) {
    order = {sig,
      working: views.filter((v) => v.working).sort((a, b) => (a.since || now) - (b.since || now) || a.key.localeCompare(b.key)).map((v) => v.key),
      resting: views.filter((v) => !v.working).sort((a, b) => b.last - a.last || a.key.localeCompare(b.key)).map((v) => v.key)};
  }
  const sorted = [...order.working, ...order.resting].map((key) => byKey.get(key));
  assignColours(colours, order.working, hash32);
  setHidden($('map-empty'), views.length > 0);
  drawTimeline(sorted, now);
  if (!W || !H) return;

  const st = layout(W, wrap.clientHeight, order.working, order.resting);
  setAttr(svg, 'width', W);
  setAttr(svg, 'height', st.height);
  if (!svg.__ways) {
    svg.__lands = el('g', {}, svg);
    svg.__ways = el('g', {class: 'ways'}, svg);   // above the islands, so a landing is never buried
    svg.__hub = el('g', {class: 'hubg'}, svg);
    svg.__boats = el('g', {class: 'boats'}, svg);
  }
  const states = new Map();
  reconcile(svg.__lands, sorted, (v) => v.key,
    () => el('g', {tabindex: 0, role: 'button', 'data-testid': 'project-tab'}),
    (g, v) => states.set(v.key, {gpt: updateIsland(g, v, st.cells.get(v.key), v.slug === openSlug, now), pts: g.__pts}));
  for (const g of svg.__lands.children) if (g.__bare) { g.__bare = false; plant(g); }
  const big = sorted.filter((v) => st.cells.get(v.key).big);
  reconcile(svg.__ways, big, (v) => v.key, () => el('g', {class: 'way-to'}), (g, v) => {
    const cell = st.cells.get(v.key), {gpt, pts} = states.get(v.key);
    whenChanged(g, 'way', [st.hub, st.narrow, cell, gpt, still.matches, pts[0], pts[24]], () => {
      drawWay(g, st, cell, pts, gpt, big.indexOf(v));
      // boats ride above every path and island, so a bridge never hides them
      g.__boat?.remove();
      g.__boat = g.querySelector('.ferry');
      if (g.__boat) svg.__boats.append(g.__boat);
    });
  });
  for (const boat of [...svg.__boats.children]) {
    if (![...svg.__ways.children].some((g) => g.__boat === boat)) boat.remove();
  }
  const unknown = !controlActive();
  whenChanged(svg.__hub, 'hub', [st.hub, st.r, st.narrow, unknown], () => drawHub(svg.__hub, st, unknown));
}
