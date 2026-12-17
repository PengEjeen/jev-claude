# Gaussian splatting (Spark 2.4.0, MIT)

Needs `WebGLRenderer` (`antialias: false` recommended). Not usable with `WebGPURenderer`.

## Kit module: procedural splats
```js
const splats = createSplats({ renderer, count: 60000, seed: 1, radius: 2 }); // kit/src/modules/splats.js
scene.add(splats.object);
await splats.ready;                       // packed; first sorted frames come a little later
splats.update(dt, elapsed);
splats.dispose();
```
Shape generator: `galaxy()` in `kit/src/modules/splat-field.js`; replace it to make your own field. Runnable: `kit/examples/splats/main.js`.

## Captured scenes (not run here)
`new SplatMesh({ url })`, add one `SparkRenderer({ renderer })` to the scene, `await mesh.initialized`. Captures are often OpenCV oriented: `mesh.quaternion.set(1, 0, 0, 0)`. Formats include ply, spz, splat, ksplat, sog; `.splat`/`.ksplat` need the extension or `fileType`. `lod: true` or prebuilt `.rad` with `paged: true` for large scenes.

## Budgets (Spark's performance docs)
iPhone 1-3M, Android 1-2M, Quest 3 up to 1M, desktop 1-5M. Cap DPR (the example uses 1.5).

## Caveats
- Signal page readiness once `splats.sorted` is true (`splats.ready` only means packed). `screenshot.mjs` allows 15 s for `window.__ready`, so keep warm-up work short and never count frames; software rendering can take about a second per frame.
- Spark adds a large chunk to the bundle (about 955 kB gzip in this kit's build); load it only on pages that need it.
- Capture files need their own licence check.

Sources: `spark:README.md`, `spark:src/SparkRenderer.ts`, `spark:src/SplatMesh.ts`, `spark:docs/docs/performance.md`, `spark:docs/docs/procedural-splats.md`. Effect ideas: `spark:examples/splat-portal`, `spark:examples/splat-transitions`.

## If you write your own renderer
Spark already sorts for you. A hand-written one needs a depth sort off the main thread (a 16-bit counting sort is enough) and can skip it while the camera barely turns, but must also re-sort on translation.
