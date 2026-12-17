import test from 'node:test';
import assert from 'node:assert/strict';
import { fbm2 } from '../src/modules/noise.js';
import { createPointerTracker } from '../src/modules/distortion.js';

test('fbm2 is deterministic, within 0..1 and continuous', () => {
  for (let i = 0; i < 500; i++) {
    const x = i * 0.137 - 20;
    const v = fbm2(x, -x * 0.7);
    assert.ok(v >= 0 && v <= 1);
    assert.equal(v, fbm2(x, -x * 0.7));
    assert.ok(Math.abs(v - fbm2(x + 1e-4, -x * 0.7)) < 0.01);
  }
});

test('pointer velocity follows movement, then decays', () => {
  const p = createPointerTracker();
  p.move(0.2, 0.5);
  p.update(1 / 60);
  assert.equal(p.vx, 0); // first sample has no previous position
  p.move(0.3, 0.5);
  p.update(1 / 60);
  const fast = p.vx;
  assert.ok(fast > 0 && p.vy === 0);
  p.update(1 / 60);
  assert.ok(p.vx < fast);
});

test('pointer tracker ignores a zero dt', () => {
  const p = createPointerTracker();
  p.move(0, 0);
  p.update(0);
  p.move(1, 1);
  p.update(0);
  assert.ok(Number.isFinite(p.vx) && Number.isFinite(p.vy));
});
