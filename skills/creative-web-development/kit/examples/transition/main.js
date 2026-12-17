import * as THREE from 'three';
import { createTransition } from '../../src/modules/transition.js';
import { createRenderer, pixelRatio, ready, reducedMotion } from '../../src/modules/ready.js';

const renderer = await createRenderer(THREE.WebGLRenderer);
document.body.prepend(renderer.domElement);
renderer.setPixelRatio(pixelRatio());
renderer.setSize(innerWidth, innerHeight);

const disposables = [];
const keep = (resource) => (disposables.push(resource), resource);

function world(background, sky, geometry, color, place) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(background);
  const material = keep(new THREE.MeshStandardMaterial({ color, roughness: 0.35, metalness: 0.4 }));
  const group = new THREE.Group();
  for (let i = 0; i < 48; i++) {
    const mesh = new THREE.Mesh(geometry, material);
    place(mesh, i);
    group.add(mesh);
  }
  const key = new THREE.DirectionalLight(0xffffff, 2.5);
  key.position.set(2, 3, 4);
  scene.add(group, key, new THREE.HemisphereLight(sky, 0x100808, 1.5));
  return { scene, group };
}

// Dusk: a spiral of crystals. Dawn: nested rings.
const dusk = world(0x0a0d1c, 0x5a78ff, keep(new THREE.OctahedronGeometry(0.28)), 0xc9d4ff, (m, i) => {
  const a = i * 2.39996, r = 0.34 * Math.sqrt(i + 1);
  m.position.set(Math.cos(a) * r, Math.sin(a) * r, -i * 0.04);
  m.scale.set(1, 2.2, 1);
  m.rotation.z = a - Math.PI / 2;
});
const dawn = world(0xe9d8c3, 0xfff1dd, keep(new THREE.TorusGeometry(1, 0.012, 8, 96)), 0xc24a2c, (m, i) => {
  m.scale.setScalar(0.25 + i * 0.045);
  m.rotation.set(Math.sin(i * 0.19) * 0.9, Math.cos(i * 0.13) * 0.9, 0);
});

const camera = new THREE.PerspectiveCamera(45, innerWidth / innerHeight, 0.1, 50);
camera.position.z = 7;
const still = reducedMotion();
const transition = createTransition({
  renderer,
  sceneA: dusk.scene, cameraA: camera,
  sceneB: dawn.scene, cameraB: camera,
  lambda: still ? Infinity : 2.2,
});

function resize() {
  renderer.setPixelRatio(pixelRatio());
  renderer.setSize(innerWidth, innerHeight);
  camera.aspect = innerWidth / innerHeight;
  camera.position.z = 7 / Math.min(1, camera.aspect);
  camera.updateProjectionMatrix();
  transition.resize();
}
let target = 0;
const toggle = () => transition.goTo((target = 1 - target));
const onKey = (e) => {
  if (e.code !== 'Space' && e.code !== 'Enter') return;
  e.preventDefault();
  toggle();
};
renderer.domElement.addEventListener('click', toggle);
addEventListener('keydown', onKey);
addEventListener('resize', resize);
resize();

const clock = new THREE.Timer();
const frame = () => {
  clock.update();
  const dt = Math.min(clock.getDelta(), 1 / 15);
  if (!still) {
    dusk.group.rotation.z += dt * 0.12;
    dawn.group.rotation.y += dt * 0.25;
  }
  transition.update(dt);
  transition.render();
};
frame();
ready({ renderer });
renderer.setAnimationLoop(frame);

window.__dispose = () => {
  renderer.setAnimationLoop(null);
  renderer.domElement.removeEventListener('click', toggle);
  removeEventListener('keydown', onKey);
  removeEventListener('resize', resize);
  transition.dispose();
  disposables.forEach((resource) => resource.dispose());
  renderer.dispose();
};
