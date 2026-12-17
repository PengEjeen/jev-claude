import assert from 'node:assert/strict';
import test from 'node:test';
import { createTrails } from '../src/modules/trails.js';

// Stands in for WebGLRenderer: only what GPUComputationRenderer touches, counting simulation passes.
function fakeRenderer({ float = true } = {}) {
  const renderer = {
    passes: 0,
    capabilities: { maxVertexTextures: 16 },
    extensions: { has: () => float },
    xr: { enabled: false },
    shadowMap: { autoUpdate: true },
    getRenderTarget: () => null,
    setRenderTarget() {},
    render() { renderer.passes++; },
  };
  return renderer;
}

test('one instanced ribbon per head, two vertices per history sample', () => {
  const trails = createTrails({ renderer: fakeRenderer(), count: 5, length: 8 });
  const { geometry } = trails.object;
  assert.equal(geometry.instanceCount, 5);
  assert.equal(geometry.getAttribute('position').count, 16);
  assert.equal(geometry.index.count, 7 * 6);
  assert.deepEqual([...geometry.getAttribute('column').array], [0, 1, 2, 3, 4]);
  trails.dispose();
});

test('history fills before the first frame', () => {
  const renderer = fakeRenderer();
  createTrails({ renderer, count: 4, length: 16 }).dispose();
  assert.ok(renderer.passes >= 15);
});

test('history advances at a fixed rate, whatever the display rate', () => {
  const run = (fps) => {
    const renderer = fakeRenderer();
    const trails = createTrails({ renderer, count: 4, length: 8, rate: 60 });
    const before = renderer.passes;
    for (let i = 0; i < fps; i++) trails.update(1 / fps);
    trails.dispose();
    return renderer.passes - before;
  };
  for (const fps of [30, 60, 144]) assert.ok(Math.abs(run(fps) - 60) <= 1, `${fps} fps`);
});

test('a long stall does not replay the lost time', () => {
  const renderer = fakeRenderer();
  const trails = createTrails({ renderer, count: 4, length: 8 });
  const before = renderer.passes;
  trails.update(5);
  trails.update(0);
  assert.equal(renderer.passes - before, 4);
  trails.dispose();
});

test('rejects sizes that are not a usable texture', () => {
  const renderer = fakeRenderer();
  for (const bad of [{ count: 0 }, { count: 5000 }, { length: 1 }, { length: 1.5 }]) {
    assert.throws(() => createTrails({ renderer, ...bad }), /createTrails/);
  }
});

test('dispose releases geometry, material and both history targets', () => {
  const trails = createTrails({ renderer: fakeRenderer({ float: false }), count: 4, length: 8 });
  let disposed = 0;
  const watch = (resource) => resource.addEventListener('dispose', () => disposed++);
  watch(trails.object.geometry);
  watch(trails.object.material);
  trails.targets.forEach(watch);
  trails.dispose();
  assert.equal(disposed, 4);
});
