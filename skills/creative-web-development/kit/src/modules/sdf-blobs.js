import { BackSide, BoxGeometry, Color, Mesh, ShaderMaterial, Vector3, Vector4 } from 'three';

/** Signed distance to the smooth union of spheres. CPU twin of the shader, for picking or collisions. */
export function blobDistance(point, balls, blend) {
  let d = Infinity;
  for (const { center, radius } of balls) {
    const s = Math.hypot(point[0] - center[0], point[1] - center[1], point[2] - center[2]) - radius;
    const h = Math.max(blend - Math.abs(d - s), 0) / blend;
    d = Math.min(d, s) - h * h * blend * 0.25;
  }
  return d;
}

const vertexShader = /* glsl */ `
varying vec3 vWorld;
void main() {
  vWorld = (modelMatrix * vec4(position, 1.0)).xyz;
  gl_Position = projectionMatrix * viewMatrix * vec4(vWorld, 1.0);
}`;

const fragmentShader = /* glsl */ `
uniform mat4 projectionMatrix;
uniform vec4 uBalls[BALLS]; // xyz centre, w radius
uniform vec3 uColors[BALLS];
uniform vec3 uMin, uMax, uLight;
uniform float uBlend;
varying vec3 vWorld;

float field(vec3 p, out vec3 color) {
  float d = 1e9;
  color = vec3(0.0);
  for (int i = 0; i < BALLS; i++) {
    float s = length(p - uBalls[i].xyz) - uBalls[i].w;
    color = mix(color, uColors[i], clamp(0.5 + 0.5 * (d - s) / uBlend, 0.0, 1.0));
    float h = max(uBlend - abs(d - s), 0.0) / uBlend;
    d = min(d, s) - h * h * uBlend * 0.25;
  }
  return d;
}

void main() {
  vec3 ro = cameraPosition;
  vec3 rd = normalize(vWorld - ro);
  vec3 a = (uMin - ro) / rd, b = (uMax - ro) / rd;
  vec3 lo = min(a, b), hi = max(a, b);
  float near = projectionMatrix[3][2] / (projectionMatrix[2][2] - 1.0);
  float t = max(max(lo.x, max(lo.y, lo.z)), near);
  float far = min(hi.x, min(hi.y, hi.z));

  vec3 color, unused;
  bool hit = false;
  for (int i = 0; i < STEPS; i++) {
    float d = field(ro + rd * t, color);
    if (d < 0.001 * t) { hit = true; break; }
    t += d;
    if (t > far) break;
  }
  if (!hit) discard;

  vec3 p = ro + rd * t;
  vec2 e = vec2(1.0, -1.0) * 0.002;
  vec3 n = normalize(e.xyy * field(p + e.xyy, unused) + e.yyx * field(p + e.yyx, unused)
                   + e.yxy * field(p + e.yxy, unused) + e.xxx * field(p + e.xxx, unused));
  float diffuse = max(dot(n, uLight), 0.0);
  float sky = 0.5 + 0.5 * n.y;
  float rim = pow(1.0 - max(dot(n, -rd), 0.0), 3.0);
  color = color * (0.12 + 0.35 * sky + 0.8 * diffuse) + pow(max(dot(reflect(rd, n), uLight), 0.0), 48.0) + rim * 0.35;

  // the ordinary depth test then sorts blobs and meshes per pixel, both ways
  vec4 clip = projectionMatrix * viewMatrix * vec4(p, 1.0);
  gl_FragDepth = clip.z / clip.w * 0.5 + 0.5;
  gl_FragColor = vec4(color, 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

/**
 * Raymarched merging spheres inside a normal three scene: perspective camera, standard depth buffer.
 * Move them through `balls[i]` (Vector4: x, y, z, radius), then call `update()`.
 */
export function createBlobs({
  balls, colors = ['#ff5a36', '#ffc145', '#2ec4b6'], blend = 0.6, steps = 64, lightDirection = [0.5, 0.8, 0.6],
}) {
  if (!balls?.length) throw new Error('createBlobs: needs at least one ball');
  if (!(blend > 0)) throw new Error('createBlobs: blend must be above 0');
  const uBalls = balls.map(({ center, radius }) => new Vector4(...center, radius));
  const uMin = new Vector3();
  const uMax = new Vector3();
  const geometry = new BoxGeometry(1, 1, 1);
  const material = new ShaderMaterial({
    defines: { BALLS: balls.length, STEPS: steps },
    vertexShader,
    fragmentShader,
    side: BackSide, // one fragment per pixel, also with the camera inside the box
    uniforms: {
      uBalls: { value: uBalls },
      uColors: { value: balls.map((_, i) => new Color(colors[i % colors.length])) },
      uMin: { value: uMin },
      uMax: { value: uMax },
      uLight: { value: new Vector3(...lightDirection).normalize() },
      uBlend: { value: blend },
    },
  });
  const object = new Mesh(geometry, material);
  const corner = new Vector3();

  // the merged surface never reaches further than `blend` beyond the plain spheres
  const update = () => {
    uMin.setScalar(Infinity);
    uMax.setScalar(-Infinity);
    for (const b of uBalls) {
      uMin.min(corner.set(b.x, b.y, b.z).subScalar(b.w + blend));
      uMax.max(corner.set(b.x, b.y, b.z).addScalar(b.w + blend));
    }
    object.position.addVectors(uMin, uMax).multiplyScalar(0.5);
    object.scale.subVectors(uMax, uMin);
  };
  update();

  return {
    object,
    balls: uBalls,
    update,
    dispose() {
      object.removeFromParent();
      geometry.dispose();
      material.dispose();
    },
  };
}
