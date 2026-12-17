# Three.js, WebGL2, WebGPU

WebGL2 is the baseline. WebGPU is opt-in with fallback.

## Imports
`three` (WebGLRenderer), `three/webgpu` (WebGPURenderer and node materials), `three/tsl`, `three/addons/*`.

## WebGPURenderer rules (three 0.187.0, read from source)
- `await renderer.init()` once. `render()` before init throws.
- The WebGL2 fallback is chosen inside `init()`. If neither backend works `init()` rejects: show static content.
- `renderer.backend.isWebGPUBackend === true` tells which you got; scale counts down otherwise.
- Device loss is only logged. Set `renderer.onDeviceLost` to tell the user or reload.
- `dispose()` is async.

Source: `three:src/renderers/common/Renderer.js`, `three:src/renderers/webgpu/WebGPURenderer.js`.

## Runnable example
`kit/examples/webgpu-tsl/main.js` covers init, fallback, device-loss message and reduced motion. Add `?webgl` to the URL to force the fallback. The WebGPU backend itself has not been verified on hardware.

## WebGL2 rules
- Wrap `new WebGLRenderer()` in try/catch and show a message (see `kit/examples/procedural/main.js`). Not every example does.
- Float render targets need `EXT_color_buffer_float`; fall back to half float (`kit/src/modules/particles.js`).
- Colour textures use `SRGBColorSpace`, data textures (depth, noise, positions) `NoColorSpace`. Custom fragment shaders end with `#include <colorspace_fragment>`.

## Using WebGPU with R3F (not run here)
Pass an async `gl` factory to `Canvas`, call `await renderer.init()` inside it, and `extend` from `three/webgpu`.
