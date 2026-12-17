import assert from 'node:assert/strict';
import test from 'node:test';
import { createWater, gerstner, waveHeight, WAVES } from '../src/modules/water.js';

const sub = (a, b) => a.map((v, i) => v - b[i]);
const cross = ([a, b, c], [d, e, f]) => [b * f - c * e, c * d - a * f, a * e - b * d];
const unit = (v) => v.map((n) => n / Math.hypot(...v));

test('flat water when there are no waves', () => {
  assert.deepEqual(gerstner(1, 2, 3, []), { position: [1, 0, 2], normal: [0, 1, 0] });
});

test('analytic normal matches the displaced surface', () => {
  const e = 1e-5;
  for (const [x, z, t] of [[0, 0, 0], [1.3, -2.1, 0.7], [-4, 5, 9]]) {
    const at = (dx, dz) => gerstner(x + dx, z + dz, t).position;
    const numeric = unit(cross(sub(at(0, e), at(0, -e)), sub(at(e, 0), at(-e, 0))));
    gerstner(x, z, t).normal.forEach((n, i) => assert.ok(Math.abs(n - numeric[i]) < 1e-4));
  }
});

test('waveHeight is the height above a world position, not above the undisplaced vertex', () => {
  for (const [x, z, t] of [[0.4, 1.9, 2], [-3, 0.2, 5.5]]) {
    const [px, py, pz] = gerstner(x, z, t).position;
    assert.ok(Math.abs(waveHeight(px, pz, t) - py) < 1e-3);
  }
});

test('rejects waves that would fold the surface over itself', () => {
  assert.throws(() => createWater({ waves: [{ ...WAVES[0], steepness: 1.4 }] }), /fold/);
});

test('waveHeight stays on the surface at total steepness near 1', () => {
  const waves = [
    { direction: [1, 0], wavelength: 6, amplitude: 0.3, steepness: 0.5 },
    { direction: [0.6, 0.8], wavelength: 3.5, amplitude: 0.3, steepness: 0.49 },
  ];
  let worst = 0;
  for (let i = 0; i < 4000; i++) {
    const [px, py, pz] = gerstner((i % 80) * 0.173 - 7, Math.floor(i / 80) * 0.291 - 7, i * 0.013, waves).position;
    worst = Math.max(worst, Math.abs(waveHeight(px, pz, i * 0.013, waves) - py));
  }
  assert.ok(worst < 0.01, `worst height error ${worst}`);
});

test('rejects empty waves and zero-length directions', () => {
  assert.throws(() => createWater({ waves: [] }), /at least one wave/);
  assert.throws(() => createWater({ waves: [{ ...WAVES[0], direction: [0, 0] }] }), /direction/);
});

test('update advances time and dispose releases geometry and material', () => {
  const water = createWater({ segments: 8 });
  let disposed = 0;
  water.object.geometry.addEventListener('dispose', () => disposed++);
  water.object.material.addEventListener('dispose', () => disposed++);
  water.update(0.1, 2.5);
  assert.equal(water.object.material.uniforms.uTime.value, 2.5);
  assert.equal(water.heightAt(1, 1), waveHeight(1, 1, 2.5));
  water.dispose();
  assert.equal(disposed, 2);
});
