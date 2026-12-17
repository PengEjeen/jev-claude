import * as THREE from 'three';
import { createRenderer, pixelRatio, ready, reducedMotion } from '../../src/modules/ready.js';
import { createTrails } from '../../src/modules/trails.js';

const renderer = await createRenderer(THREE.WebGLRenderer, { antialias: true });
renderer.setClearColor('#07080f');
document.body.prepend(renderer.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
const coarse = matchMedia('(pointer: coarse)').matches;
const trails = createTrails(coarse ? { renderer, count: 600, length: 32, rate: 40 } : { renderer });
scene.add(trails.object);

const still = reducedMotion();
let last = performance.now();
const render = (now = last) => {
  if (!still) {
    trails.update(Math.min((now - last) / 1000, 0.1));
    trails.object.rotation.y = now / 12000;
  }
  last = now;
  renderer.render(scene, camera);
};
const resize = () => {
  renderer.setPixelRatio(pixelRatio());
  renderer.setSize(innerWidth, innerHeight);
  camera.aspect = innerWidth / innerHeight;
  camera.position.z = 6 / Math.min(1, camera.aspect) ** 0.8; // portrait pulls back instead of cropping
  camera.updateProjectionMatrix();
  renderer.render(scene, camera);
};
addEventListener('resize', resize);
resize();
if (!still) renderer.setAnimationLoop(render);
ready({ renderer });

window.__dispose = () => {
  renderer.setAnimationLoop(null);
  removeEventListener('resize', resize);
  trails.dispose();
  renderer.dispose();
};
