import { CatmullRomCurve3, Vector3 } from 'three';

/** Frame-rate independent easing; lambda Infinity snaps (Infinity * 0 would be NaN). */
export const damp = (from, to, lambda, dt) =>
  lambda === Infinity ? to : from + (to - from) * (1 - Math.exp(-lambda * dt));

/**
 * Moves `camera` along a spline while looking along a second one.
 * lambda = how fast it catches up; Infinity snaps (use for reduced motion).
 */
export function createCameraRig({ camera, path, targets, lambda = 3 }) {
  const eye = new CatmullRomCurve3(path);
  const look = new CatmullRomCurve3(targets);
  const point = new Vector3();
  let goal = 0;
  let current = 0;

  const apply = () => {
    eye.getPointAt(current, camera.position);
    camera.lookAt(look.getPointAt(current, point));
  };
  apply();

  return {
    object: camera,
    get progress() { return current; },
    setProgress(p) { goal = Math.min(1, Math.max(0, p)); },
    update(dt) {
      current = damp(current, goal, lambda, dt);
      apply();
    },
    dispose() {},
  };
}
