"""Replace lower-teeth crowns with a mirrored, narrowed copy of the uppers.

Pick source faces by texture luminance (tooth enamel is bright) or --all-faces.
Mirrors about a world-space bite plane (--bite-z), scales the arch in X, and
sets the row back in Y so tips sit behind the upper incisors.

blender -b file.blend --python mirror_lower_teeth.py -- \
  --upper "Mouth upper" --lower "Mouth lower" --bite-z 0.655 --image mouth-shaded --out teeth.blend
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
import bmesh
import bpy
import numpy as np
from mathutils import Vector

from cli import parse


def face_luma(f, uvl, px, iw, ih):
    u = sum(l[uvl].uv.x for l in f.loops) / len(f.loops)
    v = sum(l[uvl].uv.y for l in f.loops) / len(f.loops)
    c = px[min(ih - 1, max(0, int(v * ih))), min(iw - 1, max(0, int(u * iw)))]
    return 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--upper", required=True)
    ap.add_argument("--lower", required=True)
    ap.add_argument("--bite-z", type=float, required=True, help="World Z of the bite plane")
    ap.add_argument("--z-offset", type=float, default=0.0015, help="Added after mirror so tips clear the uppers")
    ap.add_argument("--narrow", type=float, default=0.88, help="X scale about the midline")
    ap.add_argument("--y-front", type=float, default=None, help="World Y of the arch front; default = upper min Y")
    ap.add_argument("--y-scale", type=float, default=0.9)
    ap.add_argument("--y-setback", type=float, default=0.012, help="Push lower crowns back (world +Y if mouth faces -Y)")
    ap.add_argument("--image", default="", help="Image datablock used to pick bright crown faces")
    ap.add_argument("--luma", type=float, default=0.45)
    ap.add_argument("--all-faces", action="store_true")
    ap.add_argument("--out", default="")
    args = parse(ap)

    up = bpy.data.objects[args.upper]
    lo = bpy.data.objects[args.lower]
    for o in (up, lo):
        if o.mode != "OBJECT":
            bpy.context.view_layer.objects.active = o
            bpy.ops.object.mode_set(mode="OBJECT")

    px = iw = ih = None
    if args.image and not args.all_faces:
        img = bpy.data.images[args.image]
        iw, ih = img.size
        buf = np.empty(iw * ih * 4, dtype=np.float32)
        img.pixels.foreach_get(buf)
        px = buf.reshape(ih, iw, 4)

    bmu = bmesh.new(); bmu.from_mesh(up.data)
    bml = bmesh.new(); bml.from_mesh(lo.data)
    uvu = bmu.loops.layers.uv.active
    uvlo = bml.loops.layers.uv.active
    mwu, mwl = up.matrix_world, lo.matrix_world
    mwli = mwl.inverted()

    if args.all_faces or px is None:
        src = list(bmu.faces)
        old = list(bml.faces)
    else:
        src = [f for f in bmu.faces if uvu and face_luma(f, uvu, px, iw, ih) > args.luma]
        old = [f for f in bml.faces if uvlo and face_luma(f, uvlo, px, iw, ih) > args.luma]

    yf = args.y_front
    if yf is None:
        ys = [(mwu @ v.co).y for f in src for v in f.verts]
        yf = min(ys) if ys else 0.0

    def xf(p):
        x, y, z = p
        z2 = 2 * args.bite_z - z + args.z_offset
        x2 = x * args.narrow
        y2 = yf + (y - yf) * args.y_scale + args.y_setback
        return Vector((x2, y2, z2))

    vmap = {}
    newf = 0
    for f in src:
        vs = []
        for l in f.loops:
            v = l.vert
            if v not in vmap:
                vmap[v] = bml.verts.new(mwli @ xf(mwu @ v.co))
            vs.append(vmap[v])
        try:
            nf = bml.faces.new(list(reversed(vs)))
        except ValueError:
            continue
        nf.material_index = f.material_index
        if uvlo and uvu:
            for l, ol in zip(nf.loops, reversed(list(f.loops))):
                l[uvlo].uv = ol[uvu].uv
        newf += 1

    if old:
        bmesh.ops.delete(bml, geom=old, context="FACES")
    orphan = [v for v in bml.verts if not v.link_faces]
    if orphan:
        bmesh.ops.delete(bml, geom=orphan, context="VERTS")
    bml.normal_update()
    bml.to_mesh(lo.data)
    lo.data.update()
    print("TEETH removed_old_faces", len(old), "added_mirrored", newf, "y_front", yf)
    bmu.free(); bml.free()
    if args.out:
        bpy.ops.wm.save_as_mainfile(filepath=args.out, compress=True)
        print("SAVED", args.out)


if __name__ == "__main__":
    main()
