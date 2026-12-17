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

## DGFX account: own repositories and forks
Cloned source, read only (nothing run or built). "Licence" is what the licence file in that clone says. For forks, the upstream is the source to cite; upstream licences were checked through GitHub's licence detection only.

| name | Repository (upstream) | Commit | Licence |
|---|---|---|---|
| three-water | github.com/DGFX/three-water | 260ba75 | no licence file |
| webgl-gallery | github.com/DGFX/webgl-gallery | 09fa6fd | no licence file (`package.json` says MIT) |
| scroll-rig | github.com/14islands/r3f-scroll-rig | d669c62 | MIT, 14 Islands AB |
| dom-align | github.com/mnmxmx/three-dom-alignment | 53baf87 | MIT, Misaki Nakano |
| tsl-water | github.com/Romaixn/threejs-tsl-water-shader | e193af2 | no licence file |
| tsl-template | github.com/brunosimon/three.js-tsl-template | 8a44028 | no licence file |
| curl | github.com/AmirTru/curl-noise | 6953e9e | no licence file |
| sheen | github.com/DGFX/sheen (fork of sciecode/sheen; the commit is on the fork) | 6588112 | MIT, ScieCode |
| waterball | github.com/matsuoka-601/WaterBall | ccb3047 | MIT, matsuoka-601 |
| splash | github.com/matsuoka-601/Splash | 583f041 | MIT, matsuoka-601 |
| pbf | github.com/HectorArellanoDev/WebGPUFluids | 0bb679c | no licence file (`package.json` says ISC) |
| mcubes | github.com/Twinklebear/webgpu-marching-cubes | 1d550a3 | MIT, Will Usher |
| surfel | github.com/jure/webgiya | 0cd7f96 | MIT, Jure Triglav (vendored three-mesh-bvh: MIT, Garrett Johnson) |
| transmission-portal | github.com/akella/CodropsTransmissionPortal | 5fd8b19 | MIT, copyright line names Codrops; splat files are not covered |
| splat | github.com/antimatter15/splat | 367a943 | MIT, Kevin Kwok |
| raymarch | github.com/DGFX/three-raymarch | 5f1e614 | LICENSE is MIT text naming Tania Rascia (looks like boilerplate): ideas only |
| hyper-mix | github.com/DGFX/hyper-mix | 153b9cb | MIT, Edan Kwan |
| bubbles | github.com/DGFX/Icicle-Bubbles | fb58f02 | MIT, Edan Kwan |
| deck-particle | github.com/DGFX/deck.gl-particle | 029787a | MPL-2.0 (file-level copyleft), WeatherLayers.com: ideas only here |
| ykob | github.com/DGFX/ykob-threejs-projects | b192c2d | MIT, Yoichi Kobayashi; README excludes some textures and models |
| realism | github.com/DGFX/realism-effects | 061daea | MIT, 0beqz |
| stochastic | github.com/DGFX/stochasticsplats | b218f02 | MIT, Anthony J. Thibault (splat shader header: Shakiba Kheradmand) |
| blender-addon | github.com/DGFX/blender-webgl-addon | 18f662a | no licence file |
| site-2k25 | github.com/DGFX/website-2k25 | 87e1f85 | no licence file |
| mini-tokyo | github.com/DGFX/mini-tokyo-3d | 3072b0d | MIT, Akihiko Kusanagi |
| sea-level | github.com/DGFX/sea-level-rise-3d-map | 928471d | MIT, Akihiko Kusanagi |
| satus | github.com/DGFX/satus-clone | aa94427 | no licence file (README says MIT) |
| kart | github.com/DGFX/Mario-Kart-3.js | c690ea6 | MIT, Ron Waller (does not make the game's characters or audio free) |
| gs3d | github.com/DGFX/GaussianSplats3D | 408943e | MIT, Mark Kellogg |
| supersplat | github.com/DGFX/supersplat | 4c30898 | MIT, PlayCanvas |
| splatvfx | github.com/DGFX/SplatVFX | b1fd698 | Unlicense (public domain) |
| splatline | github.com/DGFX/Splatline | d662b2f | MIT, Jaskirat Singh |
| ring | github.com/DGFX/3d-ring-r3f | 02aba73 | LICENSE is MIT-style naming Scott Chacon (doubtful): ideas only |
| diamond | github.com/DGFX/diamond-webgl | c27d124 | GPL-3.0: ideas only |
| reflector | github.com/DGFX/mesh-reflector-setup | 5853ef4 | no licence file |

Read and skipped, nothing new: `bulge-distortion-effect` (74be8b1; MIT, Ron Waller; the committed shader only samples the image, no bulge), `curtainjs-flowmap` (d7b9a54) and `curtainjs-shader-boilerplate` (3395b51) (no licence file; a waving DOM plane, no flowmap), `threejs-hover-effect` (b0c6b52; no licence file; configures a prebuilt minified library), `UnrollingImages` (6c99a84, upstream akella; no licence file, README has its own reuse terms; the vertex shader is incomplete and would not compile).

### DOM-synced canvases
- Cache element rects at reflow and offset them by scroll, so scrolling costs no layout reads; match camera FOV or distance to the viewport height. `scroll-rig:src/hooks/useTracker.ts`, `scroll-rig:src/components/PerspectiveCamera.tsx`
- One global render for all tracked items, or a private scene and camera scissored to the element; upload textures from the `<img>` already in the page before first use. `scroll-rig:src/components/GlobalRenderer.tsx`, `scroll-rig:src/components/ViewportScrollScene.tsx`, `scroll-rig:src/hooks/useImageAsTexture.ts`
- Move meshes, or move the camera so one mesh lands on its box; scale CSS values such as corner radius into the shader. `dom-align:js/demo1/modules/Artwork.js`, `dom-align:js/demo2/modules/Artwork.js`, `dom-align:js/glsl/plane.frag`
- Scissor and viewport per element give several views from one context. `three-water:webgl/helpers/Portal.js`
- Endless gallery: move an item that left the screen by one gallery length; bend and split RGB by scroll speed. `webgl-gallery:src/js/vertical/Media.js`, `webgl-gallery:src/js/horizontal/post.glsl`
- Pitfalls (webgl-gallery): easing and auto-scroll are per frame, not per second; listeners added with inline `bind` cannot be removed.

### Water and fluids
- Fractal noise displacement, normals from two extra height samples, elevation colour bands plus environment Fresnel. It is GLSL despite the repository name. `tsl-water:src/shaders/water.vert`, `tsl-water:src/shaders/water.frag`
- Caustics: two ridged noise layers moving against each other, then thresholded. `tsl-water:src/shaders/caustics.frag`
- MLS-MPM on WebGPU: particle-to-grid with fixed-point atomics; pointer force picked through the depth under the cursor. `waterball:mls-mpm/p2g_1.wgsl`, `waterball:mls-mpm/updateGrid.wgsl`
- Screen-space fluid surface: sphere depth, edge-preserving blur, thickness, normals from the smaller of two depth differences. `waterball:render/bilateral.wgsl`, `waterball:render/fluid.wgsl`, `splash:render/narrowRangeFilter.wgsl`
- Fluid self-shadow by marching a density grid. `splash:mls-mpm/p2gDensity.wgsl`, `splash:render/densityRaymarch.wgsl`
- Position-based fluid, GPU surface extraction that writes its own indirect draw arguments, voxel cone tracing. `pbf:simulation/PBF.js`, `pbf:marchingCubes/EncodeBuffer.wgsl`, `pbf:rendering/RenderMC.wgsl`
- Pitfalls: `computeVertexNormals()` each frame does nothing for shader-displaced water and costs CPU (`three-water:webgl/components/Water/Water.js`); a `colorspace_fragment` include placed before `gl_FragColor` is written does nothing (`three-water:webgl/components/Water/fragment.glsl`); the shadow march can take hundreds of steps per pixel.

### Cloth, particles, geometry, lighting
- GPU cloth: neighbour and rest-length textures, several substeps of spring relaxation; position split into integer and fraction textures to keep precision in half float. `sheen:src/modules/fbo.js`, `sheen:src/glsl/constraints.frag.js`
- Feed the same positions to a custom depth material or shadows stay flat. `sheen:src/modules/cloth.js`
- Position-only particles following a curl field, step weighted by a power of its own length. `curl:src/shaders/fragmentSimulation.glsl`. Pitfall: one derivative samples the same point twice, so the field is not divergence-free; changing a slider re-runs `init()`.
- GPU marching cubes: mark active voxels, prefix-sum, compact, then write vertices; split dispatches above the workgroup limit. `mcubes:src/exclusive_scan.ts`, `mcubes:src/stream_compact_ids.wgsl`, `mcubes:src/push_constant_builder.ts`
- Surfel global illumination (research grade): surfel pool, cascaded hash grid, temporal mean estimator, moment-based visibility against leaks. `surfel:src/surfelPool.ts`, `surfel:src/surfelHashGrid.ts`, `surfel:src/surfelIntegratePass.ts`

### Splats, glass, transitions, post
- Sort splats by 16-bit counting sort in a worker; skip the sort while the view direction is nearly unchanged (pitfall: that test ignores camera translation). `splat:main.js`
- Splats behind frosted glass: render the scene to a target with the glass hidden and hand it to the transmission material. `transmission-portal:src/App.jsx`. Pitfalls: a full extra render each frame; a material class declared inside a component is rebuilt on every render (`transmission-portal:src/DepthBG.jsx`).
- Transition driven by a displacement image as a per-pixel threshold. Pitfall: where the map plus the soft edge exceeds 1 the change never completes. `three-water:webgl/utils/postprocessing/effects/sceneTransition/SceneTransitionShader.js`
- WebGPU post in display space: `outputColorTransform = false`, `renderOutput(scenePass)`, then the edge or antialias node. `tsl-template:src/script.js`

### Raymarching and screen-space surfaces
- Stop a fullscreen march at the raster scene's depth and smooth-union coloured shapes. `raymarch:src/RayMarching/MarchShader.ts`. The kit instead writes `gl_FragDepth` from a proxy box (`kit/src/modules/sdf-blobs.js`), which needs no extra scene render.
- Particles as one surface: depth prepass, then add up sphere normals only within a window behind the front, then shade fullscreen; a second inset matcap lookup suggests a bubble. `hyper-mix:src/glsl/particlesAdditive.frag`, `bubbles:src/glsl/particles.frag`
- Splat particles into a sliced 2D atlas as a density volume and sample it in the simulation: neighbour awareness without a neighbour search. `hyper-mix:src/glsl/volume.vert`, `hyper-mix:src/glsl/position.frag`

### Trails
- Ring of past positions: compute only the newest, shift the rest, fade by age. `deck-particle:src/particle-layer.js`
- Instanced cone whose slices read successively older position textures. `ykob:src/js/sketch/flow_field_4/glsl/MoverTrail.vs`. Pitfalls: one sampler per history step; the orientation degenerates when motion is parallel to up.

### Temporal effects and post
- Accumulate while the camera is still (weight 1/(n+1), restart on movement). `realism:src/taa/shader/taa.frag`
- Velocity motion blur, samples centred on the pixel, jittered, normalised by frame time. `realism:src/motion-blur/shader/motion_blur.frag`. Line-grid variant: `hyper-mix:src/3d/postprocessing/motionBlur/motionBlurLines.vert`
- Temporal AA: jitter the projection, reproject, clamp to the neighbourhood, lower confidence on disocclusion. `realism:src/traa/TRAAEffect.js`, `realism:src/temporal-reproject/shader/reproject.frag`
- Seamless studio floor: fade to the background colour by world distance. `realism:src/gradual-background/GradualBackgroundEffect.js`. Its peer dependencies are older than the kit's (three ^0.151.3), so port ideas, do not install.
- Bloom on every other checker cell, and a reveal ordered by block luminance. `site-2k25:src/shaders/material-postprocessing/fragment.glsl`

### Scenes, materials, loading
- Animated crowds: bone matrices baked into a texture, `BatchedMesh`, a frame index per instance. `site-2k25:src/components/characters/instanced-skinned-mesh/instanced-skinned-mesh.ts`
- Loader scene in a worker through `@react-three/offscreen`, with a fallback. `site-2k25:src/components/loading/loading-canvas.tsx`, `site-2k25:src/workers/loading-worker.tsx`
- Voxel-quantised noise reveal with an expanding ring. `site-2k25:src/shaders/material-solid-reveal/fragment.glsl`
- One baked material: lightmap and AO on a second UV set, swappable lamp lightmap, checker-stippled fake glass. `site-2k25:src/shaders/material-global-shader/fragment.glsl`
- Screen inside the scene: render to a target and raycast pointer events through the hit UV. `site-2k25:src/components/arcade-screen/render-texture.tsx`. CRT look on it (barrel remap, scan bar, scanlines): `site-2k25:src/shaders/material-screen/fragment.glsl`
- Camera position, target and fov eased per route with bounded pointer parallax. `site-2k25:src/components/camera/camera-hooks.tsx`. Pausable clock with clamped delta: `site-2k25:src/hooks/use-pausable-time.ts`
- Godray meshes authored in the model, no depth write, animated opacity. `site-2k25:src/components/godrays/index.tsx`
- Cheap glass: sample a pre-rendered scene with UVs offset by the normal, more at edges. `ykob:src/js/sketch/glass/glsl/Glass.fs`. Image change by noise threshold plus radial UV push: `ykob:src/js/sketch/dissolve/glsl/image.fs`
- Fake glow: additive fresnel shell instead of bloom. `kart:src/components/ShaderMaterials/FakeGlow/FakeGlowMaterial.jsx`. Skid marks: instanced ring buffer, `kart:src/components/Skid.jsx`. Pitfalls: `depthTest: false` shows the glow through walls; the ring index resets on every render.
- Gem refraction: drei `MeshRefractionMaterial`, `ring:src/components/models/exampleRing.jsx`; the ray-optics reasoning is explained in `diamond:README.md`.
- Blurred planar floor reflection, updated by hand per mesh (an extra render each) at forced pixel ratio 2. `reflector:src/script.js`

### Maps, authoring tools
- Draw three.js in a map's own GL context through a custom layer: no auto clear, reset state, camera rebuilt from the map matrix. `mini-tokyo:src/layers/three-layer.js`, `sea-level:index.html` (three `Water` and `Sky` inside a deck.gl layer). Check the map library's own terms. Pitfalls: relies on map transform internals; `sea-level` loads unpinned `@latest` scripts.
- One instance transform shared by the visible, colour-ID picking and back-face outline shaders. `mini-tokyo:src/mesh-sets/shaders.js`
- Blender to web beyond GLB: sampled camera position, target, focal length and sensor width as JSON; geometry-node instances read from the depsgraph; Z-up to Y-up is position `(x, z, -y)`, scale `(x, z, y)`, quaternion `[x, z, -y, w]`. `blender-addon:set_data_camera.py`, `blender-addon:set_data_geoinstances.py`. Pitfall: the stops marker is read from the wrong object.
- Keyframe authoring with Theatre.js, the studio package imported only in debug mode; debug state mirrored to another tab with `BroadcastChannel`. `satus:libs/theatre/hooks/use-studio.js`, `satus:libs/zustand-broadcast.js`. Check Theatre.js package licences before shipping it.

### Splats
- Sort-free transparency: keep a fragment with probability equal to its alpha, write it opaque, average over frames with reprojection (noisy at one sample). `stochastic:shader/splat_frag_ST.glsl`, `stochastic:shader/avg_frag.glsl`
- Splats occlude only against depth-writing opaque objects; shared-memory sort workers need COOP and COEP headers or must be turned off; centre-outward reveal while loading. `gs3d:README.md`, `gs3d:src/splatmesh/SplatMaterial.js`
- sRGB-trained captures show artifacts under linear blending. `splatvfx:README.md`
- Clean a capture in an editor before shipping it. `supersplat:README.md`
- Video to splats: per-frame reconstruction flickers, and backends carry their own licences, some non-commercial. `splatline:README.md`

Read, nothing to add for this skill: OrigamiSimulator (eef7628, MIT), Gaussian-Splatting-WebGL (61a019c, MIT), UnityGaussianSplatting (4e85853, MIT), OnScrollTypographyAnimations (84a794f, MIT), TypeShuffleAnimation (8f171f1, MIT), web-ascii-theater (1ea7f67, MIT), dgfx (3c8fe1b, no licence file).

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
