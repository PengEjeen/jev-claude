import * as THREE from 'three';
import { createRenderer, pixelRatio, ready, reducedMotion } from '../../src/modules/ready.js';
import { createBlobs } from '../../src/modules/sdf-blobs.js';

const renderer = await createRenderer(THREE.WebGLRenderer, { antialias: true });
renderer.setClearColor('#141a2b');
renderer.toneMapping = THREE.ACESFilmicToneMapping;
document.body.prepend(renderer.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
const key = new THREE.DirectionalLight('#ffffff', 2);
key.position.set(0.5, 0.8, 0.6);
scene.add(key, new THREE.HemisphereLight('#aab8ff', '#1a1020', 1.5));

// raster geometry that cuts through the blobs
const ringGeometry = new THREE.TorusGeometry(1.7, 0.09, 24, 160).rotateX(Math.PI / 2.3);
const pillarGeometry = new THREE.BoxGeometry(0.28, 4.4, 0.28);
const material = new THREE.MeshStandardMaterial({ color: '#d9d4c7', roughness: 0.4 });
const pillar = new THREE.Mesh(pillarGeometry, material);
pillar.position.set(0.55, 0, 0.1);
scene.add(new THREE.Mesh(ringGeometry, material), pillar);

const coarse = matchMedia('(pointer: coarse)').matches;
const blobs = createBlobs({
  balls: [0.85, 0.6, 0.55, 0.45, 0.4].map((radius) => ({ center: [0, 0, 0], radius })),
  blend: 0.85,
  steps: coarse ? 48 : 64,
});
scene.add(blobs.object);

const place = (t) => {
  blobs.balls.forEach((ball, i) => {
    const a = t * (0.3 + i * 0.07) + i * 2.4;
    const reach = i ? 1.15 : 0.3;
    ball.set(Math.cos(a) * reach, Math.sin(a * 1.3 + i) * reach * 0.7, Math.sin(a) * reach, ball.w);
  });
  blobs.update();
};

const still = reducedMotion();
const render = (now = 0) => {
  place(still ? 4 : now / 1000);
  renderer.render(scene, camera);
};
const resize = () => {
  // every covered pixel marches the field, so cap the pixel ratio harder than for meshes
  renderer.setPixelRatio(Math.min(pixelRatio(), 1.5));
  renderer.setSize(innerWidth, innerHeight);
  camera.aspect = innerWidth / innerHeight;
  camera.position.z = 6.5 / Math.min(1, camera.aspect) ** 0.8;
  camera.updateProjectionMatrix();
  render(performance.now());
};
addEventListener('resize', resize);
resize();
if (!still) renderer.setAnimationLoop(render);
ready({ renderer });

window.__dispose = () => {
  renderer.setAnimationLoop(null);
  removeEventListener('resize', resize);
  blobs.dispose();
  ringGeometry.dispose();
  pillarGeometry.dispose();
  material.dispose();
  renderer.dispose();
};
