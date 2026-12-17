# Procedural geometry

`kit/src/modules/procedural.js`:
- `seeded(seed)`: deterministic random.
- `superGeometry({ m, n1, n2, n3, detail, colors })`: 3D superformula with vertex colours.
- `createProcedural({ seed, detail, shards, m, n1 })`: core plus instanced shard ring; returns `{ object, update(dt, elapsed), dispose }`. Add your own lights (standard materials).

Runnable: `kit/examples/procedural/main.js` (regrow button disposes the previous one).

## Rules
- Seed everything so screenshots are comparable between iterations.
- Instance repeated shapes (`InstancedMesh`) instead of many meshes.
- Recompute normals after moving vertices. Spend segments only where the silhouette curves.
- For textures, draw to a canvas or fill a `DataTexture` (see `distortion` and `relight` examples); no external files needed.
- For baked, reusable meshes export from Blender (`assets.md`).

## Surfaces from volumes
For blobs and metaballs that merge, extract an isosurface. three ships a CPU `MarchingCubes` addon; a WebGPU version marks active voxels, prefix-sums them, compacts, writes vertices and draws indirectly (not run here; sources in `prior-art.md`).
