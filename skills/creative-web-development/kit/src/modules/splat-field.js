import { Color, Quaternion, Vector3 } from 'three';
import { seeded } from './procedural.js';

/**
 * Spiral galaxy as Gaussian splats. Calls push(center, scales, quaternion, opacity, color) `count` times;
 * the arguments are scratch objects (Spark packs them immediately).
 */
export function galaxy({ count = 60000, seed = 1, radius = 2, arms = 3 } = {}, push) {
  const random = seeded(seed);
  const center = new Vector3(), scales = new Vector3(), rotation = new Quaternion(), color = new Color();
  const up = new Vector3(0, 1, 0);
  const core = new Color('#ffd9a0'), mid = new Color('#d9548c'), rim = new Color('#3f6fe0');
  const gauss = () => (random() + random() + random() - 1.5) / 1.5;

  for (let i = 0; i < count; i++) {
    const t = random() ** 1.6; // denser towards the centre
    const r = t * radius;
    const angle = ((i % arms) / arms) * Math.PI * 2 + t * 4.2 + gauss() * (0.55 - t * 0.3);
    center.set(Math.cos(angle) * r, gauss() * 0.16 * (1 - t) ** 2, Math.sin(angle) * r);
    center.x += gauss() * 0.06;
    center.z += gauss() * 0.06;

    const dust = random() < 0.04;
    const star = !dust && random() < 0.025;
    const size = radius * (dust ? 0.03 + random() * 0.03 : star ? 0.004 + random() * 0.003 : 0.0015 + random() ** 3 * 0.005);
    scales.set(size * (star ? 1 : 2.2), size * 0.7, size * 0.7); // gas is stretched along the orbit
    rotation.setFromAxisAngle(up, -angle - Math.PI / 2);

    if (t < 0.4) color.lerpColors(core, mid, t / 0.4);
    else color.lerpColors(mid, rim, Math.min((t - 0.4) / 0.45, 1));
    color.offsetHSL(0, 0, star ? 0.35 : gauss() * 0.14);

    push(center, scales, rotation, dust ? 0.07 : star ? 1 : 0.35 + random() * 0.5, color);
  }
}
