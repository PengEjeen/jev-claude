import * as THREE from 'three';
import { createCameraRig } from '../../src/modules/camera-rig.js';
import { createScroll } from '../../src/modules/scroll.js';
import { createRenderer, pixelRatio, ready, reducedMotion } from '../../src/modules/ready.js';

const renderer = await createRenderer(THREE.WebGLRenderer, { antialias: true });
document.body.prepend(renderer.domElement);
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x06070b);
scene.fog = new THREE.FogExp2(0x06070b, 0.055);
const camera = new THREE.PerspectiveCamera(55, 1, 0.1, 120);

// A shaft of rotated square frames ending in a lit core.
const frameGeometry = new THREE.TorusGeometry(4.2, 0.07, 4, 4);
const frameMaterial = new THREE.MeshStandardMaterial({ color: 0x9aa6b8, metalness: 0.6, roughness: 0.35, emissive: 0x2c3a58 });
const frames = new THREE.InstancedMesh(frameGeometry, frameMaterial, 48);
const dummy = new THREE.Object3D();
for (let i = 0; i < 48; i++) {
  dummy.position.set(Math.sin(i * 0.3) * 1.4, Math.cos(i * 0.21) * 0.9, -i * 1.6);
  dummy.rotation.z = i * 0.14;
  dummy.updateMatrix();
  frames.setMatrixAt(i, dummy.matrix);
}
const coreGeometry = new THREE.IcosahedronGeometry(1.3, 0);
const coreMaterial = new THREE.MeshStandardMaterial({ color: 0x331405, emissive: 0xff7a2f, emissiveIntensity: 0.25, flatShading: true });
const core = new THREE.Mesh(coreGeometry, coreMaterial);
core.position.z = -62;
const coreLight = new THREE.PointLight(0xff8a3d, 300, 45);
coreLight.position.set(0, 0, -59);
const sun = new THREE.DirectionalLight(0x9fc4ff, 2.2);
sun.position.set(-3, 5, 4);
scene.add(frames, core, coreLight, sun, new THREE.AmbientLight(0x404a60, 1));

const v = (x, y, z) => new THREE.Vector3(x, y, z);
const rig = createCameraRig({
  camera,
  path: [v(0, 0.5, 9), v(1.4, 0.4, -10), v(-1.2, -0.3, -28), v(0.8, 0.6, -44), v(0, 0, -56)],
  targets: [v(0, 0, -6), v(0, 0.6, -22), v(0.4, 0, -40), v(0, 0, -60), v(0, 0, -62)],
  lambda: reducedMotion() ? Infinity : 3.5,
});
const scroll = createScroll();

function resize() {
  renderer.setPixelRatio(pixelRatio());
  renderer.setSize(innerWidth, innerHeight);
  camera.aspect = innerWidth / innerHeight;
  camera.fov = camera.aspect < 1 ? 75 : 55;
  camera.updateProjectionMatrix();
  scroll.resize();
}
addEventListener('resize', resize);
resize();

const clock = new THREE.Timer();
const frame = () => {
  clock.update();
  const dt = clock.getDelta();
  rig.setProgress(scroll.progress);
  rig.update(dt);
  if (!reducedMotion()) core.rotation.y += dt * 0.4;
  renderer.render(scene, camera);
};
frame();
ready({ renderer });
renderer.setAnimationLoop(frame);

window.__dispose = () => {
  renderer.setAnimationLoop(null);
  removeEventListener('resize', resize);
  scroll.dispose();
  frames.dispose();
  for (const resource of [frameGeometry, frameMaterial, coreGeometry, coreMaterial]) resource.dispose();
  renderer.dispose();
};
