import assert from 'node:assert/strict';
import test from 'node:test';
import { BackSide } from 'three';
import { blobDistance, createBlobs } from '../src/modules/sdf-blobs.js';

const ball = (x, y, z, radius) => ({ center: [x, y, z], radius });

test('one ball is an exact sphere distance', () => {
  assert.equal(blobDistance([3, 4, 0], [ball(0, 0, 0, 1)], 0.5), 4);
});

test('nearby balls merge, distant balls do not', () => {
  const near = [ball(-1, 0, 0, 1), ball(1, 0, 0, 1)];
  assert.ok(blobDistance([0, 0, 0], near, 0.8) < -0.1);
  const far = [ball(-5, 0, 0, 1), ball(5, 0, 0, 1)];
  assert.equal(blobDistance([-3, 0, 0], far, 0.8), 1);
});

test('the proxy box holds the whole merged surface and follows the balls', () => {
  const blobs = createBlobs({ balls: [ball(0, 0, 0, 1), ball(0, 0, 0, 1), ball(0, 0, 0, 1)], blend: 0.8 });
  blobs.balls[2].set(4, 0, 0, 0.5);
  blobs.update();
  const { uMin, uMax } = blobs.object.material.uniforms;
  assert.deepEqual(uMin.value.toArray(), [-1.8, -1.8, -1.8]);
  assert.deepEqual(uMax.value.toArray(), [5.3, 1.8, 1.8]);
  assert.deepEqual(blobs.object.scale.toArray(), [7.1, 3.6, 3.6]);
  assert.equal(blobs.object.position.x, 1.75);
  // outside the box there is never surface, even with three coincident balls
  const stacked = [ball(0, 0, 0, 1), ball(0, 0, 0, 1), ball(0, 0, 0, 1)];
  assert.ok(blobDistance([1.8, 0, 0], stacked, 0.8) > 0);
});

test('bounded march that writes depth, drawn from inside or outside the box', () => {
  const { material } = createBlobs({ balls: [ball(0, 0, 0, 1)], steps: 40 }).object;
  assert.equal(material.defines.STEPS, 40);
  assert.equal(material.defines.BALLS, 1);
  assert.equal(material.side, BackSide);
  assert.match(material.fragmentShader, /for \(int i = 0; i < STEPS; i\+\+\)/);
  assert.match(material.fragmentShader, /gl_FragDepth =/);
  assert.doesNotMatch(material.fragmentShader, /while/);
});

test('rejects no balls and a non-positive blend', () => {
  assert.throws(() => createBlobs({ balls: [] }), /at least one ball/);
  assert.throws(() => createBlobs({ balls: [ball(0, 0, 0, 1)], blend: 0 }), /blend/);
});

test('dispose releases geometry and material', () => {
  const blobs = createBlobs({ balls: [ball(0, 0, 0, 1)] });
  let disposed = 0;
  blobs.object.geometry.addEventListener('dispose', () => disposed++);
  blobs.object.material.addEventListener('dispose', () => disposed++);
  blobs.dispose();
  assert.equal(disposed, 2);
});
