import * as THREE from 'three';
import { createRenderer, pixelRatio, ready, reducedMotion } from '../../src/modules/ready.js';
import { createWater, WAVES } from '../../src/modules/water.js';

const renderer = await createRenderer(THREE.WebGLRenderer, { antialias: true });
renderer.setClearColor('#f0a878');
renderer.toneMapping = THREE.ACESFilmicToneMapping;
document.body.prepend(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color('#f0a878');
const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 200);
const coarse = matchMedia('(pointer: coarse)').matches;
// touch: fewer vertices, so drop the finest wave before it aliases
const water = createWater(coarse ? { segments: 160, waves: WAVES.slice(0, -1) } : { segments: 320 });
scene.add(water.object, new THREE.HemisphereLight('#ffe2c4', '#06202a', 2.5));

const geometry = new THREE.SphereGeometry(0.28, 32, 16);
const material = new THREE.MeshStandardMaterial({ color: '#e8452c', roughness: 0.35 });
const buoys = [[-1.2, 0.5], [0.7, -1.5], [1.6, 1.6]].map(([x, z]) => {
  const buoy = new THREE.Mesh(geometry, material);
  buoy.position.set(x, 0, z);
  scene.add(buoy);
  return buoy;
});

const still = reducedMotion();
const render = (now = 0) => {
  water.update(0, still ? 3 : now / 1000);
  for (const buoy of buoys) buoy.position.y = water.heightAt(buoy.position.x, buoy.position.z) + 0.08;
  renderer.render(scene, camera);
};
const resize = () => {
  renderer.setPixelRatio(pixelRatio());
  renderer.setSize(innerWidth, innerHeight);
  camera.aspect = innerWidth / innerHeight;
  const back = 7.5 / Math.min(1, camera.aspect) ** 0.5; // portrait pulls back instead of cropping
  camera.position.set(0, back * 0.3, back);
  camera.lookAt(0, 0, -1.5);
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
  water.dispose();
  geometry.dispose();
  material.dispose();
  renderer.dispose();
};
