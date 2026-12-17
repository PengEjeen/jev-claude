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
