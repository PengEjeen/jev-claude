"""Generate a parametric torus-knot mesh with a PBR material and export it as GLB.

    blender --background --factory-startup --python-exit-code 1 --python make_asset.py -- \
        --out knot.glb [--draco]

Written against the Blender 4.5 LTS and 5.x Python API. UNRUN: it has not been executed in
Blender; only the pure helpers below are tested. --draco output needs a DRACOLoader on the
web side (self-host the decoder from three/examples/jsm/libs/draco, no CDN).
"""
import argparse
import math
import os
import sys


def parse_args(argv):
    """Arguments after `--`; Blender keeps everything before it for itself."""
    p = argparse.ArgumentParser(prog="make_asset.py")
    p.add_argument("--out", required=True, help="output .glb path")
    p.add_argument("--p", type=int, default=2, help="knot windings around the axis")
    p.add_argument("--q", type=int, default=3, help="knot windings through the ring")
    p.add_argument("--segments", type=int, default=200)
    p.add_argument("--sides", type=int, default=16)
    p.add_argument("--radius", type=float, default=1.0)
    p.add_argument("--tube", type=float, default=0.28)
    p.add_argument("--ripple", type=float, default=0.25, help="tube radius modulation, 0..0.9")
    p.add_argument("--color", type=float, nargs=3, default=(0.8, 0.35, 0.15), metavar=("R", "G", "B"))
    p.add_argument("--metallic", type=float, default=0.8)
    p.add_argument("--roughness", type=float, default=0.3)
    p.add_argument("--draco", action="store_true", help="Draco mesh compression")
    p.add_argument("--draco-level", type=int, default=6, choices=range(11), metavar="0-10")
    a = p.parse_args(argv[argv.index("--") + 1:] if "--" in argv else [])
    if a.segments < 3 or a.sides < 3:
        p.error("--segments and --sides must be at least 3")
    if a.tube <= 0 or a.radius <= 0 or not 0 <= a.ripple <= 0.9:
        p.error("--tube and --radius must be positive, --ripple in 0..0.9")
    return a


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a):
    length = math.sqrt(sum(c * c for c in a)) or 1.0
    return tuple(c / length for c in a)


def knot_mesh(p=2, q=3, segments=200, sides=16, radius=1.0, tube=0.28, ripple=0.25):
    """Closed tube along a (p, q) torus knot, as (vertices, quad faces)."""
    def centre(t):
        r = radius * (1 + 0.4 * math.cos(q * t))
        return (r * math.cos(p * t), r * math.sin(p * t), radius * 0.4 * math.sin(q * t))

    verts, faces = [], []
    for i in range(segments):
        t = 2 * math.pi * i / segments
        c = centre(t)
        tangent = _unit(_sub(centre(t + 1e-4), centre(t - 1e-4)))
        # Frame built from the radial direction, so it closes on itself without a twist seam.
        side = _unit(_cross(tangent, (math.cos(p * t), math.sin(p * t), 0.0)))
        up = _cross(side, tangent)
        r = tube * (1 + ripple * math.sin(12 * t))
        for j in range(sides):
            a = 2 * math.pi * j / sides
            verts.append(tuple(c[k] + r * (math.cos(a) * side[k] + math.sin(a) * up[k]) for k in range(3)))
    for i in range(segments):
        for j in range(sides):
            i2, j2 = (i + 1) % segments, (j + 1) % sides
            faces.append((i * sides + j, i2 * sides + j, i2 * sides + j2, i * sides + j2))  # outward
    return verts, faces


def export_kwargs(a):
    return {
        "filepath": os.path.abspath(a.out),
        "export_format": "GLB",
        "export_apply": True,
        "export_yup": True,
        "export_draco_mesh_compression_enable": a.draco,
        "export_draco_mesh_compression_level": a.draco_level,
    }


def supported(kwargs, available):
    """Split exporter options into (accepted, skipped names); they differ between Blender versions."""
    return {k: v for k, v in kwargs.items() if k in available}, sorted(set(kwargs) - set(available))


def build(bpy, a):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    verts, faces = knot_mesh(a.p, a.q, a.segments, a.sides, a.radius, a.tube, a.ripple)
    mesh = bpy.data.meshes.new("Knot")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    mesh.shade_smooth()

    material = bpy.data.materials.new("KnotMaterial")
    # 5.x materials always use nodes and `use_nodes` is deprecated.
    if bpy.app.version < (5, 0, 0):
        material.use_nodes = True
    bsdf = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*a.color, 1.0)
    bsdf.inputs["Metallic"].default_value = a.metallic
    bsdf.inputs["Roughness"].default_value = a.roughness
    mesh.materials.append(material)
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("Knot", mesh))


def main():
    a = parse_args(sys.argv)
    try:
        import bpy
    except ImportError:
        sys.exit("bpy is not available. Run this inside Blender:\n"
                 "  blender --background --factory-startup --python-exit-code 1 --python make_asset.py -- --out knot.glb")
    build(bpy, a)
    available = bpy.ops.export_scene.gltf.get_rna_type().properties.keys()
    kwargs, skipped = supported(export_kwargs(a), set(available))
    if a.draco and "export_draco_mesh_compression_enable" in skipped:
        sys.exit("this Blender's glTF exporter has no Draco option; run without --draco")
    if skipped:
        print("skipped exporter options:", ", ".join(skipped))
    os.makedirs(os.path.dirname(kwargs["filepath"]), exist_ok=True)
    bpy.ops.export_scene.gltf(**kwargs)
    print("wrote", kwargs["filepath"])


if __name__ == "__main__":
    main()
