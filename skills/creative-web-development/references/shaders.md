# Shaders: GLSL and TSL

## GLSL (WebGLRenderer)
- `ShaderMaterial` for your own surfaces; `onBeforeCompile` to patch a built-in material and keep its lighting.
- Share noise through a string chunk: `noiseGLSL` in `kit/src/modules/noise.js` gives `vnoise(vec2)` and `fbm(vec2)`; `fbm2(x, y)` is its CPU counterpart for procedural textures.
- Full-screen quad: 2x2 plane, `gl_Position = vec4(position.xy, 0., 1.)`, `depthTest: false`, `frustumCulled = false`.

Runnable: `kit/examples/distortion/main.js`, `kit/examples/relight/main.js`, `kit/examples/transition/main.js`.

## TSL (WebGPURenderer)
- Write nodes in JavaScript: `uniform()`, `Fn()`, `instancedArray(count, 'vec3')`, `.element(instanceIndex)`, `material.positionNode / colorNode / opacityNode`.
- Compiles to WGSL or GLSL. `wgslFn` and `glslFn` break that portability.
- Compute on the WebGL2 fallback runs as transform feedback: write only your own instance; do not rely on atomics or scattered writes.

Runnable: `kit/src/modules/tsl-particles.js` with `kit/examples/webgpu-tsl/main.js`.

Sources: `three:src/nodes/accessors/Arrays.js`, `three:src/renderers/webgl-fallback/WebGLBackend.js`, `three:examples/webgpu_compute_particles.html`.
