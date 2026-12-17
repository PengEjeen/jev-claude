import {
  ACESFilmicToneMapping, DirectionalLight, HemisphereLight, PerspectiveCamera, Scene, WebGLRenderer,
} from 'three';
import { createProcedural } from '../../src/modules/procedural.js';
import { pixelRatio, ready, reducedMotion } from '../../src/modules/ready.js';

const status = document.querySelector('#status');
const button = document.querySelector('#next');
try {
  start(new WebGLRenderer({ antialias: true }));
} catch (error) {
  console.warn(error);
  status.textContent = 'This demo needs WebGL2, which is not available in this browser.';
  button.hidden = true;
}

function start(renderer) {
  renderer.setClearColor('#07070d');
  renderer.toneMapping = ACESFilmicToneMapping;
  document.body.prepend(renderer.domElement);

  const scene = new Scene();
  const camera = new PerspectiveCamera(40, 1, 0.1, 50);
  const key = new DirectionalLight('#fff1dd', 3);
  key.position.set(3, 4, 5);
  const rim = new DirectionalLight('#5a7bff', 4);
  rim.position.set(-5, 1, -3);
  scene.add(new HemisphereLight('#8d9bff', '#1a0e18', 1.2), key, rim);

  let seed = 0, sculpture;
  const grow = () => {
    sculpture?.object.removeFromParent();
    sculpture?.dispose();
    sculpture = createProcedural({ seed: ++seed });
    scene.add(sculpture.object);
    status.textContent = `Seed ${seed}: geometry built in code`;
  };

  const still = reducedMotion();
  const render = (now = 0) => {
    sculpture.update(0, still ? 0 : now / 1000);
    renderer.render(scene, camera);
  };
  const resize = () => {
    renderer.setPixelRatio(pixelRatio());
    renderer.setSize(innerWidth, innerHeight);
    camera.aspect = innerWidth / innerHeight;
    camera.position.set(0, 1, 7 / Math.min(camera.aspect, 1) ** 1.05);
    camera.lookAt(0, -0.25, 0);
    camera.updateProjectionMatrix();
    render();
  };

  grow();
  addEventListener('resize', resize);
  resize();
  button.addEventListener('click', () => { grow(); render(performance.now()); });
  if (!still) renderer.setAnimationLoop(render);
  ready({ renderer });
}
