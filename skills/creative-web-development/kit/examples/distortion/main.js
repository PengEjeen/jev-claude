import * as THREE from 'three';
import { createDistortion } from '../../src/modules/distortion.js';
import { fbm2 } from '../../src/modules/noise.js';
import { createRenderer, pixelRatio, ready, reducedMotion } from '../../src/modules/ready.js';

// Procedural poster: banded sunset over layered ridges.
function poster() {
  const canvas = Object.assign(document.createElement('canvas'), { width: 1280, height: 800 });
  const g = canvas.getContext('2d');
  const sky = g.createLinearGradient(0, 0, 0, 800);
  sky.addColorStop(0, '#141a3a');
  sky.addColorStop(0.55, '#b8456a');
  sky.addColorStop(0.8, '#ffb25c');
  g.fillStyle = sky;
  g.fillRect(0, 0, 1280, 800);
  g.fillStyle = '#ffe3a8';
  g.beginPath();
  g.arc(640, 420, 180, 0, Math.PI * 2);
  g.fill();
  g.fillStyle = sky;
  for (let i = 0; i < 7; i++) g.fillRect(440, 440 + i * 26, 400, 3 + i * 2);
  ['#7c3560', '#4d2451', '#2a173d', '#120d26'].forEach((color, layer) => {
    g.fillStyle = color;
    g.beginPath();
    g.moveTo(0, 800);
    for (let x = 0; x <= 1280; x += 8) g.lineTo(x, 430 + layer * 80 + fbm2(x / 190 + layer * 9, layer) * 170);
    g.lineTo(1280, 800);
    g.fill();
  });
  g.strokeStyle = '#ffffff30';
  for (let x = 40; x < 1280; x += 80) g.strokeRect(x, -1, 0, 802);
  g.fillStyle = '#fff4df';
  g.font = '300 56px Georgia, serif'; // narrow enough to survive a portrait crop
  g.textAlign = 'center';
  g.fillText('AFTERGLOW', 640, 140);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

const renderer = await createRenderer(THREE.WebGLRenderer);
document.body.prepend(renderer.domElement);
const scene = new THREE.Scene();
const camera = new THREE.Camera();
const texture = poster();
const distortion = createDistortion({ renderer, texture, strength: reducedMotion() ? 0 : 0.11 });
scene.add(distortion.object);

function resize() {
  renderer.setPixelRatio(pixelRatio());
  renderer.setSize(innerWidth, innerHeight);
  distortion.resize(innerWidth, innerHeight);
}
const onPointer = (e) => distortion.setPointer(e.clientX / innerWidth, 1 - e.clientY / innerHeight);
addEventListener('pointermove', onPointer);
addEventListener('pointerdown', onPointer);
addEventListener('resize', resize);
resize();

const clock = new THREE.Timer();
const frame = () => {
  clock.update();
  distortion.update(clock.getDelta());
  renderer.render(scene, camera);
};
frame();
ready({ renderer });
renderer.setAnimationLoop(frame);

window.__dispose = () => {
  renderer.setAnimationLoop(null);
  removeEventListener('pointermove', onPointer);
  removeEventListener('pointerdown', onPointer);
  removeEventListener('resize', resize);
  distortion.dispose();
  texture.dispose();
  renderer.dispose();
};
