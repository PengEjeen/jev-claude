import {
  HalfFloatType, LinearFilter, Mesh, PlaneGeometry, ShaderMaterial, Vector2,
} from 'three';
import { GPUComputationRenderer } from 'three/addons/misc/GPUComputationRenderer.js';

/** Pointer position in uv space (0..1, y up) plus a smoothed velocity in uv/second. */
export function createPointerTracker(smoothing = 12) {
  let next = null;
  let seen = false;
  const state = {
    x: -1,
    y: -1,
    vx: 0,
    vy: 0,
    move(x, y) { next = [x, y]; },
    update(dt) {
      if (dt <= 0) return;
      const k = 1 - Math.exp(-smoothing * dt);
      const [x, y] = next ?? [state.x, state.y];
      state.vx += ((seen ? (x - state.x) / dt : 0) - state.vx) * k;
      state.vy += ((seen ? (y - state.y) / dt : 0) - state.vy) * k;
      state.x = x;
      state.y = y;
      seen ||= next !== null;
    },
  };
  return state;
}

const flowShader = /* glsl */ `
uniform vec2 uPointer, uVelocity;
uniform float uDt, uAspect;
void main() {
  vec2 uv = gl_FragCoord.xy / resolution.xy;
  vec2 old = texture2D(textureFlow, uv).xy;
  old = texture2D(textureFlow, uv - old * uDt * 0.35).xy * exp(-1.6 * uDt);
  vec2 d = (uv - uPointer) * vec2(uAspect, 1.0);
  float brush = exp(-dot(d, d) * 140.0);
  vec2 v = clamp(uVelocity, -2.0, 2.0);
  gl_FragColor = vec4(mix(old, v, brush * min(1.0, length(v) * 2.0)), 0.0, 1.0);
}`;

/**
 * Full-screen image that smears along a velocity field painted by the pointer.
 * The caller owns `texture`; render `object` with any camera.
 */
export function createDistortion({ renderer, texture, strength = 0.11, size = 128 }) {
  const gpu = new GPUComputationRenderer(size, size, renderer);
  gpu.setDataType(HalfFloatType); // linearly filterable everywhere
  const flow = gpu.addVariable('textureFlow', flowShader, gpu.createTexture());
  flow.minFilter = flow.magFilter = LinearFilter;
  gpu.setVariableDependencies(flow, [flow]);
  const sim = Object.assign(flow.material.uniforms, {
    uPointer: { value: new Vector2(-1, -1) },
    uVelocity: { value: new Vector2() },
    uDt: { value: 0 },
    uAspect: { value: 1 },
  });
  const error = gpu.init();
  if (error) throw new Error(error);

  const imageAspect = texture.image.width / texture.image.height;
  const geometry = new PlaneGeometry(2, 2);
  const material = new ShaderMaterial({
    depthTest: false,
    uniforms: {
      uImage: { value: texture },
      uFlow: { value: null },
      uStrength: { value: strength },
      uCover: { value: new Vector2(1, 1) },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`,
    fragmentShader: /* glsl */ `
      uniform sampler2D uImage, uFlow;
      uniform float uStrength;
      uniform vec2 uCover;
      varying vec2 vUv;
      void main() {
        vec2 f = texture2D(uFlow, vUv).xy;
        vec2 uv = (vUv - 0.5) * uCover + 0.5 - f * uStrength * uCover;
        vec2 split = f * uStrength * 0.18;
        gl_FragColor = vec4(
          texture2D(uImage, uv - split).r,
          texture2D(uImage, uv).g,
          texture2D(uImage, uv + split).b,
          1.0);
        #include <colorspace_fragment>
      }`,
  });
  const object = new Mesh(geometry, material);
  object.frustumCulled = false;
  const pointer = createPointerTracker();

  return {
    object,
    setPointer: pointer.move,
    update(dt) {
      const step = Math.min(dt, 1 / 30);
      pointer.update(step);
      sim.uPointer.value.set(pointer.x, pointer.y);
      sim.uVelocity.value.set(pointer.vx, pointer.vy);
      sim.uDt.value = step;
      gpu.compute();
      material.uniforms.uFlow.value = gpu.getCurrentRenderTarget(flow).texture;
    },
    resize(w, h) {
      const ratio = w / h / imageAspect;
      material.uniforms.uCover.value.set(Math.min(1, ratio), Math.min(1, 1 / ratio));
      sim.uAspect.value = w / h;
    },
    dispose() {
      gpu.dispose();
      geometry.dispose();
      material.dispose();
    },
  };
}
