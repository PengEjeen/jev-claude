import * as THREE from 'three';
import { createPost } from '../../src/modules/post.js';
import { createRenderer, pixelRatio, ready, reducedMotion } from '../../src/modules/ready.js';

const renderer = await createRenderer(THREE.WebGLRenderer, { powerPreference: 'high-performance' });
document.body.prepend(renderer.domElement);
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x05060a);
const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 50);

const core = new THREE.Mesh(
  new THREE.TorusKnotGeometry(1, 0.32, 200, 32),
  new THREE.MeshStandardMaterial({ color: 0x8c93a8, metalness: 0.55, roughness: 0.3 }),
);
// HDR colours above 1 are what the bloom threshold picks up.
const tube = new THREE.TorusGeometry(2.2, 0.015, 8, 160);
const halos = [[4, 1.2, 0.35], [0.3, 2.2, 3.5], [2.5, 0.5, 3]].map((rgb, i) => {
  const halo = new THREE.Mesh(tube, new THREE.MeshBasicMaterial({ color: new THREE.Color(...rgb) }));
  halo.scale.setScalar(1 + i * 0.16);
  halo.rotation.set(1.1 + i * 0.7, i * 0.9, 0);
  return halo;
});
const warm = new THREE.PointLight(0xff8a3d, 90);
warm.position.set(3, 1, 2);
const cold = new THREE.PointLight(0x3da9ff, 90);
cold.position.set(-3, -1, 2);
const key = new THREE.DirectionalLight(0xdfe4ff, 1.2);
key.position.set(0, 2, 5);
scene.add(core, ...halos, warm, cold, key);

const still = reducedMotion();
const post = createPost({ renderer, scene, camera, grain: !still });

function resize() {
  renderer.setPixelRatio(pixelRatio());
  renderer.setSize(innerWidth, innerHeight);
  post.resize(innerWidth, innerHeight);
  camera.aspect = innerWidth / innerHeight;
  camera.position.z = 8.5 / Math.min(1, camera.aspect);
  camera.updateProjectionMatrix();
}
addEventListener('resize', resize);
resize();

const clock = new THREE.Timer();
core.rotation.set(0.5, 0.4, 0);
const frame = () => {
  clock.update();
  const dt = clock.getDelta();
  if (!still) {
    core.rotation.y += dt * 0.3;
    halos.forEach((halo, i) => { halo.rotation.y += dt * (0.15 + i * 0.07); });
  }
  post.render(dt);
};
frame();
ready({ renderer });
renderer.setAnimationLoop(frame);

window.__dispose = () => {
  renderer.setAnimationLoop(null);
  removeEventListener('resize', resize);
  post.dispose();
  core.geometry.dispose();
  tube.dispose();
  for (const mesh of [core, ...halos]) mesh.material.dispose();
  renderer.dispose();
};
