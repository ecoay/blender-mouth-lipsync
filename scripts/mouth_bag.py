"""Extrude a mouth bag from the inner lip loop: flange rings, a short tube, and a cap.

Keeps each ring behind the skin (ray-cast from in front). Optional teeth objects
are used for clearance. Assigns a dark MouthInterior material and parks UVs at (0, 0).
Weights the bag below the lip line to Jaw with the same narrow corner blend.

blender -b file.blend --python mouth_bag.py -- \
  --mesh MESH --path lip_path.json --out bag.blend \
  --teeth-upper "Mouth upper" --teeth-lower "Mouth lower" \
  --rings 0.2,0.42,0.66,1.0
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
import math
import bmesh
import bpy
from mathutils import Vector, kdtree
from mathutils.bvhtree import BVHTree

from cli import parse
from mouth_geom import (
    add_mouth_args,
    amp_fn,
    is_front,
    load_path,
    mesh_to_local,
    object_mode,
    path_range,
    require_object,
    save_out,
    smooth,
    zmid_fn,
    zp_clamped,
    half_width_of,
)


def main():
    ap = argparse.ArgumentParser()
    add_mouth_args(ap, path_required=True)
    ap.add_argument("--rings", default="0.2,0.42,0.66,1.0", help="Flange ring t values from the inner loop toward the back outline")
    ap.add_argument("--skin-offset", type=float, default=0.003)
    ap.add_argument("--skin-offset-scale", type=float, default=0.005)
    ap.add_argument("--corner-extra", type=float, default=0.006, help="Extra offset near the corners on early rings")
    ap.add_argument("--teeth-clearance", type=float, default=0.003)
    ap.add_argument("--teeth-upper", default="")
    ap.add_argument("--teeth-lower", default="")
    ap.add_argument("--flange-width", type=float, default=0.0, help="Half-width of the back flange outline; default is path half-width * 1.18")
    ap.add_argument("--flange-upper", type=float, default=0.065, help="Upper extent of the back outline above the lip line")
    ap.add_argument("--flange-lower", type=float, default=0.123, help="Lower extent of the back outline below the lip line")
    ap.add_argument("--tube-depth", type=float, default=0.10, help="How far the tube continues into the head (+Y)")
    ap.add_argument("--tube-scale", type=float, default=0.97)
    ap.add_argument("--material", default="MouthInterior")
    ap.add_argument("--half-width", type=float, default=0.10)
    ap.add_argument("--corner-inner", type=float, default=0.012)
    ap.add_argument("--corner-inner-scale", type=float, default=0.06)
    args = parse(ap)

    mesh = require_object(args.mesh, "MESH")
    object_mode(mesh)
    P = load_path(args.path)
    zp = zp_clamped(P)
    xmin, xmax, zmin, zmax = path_range(P)
    amp = amp_fn(P)
    zmid = zmid_fn(zp, amp)
    hw = args.half_width if args.half_width else half_width_of(P)
    rings = tuple(float(x) for x in args.rings.split(",") if x.strip())
    if not rings:
        raise SystemExit("--rings needs at least one t value")

    teeth = []
    for n in (args.teeth_upper, args.teeth_lower):
        if n:
            teeth.append(require_object(n, "MESH"))

    bm = bmesh.new()
    bm.from_mesh(mesh.data)
    deform = bm.verts.layers.deform.active
    uvl = bm.loops.layers.uv.active
    gi = {g.name: g.index for g in mesh.vertex_groups}

    def is_rim_vert(v):
        return (
            is_front(v.co, args.front_max)
            and xmin - 0.002 <= v.co.x <= xmax + 0.002
            and abs(v.co.z - zmid(v.co.x)) < 0.01
            and any(e.is_boundary for e in v.link_edges)
        )

    area = [
        v
        for v in bm.verts
        if is_front(v.co, args.front_max) and abs(v.co.x) < hw + 0.10 and zmin - 0.12 < v.co.z < zmax + 0.10
    ]
    kd = kdtree.KDTree(len(area)) if area else None
    if kd:
        for i, v in enumerate(area):
            kd.insert(v.co, i)
        kd.balance()

    def has_twin(e):
        if not kd:
            return False
        a, b = e.verts
        ca = [area[j] for _c, j, _d in kd.find_range(a.co, 1e-6)]
        cb = [area[j] for _c, j, _d in kd.find_range(b.co, 1e-6)]
        for a2 in ca or [a]:
            for b2 in cb or [b]:
                if a2 is a and b2 is b:
                    continue
                for e2 in a2.link_edges:
                    if e2.other_vert(a2) is b2:
                        return True
        return False

    # Prefer the already-extruded inner lip loop (boundary, slightly inside the path).
    inner_edges = [
        e
        for e in bm.edges
        if e.is_boundary
        and all(is_front(v.co, args.front_max) and xmin - 0.01 <= v.co.x <= xmax + 0.01 for v in e.verts)
        and all(abs(v.co.z - zmid(v.co.x)) < 0.02 for v in e.verts)
        and not has_twin(e)
    ]
    if not inner_edges:
        bm.free()
        raise SystemExit("BAG no inner lip loop; run shape_lips.py first (or check --path / --front-max)")

    bvh_skin = BVHTree.FromBMesh(bm)
    tv, tf = [], []
    for o in teeth:
        off = len(tv)
        tv += [mesh_to_local(o, mesh, v.co) for v in o.data.vertices]
        tf += [[off + i for i in p.vertices] for p in o.data.polygons]
    bvh_teeth = BVHTree.FromPolygons(tv, tf) if tv else None

    def ray_y(bvh, x, z):
        loc, _n, _i, _d = bvh.ray_cast(Vector((x, args.front_max - 1.2, z)), Vector((0, 1, 0)))
        return loc.y if loc else None

    inner = list(set(v for e in inner_edges for v in e.verts))
    HX = max(abs(v.co.x) for v in inner) or hw
    HZ = max(1e-4, 0.5 * (max(v.co.z for v in inner) - min(v.co.z for v in inner)))
    ZC = zp(0.0)
    RX = args.flange_width if args.flange_width else HX * 1.18
    RZU = args.flange_upper
    RZL = args.flange_lower

    def outline(theta):
        c, s_ = math.cos(theta), math.sin(theta)
        x = RX * math.copysign(abs(c) ** 0.5, c)
        z = ZC + (RZU if s_ > 0 else RZL) * math.copysign(abs(s_) ** 0.5, s_)
        return x, z

    theta, ixz = {}, {}
    for v in inner:
        theta[v] = math.atan2((v.co.z - zmid(v.co.x)) / HZ, v.co.x / (HX or 1e-6))
        ixz[v] = (v.co.x, v.co.z)

    cur_edges = inner_edges
    flv, fl_faces, nconf = [], [], 0
    last_ring = set()
    for _k, tk in enumerate(rings):
        rr = bmesh.ops.extrude_edge_only(bm, edges=cur_edges)
        nv = [g for g in rr["geom"] if isinstance(g, bmesh.types.BMVert)]
        fl_faces += [g for g in rr["geom"] if isinstance(g, bmesh.types.BMFace)]
        for v in nv:
            srcv = None
            for e in v.link_edges:
                o = e.other_vert(v)
                if o in theta and (o.co - v.co).length < 1e-9:
                    srcv = o
            if srcv is None:
                continue
            th = theta[srcv]
            theta[v] = th
            ixz[v] = ixz[srcv]
            ox, oz = outline(th)
            ix, iz = ixz[v]
            x = ix + (ox - ix) * tk
            z = iz + (oz - iz) * tk
            ys = ray_y(bvh_skin, x, z)
            yt = ray_y(bvh_teeth, x, z) if bvh_teeth else None
            off = args.skin_offset + args.skin_offset_scale * tk + args.corner_extra * smooth((abs(x) - 0.07) / 0.025) * (1 - tk)
            y = (ys + off) if ys is not None else v.co.y + 0.01
            if yt is not None and y > yt - args.teeth_clearance:
                nconf += 1
                y = max(ys + 0.0015, yt - args.teeth_clearance) if ys is not None else yt - args.teeth_clearance
                if ys is not None and y > yt - 0.0005:
                    y = (ys + yt) / 2
            v.co = Vector((x, y, z))
        flv += nv
        nvs = set(nv)
        last_ring = nvs
        cur_edges = [e for e in bm.edges if e.is_boundary and all(x in nvs for x in e.verts)]

    fl_edges = cur_edges
    r3 = bmesh.ops.extrude_edge_only(bm, edges=fl_edges)
    tbv = [g for g in r3["geom"] if isinstance(g, bmesh.types.BMVert)]
    tb_faces = [g for g in r3["geom"] if isinstance(g, bmesh.types.BMFace)]
    for v in tbv:
        v.co = Vector((v.co.x * args.tube_scale, v.co.y + args.tube_depth, ZC + (v.co.z - ZC) * args.tube_scale))
    tbs = set(tbv)
    end_edges = [e for e in bm.edges if e.is_boundary and all(x in tbs for x in e.verts)]
    cap = bmesh.ops.contextual_create(bm, geom=end_edges)["faces"]
    tri = bmesh.ops.triangulate(bm, faces=cap, quad_method="BEAUTY", ngon_method="BEAUTY")["faces"]
    tb_faces += tri
    print("BAG tube capped, cap tris", len(tri))
    print("BAG flange verts", len(flv), "teeth-clearance adjustments", nconf, "tube verts", len(tbv))

    if args.material not in bpy.data.materials:
        mi = bpy.data.materials.new(args.material)
        mi.diffuse_color = (0.045, 0.012, 0.012, 1)
        mi.use_nodes = True
        bsdf = mi.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (0.06, 0.015, 0.015, 1)
            bsdf.inputs["Roughness"].default_value = 0.6
    else:
        mi = bpy.data.materials[args.material]
    if mi.name not in [x.name for x in mesh.data.materials]:
        mesh.data.materials.append(mi)
    MI = [x.name for x in mesh.data.materials].index(mi.name)
    for f in fl_faces + tb_faces:
        if not f.is_valid:
            continue
        f.material_index = MI
        if uvl:
            for l in f.loops:
                l[uvl].uv = (0.0, 0.0)

    if args.head in gi and args.jaw in gi and deform is not None:
        HEAD, JAW = gi[args.head], gi[args.jaw]
        xc = max(abs(xmin), abs(xmax)) or hw
        for v in flv + tbv:
            if not v.is_valid:
                continue
            bw = args.corner_inner + args.corner_inner_scale * (abs(v.co.x) / xc) ** 2
            j = smooth(0.5 + (zmid(v.co.x) - 0.002 - v.co.z) / (2 * bw))
            dv = v[deform]
            dv.clear()
            dv[JAW] = j
            dv[HEAD] = 1 - j

    for nm in ("MouthBag_inner", "MouthBag_outer"):
        if nm not in mesh.vertex_groups:
            mesh.vertex_groups.new(name=nm)
    # Refresh group indices after possible creates; deform layer follows the mesh groups.
    gi = {g.name: g.index for g in mesh.vertex_groups}
    GI, GO = gi["MouthBag_inner"], gi["MouthBag_outer"]
    if deform is not None:
        for v in inner:
            if v.is_valid:
                v[deform][GI] = 1.0
        for v in flv:
            if v.is_valid:
                v[deform][GO] = 0.5
        for v in tbv:
            if v.is_valid:
                v[deform][GO] = 1.0

    outside = 0
    for v in list(flv) + list(tbv):
        if not v.is_valid:
            continue
        loc, _, _, _ = bvh_skin.ray_cast(v.co, Vector((0, -1, 0)))
        if loc is None:
            outside += 1
    print("BAG verts with no skin in front (outside head)", outside)

    bm.normal_update()
    bm.to_mesh(mesh.data)
    mesh.data.update()
    bm.free()
    save_out(args.out)


if __name__ == "__main__":
    main()
