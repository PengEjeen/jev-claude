import { Color, Mesh, PlaneGeometry, ShaderMaterial, Vector3, Vector4 } from 'three';

// direction on the XZ plane, wavelength and amplitude in world units, steepness 0..1 (crest sharpness)
export const WAVES = [
  { direction: [1, 0.25], wavelength: 9, amplitude: 0.22, steepness: 0.22 },
  { direction: [0.5, 1], wavelength: 5.3, amplitude: 0.12, steepness: 0.2 },
  { direction: [-0.3, 1], wavelength: 2.9, amplitude: 0.055, steepness: 0.18 },
  { direction: [1, -0.8], wavelength: 1.6, amplitude: 0.028, steepness: 0.14 },
  { direction: [-1, -0.2], wavelength: 0.9, amplitude: 0.012, steepness: 0.1 },
];

// Per wave: unit direction, wave number, angular speed (deep water), and the horizontal pull q * amplitude.
function prepare({ direction: [x, z], wavelength, amplitude, steepness }) {
  const length = Math.hypot(x, z);
  const k = (2 * Math.PI) / wavelength;
  return { dx: x / length, dz: z / length, k, omega: Math.sqrt(9.81 * k), amplitude, pull: steepness / k };
}

function sample(x, z, t, waves) {
  let px = x, py = 0, pz = z;
  // partial derivatives of the displaced point along the grid's x and z
  let xx = 1, xy = 0, xz = 0, zy = 0, zz = 1;
  for (const w of waves) {
    const phase = w.k * (w.dx * x + w.dz * z) - w.omega * t;
    const s = Math.sin(phase), c = Math.cos(phase);
    px += w.pull * w.dx * c;
    py += w.amplitude * s;
    pz += w.pull * w.dz * c;
    const flat = w.pull * w.k * s, slope = w.amplitude * w.k * c;
    xx -= flat * w.dx * w.dx;
    xz -= flat * w.dx * w.dz;
    zz -= flat * w.dz * w.dz;
    xy += slope * w.dx;
    zy += slope * w.dz;
  }
  const n = [xz * zy - xy * zz, zz * xx - xz * xz, xy * xz - zy * xx];
  const length = Math.hypot(...n);
  return { position: [px, py, pz], normal: n.map((v) => v / length + 0) };
}

/** Surface point and normal for the grid vertex at (x, z). CPU twin of the vertex shader. */
export const gerstner = (x, z, t, waves = WAVES) => sample(x, z, t, waves.map(prepare));

/** Height above the world position (x, z): undoes the sideways pull by fixed-point iteration. */
export function waveHeight(x, z, t, waves = WAVES) {
  const prepared = waves.map(prepare);
  let gx = x, gz = z;
  let [px, py, pz] = sample(gx, gz, t, prepared).position;
  // shortcut: fixed point crawls on cusped crests, so at total steepness 1 the cap leaves a few percent error; use Newton if that shows
  for (let i = 0; i < 32 && Math.hypot(x - px, z - pz) > 1e-4; i++) {
    gx += x - px;
    gz += z - pz;
    [px, py, pz] = sample(gx, gz, t, prepared).position;
  }
  return py;
}

const vertexShader = /* glsl */ `
uniform float uTime;
uniform vec4 uWaves[WAVE_COUNT]; // dx, dz, k, omega
uniform vec2 uShape[WAVE_COUNT]; // amplitude, pull
varying vec3 vWorld, vNormal2;
varying float vHeight;
void main() {
  vec3 base = (modelMatrix * vec4(position, 1.0)).xyz;
  vec3 p = base;
  vec3 tx = vec3(1.0, 0.0, 0.0), tz = vec3(0.0, 0.0, 1.0);
  for (int i = 0; i < WAVE_COUNT; i++) {
    vec2 d = uWaves[i].xy;
    float k = uWaves[i].z;
    float phase = k * dot(d, base.xz) - uWaves[i].w * uTime;
    float s = sin(phase), c = cos(phase);
    float amplitude = uShape[i].x, pull = uShape[i].y;
    p += vec3(pull * d.x * c, amplitude * s, pull * d.y * c);
    float flatness = pull * k * s, slope = amplitude * k * c;
    tx += vec3(-flatness * d.x * d.x, slope * d.x, -flatness * d.x * d.y);
    tz += vec3(-flatness * d.x * d.y, slope * d.y, -flatness * d.y * d.y);
  }
  vNormal2 = cross(tz, tx);
  vWorld = p;
  vHeight = p.y - base.y;
  gl_Position = projectionMatrix * viewMatrix * vec4(p, 1.0);
}`;

