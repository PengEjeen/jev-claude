# Water and fluids

## Kit module: Gerstner surface (WebGL)
```js
const water = createWater({ size: 60, segments: 320 }); // kit/src/modules/water.js
renderer.setClearColor(horizon);             // same colour as the `horizon` option
scene.add(water.object);
water.update(dt, elapsed);
float.position.y = water.heightAt(x, z);     // same waves on the CPU
water.dispose();
```
Analytic normals, procedural sky reflection, sun glint, horizon fade; no textures. Shape it with `waves` (`direction`, `wavelength`, `amplitude`, `steepness`; the steepness total must stay at or below 1) and the colour options. Keep the mesh at the origin, unrotated. The finest wave needs about four vertices per wavelength (`wavelength / (size / segments)`) or it shimmers: on touch use `segments: 160` and drop the finest default wave with `waves: WAVES.slice(0, -1)`. Runnable: `kit/examples/water/main.js`.

## Choosing more than this
| Need | Approach |
|---|---|
| Ponds, oceans, floating objects | the module above |
| Caustics on a floor | two ridged noise layers moving in opposite directions, thresholded and added |
| Splashing, pouring, containers | particle simulation (MLS-MPM or position based) on WebGPU compute plus screen-space surface rendering; far more work, desktop GPU first |

None of the last two rows is implemented or run in this kit. Sources are listed under "Water and fluids" in `prior-art.md`.
