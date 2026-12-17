import assert from 'node:assert/strict';
import test from 'node:test';
import { PerspectiveCamera, Texture, Vector3 } from 'three';
import { coverScale, createDomPlanes, fitDistance } from '../src/modules/dom-planes.js';

const element = (rect) => ({ rect, getBoundingClientRect() { return this.rect; } });
const texture = (width, height) => Object.assign(new Texture(), { image: { width, height } });

test('at fitDistance one world unit is one CSS pixel', () => {
  const camera = new PerspectiveCamera(35, 800 / 600, 1, 1e4);
  camera.position.z = fitDistance(600, camera.fov);
  camera.updateMatrixWorld();
  const corner = new Vector3(400, 300, 0).project(camera);
  assert.ok(Math.abs(corner.x - 1) < 1e-6 && Math.abs(corner.y - 1) < 1e-6);
});

test('coverScale crops the longer image axis', () => {
  assert.deepEqual(coverScale(1, 1, 200, 100), [0.5, 1]);
  assert.deepEqual(coverScale(200, 100, 100, 100), [1, 0.5]);
});

test('planes follow their elements and are hidden off screen', () => {
  const camera = new PerspectiveCamera();
  const el = element({ left: 100, top: 50, width: 200, height: 100 });
  const planes = createDomPlanes({ camera, items: [{ element: el, texture: texture(400, 400) }] });
  planes.resize(800, 600);
  planes.update(1 / 60);
  const [mesh] = planes.object.children;
  assert.deepEqual(mesh.position.toArray(), [-200, 200, 0]);
  assert.deepEqual([mesh.scale.x, mesh.scale.y], [200, 100]);
  assert.equal(mesh.visible, true);

  el.rect = { left: 100, top: 900, width: 200, height: 100 };
  planes.update(1 / 60);
  assert.equal(mesh.visible, false);
});

test('uv scale waits for the image and reads the video frame size', () => {
  const el = element({ left: 0, top: 0, width: 100, height: 100 });
  const loading = new Texture(); // image stays null until a loader finishes
  const video = Object.assign(new Texture(), { image: { width: 0, height: 0, videoWidth: 0, videoHeight: 0 } });
  const items = [loading, video].map((map) => ({ element: el, texture: map }));
  const planes = createDomPlanes({ camera: new PerspectiveCamera(), items });
  planes.resize(800, 600);
  const scales = () => planes.object.children.map((mesh) => mesh.material.uniforms.uScale.value.toArray());
  planes.update(1 / 60);
  assert.deepEqual(scales(), [[1, 1], [1, 1]]);
  loading.image = { width: 200, height: 100 };
  Object.assign(video.image, { videoWidth: 100, videoHeight: 200 });
  planes.update(1 / 60);
  assert.deepEqual(scales(), [[0.5, 1], [1, 0.5]]);
});

test('bend follows scroll velocity, stays bounded and settles', () => {
  const el = element({ left: 0, top: 500, width: 100, height: 100 });
  const planes = createDomPlanes({ camera: new PerspectiveCamera(), items: [{ element: el, texture: texture(1, 1) }], maxBend: 50 });
  planes.resize(800, 600);
  const bend = () => planes.object.children[0].material.uniforms.uBend.value;
  planes.update(1 / 60);
  assert.equal(bend(), 0); // the first frame has no previous position
  el.rect = { ...el.rect, top: 100 };
  planes.update(1 / 60);
  assert.ok(bend() > 0 && bend() <= 50);
  for (let i = 0; i < 200; i++) planes.update(1 / 60);
  assert.ok(Math.abs(bend()) < 0.01);
});

test('dispose releases meshes but leaves the caller textures', () => {
  const map = texture(2, 2);
  let textureDisposed = false, released = 0;
  map.addEventListener('dispose', () => (textureDisposed = true));
  const planes = createDomPlanes({ camera: new PerspectiveCamera(), items: [{ element: element({}), texture: map }] });
  const [mesh] = planes.object.children;
  mesh.geometry.addEventListener('dispose', () => released++);
  mesh.material.addEventListener('dispose', () => released++);
  planes.dispose();
  assert.equal(released, 2);
  assert.equal(textureDisposed, false);
  assert.equal(planes.object.children.length, 0);
});
