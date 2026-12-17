import { test } from 'node:test';
import assert from 'node:assert/strict';
import { PerspectiveCamera, Vector3 } from 'three';
import { createPortalTransition } from '../src/modules/portal-transition.js';

const make = (options) => {
  const camera = new PerspectiveCamera();
  const t = createPortalTransition({
    camera,
    outside: { position: [0, 0, 6], target: [0, 0, 0] },
    inside: { position: [0, 0, 1], target: [0, 0, -2] },
    duration: 1,
    ...options,
  });
  return { camera, t };
};

test('starts outside and ends exactly inside, blend following', () => {
  const { camera, t } = make();
  t.update(0);
  assert.deepEqual(camera.position.toArray(), [0, 0, 6]);
  assert.equal(t.blend, 0);
  t.open(true);
  t.update(0.5);
  assert.ok(camera.position.z < 6 && camera.position.z > 1);
  t.update(10);
  assert.deepEqual(camera.position.toArray(), [0, 0, 1]);
  assert.equal(t.blend, 1);
  assert.ok(camera.getWorldDirection(new Vector3()).z < -0.99);
});

test('reverses from the current pose without a jump', () => {
  const { camera, t } = make();
  t.open(true);
  t.update(0.6);
  const before = camera.position.z;
  t.open(false);
  t.update(0);
  assert.equal(camera.position.z, before);
  t.update(10);
  assert.equal(camera.position.z, 6);
  assert.equal(t.blend, 0);
});

test('instant mode (reduced motion) jumps to the end pose', () => {
  const { camera, t } = make({ instant: true });
  t.open(true);
  t.update(0);
  assert.equal(camera.position.z, 1);
  assert.equal(t.blend, 1);
});
