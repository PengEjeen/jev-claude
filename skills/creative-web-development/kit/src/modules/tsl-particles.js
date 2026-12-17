import { AdditiveBlending, Color, Sprite, SpriteNodeMaterial } from 'three/webgpu';
import {
  Fn, cos, float, hash, instanceIndex, instancedArray, mix, sin, smoothstep, uniform, uv, vec3,
} from 'three/tsl';

export const particleCount = ({ webgpu, mobile }) =>
  webgpu ? (mobile ? 60_000 : 200_000) : mobile ? 20_000 : 60_000;

/**
 * GPU particles flowing along a torus knot. `renderer` is an initialised WebGPURenderer; on its WebGL2
 * backend compute runs as transform feedback, so each kernel only writes its own instance.
 */
export function createTslParticles({ renderer, count = 60_000, colors = ['#2647d9', '#ff8a5c'] }) {
  const positions = instancedArray(count, 'vec3');
  const velocities = instancedArray(count, 'vec3');
  const dt = uniform(0);
  const time = uniform(0);

  const random = (salt) => hash(instanceIndex.add(salt * count));

  // Point on a (2,3) torus knot, scattered into a soft tube around it.
  const home = () => {
    const a = random(1).mul(Math.PI * 2).add(time.mul(0.06));
    const r = cos(a.mul(3)).mul(0.55).add(1.35);
    const knot = vec3(r.mul(cos(a.mul(2))), r.mul(sin(a.mul(2))), sin(a.mul(3)).mul(0.6));
    const theta = random(2).mul(Math.PI * 2);
    const z = random(3).mul(2).sub(1);
    const ring = float(1).sub(z.mul(z)).sqrt();
    return knot.add(vec3(cos(theta).mul(ring), sin(theta).mul(ring), z).mul(random(4).pow(2).mul(0.34)));
  };

  const init = Fn(() => {
    positions.element(instanceIndex).assign(home());
    velocities.element(instanceIndex).assign(vec3(0));
  })().compute(count);

  const step = Fn(() => {
    const p = positions.element(instanceIndex);
    const v = velocities.element(instanceIndex);
    const swirl = vec3(
      sin(p.y.mul(3.1).add(time)), sin(p.z.mul(2.7).add(time.mul(1.3))), sin(p.x.mul(3.4).add(time.mul(0.7))),
    );
    v.addAssign(home().sub(p).mul(5).add(swirl.mul(1.4)).mul(dt));
    v.mulAssign(float(1).sub(dt.mul(2.2)));
    p.addAssign(v.mul(dt));
  })().compute(count);

  const material = new SpriteNodeMaterial({ transparent: true, depthWrite: false, blending: AdditiveBlending });
  material.positionNode = positions.toAttribute();
  material.scaleNode = random(5).mul(0.014).add(0.008);
  material.colorNode = mix(
    uniform(new Color(colors[0])), uniform(new Color(colors[1])),
    smoothstep(0.1, 0.75, velocities.toAttribute().length()),
  );
  material.opacityNode = float(1).sub(smoothstep(0.1, 0.5, uv().sub(0.5).length())).mul(0.5);

  const object = new Sprite(material);
  object.count = count;
  object.frustumCulled = false; // positions only exist on the GPU

  renderer.compute(init);

  return {
    object,
    update(delta) {
      dt.value = Math.min(delta, 1 / 30);
      time.value += dt.value;
      renderer.compute(step);
    },
    dispose() {
      object.removeFromParent();
      init.dispose();
      step.dispose();
      positions.value.dispose();
      velocities.value.dispose();
      material.dispose(); // the Sprite geometry is shared by every sprite; leave it
    },
  };
}
