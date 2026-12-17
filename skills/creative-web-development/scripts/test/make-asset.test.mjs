import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { join } from 'node:path';
import test from 'node:test';

const script = join(import.meta.dirname, '..', 'blender', 'make_asset.py');
const env = { ...process.env, PYTHONDONTWRITEBYTECODE: '1' };

// Runs `body` with the script loaded as module m; bpy is never imported.
function py(body) {
  const code = `import importlib.util, json, sys
s = importlib.util.spec_from_file_location('m', sys.argv[1])
m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
${body}
assert 'bpy' not in sys.modules`;
  const r = spawnSync('python3', ['-c', code, script], { encoding: 'utf8', env });
  assert.equal(r.status, 0, r.stderr);
  return r.stdout && JSON.parse(r.stdout);
}

test('knot mesh is closed, sized by its segments, and parametric', () => {
  const [a, b] = py(`print(json.dumps([m.knot_mesh(segments=40, sides=8), m.knot_mesh(segments=40, sides=8, p=3, q=4)]))`);
  const [verts, faces] = a;
  assert.equal(verts.length, 320);
  assert.equal(faces.length, 320);
  const edges = new Map();
  for (const f of faces) f.forEach((v, i) => {
    const key = [v, f[(i + 1) % f.length]].sort((x, y) => x - y).join();
    edges.set(key, (edges.get(key) ?? 0) + 1);
  });
  assert.ok([...edges.values()].every((n) => n === 2), 'every edge is shared by two faces');
  assert.notDeepEqual(a[0], b[0]);
});

test('knot mesh faces wind outward from the tube centre', () => {
  const [verts, faces] = py(`print(json.dumps(m.knot_mesh(segments=40, sides=8)))`);
  const mean = (ids) => [0, 1, 2].map((k) => ids.reduce((s, i) => s + verts[i][k], 0) / ids.length);
  const sub = (a, b) => a.map((v, k) => v - b[k]);
  const inward = faces.filter((f) => {
    const [a, b, c, d] = f.map((i) => verts[i]);
    const u = sub(c, a), v = sub(d, b); // diagonals give the quad normal
    const n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
    const ring = Math.floor(f[0] / 8), next = (ring + 1) % 40;
    const centre = mean([ring, next].flatMap((r) => Array.from({ length: 8 }, (_, j) => r * 8 + j)));
    return sub(mean(f), centre).reduce((s, x, k) => s + x * n[k], 0) <= 0;
  });
  assert.equal(inward.length, 0, `${inward.length} of ${faces.length} faces point inward`);
});

test('export options cover draco and drop what this Blender lacks', () => {
  const [plain, draco, old] = py(`
a = m.parse_args(['blender', '--', '--out', 'x.glb'])
b = m.parse_args(['blender', '--', '--out', 'x.glb', '--draco', '--draco-level', '8'])
print(json.dumps([m.export_kwargs(a), m.export_kwargs(b),
  m.supported(m.export_kwargs(b), {'filepath', 'export_format'})]))`);
  assert.equal(plain.export_format, 'GLB');
  assert.equal(plain.export_draco_mesh_compression_enable, false);
  assert.equal(draco.export_draco_mesh_compression_enable, true);
  assert.equal(draco.export_draco_mesh_compression_level, 8);
  assert.deepEqual(Object.keys(old[0]).sort(), ['export_format', 'filepath']);
  assert.ok(old[1].includes('export_draco_mesh_compression_enable'));
});

test('rejects parameters that would make a broken mesh', () => {
  for (const extra of [['--segments', '2'], ['--sides', '2'], ['--tube', '0']]) {
    const r = spawnSync('python3', [script, '--', '--out', 'x.glb', ...extra], { encoding: 'utf8', env });
    assert.equal(r.status, 2, extra.join(' '));
  }
});

test('without bpy it fails with a clear message and no traceback', () => {
  const r = spawnSync('python3', [script, '--', '--out', 'x.glb'], { encoding: 'utf8', env });
  assert.equal(r.status, 1);
  assert.match(r.stderr, /bpy.*blender --background/s);
  assert.doesNotMatch(r.stderr, /Traceback/);
});
