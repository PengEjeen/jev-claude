import {
  AdditiveBlending, BufferAttribute, BufferGeometry, FloatType, HalfFloatType,
  Points, ShaderMaterial, Vector3,
} from 'three';
import { GPUComputationRenderer } from 'three/addons/misc/GPUComputationRenderer.js';

const velocityShader = /* glsl */ `
uniform sampler2D uHome;
uniform float uDt, uTime, uFlow;
uniform vec3 uPointer;
void main() {
  vec2 uv = gl_FragCoord.xy / resolution.xy;
  vec3 p = texture2D(texturePosition, uv).xyz;
  vec3 v = texture2D(textureVelocity, uv).xyz;
  vec3 home = texture2D(uHome, uv).xyz;

  // divergence-free (ABC) flow: swirls without clumping
  vec3 q = p * 2.1 + uTime * 0.25;
  vec3 flow = vec3(sin(q.z) + cos(q.y), sin(q.x) + cos(q.z), sin(q.y) + cos(q.x));

  vec3 away = p - uPointer;
  float push = exp(-dot(away, away) * 3.0);

  v += ((home - p) * 2.5 + flow * uFlow + normalize(away + 1e-4) * push * 14.0) * uDt;
  v *= exp(-2.2 * uDt);
  gl_FragColor = vec4(v, 1.0);
}`;

const positionShader = /* glsl */ `
uniform float uDt;
void main() {
  vec2 uv = gl_FragCoord.xy / resolution.xy;
  vec3 p = texture2D(texturePosition, uv).xyz;
  vec3 v = texture2D(textureVelocity, uv).xyz;
  gl_FragColor = vec4(p + v * uDt, 1.0);
}`;

/** Default home shape: a (2,3) torus knot with a soft tube around it. */
export function torusKnot(i, count) {
  const t = (i / count) * Math.PI * 2;
  const r = 1.2 + 0.45 * Math.cos(3 * t);
  const spread = 0.22 * Math.sqrt(Math.random());
  const a = Math.random() * Math.PI * 2;
  const b = Math.acos(2 * Math.random() - 1);
  return [
    r * Math.cos(2 * t) + spread * Math.sin(b) * Math.cos(a),
    r * Math.sin(2 * t) + spread * Math.sin(b) * Math.sin(a),
    0.55 * Math.sin(3 * t) + spread * Math.cos(b),
  ];
}

/** size*size particles simulated on the GPU (WebGL2). */
export function createParticles({ renderer, size = 256, shape = torusKnot, flow = 0.55, pointSize = 2.4 }) {
  const count = size * size;
  const gpu = new GPUComputationRenderer(size, size, renderer);
  // Float targets are an extension in WebGL2; half float is the portable fallback.
  gpu.setDataType(renderer.extensions.has('EXT_color_buffer_float') ? FloatType : HalfFloatType);

  const home = gpu.createTexture();
  const start = gpu.createTexture();
  for (let i = 0; i < count; i++) {
    const p = shape(i, count);
    home.image.data.set([...p, 1], i * 4);
    start.image.data.set([p[0], p[1], p[2], 1], i * 4);
  }

  const velocity = gpu.addVariable('textureVelocity', velocityShader, gpu.createTexture());
  const position = gpu.addVariable('texturePosition', positionShader, start);
  gpu.setVariableDependencies(velocity, [position, velocity]);
  gpu.setVariableDependencies(position, [position, velocity]);
  Object.assign(velocity.material.uniforms, {
    uHome: { value: home },
    uDt: { value: 0 },
    uTime: { value: 0 },
    uFlow: { value: flow },
    uPointer: { value: new Vector3(1e3, 1e3, 0) },
  });
  position.material.uniforms.uDt = velocity.material.uniforms.uDt;

  const error = gpu.init();
  if (error) throw new Error(error);

  const refs = new Float32Array(count * 2);
  for (let i = 0; i < count; i++) {
    refs.set([((i % size) + 0.5) / size, (Math.floor(i / size) + 0.5) / size], i * 2);
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new BufferAttribute(new Float32Array(count * 3), 3));
  geometry.setAttribute('ref', new BufferAttribute(refs, 2));

  const material = new ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: AdditiveBlending,
    uniforms: {
      uPosition: { value: null },
      uVelocity: { value: null },
      uSize: { value: pointSize * renderer.getPixelRatio() },
      uAlpha: { value: Math.min(1, 26000 / count) },
    },
    vertexShader: /* glsl */ `
      attribute vec2 ref;
      uniform sampler2D uPosition, uVelocity;
      uniform float uSize;
      varying float vSpeed;
      void main() {
        vec4 mv = modelViewMatrix * vec4(texture2D(uPosition, ref).xyz, 1.0);
        vSpeed = length(texture2D(uVelocity, ref).xyz);
        gl_Position = projectionMatrix * mv;
        gl_PointSize = uSize * (5.0 / -mv.z);
      }`,
    fragmentShader: /* glsl */ `
      uniform float uAlpha;
      varying float vSpeed;
      void main() {
        float d = length(gl_PointCoord - 0.5);
        if (d > 0.5) discard;
        vec3 color = mix(vec3(0.08, 0.55, 0.75), vec3(1.0, 0.42, 0.16), smoothstep(0.15, 1.1, vSpeed));
        gl_FragColor = vec4(color, uAlpha * (1.0 - smoothstep(0.1, 0.5, d)));
        #include <colorspace_fragment>
      }`,
  });

  const object = new Points(geometry, material);
  object.frustumCulled = false; // positions live on the GPU

  const sync = () => {
    material.uniforms.uPosition.value = gpu.getCurrentRenderTarget(position).texture;
    material.uniforms.uVelocity.value = gpu.getCurrentRenderTarget(velocity).texture;
  };
  sync();

  return {
    object,
    /** World-space repulsor; move it far away to disable. */
    setPointer(v) { velocity.material.uniforms.uPointer.value.copy(v); },
    update(dt, elapsed = 0) {
      velocity.material.uniforms.uDt.value = Math.min(dt, 1 / 30);
      velocity.material.uniforms.uTime.value = elapsed;
      gpu.compute();
      sync();
    },
    resize() { material.uniforms.uSize.value = pointSize * renderer.getPixelRatio(); },
    dispose() {
      gpu.dispose();
      home.dispose();
      geometry.dispose();
      material.dispose();
    },
  };
}
