import { Mesh, PlaneGeometry, ShaderMaterial, Vector2, Vector3 } from 'three';

/**
 * Relights a flat image using its depth map (white = near): normals, soft
 * shadows and occlusion, all in screen space. The caller owns both textures.
 */
export function createDepthRelight({ colorMap, depthMap, depthScale = 0.12, lightColor = [1.0, 0.72, 0.45] }) {
  const imageAspect = colorMap.image.width / colorMap.image.height;
  const geometry = new PlaneGeometry(2, 2);
  const material = new ShaderMaterial({
    depthTest: false,
    uniforms: {
      uColor: { value: colorMap },
      uDepth: { value: depthMap },
      uTexel: { value: new Vector2(1 / depthMap.image.width, 1 / depthMap.image.height) },
      uScale: { value: depthScale },
      uCover: { value: new Vector2(1, 1) },
      uLight: { value: new Vector3(0.2, 0.8, 0.3) },
      uLightColor: { value: new Vector3(...lightColor) },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`,
    fragmentShader: /* glsl */ `
      uniform sampler2D uColor, uDepth;
      uniform vec2 uTexel, uCover;
      uniform float uScale;
      uniform vec3 uLight, uLightColor;
      varying vec2 vUv;
      float height(vec2 uv) { return texture2D(uDepth, uv).r * uScale; }
      void main() {
        vec2 uv = (vUv - 0.5) * uCover + 0.5; // contain: never crop the artwork
        if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))) {
          gl_FragColor = vec4(0.004, 0.004, 0.006, 1.0);
          #include <colorspace_fragment>
          return;
        }
        float h = height(uv);
        vec2 e = uTexel * 2.0;
        vec3 n = normalize(vec3(
          (height(uv - vec2(e.x, 0.0)) - height(uv + vec2(e.x, 0.0))) / (2.0 * e.x),
          (height(uv - vec2(0.0, e.y)) - height(uv + vec2(0.0, e.y))) / (2.0 * e.y),
          1.0));

        vec3 to = uLight - vec3(uv, h);
        vec3 l = normalize(to);
        float falloff = 1.0 / (1.0 + dot(to, to) * 2.2);

        float shadow = 1.0;
        for (int i = 1; i <= 24; i++) {
          float t = float(i) / 25.0;
          vec3 s = vec3(uv, h) + to * t * t;
          shadow = min(shadow, 1.0 - smoothstep(0.0, 0.012, height(s.xy) - s.z - 0.002));
        }

        float around = 0.0;
        for (int i = 0; i < 8; i++) {
          float a = float(i) * 0.785398;
          around += max(0.0, height(uv + vec2(cos(a), sin(a)) * 0.014) - h);
        }
        float ao = clamp(1.0 - around * 6.0 / uScale * 0.12, 0.35, 1.0);

        vec3 albedo = texture2D(uColor, uv).rgb;
        float diffuse = max(dot(n, l), 0.0) * shadow;
        float spec = pow(max(dot(n, normalize(l + vec3(0.0, 0.0, 1.0))), 0.0), 40.0) * shadow;
        vec3 fill = vec3(0.10, 0.14, 0.24) * (0.5 + 0.5 * dot(n, normalize(vec3(0.6, -0.5, 0.6))));
        vec3 color = albedo * (fill + uLightColor * diffuse * falloff * 3.2) * ao
                   + uLightColor * spec * falloff * 0.5;
        gl_FragColor = vec4(color / (1.0 + color * 0.25), 1.0);
        #include <colorspace_fragment>
      }`,
  });
  const object = new Mesh(geometry, material);
  object.frustumCulled = false;
  const cover = material.uniforms.uCover.value;

  return {
    object,
    /** Light position in image uv space; z is height above the image plane. */
    setLight(x, y, z = 0.3) { material.uniforms.uLight.value.set(x, y, z); },
    /** Screen uv (0..1, y up) to image uv. */
    toImageUv: (x, y) => [(x - 0.5) * cover.x + 0.5, (y - 0.5) * cover.y + 0.5],
    update() {},
    resize(w, h) {
      const ratio = w / h / imageAspect;
      cover.set(Math.max(1, ratio), Math.max(1, 1 / ratio));
    },
    dispose() {
      geometry.dispose();
      material.dispose();
    },
  };
}
