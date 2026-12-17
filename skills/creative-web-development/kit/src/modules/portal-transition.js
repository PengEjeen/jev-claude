import { Vector3 } from 'three';

const smooth = (a, b, x) => {
  const t = Math.min(Math.max((x - a) / (b - a), 0), 1);
  return t * t * (3 - 2 * t);
};

// Camera fly-through between two poses; `blend` drives MeshPortalMaterial and ramps late, near the door.
export function createPortalTransition({ camera, outside, inside, duration = 1.6, instant = false }) {
  const from = new Vector3(), to = new Vector3(), look = new Vector3();
  let progress = 0, goal = 0;

  const api = {
    blend: 0,
    open(value) { goal = value ? 1 : 0; },
    update(dt) {
      const step = instant ? 1 : dt / duration;
      progress = goal > progress ? Math.min(goal, progress + step) : Math.max(goal, progress - step);
      // instant mode must still land when dt is 0
      if (instant) progress = goal;
      const e = smooth(0, 1, progress);
      camera.position.copy(from.fromArray(outside.position).lerp(to.fromArray(inside.position), e));
      camera.lookAt(look.fromArray(outside.target).lerp(to.fromArray(inside.target), e));
      api.blend = smooth(0.3, 1, progress);
    },
    dispose() {},
  };
  return api;
}
