#!/usr/bin/env node
// Check an asset directory: size budgets, image dimensions, and source + licence in ASSETS.json.
// ASSETS.json: {"assets": [{"path": "textures/a.png", "source": "...", "license": "..."}]}
import { closeSync, fstatSync, openSync, readdirSync, readFileSync, readSync, statSync } from 'node:fs';
import { extname, join, relative, sep } from 'node:path';

const MB = 1024 * 1024;
const MAX_SIDE = 4096;
// Per-file budgets for the web; edit here to change them.
const BUDGETS = [
  ['image', 2 * MB, ['png', 'jpg', 'jpeg', 'webp', 'avif', 'gif', 'svg', 'ktx2', 'basis']],
  ['environment map', 8 * MB, ['hdr', 'exr']],
  ['model', 5 * MB, ['glb', 'gltf', 'bin', 'obj', 'fbx', 'drc']],
  ['splat', 20 * MB, ['ply', 'splat', 'spz', 'ksplat', 'sog', 'rad', 'radc', 'zip']],
  ['video', 10 * MB, ['mp4', 'webm']],
  ['audio', 2 * MB, ['mp3', 'ogg', 'wav', 'm4a']],
  ['font', 0.25 * MB, ['woff2', 'woff', 'ttf', 'otf']],
];
const budgetFor = new Map(BUDGETS.flatMap(([type, max, exts]) => exts.map((ext) => [`.${ext}`, { type, max }])));

// [width, height] from the header, or null for formats not worth parsing.
function dimensions(b) {
  if (b.length >= 24 && b.toString('latin1', 1, 4) === 'PNG') return [b.readUInt32BE(16), b.readUInt32BE(20)];
  if (b.length >= 28 && b.toString('latin1', 1, 7) === 'KTX 20') return [b.readUInt32LE(20), b.readUInt32LE(24)];
  if (b.length >= 30 && b.toString('latin1', 8, 12) === 'WEBP') {
    const kind = b.toString('latin1', 12, 16);
    if (kind === 'VP8X') return [b.readUIntLE(24, 3) + 1, b.readUIntLE(27, 3) + 1];
    if (kind === 'VP8 ') return [b.readUInt16LE(26) & 0x3fff, b.readUInt16LE(28) & 0x3fff];
    if (kind === 'VP8L') {
      const bits = b.readUInt32LE(21);
      return [(bits & 0x3fff) + 1, ((bits >>> 14) & 0x3fff) + 1];
    }
  }
  if (b.length > 4 && b[0] === 0xff && b[1] === 0xd8) {
    for (let i = 2; i + 9 <= b.length && b[i] === 0xff; i += 2 + b.readUInt16BE(i + 2)) {
      const marker = b[i + 1];
      // SOF0..SOF15, except DHT (c4), JPG (c8) and DAC (cc)
      if (marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker)) {
        return [b.readUInt16BE(i + 7), b.readUInt16BE(i + 5)];
      }
    }
  }
  return null;
}

function header(path) {
  const fd = openSync(path, 'r');
  try {
    // JPEG frame headers can sit behind large EXIF/ICC segments.
    const b = Buffer.alloc(Math.min(fstatSync(fd).size, MB));
    return b.subarray(0, readSync(fd, b, 0, b.length, 0));
  } finally {
    closeSync(fd);
  }
}

const root = process.argv[2];
if (!root || !statSync(root, { throwIfNoEntry: false })?.isDirectory()) {
  console.error('usage: check-assets.mjs <asset dir>');
  process.exit(2);
}

const problems = [];
let listed = [];
try {
  listed = JSON.parse(readFileSync(join(root, 'ASSETS.json'), 'utf8')).assets;
  if (!Array.isArray(listed)) throw new Error('"assets" must be an array');
} catch (error) {
  listed = [];
  if (error.code !== 'ENOENT') problems.push(`ASSETS.json: ${error.message}`);
  else problems.push('ASSETS.json: missing');
}
const manifest = new Map(listed.map((entry) => [String(entry?.path).replace(/^\.\//, ''), entry]));

let count = 0;
for (const item of readdirSync(root, { recursive: true, withFileTypes: true })) {
  const budget = budgetFor.get(extname(item.name).toLowerCase());
  if (item.isDirectory() || !budget) continue;
  const path = join(item.parentPath, item.name);
  const name = relative(root, path).split(sep).join('/');
  if (name.split('/').includes('node_modules')) continue;
  count++;

  const entry = manifest.get(name);
  if (!entry) problems.push(`${name}: not listed in ASSETS.json`);
  else {
    for (const [field, value] of [['source', entry.source], ['license', entry.license ?? entry.licence]]) {
      if (typeof value !== 'string' || !value.trim()) problems.push(`${name}: no ${field} in ASSETS.json`);
    }
  }

  const { size } = statSync(path);
  if (size > budget.max) {
    problems.push(`${name}: ${(size / MB).toFixed(2)} MB is over the ${budget.max / MB} MB ${budget.type} budget`);
  }
  if (budget.type !== 'image') continue;
  const dims = dimensions(header(path));
  if (!dims) continue;
  if (Math.max(...dims) > MAX_SIDE) problems.push(`${name}: ${dims.join('x')} is larger than ${MAX_SIDE}px`);
  // shortcut: flags UI images too; keep those outside the texture dir, or add a manifest opt-out if that hurts.
  if (dims.some((n) => n === 0 || n & (n - 1))) problems.push(`${name}: ${dims.join('x')} is not a power of two`);
}

for (const problem of problems) console.log(problem);
console.log(`${count} asset(s), ${problems.length} problem(s)`);
process.exitCode = problems.length ? 1 : 0;
