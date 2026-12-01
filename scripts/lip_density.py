"""Add local subdivision around the lips, without remeshing the head.

Two passes: a wider mouth band, then a tighter lip band. Every edge is
subdivided together with any coincident twin on a neighboring UV island.
Then triangulate leftover n-gons in the mouth area only. Leave smooth at 0.

blender -b file.blend --python lip_density.py -- \
  --mesh MESH --path lip_path.json --out dense.blend
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
import bmesh
import bpy
from mathutils import kdtree

from cli import parse
from mouth_geom import (
    add_mouth_args,
    is_front,
    load_path,
    object_mode,
    path_range,
    require_object,
    save_out,
)


def main():
    ap = argparse.ArgumentParser()
    add_mouth_args(ap, path_required=True)
    ap.add_argument("--wide-margin-x", type=float, default=0.07)
    ap.add_argument("--wide-margin-z", type=float, default=0.07)
    ap.add_argument("--tight-margin-x", type=float, default=0.025)
    ap.add_argument("--tight-margin-z", type=float, default=0.035)
    ap.add_argument("--twin", type=float, default=1e-6, help="Coincident twin-edge threshold")
    ap.add_argument("--cuts", type=int, default=1)
    ap.add_argument("--smooth", type=float, default=0.0, help="Must stay 0 or the opening shrinks")
    ap.add_argument("--normal-max", type=float, default=0.5)
    args = parse(ap)

    mesh = require_object(args.mesh, "MESH")
    object_mode(mesh)
    P = load_path(args.path)
    xmin, xmax, zmin, zmax = path_range(P)
    cx = 0.5 * (xmin + xmax)

    def band(mx, mz):
        x0 = max(abs(xmin - cx), abs(xmax - cx)) + mx
        return x0, zmin - mz, zmax + mz

    bm = bmesh.new()
    bm.from_mesh(mesh.data)

    def area_faces(x0, z0, z1):
        return [
            f
            for f in bm.faces
            if all(is_front(v.co, args.front_max) and abs(v.co.x - cx) < x0 and z0 < v.co.z < z1 for v in f.verts)
            and f.normal.y < args.normal_max
        ]

    def twin_edges(es, xpad, z0, z1):
        allv = [
            v
            for v in bm.verts
            if is_front(v.co, args.front_max) and abs(v.co.x - cx) < xpad and z0 < v.co.z < z1
        ]
        if not allv:
            return list(es)
        kd0 = kdtree.KDTree(len(allv))
        for i, v in enumerate(allv):
            kd0.insert(v.co, i)
        kd0.balance()
        out = set(es)
        for e in es:
            a, b = e.verts
            for _, i, _ in kd0.find_range(a.co, args.twin):
                a2 = allv[i]
                for e2 in a2.link_edges:
                    if (e2.other_vert(a2).co - b.co).length < args.twin:
                        out.add(e2)
        return list(out)

    bands = [band(args.wide_margin_x, args.wide_margin_z), band(args.tight_margin_x, args.tight_margin_z)]
    for x0, z0, z1 in bands:
        fs = area_faces(x0, z0, z1)
        es = twin_edges(list(set(e for f in fs for e in f.edges)), x0 + 0.08, z0 - 0.06, z1 + 0.05)
        bmesh.ops.subdivide_edges(bm, edges=es, cuts=args.cuts, use_grid_fill=True, smooth=args.smooth)
        print("DENSITY subdivided faces", len(fs), "edges", len(es), "band", x0, z0, z1)

    wx, wz0, wz1 = bands[0]
    ngons = [
        f
        for f in bm.faces
        if len(f.verts) > 4
        and all(is_front(v.co, args.front_max) and abs(v.co.x - cx) < wx and wz0 < v.co.z < wz1 for v in f.verts)
    ]
    if ngons:
        bmesh.ops.triangulate(bm, faces=ngons)
        print("DENSITY triangulated n-gons", len(ngons))
    bm.verts.ensure_lookup_table()
    bm.normal_update()
    bm.to_mesh(mesh.data)
    mesh.data.update()
    bm.free()
    save_out(args.out)


if __name__ == "__main__":
    main()
