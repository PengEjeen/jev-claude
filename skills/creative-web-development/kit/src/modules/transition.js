import {
  HalfFloatType, Mesh, OrthographicCamera, PlaneGeometry, Scene, ShaderMaterial,
  Vector2, WebGLRenderTarget,
} from 'three';
import { damp } from './camera-rig.js';
import { noiseGLSL } from './noise.js';

/** Burning-edge noise dissolve between two live scenes. */
export function createTransition({ renderer, sceneA, cameraA, sceneB, cameraB, lambda = 3, edgeColor = [3.0, 1.1, 0.25] }) {
  const size = renderer.getDrawingBufferSize(new Vector2());
  const options = { type: HalfFloatType, samples: 4 };
  const targetA = new WebGLRenderTarget(size.x, size.y, options);
  const targetB = new WebGLRenderTarget(size.x, size.y, options);
  const geometry = new PlaneGeometry(2, 2);
  const material = new ShaderMaterial({
    depthTest: false,
    uniforms: {
      uA: { value: targetA.texture },
      uB: { value: targetB.texture },
      uProgress: { value: 0 },
      uAspect: { value: size.x / size.y },
      uEdge: { value: edgeColor },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`,
    fragmentShader: /* glsl */ `
      uniform sampler2D uA, uB;
      uniform float uProgress, uAspect;
      uniform vec3 uEdge;
      varying vec2 vUv;
      ${noiseGLSL}
      void main() {
        vec2 p = (vUv - 0.5) * vec2(uAspect, 1.0);
        float n = fbm(p * 4.0) * 0.55 + length(p) * 0.45; // opens from the centre
        float front = mix(-0.08, 1.2, uProgress);
        float toB = 1.0 - smoothstep(front - 0.01, front + 0.01, n);
        float edge = exp(-abs(n - front) * 45.0) * step(0.001, uProgress) * step(uProgress, 0.999);
        vec2 warp = p * edge * 0.06;
        vec3 color = mix(texture2D(uA, vUv + warp).rgb, texture2D(uB, vUv - warp).rgb, toB);
        gl_FragColor = vec4(color + uEdge * edge, 1.0);
        #include <colorspace_fragment>
      }`,
  });
  const quad = new Scene().add(new Mesh(geometry, material));
  const camera = new OrthographicCamera();
  let goal = 0;
  let progress = 0;

  return {
    material,
    get progress() { return progress; },
    /** Jumps there; use `goTo` to ease. */
    setProgress(p) { goal = progress = Math.min(1, Math.max(0, p)); },
    goTo(p) { goal = Math.min(1, Math.max(0, p)); },
    update(dt) {
      progress = damp(progress, goal, lambda, dt);
      if (Math.abs(goal - progress) < 0.002) progress = goal;
    },
    render() {
      material.uniforms.uProgress.value = progress;
      if (progress < 1) {
        renderer.setRenderTarget(targetA);
        renderer.render(sceneA, cameraA);
      }
      if (progress > 0) {
        renderer.setRenderTarget(targetB);
        renderer.render(sceneB, cameraB);
      }
      renderer.setRenderTarget(null);
      renderer.render(quad, camera);
    },
    resize() {
      renderer.getDrawingBufferSize(size);
      targetA.setSize(size.x, size.y);
      targetB.setSize(size.x, size.y);
      material.uniforms.uAspect.value = size.x / size.y;
    },
    dispose() {
      targetA.dispose();
      targetB.dispose();
      geometry.dispose();
      material.dispose();
    },
  };
}
