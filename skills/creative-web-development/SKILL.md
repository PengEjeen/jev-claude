---
name: creative-web-development
description: Build original immersive 3D websites with Three.js or React Three Fiber - WebGL/WebGPU, GLSL/TSL shaders, GPU particles, Gaussian splats, portals, scroll-driven cinematic camera, post-processing, depth relighting, Blender asset scripts. Use for 3D 웹사이트, 몰입형·인터랙티브 3D, 셰이더, 파티클, 3D 스크롤 애니메이션, 가우시안 스플래팅. Not for ordinary frontend work (forms, dashboards, CSS-only animation).
---

# Creative web development

Paths here are relative to this skill's base directory. `$SKILL` below means its absolute path, `$APP` the user's project.

## Workflow

1. **Brief.** Settle: subject and mood, the one interaction that matters, target devices, content that must stay readable as HTML, assets available and their licences. Write 2-3 sentences of art direction (palette, lens, motion character). If the user gave a reference site, take techniques from it, never its look, code or assets (`references/licensing.md`).
2. **Choose techniques** with the tables below. One hero effect plus support; each extra pass or simulation costs mobile frames.
3. **Scaffold** into a new or empty directory:
   ```bash
   node $SKILL/scripts/new-project.mjs $APP
   cd $APP && npm install && npx playwright install chromium
   npm run dev        # run in background; examples at http://localhost:5173/examples/<name>/
   ```
   Versions are pinned in `kit/package.json` (three 0.187.0; `postprocessing` needs three below 0.188). For an existing project, copy only the modules you need from `kit/src/modules/`.
4. **Build.** Add your page as `$APP/examples/<your-page>/{index.html,main.js}` (the Vite config builds every such folder, and only those). Start from the nearest example. Rules:
   - Modules are factories: `createX(options)` returning `object` or `pass`, plus `update`, `resize` where needed, and `dispose`. Read the module source for its exact shape.
   - Call `ready({ renderer })` from `src/modules/ready.js` after the first real frame. The screenshot tool waits for it.
   - Cap DPR with `pixelRatio()`, honour `reducedMotion()`, use delta time, clamp large deltas.
   - One owner per animated uniform or texture. Modules never dispose textures you pass in.
   - Show readable text when the renderer cannot be created.
5. **Test.** `npm test && npm run build`. Add a `test/*.test.js` for new pure logic.
6. **Look at it.** With the dev server running, from `$APP`:
   ```bash
   node $SKILL/scripts/screenshot.mjs http://localhost:5173/examples/<your-page>/ --out shots
   ```
   Open every PNG with the Read tool, read `shots/report.json`, fix, repeat. Procedure and checklist: `references/visual-qa.md`.
7. **Check assets** (if the project ships any): `node $SKILL/scripts/check-assets.mjs $APP/public` (needs `ASSETS.json` there; see `references/assets.md`).
8. **Report** what was run, the renderer string, what you could not verify (real GPU, real phone, WebGPU path), and the asset licences.

## Renderer: pick one stack per canvas

| Need | Stack |
|---|---|
| Default; drei materials, `postprocessing`, Spark splats, GLSL, `onBeforeCompile` | `WebGLRenderer` (`three`) |
| Heavy compute, very large particle counts, node-based post | `WebGPURenderer` + TSL (`three/webgpu`, `three/tsl`), `await renderer.init()`, test the WebGL2 fallback |

Do not mix: GLSL `ShaderMaterial`, `EffectComposer`, drei GLSL materials and Spark do not run on `WebGPURenderer`. Spark is WebGL only, so a splat page cannot also use TSL compute. Details: `references/renderers.md`.

## Vanilla or React Three Fiber

| Situation | Choose |
|---|---|
| Single canvas experience, custom render loop, smallest bundle | vanilla Three.js |
| React app, many UI states, drei helpers (portal, loaders, performance monitor) | R3F + drei (`references/r3f-drei.md`) |

## Technique to reference and runnable example

| Goal | Reference | Example (`kit/examples/`) |
|---|---|---|
| Custom shading, GLSL or TSL | `references/shaders.md` | `distortion`, `webgpu-tsl` |
| GPU particles | `references/particles.md` | `particles` (WebGL2), `webgpu-tsl` |
| Particle trails | `references/particles.md` | `trails` |
| Merging blobs (SDF raymarch) among meshes | `references/shaders.md` | `blobs` |
| Gaussian splats | `references/splats.md` | `splats` |
| Portals, scene transitions | `references/portals-transitions.md` | `portal-r3f`, `transition` |
| Scroll-driven, cinematic camera | `references/scroll-camera.md` | `scroll-camera` |
| Bloom, grain, tone mapping | `references/postprocessing.md` | `postfx` |
| Geometry from code | `references/procedural.md` | `procedural` |
| Image and texture warping | `references/distortion.md` | `distortion` |
| Water surface, floating objects | `references/water.md` | `water` |
| Images in an HTML layout, scroll bend | `references/scroll-camera.md` | `dom-planes` |
| Depth-map relighting, dynamic light | `references/relighting.md` | `relight` |
| Models, textures, Blender, compression | `references/assets.md` | `scripts/blender/make_asset.py` (never run in Blender) |
| Mobile, GPU, memory, loading | `references/performance.md` | all |
| Screenshot loop | `references/visual-qa.md` | `scripts/screenshot.mjs` |
| Licences | `references/licensing.md` | |
| Patterns seen in other work | `references/prior-art.md` | |

## Done when

- `npm test` and `npm run build` pass.
- `screenshot.mjs` exits 0, `consoleErrors` and `failedRequests` are empty, no horizontal overflow, and you have looked at desktop and phone PNGs.
- Reduced motion, touch and the no-WebGL/WebGPU path are handled; interactions were exercised, or reported as not exercised.
- Loops, listeners and GPU resources are released on unmount or route change.
- Every shipped asset and dependency has a known licence.
- The result has its own composition, palette and motion, not a recoloured example.
