# Dynamic lighting with depth maps

```js
const r = createDepthRelight({ colorMap, depthMap, depthScale: 0.12, lightColor: [1, 0.72, 0.45] }); // kit/src/modules/depth-relight.js
scene.add(r.object);
r.resize(w, h);                               // contain fit
const [x, y] = r.toImageUv(screenU, screenV);
r.setLight(x, y, 0.3);                        // image uv, z above the plane
r.dispose();                                  // textures are yours
```
Depth: white = near. Colour map `SRGBColorSpace`, depth map `NoColorSpace`. Normals come from depth differences, shadows from a short march toward the light, plus cheap occlusion. Runnable: `kit/examples/relight/main.js` (both maps generated in code).

## With real photos (not implemented in the kit)
- 8-bit depth terraces: blur, then clamp the result close to the original, and upload as half float.
- Depth estimated by a model (for example Depth Anything): check the licence of the exact model size.
- Verify shadows by toggling them on and off in screenshots; a shadow wired to an ambient-occlusion slot does not darken direct light.
- Render on demand when nothing moves. Ship textures near 2k.

## Lights in a 3D scene
Animate a few lights rather than many; shadow maps re-render the scene per light, so prefer baked lighting for static content.
