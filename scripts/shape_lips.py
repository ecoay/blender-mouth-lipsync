"""Volume, rounding, inner roll, pull-in, then a normal-only relax and corner weights.

Keeps existing UVs; moves UV-seam duplicates as a group. Starting values are in
mesh-local units and should be scaled to the head.

blender -b file.blend --python shape_lips.py -- \
  --mesh MESH --path lip_path.json --out shaped.blend \
  --lip-volume 0.0042 --half-width 0.10 --pull-scale 0.985 --roll 0.004
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
import math
import bmesh
import bpy
from mathutils import Vector, kdtree

from cli import parse
from mouth_geom import (
    add_mouth_args,
    add_outline_args,
    amp_fn,
    is_front,
    load_path,
    object_mode,
    outline_fns,
    path_range,
    require_object,
    save_out,
    smooth,
    xcorner_fn,
    zmid_fn,
    zp_clamped,
    half_width_of,
)


def main():
    ap = argparse.ArgumentParser()
    add_mouth_args(ap, path_required=True)
    add_outline_args(ap)
    ap.add_argument("--lip-volume", type=float, default=0.0042, help="Outward push along a blended normal (LIPV)")
    ap.add_argument("--half-width", type=float, default=0.10, help="Lip half-width used for the corner taper")
    ap.add_argument("--corner-taper", type=float, default=0.03, help="Taper hits zero this far inside each corner")
    ap.add_argument("--outline-fade", type=float, default=0.012)
    ap.add_argument("--outside-fade", type=float, default=0.15)
    ap.add_argument("--pull-scale", type=float, default=0.985, help="Scale the new inner rim toward the midline")
    ap.add_argument("--pull-depth", type=float, default=0.009)
    ap.add_argument("--pull-depth-center", type=float, default=0.4, help="0.4 + 0.6*tp at the center")
    ap.add_argument("--pull-corner-extra", type=float, default=0.005)
    ap.add_argument("--pull-corner-start", type=float, default=0.07)
    ap.add_argument("--pull-corner-width", type=float, default=0.02)
    ap.add_argument("--roll", type=float, default=0.004, help="Inner-roll offset along lip height, times tp")
    ap.add_argument("--roll-taper", type=float, default=0.02)
    ap.add_argument("--weld-inner", type=float, default=1e-6)
    ap.add_argument("--smooth-iters", type=int, default=4)
    ap.add_argument("--smooth-weight", type=float, default=0.5)
    ap.add_argument("--corner-inner", type=float, default=0.003)
    ap.add_argument("--corner-inner-scale", type=float, default=0.025)
    ap.add_argument("--corner-inner-power", type=float, default=4.0)
    ap.add_argument("--corner-outer", type=float, default=0.028)
    ap.add_argument("--corner-outer-scale", type=float, default=0.3)
    ap.add_argument("--rim-mid-x", type=float, default=None, help="Half-width where mid-lip rims are Head-only / Jaw-only; default 0.75 of the path")
    ap.add_argument("--no-roll", action="store_true")
    ap.add_argument("--no-smooth", action="store_true")
    ap.add_argument("--no-reweight", action="store_true")
    args = parse(ap)

    mesh = require_object(args.mesh, "MESH")
    object_mode(mesh)
    P = load_path(args.path)
    zp = zp_clamped(P)
    xmin, xmax, zmin, zmax = path_range(P)
    amp = amp_fn(P)
    zmid = zmid_fn(zp, amp)
    xcorner = xcorner_fn(P)
    ztop, zbot = outline_fns(
        zp,
        args.outline_upper,
        args.outline_lower,
        args.outline_upper_width,
        args.outline_lower_width,
    )
    hw = args.half_width if args.half_width else half_width_of(P)
    mid_x = args.rim_mid_x if args.rim_mid_x is not None else max(abs(xmin), abs(xmax)) * 0.75

    bm = bmesh.new()
    bm.from_mesh(mesh.data)
    deform = bm.verts.layers.deform.active
    gi = {g.name: g.index for g in mesh.vertex_groups}

    def is_rim(v):
        return (
            is_front(v.co, args.front_max)
            and xmin - 0.002 <= v.co.x <= xmax + 0.002
            and abs(v.co.z - zmid(v.co.x)) < 0.006
            and any(e.is_boundary for e in v.link_edges)
        )

    area = [
        v
        for v in bm.verts
        if is_front(v.co, args.front_max)
        and abs(v.co.x) < hw + 0.10
        and zmin - 0.10 < v.co.z < zmax + 0.08
    ]
    if not area:
        bm.free()
        raise SystemExit("SHAPE no verts in the mouth area; check --path and --front-max")
    kd = kdtree.KDTree(len(area))
    for i, v in enumerate(area):
        kd.insert(v.co, i)
    kd.balance()
    clusters = {}
    for i, v in enumerate(area):
        clusters[v] = [area[j] for _co, j, _d in kd.find_range(v.co, 1e-6)]

    def has_twin(e):
        a, b = e.verts
        for a2 in clusters.get(a, [a]):
            for b2 in clusters.get(b, [b]):
                if a2 is a and b2 is b:
                    continue
                for e2 in a2.link_edges:
                    if e2.other_vert(a2) is b2:
                        return True
        return False

    rim_edges = [
        e
        for e in bm.edges
        if e.is_boundary and all(is_rim(v) for v in e.verts) and not has_twin(e)
    ]
    rimv = set(v for e in rim_edges for v in e.verts)
    upper_rim = set(v for v in rimv if v.co.z > zmid(v.co.x))
    lower_rim = rimv - upper_rim
    cracks = [
        e
        for e in bm.edges
        if e.is_boundary
        and e not in set(rim_edges)
        and all(is_front(v.co, args.front_max) and abs(v.co.x) < hw + 0.05 and zmin - 0.075 < v.co.z < zmax + 0.06 for v in e.verts)
        and not has_twin(e)
    ]
    print("SHAPE CRACK edges", len(cracks))
    print("SHAPE rim edges", len(rim_edges), "upper", len(upper_rim), "lower", len(lower_rim))

    def jaw_target(co):
        x = co.x
        ax = abs(x)
        xc = abs(xcorner(x)) or 1e-6
        d = zmid(x) - co.z
        if ax <= xc:
            bw = args.corner_inner + args.corner_inner_scale * (ax / xc) ** args.corner_inner_power
        else:
            bw = args.corner_outer + args.corner_outer_scale * (ax - xc)
        return smooth(0.5 + d / (2 * bw))

    def area_mask(co):
        zc = zp(0.0)
        return smooth(1 - (abs(co.x) - (hw + 0.03)) / 0.05) * smooth(1 - (abs(co.z - zc) - 0.045) / 0.03)

    if not args.no_reweight:
        if args.head not in gi or args.jaw not in gi:
            raise SystemExit(f"reweight needs vertex groups {args.head!r} and {args.jaw!r}")
        HEAD, JAW = gi[args.head], gi[args.jaw]
        nw = 0
        for v in area:
            mk = area_mask(v.co)
            if mk <= 0 or deform is None:
                continue
            dv = v[deform]
            j0 = dv.get(JAW, 0.0)
            if v in upper_rim and abs(v.co.x) < mid_x:
                jt = 0.0
            elif v in lower_rim and abs(v.co.x) < mid_x:
                jt = 1.0
            else:
                jt = jaw_target(v.co)
            j = mk * jt + (1 - mk) * j0
            dv[JAW] = j
            dv[HEAD] = 1 - j
            nw += 1
        print("SHAPE reweighted", nw)

    def cl_key(v):
        return min(id(x) for x in clusters.get(v, [v]))

    groups = {}
    for v in area:
        groups.setdefault(cl_key(v), []).append(v)

    if not args.no_smooth:
        smooth_set = [g for g in groups.values() if not any(x in rimv for x in g) and area_mask(g[0].co) > 0]
        for _it in range(args.smooth_iters):
            moves = []
            for g in smooth_set:
                nb = set()
                for x in g:
                    for e in x.link_edges:
                        nb.add(cl_key(e.other_vert(x)))
                pts = [groups[k][0].co for k in nb if k in groups]
                if len(pts) < 3:
                    continue
                c = sum(pts, Vector()) / len(pts)
                nrm = sum((x.normal for x in g), Vector())
                if nrm.length < 1e-9:
                    continue
                nrm.normalize()
                w = args.smooth_weight * area_mask(g[0].co)
                moves.append((g, nrm * ((c - g[0].co).dot(nrm)) * w))
            for g, dlt in moves:
                for x in g:
                    x.co += dlt
            bm.normal_update()
        print("SHAPE normal-smoothed groups", len(smooth_set))

    def lip_profile(co):
        x = co.x
        zm = zmid(x)
        taper = smooth((hw - abs(x)) / args.corner_taper) if args.corner_taper else 1.0
        if co.z >= zm:
            h = max(1e-4, ztop(x) - zm)
            t = (co.z - zm) / h
        else:
            h = max(1e-4, zm - zbot(x))
            t = (zm - co.z) / h
        if t <= 1:
            p = math.sin(math.pi * (0.25 + 0.75 * t))
        else:
            p = 0.0
        out = smooth(1 - (t - 1) * h / args.outline_fade) if t > 1 else 1.0
        return (max(p, 0.0) * taper if t <= 1 else 0.0), out * taper

    pushed = 0
    for g in groups.values():
        co = g[0].co
        if abs(co.x) > hw + 0.02:
            continue
        p, o = lip_profile(co)
        pp = max(p, args.outside_fade * o) if o > 0 else p
        if pp <= 0:
            continue
        nrm = sum((x.normal for x in g), Vector()) + Vector((0, -1.0 * len(g), 0))
        if nrm.length < 1e-9:
            continue
        nrm.normalize()
        for x in g:
            x.co += nrm * args.lip_volume * pp
        pushed += 1
    bm.normal_update()
    print("SHAPE lip volume pushed groups", pushed)

    if not args.no_roll and rim_edges:
        r = bmesh.ops.extrude_edge_only(bm, edges=rim_edges)
        inner = [g for g in r["geom"] if isinstance(g, bmesh.types.BMVert)]
        src = {}
        for v in inner:
            for e in v.link_edges:
                o = e.other_vert(v)
                if o in rimv and (o.co - v.co).length < 1e-9:
                    src[v] = o
        for v in inner:
            side = 1 if v.co.z > zmid(v.co.x) else -1
            tp = smooth((abs(xcorner(v.co.x)) - abs(v.co.x)) / args.roll_taper) if args.roll_taper else 1.0
            depth = args.pull_depth * (args.pull_depth_center + (1.0 - args.pull_depth_center) * tp)
            depth += args.pull_corner_extra * smooth((abs(v.co.x) - args.pull_corner_start) / args.pull_corner_width)
            v.co = Vector((v.co.x * args.pull_scale, v.co.y + depth, v.co.z + side * args.roll * tp))
        kdi = kdtree.KDTree(len(inner))
        for i, v in enumerate(inner):
            kdi.insert(v.co, i)
        kdi.balance()
        tmap = {}
        for i, v in enumerate(inner):
            if v in tmap:
                continue
            for _co, j, _d in kdi.find_range(v.co, args.weld_inner):
                w = inner[j]
                if w is not v and w not in tmap and v not in tmap:
                    tmap[w] = v
        if tmap:
            bmesh.ops.weld_verts(bm, targetmap=tmap)
        inner = [v for v in inner if v.is_valid]
        print("SHAPE inner lip loop verts", len(inner), "welded", len(tmap))

    bm.normal_update()
    bm.to_mesh(mesh.data)
    mesh.data.update()
    bm.free()
    save_out(args.out)


if __name__ == "__main__":
    main()
