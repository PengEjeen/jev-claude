import { PerspectiveCamera, Scene, WebGPURenderer } from 'three/webgpu';
import { createTslParticles, particleCount } from '../../src/modules/tsl-particles.js';
import { pixelRatio, ready, reducedMotion } from '../../src/modules/ready.js';

const status = document.querySelector('#status');
// ?webgl forces the fallback path so it can be tested on WebGPU hardware.
const renderer = new WebGPURenderer({ antialias: true, forceWebGL: new URLSearchParams(location.search).has('webgl') });

try {
  await renderer.init();
  start();
} catch (error) {
  console.warn(error);
  status.textContent = 'This demo needs WebGPU or WebGL2, and neither is available in this browser.';
}

function start() {
  const webgpu = renderer.backend.isWebGPUBackend === true;
  const count = particleCount({ webgpu, mobile: matchMedia('(pointer: coarse)').matches });
  status.textContent = `Backend: ${webgpu ? 'WebGPU' : 'WebGL2 fallback'}, ${count.toLocaleString('en')} particles`;
  renderer.onDeviceLost = () => { status.textContent = 'The GPU device was lost. Reload the page.'; };

  renderer.setClearColor('#07070d');
  document.body.prepend(renderer.domElement);
  const scene = new Scene();
  const camera = new PerspectiveCamera(45, 1, 0.1, 50);
  const particles = createTslParticles({ renderer, count });
  scene.add(particles.object);

  const resize = () => {
    renderer.setPixelRatio(pixelRatio());
    renderer.setSize(innerWidth, innerHeight);
    camera.aspect = innerWidth / innerHeight;
    camera.position.z = 5.8 / Math.min(camera.aspect, 1);
    camera.updateProjectionMatrix();
    renderer.render(scene, camera);
  };
  addEventListener('resize', resize);
  resize();

  // Let the current settle before the first visible frame.
  for (let i = 0; i < 10; i++) particles.update(1 / 30); // keep short: every step delays the first frame on slow GPUs

  if (!reducedMotion()) {
    let last = performance.now();
    renderer.setAnimationLoop((now) => {
      particles.update(Math.max(now - last, 0) / 1000);
      last = now;
      renderer.render(scene, camera);
    });
  } else {
    renderer.render(scene, camera);
  }
  ready({ renderer });
}
