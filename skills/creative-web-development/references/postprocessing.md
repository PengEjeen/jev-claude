# Post-processing

Use one stack per renderer.

| Stack | Renderer |
|---|---|
| `postprocessing` (pmndrs), used by the kit | WebGL |
| three `EffectComposer` addons | WebGL |
| `RenderPipeline` + TSL nodes (`three/addons/tsl/display/`) | WebGPURenderer |

## Kit module
```js
const post = createPost({ renderer, scene, camera, bloom: 1.4, grain: !reducedMotion() }); // kit/src/modules/post.js
renderer.setSize(w, h); post.resize(w, h);
post.render(dt);      // instead of renderer.render
post.dispose();       // restores renderer.toneMapping and autoClear
```
Bloom, ACES, vignette, grain, lens fringing. Runnable: `kit/examples/postfx/main.js`.

## Rules
- Tone map once, at the end of the chain.
- Drive bloom with HDR colours above the threshold (0.8 here), not by lowering the threshold to catch everything.
- `postprocessing` requires three below 0.188.
- Three's `EffectComposer.dispose()` does not dispose your added passes; dispose them yourself. With `RenderPipeline`, dispose pass and effect nodes yourself.

Sources: `three:examples/jsm/postprocessing/EffectComposer.js`, `three:src/renderers/common/RenderPipeline.js`, `three:src/nodes/display/PassNode.js`.
