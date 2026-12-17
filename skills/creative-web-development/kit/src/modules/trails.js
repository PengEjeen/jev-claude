import {
  AdditiveBlending, BufferAttribute, Color, DoubleSide, FloatType, HalfFloatType,
  InstancedBufferAttribute, InstancedBufferGeometry, Mesh, ShaderMaterial,
} from 'three';
import { GPUComputationRenderer } from 'three/addons/misc/GPUComputationRenderer.js';
import { seeded } from './procedural.js';

const MAX_CATCH_UP = 4;

// One texture holds the whole history: column = trail, row = age. Row 0 moves, every other row copies the one above.
const historyShader = /* glsl */ `
uniform float uStep, uTime, uSpeed, uRadius;
void main() {
  ivec2 at = ivec2(gl_FragCoord.xy);
  if (at.y > 0) {
    gl_FragColor = texelFetch(textureHistory, at - ivec2(0, 1), 0);
    return;
  }
  vec3 p = texelFetch(textureHistory, at, 0).xyz;
  // swirling (ABC) flow, phase shifted per trail so neighbours do not merge
  vec3 q = p * 1.4 + 0.9 * sin(float(at.x) * vec3(1.0, 1.7, 2.3)) + uTime * 0.2;
  vec3 flow = vec3(sin(q.z) + cos(q.y), sin(q.x) + cos(q.z), sin(q.y) + cos(q.x));
  float r = max(length(p), 1e-4);
  vec3 velocity = flow * uSpeed * 0.6 - p / r * (r - uRadius) * 2.0; // stay near a shell
  gl_FragColor = vec4(p + velocity * uStep, 1.0);
}`;

const vertexShader = /* glsl */ `
attribute float column;
uniform sampler2D uHistory;
uniform float uWidth;
uniform int uLength;
varying float vAge, vSide;
vec3 sampleAt(int age) {
  return (modelViewMatrix * vec4(texelFetch(uHistory, ivec2(int(column), age), 0).xyz, 1.0)).xyz;
}
void main() {
  int age = int(position.x);
  bool tail = age == uLength - 1;
  vec3 here = sampleAt(age);
  vec3 along = tail ? sampleAt(age - 1) - here : here - sampleAt(age + 1);
  vec3 across = cross(along, -here);
  float size = length(across);
  across = size > 1e-6 ? across / size : vec3(0.0);
  vAge = float(age) / float(uLength - 1);
  vSide = position.y;
  here += across * position.y * 0.5 * uWidth * (1.0 - vAge);
  gl_Position = projectionMatrix * vec4(here, 1.0);
}`;

const fragmentShader = /* glsl */ `
uniform vec3 uHead, uTail;
uniform float uAlpha;
varying float vAge, vSide;
void main() {
  float alpha = uAlpha * (1.0 - vAge) * (1.0 - smoothstep(0.4, 1.0, abs(vSide)));
  gl_FragColor = vec4(mix(uHead, uTail, vAge), alpha);
  #include <colorspace_fragment>
}`;

/**
 * `count` camera-facing ribbons drawn through a GPU position history (WebGL2).
 * `rate` is history samples per second, so a trail covers `length / rate` seconds on any display.
 */
export function createTrails({
  renderer, count = 1200, length = 48, rate = 60, radius = 1.7, speed = 1, width = 0.03,
  head = '#ffd7a1', tail = '#3a5bff', seed = 1,
}) {
  // shortcut: one column per trail caps count at 4096; wrap into several row blocks if more are needed
  if (!Number.isInteger(count) || count < 1 || count > 4096) throw new Error('createTrails: count must be 1..4096');
  if (!Number.isInteger(length) || length < 2 || length > 256) throw new Error('createTrails: length must be 2..256');

  const gpu = new GPUComputationRenderer(count, length, renderer);
  gpu.setDataType(renderer.extensions.has('EXT_color_buffer_float') ? FloatType : HalfFloatType);

  const start = gpu.createTexture();
  const random = seeded(seed);
  for (let i = 0; i < count; i++) {
    const y = random() * 2 - 1;
    const angle = random() * Math.PI * 2;
    const ring = Math.sqrt(1 - y * y);
    const point = [ring * Math.cos(angle) * radius, y * radius, ring * Math.sin(angle) * radius, 1];
    for (let row = 0; row < length; row++) start.image.data.set(point, (row * count + i) * 4);
  }

  const history = gpu.addVariable('textureHistory', historyShader, start);
  gpu.setVariableDependencies(history, [history]);
  const step = 1 / rate;
  Object.assign(history.material.uniforms, {
    uStep: { value: step },
    uTime: { value: 0 },
    uSpeed: { value: speed },
    uRadius: { value: radius },
  });
  const error = gpu.init();
  if (error) throw new Error(error);

  const vertices = new Float32Array(length * 2 * 3);
  const index = [];
  for (let age = 0; age < length; age++) {
    vertices.set([age, -1, 0, age, 1, 0], age * 6);
    if (age < length - 1) {
      const a = age * 2;
      index.push(a, a + 1, a + 2, a + 2, a + 1, a + 3);
    }
  }
  const geometry = new InstancedBufferGeometry();
  geometry.setAttribute('position', new BufferAttribute(vertices, 3));
  geometry.setAttribute('column', new InstancedBufferAttribute(Float32Array.from({ length: count }, (_, i) => i), 1));
  geometry.setIndex(index);
  geometry.instanceCount = count;

  const material = new ShaderMaterial({
    vertexShader,
    fragmentShader,
    transparent: true,
    depthWrite: false,
    side: DoubleSide,
    blending: AdditiveBlending,
    uniforms: {
      uHistory: { value: null },
      uWidth: { value: width },
      uLength: { value: length },
      uHead: { value: new Color(head) },
      uTail: { value: new Color(tail) },
      uAlpha: { value: 0.7 },
    },
  });
  const object = new Mesh(geometry, material);
  object.frustumCulled = false; // positions live on the GPU

  let time = 0;
  let owed = 0;
  const advance = () => {
    time += step;
    history.material.uniforms.uTime.value = time;
    gpu.compute();
    material.uniforms.uHistory.value = gpu.getCurrentRenderTarget(history).texture;
  };
  for (let i = 0; i < length; i++) advance(); // trails exist on the first frame, and in a still one

  return {
    object,
    targets: history.renderTargets,
    update(dt) {
      owed = Math.min(owed + dt, MAX_CATCH_UP * step);
      for (; owed > step - 1e-9; owed -= step) advance();
    },
    dispose() {
      object.removeFromParent();
      gpu.dispose();
      geometry.dispose();
      material.dispose();
    },
  };
}
