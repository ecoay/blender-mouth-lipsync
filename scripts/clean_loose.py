"""Remove wire edges, loose verts, and zero-area faces.

blender -b file.blend --python clean_loose.py -- --meshes Mesh0,"Mouth upper","Mouth lower" --out cleaned.blend
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
import bmesh
import bpy

from cli import parse


def clean(ob):
    if ob.mode != "OBJECT":
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.mode_set(mode="OBJECT")
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    wire = [e for e in bm.edges if e.is_wire]
    bmesh.ops.delete(bm, geom=wire, context="EDGES")
    loose = [v for v in bm.verts if not v.link_edges]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
    degen = [f for f in bm.faces if f.calc_area() < 1e-12]
    if degen:
        bmesh.ops.delete(bm, geom=degen, context="FACES_ONLY")
    bm.to_mesh(ob.data)
    ob.data.update()
    bm.free()
    print("CLEAN", ob.name, "wire", len(wire), "loose", len(loose), "degenerate", len(degen))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--meshes", required=True, help="Comma-separated mesh object names")
    ap.add_argument("--out", default="")
    args = parse(ap)
    for name in args.meshes.split(","):
        name = name.strip()
        if name not in bpy.data.objects:
            print("MISSING", name)
            continue
        clean(bpy.data.objects[name])
    if args.out:
        bpy.ops.wm.save_as_mainfile(filepath=args.out, compress=True)
        print("SAVED", args.out)


if __name__ == "__main__":
    main()
