import test from 'node:test';
import assert from 'node:assert/strict';
import { PerspectiveCamera, Scene, Vector2 } from 'three';
import { createTransition } from '../src/modules/transition.js';

function fakeRenderer() {
  const drawn = [];
  return {
    drawn,
    getDrawingBufferSize: () => new Vector2(100, 50),
    setRenderTarget() {},
    render: (scene) => drawn.push(scene.name || 'quad'),
  };
}
const scene = (name) => Object.assign(new Scene(), { name });

test('only the visible scenes are rendered', () => {
  const renderer = fakeRenderer();
  const camera = new PerspectiveCamera();
  const t = createTransition({ renderer, sceneA: scene('a'), cameraA: camera, sceneB: scene('b'), cameraB: camera });
  const frame = (p) => {
    renderer.drawn.length = 0;
    t.setProgress(p);
    t.render();
    return renderer.drawn.join();
  };
  assert.equal(frame(0), 'a,quad');
  assert.equal(frame(0.5), 'a,b,quad');
  assert.equal(frame(7), 'b,quad');
  t.dispose();
});

test('instant transition (reduced motion) renders on the very first frame', () => {
  const renderer = fakeRenderer();
  const camera = new PerspectiveCamera();
  const t = createTransition({ renderer, sceneA: scene('a'), cameraA: camera, sceneB: scene('b'), cameraB: camera, lambda: Infinity });
  t.update(0);
  t.render();
  assert.equal(renderer.drawn.join(), 'a,quad');
});
