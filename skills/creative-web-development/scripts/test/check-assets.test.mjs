import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import test from 'node:test';

const script = join(import.meta.dirname, '..', 'check-assets.mjs');

function png(w, h, pad = 0) {
  const b = Buffer.alloc(24 + pad);
  b.write('\x89PNG\r\n\x1a\n', 0, 'latin1');
  b.writeUInt32BE(13, 8);
  b.write('IHDR', 12);
  b.writeUInt32BE(w, 16);
  b.writeUInt32BE(h, 20);
  return b;
}
function jpeg(w, h) {
  // SOI, an APP0 segment to skip over, then SOF0
  return Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0, 4, 0, 0, 0xff, 0xc0, 0, 11, 8, h >> 8, h & 255, w >> 8, w & 255, 1, 1, 0x11, 0]);
}
function webpX(w, h) {
  const b = Buffer.alloc(30);
  b.write('RIFF', 0);
  b.write('WEBPVP8X', 8);
  b.writeUIntLE(w - 1, 24, 3);
  b.writeUIntLE(h - 1, 27, 3);
  return b;
}

function run(files, manifest) {
  const dir = mkdtempSync(join(tmpdir(), 'cwd-assets-'));
  for (const [name, data] of Object.entries(files)) {
    mkdirSync(dirname(join(dir, name)), { recursive: true });
    writeFileSync(join(dir, name), data);
  }
  if (manifest !== undefined) {
    writeFileSync(join(dir, 'ASSETS.json'), typeof manifest === 'string' ? manifest : JSON.stringify(manifest));
  }
  return spawnSync(process.execPath, [script, dir], { encoding: 'utf8' });
}
const listed = (...paths) => ({ assets: paths.map((path) => ({ path, source: 'generated', license: 'CC0-1.0' })) });

test('passes a listed, in-budget, power-of-two set and ignores non-assets', () => {
  const r = run({ 'tex/a.png': png(512, 256), 'b.jpg': jpeg(1024, 1024), 'c.webp': webpX(64, 64), 'readme.md': 'x' },
    listed('tex/a.png', 'b.jpg', 'c.webp'));
  assert.equal(r.status, 0, r.stdout + r.stderr);
});

test('flags an asset missing from the manifest', () => {
  const r = run({ 'm.glb': 'x' }, listed());
  assert.equal(r.status, 1);
  assert.match(r.stdout, /m\.glb.*not listed/);
});

test('flags a missing manifest, and an entry without source or licence', () => {
  assert.equal(run({ 'm.glb': 'x' }).status, 1);
  const r = run({ 'm.glb': 'x' }, { assets: [{ path: 'm.glb', source: ' ' }] });
  assert.equal(r.status, 1);
  assert.match(r.stdout, /m\.glb.*source/);
  assert.match(r.stdout, /m\.glb.*licen[cs]e/);
});

test('reports an unreadable manifest without a stack trace', () => {
  const r = run({}, '{nope');
  assert.equal(r.status, 1);
  assert.match(r.stdout, /ASSETS\.json/);
  assert.doesNotMatch(r.stderr, /at /);
});

test('flags non-power-of-two and oversized images in png, jpeg and webp', () => {
  const r = run({ 'a.png': png(500, 256), 'b.jpg': jpeg(8192, 8192), 'c.webp': webpX(300, 300) },
    listed('a.png', 'b.jpg', 'c.webp'));
  assert.equal(r.status, 1);
  assert.match(r.stdout, /a\.png.*500x256.*power of two/);
  assert.match(r.stdout, /b\.jpg.*8192x8192.*larger/);
  assert.match(r.stdout, /c\.webp.*300x300/);
});

test('flags a file over its type budget', () => {
  const r = run({ 'big.png': png(512, 512, 3 * 1024 * 1024) }, listed('big.png'));
  assert.equal(r.status, 1);
  assert.match(r.stdout, /big\.png.*budget/);
});

test('a missing directory is a usage error', () => {
  const r = spawnSync(process.execPath, [script, '/nonexistent-cwd'], { encoding: 'utf8' });
  assert.equal(r.status, 2);
});

test('unlisted streaming and zipped splats are reported', () => {
  for (const name of ['scene.rad', 'chunk.radc', 'scene.zip']) {
    const dir = mkdtempSync(join(tmpdir(), 'splat-'));
    writeFileSync(join(dir, name), 'x');
    writeFileSync(join(dir, 'ASSETS.json'), '{"assets":[]}');
    const run = spawnSync(process.execPath, [script, dir], { encoding: 'utf8' });
    assert.equal(run.status, 1, `${name}: ${run.stdout}${run.stderr}`);
  }
});
