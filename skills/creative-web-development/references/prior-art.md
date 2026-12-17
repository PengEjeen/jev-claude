# Patterns from analysed work

Techniques in our own words, from reading source (and, for one portfolio, watching it). Bugs listed are inferred from source, not reproduced. Nothing here may be copied from unlicensed sources.

Citations are `name:path` into these public repositories at the commit read:

| name | Repository | Commit | Licence |
|---|---|---|---|
| kinetic | github.com/DGFX/codrops-kinetic-images | 965dda3 | no licence file |
| dreamy | github.com/DGFX/codrops-dreamy-particles | 75d9765 | no licence file |
| relight | github.com/DGFX/codrops-relightning-images | d0ec868 | no licence file (README says MIT) |
| three | github.com/mrdoob/three.js | ea24abb | MIT |
| drei | github.com/pmndrs/drei | cde4f6a | MIT |
| spark | github.com/sparkjsdev/spark | fa96911 | MIT |

## Scrolling imagery (kinetic)
- Pack many images into one canvas texture and move UVs, not geometry: cylinders, spirals, paper loops. `kinetic:src/webgl/helpers/getCanvasTexture.js`, `kinetic:src/components/webgl/Billboard/Billboard.jsx`
- One persistent canvas with DOM-tracked views, so route changes keep the GL context. `kinetic:src/webgl/View.jsx`, `kinetic:src/webgl/Scene.jsx`
- Style back faces via `gl_FrontFacing` patched into a basic material. `kinetic:src/webgl/materials/MeshImageMaterial.js`
- Long lens (small FOV, far camera) for a flat editorial look. `kinetic:src/app/page.jsx`
- Pitfalls: a shared texture offset advanced by every instance; atlas size never checked.

## Surface particles (dreamy)
- Sample points area-weighted on a mesh; that texture is both start state and spring target. `dreamy:webgl/gpgpu/GPGPUUtils.js`
- Damped spring plus pointer push, strength from recent pointer speed so a resting cursor stops pushing. `dreamy:webgl/gpgpu/shaders/simFragmentVelocity.glsl`, `dreamy:webgl/gpgpu/GPGPUEvents.js`
- Stretched, non-orthogonal bloom blur directions give a streak look. `dreamy:webgl/postprocessing/MotionBloomPass.js`
- Pitfalls: simulation textures sized by window width; render material not rebound to the current ping-pong target; no delta time.

## Photo relighting (relight)
- Depth map as heightfield: cleaned depth, central-difference normals, marched self-shadow, cover-fit UVs, debug output switches. `relight:src/effect/depth-map.js`, `relight:src/effect/nodes/normal.js`, `relight:src/effect/nodes/shadow.js`, `relight:src/debug.js`
- Pitfall: the shadow feeds the ambient-occlusion slot, which only affects indirect light. `relight:src/effect/plane.js`

## Portfolio observation (fojcikdominik.com)
Observed once per profile in headless software rendering; stack inferred from minified bundles. Desktop transitions were not seen. All rights reserved as far as observed.
Generic ideas worth reusing:
- Rendering in a worker with `OffscreenCanvas`, main-thread fallback.
- DOM text over the canvas for legibility and accessibility.
- Device quality tiers picked before allocation; a separate portrait composition.
- Pipeline warm-up behind the preloader.
- KTX2 atlases, baked lighting, impostors and splats for heavy content, loaded per section.
- Scissoring a portal to its visible rectangle; scroll as a virtual timeline.

## Libraries
- three: examples are the best compute and post references. `three:examples/webgpu_compute_particles.html`, `three:examples/webgl_gpgpu_birds.html`, `three:examples/webgpu_tsl_galaxy.html`, `three:examples/webgpu_postprocessing_dof.html`
- drei: portal as a render texture with its own scene. `drei:src/core/MeshPortalMaterial.tsx`
- spark: splat effects through GPU modifiers. `spark:docs/docs/dyno-overview.md`, `spark:examples/splat-reveal-effects`

## Codrops
Tutorial listings (May-Dec 2026, titles only, not analysed): TSL procedural work, depth-map relighting, lit GPU tubes, cloth, lens distortion, cursor trails, scroll typography, persistent page transitions. Search https://tympanus.net/codrops/ and read the licence note above before reusing anything.
