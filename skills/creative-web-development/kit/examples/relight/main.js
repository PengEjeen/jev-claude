import * as THREE from 'three';
import { createDepthRelight } from '../../src/modules/depth-relight.js';
import { fbm2 } from '../../src/modules/noise.js';
import { createRenderer, pixelRatio, ready, reducedMotion } from '../../src/modules/ready.js';

const smooth = (a, b, x) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};

// A carved stone medallion: colour and depth are authored together.
function medallion(size = 640) {
  const color = new Uint8Array(size * size * 4);
  const depth = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const px = (x / size) * 2 - 1, py = (y / size) * 2 - 1;
      const r = Math.hypot(px, py), a = Math.atan2(py, px);
      const grain = fbm2(px * 14, py * 14);
      const vein = 1 - smooth(0, 0.035, Math.abs(fbm2(px * 3 + 7, py * 3) - 0.5));

      const dome = 0.75 * Math.sqrt(Math.max(0, 1 - (r / 0.2) ** 2));
      const petal = Math.abs(Math.cos(a * 6));
      const petals = smooth(0.02, -0.02, r - (0.34 + 0.24 * petal)) * smooth(0.2, 0.24, r) * (0.25 + 0.3 * petal);
      const ring = (at, width, h) => h * Math.sqrt(Math.max(0, 1 - ((r - at) / width) ** 2));
      const beads = ring(0.72, 0.05, 0.45) * Math.max(0, Math.cos(a * 36)) ** 0.5;
      const relief = dome + petals + ring(0.64, 0.025, 0.3) + beads + ring(0.83, 0.05, 0.55);
      const h = Math.min(1, 0.12 + relief + (grain - 0.5) * 0.07);

      const gold = Math.max(vein * 0.8, smooth(0.02, 0, Math.abs(r - 0.83) - 0.02), smooth(0.02, -0.02, r - 0.2));
      const stone = [118, 112, 108].map((c) => c * (0.7 + grain * 0.6));
      const metal = [205, 150, 62];
      const i = (y * size + x) * 4;
      color.set([...stone.map((c, k) => c + (metal[k] - c) * gold), 255], i);
      depth.set([h * 255, 0, 0, 255], i);
    }
  }
  const make = (data, colorSpace) => {
    const texture = new THREE.DataTexture(data, size, size);
    texture.colorSpace = colorSpace;
    texture.magFilter = texture.minFilter = THREE.LinearFilter;
    texture.needsUpdate = true;
    return texture;
  };
  return { colorMap: make(color, THREE.SRGBColorSpace), depthMap: make(depth, THREE.NoColorSpace) };
}

const renderer = await createRenderer(THREE.WebGLRenderer);
document.body.prepend(renderer.domElement);
const scene = new THREE.Scene();
const camera = new THREE.Camera();
const maps = medallion();
const relight = createDepthRelight(maps);
scene.add(relight.object);

let pointer = null;
function resize() {
  renderer.setPixelRatio(pixelRatio());
  renderer.setSize(innerWidth, innerHeight);
  relight.resize(innerWidth, innerHeight);
}
const onPointer = (e) => { pointer = [e.clientX / innerWidth, 1 - e.clientY / innerHeight]; };
addEventListener('pointermove', onPointer);
addEventListener('pointerdown', onPointer);
addEventListener('resize', resize);
resize();

const still = reducedMotion();
const clock = new THREE.Timer();
const frame = () => {
  clock.update();
  const t = still ? 0 : clock.getElapsed() * 0.5;
  const [x, y] = pointer
    ? relight.toImageUv(...pointer)
    : [0.5 - 0.36 * Math.cos(t), 0.72 + 0.14 * Math.sin(t)];
  relight.setLight(x, y, 0.3);
  renderer.render(scene, camera);
};
frame();
ready({ renderer });
renderer.setAnimationLoop(frame);

window.__dispose = () => {
  renderer.setAnimationLoop(null);
  removeEventListener('pointermove', onPointer);
  removeEventListener('pointerdown', onPointer);
  removeEventListener('resize', resize);
  relight.dispose();
  maps.colorMap.dispose();
  maps.depthMap.dispose();
  renderer.dispose();
};
