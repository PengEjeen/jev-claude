# GPU particles

| | `createParticles` | `createTslParticles` |
|---|---|---|
| File | `kit/src/modules/particles.js` | `kit/src/modules/tsl-particles.js` |
| Renderer | `WebGLRenderer` (ping-pong textures, `GPUComputationRenderer`) | initialised `WebGPURenderer` (compute, or transform feedback on fallback) |
| Count | `size * size`, default 256 | `count`; `particleCount({ webgpu, mobile })` gives tiers |

```js
const particles = createParticles({ renderer, size: 256, shape: (i, count) => [x, y, z] });
scene.add(particles.object);
particles.setPointer(worldVector3);      // repulsor; move far away to disable
particles.update(dt, elapsed);           // every frame
particles.resize();                      // after pixel ratio changes
particles.dispose();
```
TSL: `createTslParticles({ renderer, count, colors })` returns `{ object, update(dt), dispose }`.

Runnable: `kit/examples/particles/main.js`, `kit/examples/webgpu-tsl/main.js`.

## Design notes
- Originality comes from the home shape (`shape`), the force field and the colour mapping. Morph by replacing home positions.
- Motion model: spring to home, plus flow, plus pointer push, then damping. Tune spring and damping together.
- Pre-run some steps before the first frame so the shape is settled.
- Additive blending saturates as count rises; `createParticles` scales alpha by count.
- Choose the size tier before allocating (particles example: 128 on touch, 256 otherwise).
- `GPUComputationRenderer.dispose()` leaves its internal copy shader undisposed.

Source: `three:examples/jsm/misc/GPUComputationRenderer.js`.

## Beyond springs
- Cloth: keep neighbour indices and rest lengths in textures and relax them several substeps per frame; give shadows the same displaced positions.
- Half-float only: split a position into integer and fraction textures to recover precision.
- Curl noise: sample each partial derivative at two different points, or the field is not divergence-free and particles clump.
- Fluids: `water.md`. Sources: `prior-art.md`.

## Trails (position history)
```js
const trails = createTrails({ renderer, count: 1200, length: 48, rate: 60 }); // kit/src/modules/trails.js
scene.add(trails.object);
trails.update(dt);      // history advances at `rate` per second, not per frame
trails.dispose();
```
WebGL2. One texture holds the history (column = trail, row = age): row 0 follows a flow field, other rows copy the row above, instanced ribbons read it. A trail lasts `length / rate` seconds. `count` up to 4096, `length` up to 256. Options: `radius`, `speed`, `width` (world units), `head`, `tail`, `seed`. Heads never teleport; if you add respawn, break the ribbon there or it streaks. Runnable: `kit/examples/trails/main.js`.

Screen-space blob particles, density volumes and other trail builds: `prior-art.md`.
