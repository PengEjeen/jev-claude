import { PerspectiveCamera, Scene, WebGLRenderer } from 'three';
import { createSplats } from '../../src/modules/splats.js';
import { pixelRatio, ready, reducedMotion } from '../../src/modules/ready.js';

const status = document.querySelector('#status');
try {
  await start(new WebGLRenderer({ antialias: false }));
} catch (error) {
  console.warn(error);
  status.textContent = 'This demo needs WebGL2, which is not available in this browser.';
}

async function start(renderer) {
  renderer.setClearColor('#07070d');
  document.body.prepend(renderer.domElement);
  const scene = new Scene();
  const camera = new PerspectiveCamera(45, 1, 0.1, 50);
  const count = matchMedia('(pointer: coarse)').matches ? 25_000 : 70_000;
  const splats = createSplats({ renderer, count });
  scene.add(splats.object);

  const resize = () => {
    // Splats are soft already; full device resolution mostly costs fill rate.
    renderer.setPixelRatio(Math.min(pixelRatio(), 1.5));
    renderer.setSize(innerWidth, innerHeight);
    camera.aspect = innerWidth / innerHeight;
    const fit = 1 / Math.min(camera.aspect, 1) ** 1.1;
    camera.position.set(0, 2.1 * fit, 3.7 * fit);
    camera.lookAt(0, -0.15, 0);
    camera.updateProjectionMatrix();
  };
  addEventListener('resize', resize);
  resize();

  await splats.ready;
  status.textContent = `${count.toLocaleString('en')} splats generated in code, rendered with Spark`;

  const still = reducedMotion();
  let signalled = false;
  renderer.setAnimationLoop((now) => {
    splats.update(0, still ? 0 : now / 1000);
    renderer.render(scene, camera);
    // Spark sorts asynchronously, so wait for drawn splats rather than a frame count.
    if (!signalled && splats.sorted) {
      signalled = true;
      ready({ renderer });
    }
  });
}
