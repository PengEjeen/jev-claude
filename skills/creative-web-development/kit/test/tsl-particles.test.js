import { test } from 'node:test';
import assert from 'node:assert/strict';
import { particleCount } from '../src/modules/tsl-particles.js';

test('particle budget scales down for the WebGL2 fallback and for touch devices', () => {
  const full = particleCount({ webgpu: true, mobile: false });
  assert.ok(particleCount({ webgpu: false, mobile: false }) < full);
  assert.ok(particleCount({ webgpu: true, mobile: true }) < full);
  assert.ok(particleCount({ webgpu: false, mobile: true }) <= particleCount({ webgpu: false, mobile: false }));
});
