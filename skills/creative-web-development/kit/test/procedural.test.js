import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createProcedural, seeded, superGeometry } from '../src/modules/procedural.js';

test('seeded rng is deterministic and in [0, 1)', () => {
  const a = seeded(7), b = seeded(7);
  for (let i = 0; i < 100; i++) {
    const v = a();
    assert.equal(v, b());
    assert.ok(v >= 0 && v < 1);
  }
  assert.notEqual(seeded(1)(), seeded(2)());
});

test('superGeometry is finite, indexed within range and coloured per vertex', () => {
  const g = superGeometry({ m: 7, n1: 0.3, detail: 24 });
  const p = g.attributes.position;
  assert.ok(p.array.every(Number.isFinite));
  assert.ok(g.attributes.normal.array.every(Number.isFinite));
  assert.equal(g.attributes.color.count, p.count);
  assert.ok(g.index.array.every((i) => i < p.count));
});

test('dispose releases every geometry and material', () => {
  const s = createProcedural({ seed: 3, detail: 16, shards: 5 });
  const resources = new Set();
  s.object.traverse((o) => {
    if (o.geometry) resources.add(o.geometry);
    if (o.material) resources.add(o.material);
  });
  let disposed = 0;
  for (const r of resources) r.addEventListener('dispose', () => disposed++);
  s.update(0.016, 1);
  s.dispose();
  assert.equal(disposed, resources.size);
  assert.equal(s.object.children.length, 0);
});
