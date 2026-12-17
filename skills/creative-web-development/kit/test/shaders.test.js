import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';

// smoothstep is undefined when edge0 >= edge1 (GLSL ES 3.0, WGSL differs). Only literal edges are checked.
const NUM = String.raw`(-?(?:\d+\.?\d*|\.\d+))`;
const reversed = (source) => [...source.matchAll(new RegExp(String.raw`smoothstep\(\s*${NUM}\s*,\s*${NUM}\s*,`, 'g'))]
  .filter(([, a, b]) => Number(a) >= Number(b)).map(([call]) => call);

test('detects literal reversed edges', () => {
  assert.equal(reversed('smoothstep(0.5, 0.1, d) smoothstep(.2,.2,x)').length, 2);
  assert.equal(reversed('smoothstep(-0.5, 0.1, d) smoothstep(front - 0.1, front, n)').length, 0);
});

test('no shader or TSL in the kit reverses the edges', () => {
  const root = join(import.meta.dirname, '..');
  const bad = ['src', 'examples'].flatMap((dir) => readdirSync(join(root, dir), { recursive: true })
    .filter((f) => /\.(js|jsx|glsl|html)$/.test(f))
    .flatMap((f) => reversed(readFileSync(join(root, dir, f), 'utf8')).map((call) => `${dir}/${f}: ${call}`)));
  assert.deepEqual(bad, []);
});
