import { Group } from 'three';
import { SparkRenderer, SplatMesh } from '@sparkjsdev/spark';
import { galaxy } from './splat-field.js';

/**
 * Procedural Gaussian splats rendered by Spark. Needs a THREE.WebGLRenderer (antialias: false recommended).
 * `ready` resolves once the splats are packed; `sorted` turns true a little later, when they can be drawn.
 */
export function createSplats({ renderer, count = 60000, seed = 1, radius = 2 }) {
  const spark = new SparkRenderer({ renderer });
  const mesh = new SplatMesh({
    constructSplats: (splats) =>
      galaxy({ count, seed, radius }, (...splat) => splats.pushSplat(...splat)),
  });
  const object = new Group();
  object.add(spark, mesh);

  return {
    object,
    ready: mesh.initialized,
    /** True once Spark's first asynchronous sort has landed, i.e. the splats are drawable. */
    get sorted() { return spark.activeSplats > 0; },
    update(dt, elapsed) {
      mesh.rotation.y = elapsed * 0.06;
    },
    dispose() {
      object.removeFromParent();
      mesh.dispose();
      spark.dispose();
    },
  };
}
