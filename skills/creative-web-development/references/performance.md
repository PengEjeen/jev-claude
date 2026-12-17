# Mobile, GPU, memory, loading

## Frame cost
- DPR cap via `pixelRatio()` in `kit/src/modules/ready.js` (1.5 touch, 2 otherwise). Fill rate is the usual phone limit.
- Quality tiers chosen before allocating: particle count, segments, splat count, post on or off.
- Draw calls: a few hundred; 1000 as a ceiling (R3F scaling docs). Instance and merge.
- Render on demand for static scenes; stop the loop when hidden or off screen (the examples do not all do this).
- Avoid per-frame allocations, pixel readbacks and extra full-scene passes.

## Memory
- GPU resources are not garbage collected: dispose geometry, material, each texture (material disposal does not), render targets, passes, renderer; stop the loop and remove listeners.
- Compressed textures (KTX2) stay compressed on the GPU; PNG and JPEG do not. A 4096 px RGBA8 texture with mips is roughly 85 MiB.
- Check `renderer.info.memory` after create/dispose cycles. Most WebGL2 examples expose `window.__dispose()`; the splats, procedural, TSL and portal-r3f pages do not.

## Loading
- Show HTML content first; lazy-load the 3D chunk and heavy libraries (Spark) per page.
- No runtime CDN decoders or environment presets; host them (`r3f-drei.md`).
- Precompile shaders (`renderer.compileAsync`) behind a loader if first-use stutter shows.
- Budgets per file: `assets.md`.

## Measuring
`report.json` has `frameTimeMs` and `renderer`. When the renderer is software (SwiftShader, llvmpipe) those times say nothing about GPU performance. Measure on a real phone and desktop, or report it as unmeasured.
