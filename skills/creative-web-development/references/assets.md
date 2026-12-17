# 3D assets: generate, optimise, check

## Blender Python: `scripts/blender/make_asset.py`
Never run in any Blender (none was available). Only its pure helpers are tested. Treat the first run as a debugging session.
```bash
blender --background --factory-startup --python-exit-code 1 --python $SKILL/scripts/blender/make_asset.py -- --out $APP/public/knot.glb
```
Add `--draco` for Draco compression (optional). Other options: `--p --q --segments --sides --radius --tube --ripple --color R G B --metallic --roughness --draco-level`. It offers Draco only, not meshopt. Check `command -v blender` first; ask before installing Blender.

To write your own: keep geometry math pure (testable without `bpy`), start from `read_factory_settings(use_empty=True)`, export with `bpy.ops.export_scene.gltf`, filter exporter options by what the running version supports.

Blender 5.0 API breaks: `action.fcurves` removed (use channelbags), `scene.node_tree` renamed to `scene.compositing_node_group`, `BLENDER_EEVEE_NEXT` renamed to `BLENDER_EEVEE`.

## Optimise (not run here)
- `npx @gltf-transform/cli@4.5.1 optimize in.glb out.glb --compress meshopt` (MIT). Load meshopt with `MeshoptDecoder`.
- KTX2: ETC1S for simple colour, UASTC for normals, ORM and detail; dimensions multiple of 4. Needs extra encoder tooling.
- Draco needs a decoder you host, copied from `three/examples/jsm/libs/draco`.

## Check: `scripts/check-assets.mjs`
`node $SKILL/scripts/check-assets.mjs <dir>`; `<dir>/ASSETS.json`:
```json
{ "assets": [ { "path": "textures/a.png", "source": "https://polyhaven.com/a/...", "license": "CC0" } ] }
```
Exit 1 on violations, 2 on usage errors. Per-file budgets: image 2 MB, environment map 8 MB, model 5 MB, splat 20 MB, video 10 MB, audio 2 MB, font 256 KB (edit the constants to change). Images must be power-of-two (UI images too) and at most 4096 px. Dimensions are not read for AVIF, GIF, SVG or Basis. It checks that source and licence are written, not that they are true.
