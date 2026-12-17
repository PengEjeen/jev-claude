# 3D portals and space transitions

## Portal with camera fly-through (R3F)
drei `MeshPortalMaterial` renders a child scene inside a mesh; `createPortalTransition` (`kit/src/modules/portal-transition.js`) flies the camera and ramps `blend` from 0 to 1.

```js
const t = createPortalTransition({ camera, outside: { position, target }, inside: { position, target }, duration: 1.6, instant });
t.open(true);
t.update(dt); material.blend = t.blend;   // every frame
```
On resize, mutate the pose arrays in place; creating a new transition replays the flight.

Runnable: `kit/examples/portal-r3f/main.jsx`.

- Use `<Canvas flat>` (or keep tone mapping off): with tone mapping on, the background shifted colour at the end of the crossfade.
- During the crossfade both scenes render each frame. With `blend > 0` the material takes over the render loop, which conflicts with a composer.
- `blur > 0` does a synchronous pixel readback at startup.
- Give a button and Escape, not only a click on the mesh.

## Dissolve between two live scenes (vanilla)
`createTransition({ renderer, sceneA, cameraA, sceneB, cameraB, lambda })` from `kit/src/modules/transition.js`: `goTo(p)`, `setProgress(p)`, `update(dt)`, `render()` (instead of `renderer.render`), `resize()` after `setSize`, `dispose()`. `lambda: Infinity` for reduced motion.

Runnable: `kit/examples/transition/main.js`.

Variations: replace the noise front with a depth, mesh silhouette or directional wipe. Sources: `drei:src/core/MeshPortalMaterial.tsx`, `three:examples/webgl_portal.html`.

## Other ways to open a window
- Scissor and viewport set to a DOM element's rect draw several scenes with one context; restore both before the next full-screen pass.
- Frosted glass over another scene: render that scene to a target with the glass hidden and pass it to drei `MeshTransmissionMaterial` as `buffer`. Costs an extra full render per frame.
- A displacement image can replace the noise front; scale the threshold so progress 1 finishes every pixel: `smoothstep(map, map + edge, progress * (1.0 + edge))`.
