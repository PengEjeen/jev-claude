import {
  Color, Float32BufferAttribute, Group, InstancedMesh, Mesh, MeshStandardMaterial,
  Object3D, OctahedronGeometry, SphereGeometry, Vector3,
} from 'three';

// mulberry32
export function seeded(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), a | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const superRadius = (angle, m, n1, n2, n3) =>
  (Math.abs(Math.cos((m * angle) / 4)) ** n2 + Math.abs(Math.sin((m * angle) / 4)) ** n3) ** (-1 / n1);

/** 3D superformula solid, normalised to radius 1, coloured along its height and radius. */
export function superGeometry({ m = 7, n1 = 0.6, n2 = 1.2, n3 = 1.2, detail = 128, colors = ['#1b2a6b', '#ff7a59', '#ffe3b0'] } = {}) {
  const geometry = new SphereGeometry(1, detail * 2, detail);
  const position = geometry.attributes.position;
  const v = new Vector3();
  let max = 0;
  for (let i = 0; i < position.count; i++) {
    v.fromBufferAttribute(position, i);
    const theta = Math.atan2(v.z, v.x), phi = Math.asin(Math.min(Math.max(v.y, -1), 1));
    const r1 = superRadius(theta, m, n1, n2, n3), r2 = superRadius(phi, m, n1, n2, n3);
    v.set(r1 * Math.cos(theta) * r2 * Math.cos(phi), r2 * Math.sin(phi), r1 * Math.sin(theta) * r2 * Math.cos(phi));
    max = Math.max(max, v.length());
    position.setXYZ(i, v.x, v.y, v.z);
  }
  geometry.scale(1 / max, 1 / max, 1 / max);

  const stops = colors.map((c) => new Color(c));
  const color = new Color(), rgb = [];
  for (let i = 0; i < position.count; i++) {
    const t = Math.min(v.fromBufferAttribute(position, i).length(), 0.999) * (stops.length - 1);
    const k = Math.floor(t);
    color.lerpColors(stops[k], stops[k + 1], t - k);
    rgb.push(color.r, color.g, color.b);
  }
  geometry.setAttribute('color', new Float32BufferAttribute(rgb, 3));
  geometry.computeVertexNormals();
  return geometry;
}

/** A seeded sculpture: superformula core with a ring of crystal shards. Add your own lights. */
export function createProcedural({ seed = 1, detail = 128, shards = 140, m, n1 } = {}) {
  const random = seeded(seed);
  const core = new Mesh(
    superGeometry({ m: m ?? 5 + Math.floor(random() * 5), n1: n1 ?? 0.5 + random() * 0.5, detail }),
    new MeshStandardMaterial({ vertexColors: true, roughness: 0.32, metalness: 0.45 }),
  );
  core.scale.setScalar(1.35);

  const ring = new InstancedMesh(
    new OctahedronGeometry(1),
    new MeshStandardMaterial({ color: '#cfd8ff', roughness: 0.2, metalness: 0.8, flatShading: true }),
    shards,
  );
  const dummy = new Object3D();
  for (let i = 0; i < shards; i++) {
    const angle = (i / shards) * Math.PI * 2 + random() * 0.1;
    const radius = 1.75 + random() * 0.55;
    dummy.position.set(Math.cos(angle) * radius, (random() - 0.5) * 0.3, Math.sin(angle) * radius);
    dummy.rotation.set(random() * 6, random() * 6, random() * 6);
    const s = 0.012 + random() ** 3 * 0.09;
    dummy.scale.set(s, s * (1.5 + random() * 2), s);
    dummy.updateMatrix();
    ring.setMatrixAt(i, dummy.matrix);
  }
  const tilt = new Group();
  tilt.rotation.set(0.35, 0, -0.18);
  tilt.add(ring);

  const object = new Group();
  object.add(core, tilt);

  return {
    object,
    update(dt, elapsed) {
      core.rotation.y = elapsed * 0.18;
      ring.rotation.y = -elapsed * 0.08;
    },
    dispose() {
      for (const mesh of [core, ring]) {
        mesh.geometry.dispose();
        mesh.material.dispose();
      }
      ring.dispose();
      tilt.clear();
      object.clear();
    },
  };
}
