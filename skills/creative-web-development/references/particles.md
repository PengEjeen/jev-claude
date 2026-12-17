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
