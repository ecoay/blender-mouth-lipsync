"""Weld only coincident duplicate verts, never a global Merge by Distance.

On dense scan meshes, remove_doubles / Merge by Distance collapses unique
nearby verts and wrecks UV islands. Cluster verts within --threshold and
weld each cluster to its first vert.

blender -b file.blend --python weld_pairs.py -- --mesh Mesh0 --threshold 2e-5 --out welded.blend
Optional --region xmin,xmax,ymin,ymax,zmin,zmax limits the search (mesh local).
Pass --fill-holes to contextual-create remaining boundary loops in that region.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
import bmesh
import bpy

from cli import parse


def in_region(co, region):
    if region is None:
        return True
    xmin, xmax, ymin, ymax, zmin, zmax = region
    return xmin <= co.x <= xmax and ymin <= co.y <= ymax and zmin <= co.z <= zmax


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mesh", required=True)
    ap.add_argument("--threshold", type=float, default=2e-5)
    ap.add_argument("--region", default="", help="xmin,xmax,ymin,ymax,zmin,zmax in mesh local space")
    ap.add_argument("--fill-holes", action="store_true")
    ap.add_argument("--out", default="")
    args = parse(ap)
    region = None
    if args.region:
        region = tuple(float(x) for x in args.region.split(","))
        if len(region) != 6:
            raise SystemExit("--region needs six comma-separated numbers")

    ob = bpy.data.objects[args.mesh]
    if ob.mode != "OBJECT":
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.mode_set(mode="OBJECT")
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    cand = [v for v in bm.verts if v.link_faces and in_region(v.co, region)]
    # greedy clusters: same as pair-by-pair welding of coincidents
    clusters = []
    for v in cand:
        for c in clusters:
            if (c[0].co - v.co).length < args.threshold:
                c.append(v)
                break
        else:
            clusters.append([v])
    targetmap = {}
    for c in clusters:
        for v in c[1:]:
            targetmap[v] = c[0]
    multi = [len(c) for c in clusters if len(c) > 1]
    bnd_before = sum(1 for e in bm.edges if e.is_boundary)
    if targetmap:
        bmesh.ops.weld_verts(bm, targetmap=targetmap)
    filled = 0
    if args.fill_holes:
        rem = [
            e
            for e in bm.edges
            if e.is_boundary and all(in_region(v.co, region) for v in e.verts)
        ]
        if rem:
            r = bmesh.ops.contextual_create(bm, geom=rem)
            filled = len(r.get("faces", []))
    degen = [f for f in bm.faces if f.calc_area() < 1e-12]
    if degen:
        bmesh.ops.delete(bm, geom=degen, context="FACES_ONLY")
    bnd_after = sum(1 for e in bm.edges if e.is_boundary)
    print(
        "WELD clusters_multi", len(multi), "sizes", multi[:40], "welded", len(targetmap),
        "boundary", bnd_before, "->", bnd_after, "filled_faces", filled, "degenerate_removed", len(degen),
    )
    bm.to_mesh(ob.data)
    ob.data.update()
    bm.free()
    if args.out:
        bpy.ops.wm.save_as_mainfile(filepath=args.out, compress=True)
        print("SAVED", args.out)


if __name__ == "__main__":
    main()
