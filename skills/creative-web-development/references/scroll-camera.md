# Scroll-driven animation and cinematic camera

```js
const rig = createCameraRig({ camera, path: [v3, ...], targets: [v3, ...], lambda: reducedMotion() ? Infinity : 3.5 });
const scroll = createScroll();            // native document scroll, no hijacking
// each frame
rig.setProgress(scroll.progress);
rig.update(dt);
```
Files: `kit/src/modules/camera-rig.js` (also `damp`), `kit/src/modules/scroll.js` (also `scrollProgress`, `segment(progress, from, length)`). Runnable: `kit/examples/scroll-camera/main.js`.

## Direction
- Separate curves for position and gaze. Give each section one camera idea; hold still where text must be read.
- Damp with `1 - exp(-lambda * dt)` so speed is frame-rate independent.
- Widen FOV or pull back on portrait screens instead of cropping.
- Real content stays in HTML; canvas fixed behind with `pointer-events: none`.
- Use `svh` for section heights on phones.

## Other drivers
- drei `ScrollControls` (own scroll container), see `r3f-drei.md`.
- The kit uses native scroll and installs neither `lenis` nor `gsap`. If you add one, check its licence first: GSAP is not open source (`licensing.md`).

## WebGL planes on DOM elements
```js
const planes = createDomPlanes({ camera, items: [{ element, texture }], maxBend: reducedMotion() ? 0 : 80 }); // kit/src/modules/dom-planes.js
scene.add(planes.object);
planes.resize(innerWidth, innerHeight);      // also sets the camera: one world unit = one CSS pixel
planes.update(dt); renderer.render(scene, camera);
planes.dispose();                            // textures are yours
```
HTML keeps layout, captions and alt text; hide the fallback only after the first frame (`visibility: hidden`). Images are cover-fitted and bend with scroll speed. The canvas must be fixed over the whole viewport with `pointer-events: none`. Rects are read every frame, fine for tens of elements; beyond that cache them at reflow and offset by scroll. Native scrolling runs ahead of the canvas by up to a frame on some phones: not checked on a device. Runnable: `kit/examples/dom-planes/main.js`.
