import test from 'node:test';
import assert from 'node:assert/strict';
import { PerspectiveCamera, Vector3 } from 'three';
import { createCameraRig, damp } from '../src/modules/camera-rig.js';

const path = [new Vector3(0, 0, 10), new Vector3(0, 0, 0)];
const targets = [new Vector3(0, 0, 0), new Vector3(0, 0, -10)];

test('damp is frame-rate independent', () => {
  const once = damp(0, 1, 4, 0.1);
  const twice = damp(damp(0, 1, 4, 0.05), 1, 4, 0.05);
  assert.ok(Math.abs(once - twice) < 1e-12);
});

test('rig eases toward progress and converges', () => {
  const camera = new PerspectiveCamera();
  const rig = createCameraRig({ camera, path, targets, lambda: 4 });
  assert.equal(camera.position.z, 10);
  rig.setProgress(1);
  rig.update(0.1);
  assert.ok(camera.position.z < 10 && camera.position.z > 0);
  for (let i = 0; i < 200; i++) rig.update(0.05);
  assert.ok(Math.abs(camera.position.z) < 1e-3);
});

test('lambda Infinity snaps (reduced motion) and progress is clamped', () => {
  const camera = new PerspectiveCamera();
  const rig = createCameraRig({ camera, path, targets, lambda: Infinity });
  rig.setProgress(5);
  rig.update(0);
  assert.ok(Math.abs(camera.position.z) < 1e-9);
});

test('damp with lambda Infinity snaps even on a zero-length first frame', () => {
  assert.equal(damp(0, 1, Infinity, 0), 1);
});
