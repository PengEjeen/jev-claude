import { test } from 'node:test';
import assert from 'node:assert/strict';
import { galaxy } from '../src/modules/splat-field.js';

const collect = (options) => {
  const out = [];
  galaxy(options, (center, scales, quaternion, opacity, color) =>
    out.push({ center: center.clone(), scales: scales.clone(), q: quaternion.clone(), opacity, color: color.clone() }));
  return out;
};

test('emits exactly count splats, deterministically, within bounds', () => {
  const a = collect({ count: 500, seed: 4, radius: 2 });
  assert.equal(a.length, 500);
  assert.deepEqual(a, collect({ count: 500, seed: 4, radius: 2 }));
  for (const s of a) {
    assert.ok(Math.hypot(s.center.x, s.center.z) <= 2.5);
    assert.ok(s.scales.toArray().every((v) => v > 0 && v < 0.3));
    assert.ok(Math.abs(s.q.length() - 1) < 1e-6);
    assert.ok(s.opacity > 0 && s.opacity <= 1);
  }
});
