# Image and texture distortion

```js
const d = createDistortion({ renderer, texture, strength: reducedMotion() ? 0 : 0.11 }); // kit/src/modules/distortion.js
scene.add(d.object);                  // full-screen quad, any camera
d.resize(w, h);                       // cover fit
d.setPointer(u, v);                   // uv 0..1, y up
d.update(dt); renderer.render(scene, camera);
d.dispose(); texture.dispose();       // the texture is yours
```
A small velocity field is painted by the pointer, advected and decayed, then offsets the image UVs with a slight RGB split. Also exports `createPointerTracker`. Runnable: `kit/examples/distortion/main.js`.

## Other patterns
- Scroll UVs over static geometry (ribbon, cylinder) with `RepeatWrapping` and `map.offset`; one owner advances the offset.
- Build an atlas on a 2D canvas, but clamp it to `renderer.capabilities.maxTextureSize`, set sRGB and keep mipmaps.
- Displace by noise or scroll velocity in the vertex shader for bend and wobble.
