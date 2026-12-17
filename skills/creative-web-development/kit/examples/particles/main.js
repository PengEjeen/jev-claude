import * as THREE from 'three';
import { createParticles } from '../../src/modules/particles.js';
import { createRenderer, pixelRatio, ready, reducedMotion } from '../../src/modules/ready.js';

const renderer = await createRenderer(THREE.WebGLRenderer, { powerPreference: 'high-performance' });
renderer.setClearColor(0x06070b);
document.body.prepend(renderer.domElement);
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 50);

const mobile = matchMedia('(pointer: coarse)').matches;
renderer.setPixelRatio(pixelRatio());
const particles = createParticles({ renderer, size: mobile ? 128 : 256, pointSize: mobile ? 5 : 2.4 });
scene.add(particles.object);
document.querySelector('#count').textContent = particles.object.geometry.attributes.ref.count.toLocaleString('en');

function resize() {
  renderer.setPixelRatio(pixelRatio());
  renderer.setSize(innerWidth, innerHeight);
  camera.aspect = innerWidth / innerHeight;
  // keep the whole shape visible on portrait screens
  camera.position.z = Math.max(5.6, 5 / Math.min(1, camera.aspect * 0.9));
  camera.updateProjectionMatrix();
  particles.resize();
  renderer.render(scene, camera);
}

const pointer = new THREE.Vector3();
const onPointer = (e) => {
  pointer.set((e.clientX / innerWidth) * 2 - 1, 1 - (e.clientY / innerHeight) * 2, 0.5).unproject(camera);
  pointer.sub(camera.position).normalize();
  particles.setPointer(pointer.multiplyScalar(-camera.position.z / pointer.z).add(camera.position));
};
addEventListener('pointermove', onPointer);
addEventListener('resize', resize);

// settle the flow before the first frame
let time = 0;
const step = () => particles.update(1 / 60, (time += 1 / 60));
for (let i = 0; i < 90; i++) step();
resize();
ready({ renderer });

if (!reducedMotion()) {
  const clock = new THREE.Timer();
  renderer.setAnimationLoop(() => {
    clock.update();
    particles.update(clock.getDelta(), clock.getElapsed() + time);
    renderer.render(scene, camera);
  });
}

window.__dispose = () => {
  renderer.setAnimationLoop(null);
  removeEventListener('pointermove', onPointer);
  removeEventListener('resize', resize);
  particles.dispose();
  renderer.dispose();
};