const fragmentShader = /* glsl */ `
uniform vec3 uDeep, uShallow, uZenith, uHorizon, uSun, uSunDirection;
uniform float uFade;
varying vec3 vWorld, vNormal2;
varying float vHeight;
void main() {
  vec3 n = normalize(vNormal2);
  vec3 toEye = cameraPosition - vWorld;
  float distance = length(toEye);
  vec3 view = toEye / distance;
  vec3 r = reflect(-view, n);
  vec3 sky = mix(uHorizon, uZenith, pow(clamp(r.y, 0.0, 1.0), 0.5));
  float fresnel = 0.02 + 0.98 * pow(1.0 - clamp(dot(n, view), 0.0, 1.0), 5.0);
  vec3 body = mix(uDeep, uShallow, smoothstep(-0.25, 0.4, vHeight));
  vec3 color = mix(body, sky, fresnel);
  color += uSun * pow(max(dot(r, uSunDirection), 0.0), 240.0) * 3.0;
  gl_FragColor = vec4(color, 1.0);
  #include <tonemapping_fragment>
  // after tone mapping, so the mesh edge meets the clear colour exactly
  gl_FragColor.rgb = mix(gl_FragColor.rgb, uHorizon, smoothstep(uFade * 0.35, uFade, distance));
  #include <colorspace_fragment>
}`;

/**
 * Gerstner-wave water plane with analytic normals and a procedural sky reflection (no textures).
 * Clear the renderer to `horizon` so the far edge disappears. Keep the mesh unrotated and unscaled.
 */
export function createWater({
  size = 60, segments = 256, waves = WAVES, sunDirection = [-0.3, 0.28, -1],
  deep = '#03141f', shallow = '#0f6b70', zenith = '#142a5c', horizon = '#f0a878', sun = '#ffd9a0',
} = {}) {
  if (!waves.length) throw new Error('createWater: needs at least one wave');
  if (waves.some((w) => !Math.hypot(...w.direction))) throw new Error('createWater: wave direction must not be zero');
  const prepared = waves.map(prepare);
  if (prepared.reduce((sum, w) => sum + w.pull * w.k, 0) > 1) {
    throw new Error('createWater: total steepness above 1 would fold the surface over itself');
  }
  const geometry = new PlaneGeometry(size, size, segments, segments).rotateX(-Math.PI / 2);
  const color = (value) => ({ value: new Color(value) });
  const material = new ShaderMaterial({
    defines: { WAVE_COUNT: waves.length },
    vertexShader,
    fragmentShader,
    uniforms: {
      uTime: { value: 0 },
      uWaves: { value: prepared.map((w) => new Vector4(w.dx, w.dz, w.k, w.omega)) },
      uShape: { value: prepared.flatMap((w) => [w.amplitude, w.pull]) },
      uDeep: color(deep),
      uShallow: color(shallow),
      uZenith: color(zenith),
      uHorizon: color(horizon),
      uSun: color(sun),
      uSunDirection: { value: new Vector3(...sunDirection).normalize() },
      uFade: { value: size / 2 },
    },
  });
  const object = new Mesh(geometry, material);
  object.frustumCulled = false;
  let time = 0;

  return {
    object,
    /** Pass elapsed seconds; `dt` is unused, kept for the module shape. */
    update(dt, elapsed) {
      time = elapsed;
      material.uniforms.uTime.value = elapsed;
    },
    /** World-space height at (x, z) for floating objects, assuming the mesh sits at the origin. */
    heightAt: (x, z) => waveHeight(x, z, time, waves),
    dispose() {
      object.removeFromParent();
      geometry.dispose();
      material.dispose();
    },
  };
}
