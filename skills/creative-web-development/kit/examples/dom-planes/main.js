import * as THREE from 'three';
import { createDomPlanes } from '../../src/modules/dom-planes.js';
import { createRenderer, pixelRatio, ready, reducedMotion } from '../../src/modules/ready.js';

// Procedural artwork, one per figure.
function art([back, ink], draw) {
  const canvas = Object.assign(document.createElement('canvas'), { width: 800, height: 600 });
  const g = canvas.getContext('2d');
  g.fillStyle = back;
  g.fillRect(0, 0, 800, 600);
  g.strokeStyle = g.fillStyle = ink;
  draw(g);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}
const textures = [
  art(['#232052', '#ff9b54'], (g) => {
    g.lineWidth = 14;
    for (let r = 40; r < 520; r += 56) { g.beginPath(); g.arc(520, 330, r, 0, Math.PI * 2); g.stroke(); }
  }),
  art(['#0d3b3f', '#7fe0c8'], (g) => {
    for (let x = -600; x < 800; x += 90) { g.beginPath(); g.moveTo(x, 600); g.lineTo(x + 600, 0); g.lineTo(x + 636, 0); g.lineTo(x + 36, 600); g.fill(); }
  }),
  art(['#4a1836', '#ffb3c1'], (g) => {
    for (let y = 50; y < 600; y += 70) for (let x = 50; x < 800; x += 70) { g.beginPath(); g.arc(x, y, 6 + (x + y) / 70, 0, Math.PI * 2); g.fill(); }
  }),
];

const renderer = await createRenderer(THREE.WebGLRenderer, { antialias: true, alpha: true });
document.body.prepend(renderer.domElement);
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(35);
const planes = createDomPlanes({
  camera,
  items: [...document.querySelectorAll('.frame')].map((element, i) => ({ element, texture: textures[i] })),
  maxBend: reducedMotion() ? 0 : 80,
});
scene.add(planes.object);

const resize = () => {
  renderer.setPixelRatio(pixelRatio());
  renderer.setSize(innerWidth, innerHeight);
  planes.resize(innerWidth, innerHeight);
};
addEventListener('resize', resize);
resize();

const clock = new THREE.Timer();
const frame = () => {
  clock.update();
  planes.update(clock.getDelta());
  renderer.render(scene, camera);
};
frame();
document.body.classList.add('gl');
renderer.setAnimationLoop(frame);
ready({ renderer });

window.__dispose = () => {
  renderer.setAnimationLoop(null);
  removeEventListener('resize', resize);
  document.body.classList.remove('gl');
  planes.dispose();
  for (const texture of textures) texture.dispose();
  renderer.dispose();
};
