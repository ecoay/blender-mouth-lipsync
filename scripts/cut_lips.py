"""Cut a real lip seam along a painted path, reweight a narrow band, and open the mouth.

Does not Merge by Distance. Clean loose geometry and weld true duplicates first
(clean_loose.py, weld_pairs.py). Path tolerance and opening falloff match the skill.

blender -b file.blend --python cut_lips.py -- \
  --mesh MESH --path lip_path.json --out cut.blend \
  --path-tol 0.0006 --open-amp 0.005
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
import json
import bmesh
import bpy
from mathutils import Vector, kdtree

from cli import parse
from mouth_geom import (
    add_mouth_args,
    amp_fn,
    is_front,
    load_path,
    object_mode,
    path_range,
    require_object,
    save_out,
    smooth,
    zp_fn,
)


def bary2(p, a, b, c):
    ax, az, bx, bz, cx, cz, px, pz = a.x, a.z, b.x, b.z, c.x, c.z, p[0], p[1]
    den = (bz - cz) * (ax - cx) + (cx - bx) * (az - cz)
    if abs(den) < 1e-14:
        return None
    l1 = ((bz - cz) * (px - cx) + (cx - bx) * (pz - cz)) / den
    l2 = ((cz - az) * (px - cx) + (ax - cx) * (pz - cz)) / den
    return (l1, l2, 1 - l1 - l2)


def main():
    ap = argparse.ArgumentParser()
    add_mouth_args(ap, path_required=True)
    ap.add_argument("--path-tol", type=float, default=0.0006, help="Snap / bisect tolerance around the path")
    ap.add_argument("--path-warn", type=float, default=0.002, help="Warn if a new path vert is farther than this")
    ap.add_argument("--region-margin", type=float, default=0.05, help="Padding around the path used as the cut region (x and z)")
    ap.add_argument("--region", default="", help="Override region xmin,xmax,ymin,ymax,zmin,zmax in mesh local space")
    ap.add_argument("--normal-max", type=float, default=0.3, help="Only faces with normal.y below this are cut")
    ap.add_argument("--open-amp", type=float, default=0.005, help="Midline opening amplitude A0")
    ap.add_argument("--open-power", type=float, default=0.8)
    ap.add_argument("--upper-scale", type=float, default=0.2, help="Upper rim opens this fraction of the lower drop")
    ap.add_argument("--falloff-below", type=float, default=0.03)
    ap.add_argument("--falloff-above", type=float, default=0.012)
    ap.add_argument("--tear-threshold", type=float, default=2e-5)
    ap.add_argument("--reweight-x", type=float, default=None, help="Half-width of the Head/Jaw reweight band; default is just inside the corners")
    ap.add_argument("--no-reweight", action="store_true")
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--dump-path-edges", default="", help="Optional JSON of the cut path-edge coordinates")
    args = parse(ap)

    mesh = require_object(args.mesh, "MESH")
    object_mode(mesh)
    P = load_path(args.path)
    zp = zp_fn(P)
    xmin, xmax, zmin, zmax = path_range(P)
    amp = amp_fn(P, args.open_amp, args.open_power)
    TOL = args.path_tol

    if args.region:
        parts = [float(x) for x in args.region.split(",")]
        if len(parts) != 6:
            raise SystemExit("--region needs xmin,xmax,ymin,ymax,zmin,zmax")
        rx0, rx1, ry0, ry1, rz0, rz1 = parts

        def inreg(v):
            c = v.co
            return rx0 < c.x < rx1 and ry0 < c.y < ry1 and rz0 < c.z < rz1
    else:
        m = args.region_margin

        def inreg(v):
            c = v.co
            return (xmin - m < c.x < xmax + m and zmin - m < c.z < zmax + m and is_front(c, args.front_max))

    def s(co):
        z = zp(co.x)
        return None if z is None else co.z - z

    def fside(f):
        c = f.calc_center_median()
        z = zp(c.x)
        if z is None:
            x = min(max(c.x, xmin), xmax)
            z = zp(x)
        return c.z - z

    bm = bmesh.new()
    bm.from_mesh(mesh.data)
    deform = bm.verts.layers.deform.active
    gi = {g.name: g.index for g in mesh.vertex_groups}

    rf = [f for f in bm.faces if all(inreg(v) for v in f.verts) and f.normal.y < args.normal_max]
    rv = set(v for f in rf for v in f.verts)
    onpath = set(v for v in rv if s(v.co) is not None and abs(s(v.co)) < TOL)
    print("CUT region faces", len(rf), "snapped existing verts", len(onpath))

    edges = set(e for f in rf for e in f.edges)
    ep = {}
    for e in edges:
        a, b = e.verts
        if a in onpath or b in onpath:
            continue
        sa, sb = s(a.co), s(b.co)
        if sa is None or sb is None or sa * sb > 0:
            continue
        t = sa / (sa - sb)
        for _ in range(4):
            p = a.co.lerp(b.co, t)
            sp = s(p)
            if sp is None:
                break
            if sa * sp > 0:
                t = t + (1 - t) * sp / (sp - sb) if sp != sb else t
                sa = sp
            else:
                t = t * sa / (sa - sp) if sa != sp else t
        ep[e] = t
    print("CUT edges to bisect", len(ep))
    res = bmesh.ops.bisect_edges(bm, edges=list(ep.keys()), cuts=1, edge_percents=ep)
    bm.verts.ensure_lookup_table()
    bm.verts.index_update()
    newv = [g for g in res["geom_split"] if isinstance(g, bmesh.types.BMVert)]
    errs = [abs(s(v.co)) for v in newv if s(v.co) is not None]
    max_err = max(errs) if errs else 0.0
    print("CUT new verts", len(newv), "max path error", max_err)
    if max_err > args.path_warn:
        print("WARN path error", max_err, "exceeds", args.path_warn)

    rf = [f for f in bm.faces if all(inreg(v) for v in f.verts) and f.normal.y < args.normal_max]
    onpath = set(v for f in rf for v in f.verts if s(v.co) is not None and abs(s(v.co)) < TOL)
    print("CUT onpath after bisect", len(onpath))

    nsplit = 0
    multi = 0
    for _ in range(3):
        for f in list(set(f for v in onpath for f in v.link_faces)):
            if not f.is_valid:
                continue
            pv = [l.vert for l in f.loops if l.vert in onpath]
            if len(pv) < 2:
                continue
            if len(pv) > 2:
                multi += 1
            pv.sort(key=lambda v: v.co.x)
            for a, b in zip(pv, pv[1:]):
                if not f.is_valid:
                    break
                if any(e.other_vert(a) is b for e in a.link_edges):
                    continue
                mid = s((a.co + b.co) / 2)
                if mid is None or abs(mid) > TOL * 1.5:
                    continue
                if b not in [l.vert for l in f.loops]:
                    continue
                nf, _nl = bmesh.utils.face_split(f, a, b)
                nsplit += 1
                f = nf if a in [l.vert for l in nf.loops] and len(nf.verts) > len(f.verts) else f
    print("CUT face splits", nsplit, "faces w/ >2 path verts", multi)

    def get_pe():
        pe = [
            e
            for e in set(e for v in onpath for e in v.link_edges)
            if all(v in onpath for v in e.verts)
            and s((e.verts[0].co + e.verts[1].co) / 2) is not None
            and abs(s((e.verts[0].co + e.verts[1].co) / 2)) < TOL * 1.5
            and len(e.link_faces) == 2
        ]
        pe = [
            e
            for e in pe
            if fside(e.link_faces[0]) is not None
            and fside(e.link_faces[1]) is not None
            and fside(e.link_faces[0]) * fside(e.link_faces[1]) < 0
        ]
        return pe

    uvl = bm.loops.layers.uv.active
    for side, target in (("L", (xmin, P[0][1])), ("R", (xmax, P[-1][1]))):
        pe_now = get_pe()
        if not pe_now:
            print("CUT end", side, "no path edges yet")
            continue
        pv = sorted(set(v for e in pe_now for v in e.verts), key=lambda v: v.co.x)
        endv = pv[0] if side == "L" else pv[-1]
        if abs(endv.co.x - target[0]) < 0.004:
            print("CUT end", side, "already near corner", round(endv.co.x, 4))
            continue
        eco = endv.co.copy()
        tj = {}
        for f in rf:
            if not f.is_valid:
                continue
            for e in f.edges:
                a, b = e.verts[0].co, e.verts[1].co
                if (a - eco).length < 2e-5 or (b - eco).length < 2e-5:
                    continue
                ab = b - a
                if ab.length_squared < 1e-18:
                    continue
                tt = (eco - a).dot(ab) / ab.length_squared
                if 0.02 < tt < 0.98 and (a + ab * tt - eco).length < 2e-5:
                    tj[e] = tt
        if tj:
            bmesh.ops.bisect_edges(bm, edges=list(tj.keys()), cuts=1, edge_percents=tj)
            print("CUT end", side, "added T-junction vertex on", len(tj), "edge(s)")
            rf = [f for f in bm.faces if all(inreg(v) for v in f.verts) and f.normal.y < args.normal_max]
            rv = set(v for f in rf for v in f.verts)
            onpath = set(v for v in rv if s(v.co) is not None and abs(s(v.co)) < TOL)
        co_end = [v for v in rv if v.is_valid and (v.co - eco).length < 2e-5]
        hit = None
        for ev in co_end:
            for f in ev.link_faces:
                if f.normal.y > args.normal_max:
                    continue
                loops = list(f.loops)
                for a in range(1, len(loops) - 1):
                    tri = [loops[0], loops[a], loops[a + 1]]
                    bc = bary2(target, *[l.vert.co for l in tri])
                    if bc and min(bc) > 0.01:
                        hit = (f, tri, bc, ev)
                        break
                if hit:
                    break
            if hit:
                break
        if not hit:
            print("CUT end", side, "corner not in a face touching the cut end; cut ends at", round(endv.co.x, 4))
            continue
        f, loops, bc, ev = hit
        vs = [l.vert for l in loops]
        pos = sum((v.co * w for v, w in zip(vs, bc)), Vector())
        uv = sum((l[uvl].uv * w for l, w in zip(loops, bc)), Vector((0, 0))) if uvl else None
        dw = {}
        if deform is not None:
            for v, w in zip(vs, bc):
                for g, x in v[deform].items():
                    dw[g] = dw.get(g, 0) + x * w
        r = bmesh.ops.poke(bm, faces=[f])
        cv = r["verts"][0]
        cv.co = pos
        if uvl:
            for l in cv.link_loops:
                l[uvl].uv = uv
        if deform is not None:
            cv[deform].clear()
            for g, x in dw.items():
                cv[deform][g] = x
        cvco = cv.co.copy()
        rf = [f for f in bm.faces if all(inreg(v) for v in f.verts) and f.normal.y < args.normal_max]
        rv = set(v for f in rf for v in f.verts)
        onpath = set(v for v in rv if s(v.co) is not None and abs(s(v.co)) < TOL)
        print("CUT end", side, "extended cut to corner", tuple(round(c, 4) for c in pos), "onpath", len(onpath), "cv in", any((v.co - cvco).length < 1e-7 for v in onpath))

    pe = get_pe()
    if not pe:
        bm.free()
        raise SystemExit("CUT failed: no path edges after split attempts")
    xs_lo = min(min(v.co.x for v in e.verts) for e in pe)
    xs_hi = max(max(v.co.x for v in e.verts) for e in pe)
    print("CUT path edges", len(pe), "covered x", xs_lo, xs_hi)
    iv = sorted((min(v.co.x for v in e.verts), max(v.co.x for v in e.verts)) for e in pe)
    gaps = []
    cur = iv[0][1]
    for a, b in iv[1:]:
        if a > cur + 1e-5:
            gaps.append((round(cur, 4), round(a, 4)))
        cur = max(cur, b)
    print("CUT x gaps in cut", gaps)
    if args.dump_path_edges:
        with open(args.dump_path_edges, "w") as f:
            json.dump([[[*v.co] for v in e.verts] for e in pe], f)
        print("CUT wrote", args.dump_path_edges)

    def sc(co):
        x = min(max(co.x, xmin), xmax)
        return co.z - zp(x)

    rw_x = args.reweight_x
    if rw_x is None:
        rw_x = max(abs(xmin), abs(xmax)) * 0.9

    if not args.no_reweight:
        if args.head not in gi or args.jaw not in gi:
            raise SystemExit(f"reweight needs vertex groups {args.head!r} and {args.jaw!r}")
        HEAD, JAW = gi[args.head], gi[args.jaw]
        band = set(
            v
            for f in rf if f.is_valid
            for v in f.verts
            if abs(v.co.x) < rw_x and v not in onpath and abs(sc(v.co)) < 0.012
        )
        nw = 0
        for v in band:
            if deform is None:
                break
            up = sc(v.co) > 0
            d = v[deform]
            d[HEAD] = 1.0 if up else 0.0
            d[JAW] = 0.0 if up else 1.0
            nw += 1
        print("CUT band verts reweighted", nw)

    pathverts = set(v for e in pe for v in e.verts)
    bmesh.ops.split_edges(bm, edges=pe)
    bm.verts.ensure_lookup_table()
    rim = [
        v
        for v in bm.verts
        if is_front(v.co, args.front_max)
        and xmin - 0.001 <= v.co.x <= xmax + 0.001
        and abs(sc(v.co)) < TOL
        and any(e.is_boundary for e in v.link_edges)
    ]

    def vside(v):
        ss = [fside(f) for f in v.link_faces]
        return sum(ss) / len(ss) if ss else 0.0

    upper = [v for v in rim if vside(v) > 0]
    lower = [v for v in rim if vside(v) < 0]
    ends = [v for v in rim if v.link_faces and min(fside(f) for f in v.link_faces) < 0 < max(fside(f) for f in v.link_faces)]
    print("CUT rim verts", len(rim), "upper", len(upper), "lower", len(lower), "shared ends", len(ends))

    if not args.no_reweight and deform is not None and args.head in gi and args.jaw in gi:
        HEAD, JAW = gi[args.head], gi[args.jaw]
        endset = set(ends)
        for v in upper:
            if v in endset:
                continue
            if abs(v.co.x) < rw_x:
                d = v[deform]
                d[HEAD] = 1.0
                d[JAW] = 0.0
        for v in lower:
            if v in endset:
                continue
            if abs(v.co.x) < rw_x:
                d = v[deform]
                d[HEAD] = 0.0
                d[JAW] = 1.0

    if not args.no_open:
        endset = set(ends)
        lower_set = set(lower)
        upper_set = set(upper)
        area = [
            v
            for v in bm.verts
            if is_front(v.co, args.front_max)
            and xmin - 0.03 < v.co.x < xmax + 0.03
            and zmin - 0.075 < v.co.z < zmax + 0.03
        ]
        disp = {}
        for v in area:
            if v in endset:
                continue
            a = amp(v.co.x)
            if a <= 0:
                continue
            if v in lower_set:
                dz = -a
            elif v in upper_set:
                dz = args.upper_scale * a
            else:
                ss = sc(v.co)
                if ss < 0:
                    dz = -a * smooth(1 + ss / args.falloff_below)
                else:
                    dz = args.upper_scale * a * smooth(1 - ss / args.falloff_above)
            if abs(dz) > 1e-7:
                disp[v] = dz
        if area:
            kd = kdtree.KDTree(len(area))
            for i, v in enumerate(area):
                kd.insert(v.co, i)
            kd.balance()
            tears = []
            for i, v in enumerate(area):
                for _co, j, _dist in kd.find_range(v.co, args.tear_threshold):
                    if j <= i:
                        continue
                    w = area[j]
                    if abs(disp.get(v, 0) - disp.get(w, 0)) > 1e-6:
                        pair = {
                            ("U" if v in upper_set else "L" if v in lower_set else "n"),
                            ("U" if w in upper_set else "L" if w in lower_set else "n"),
                        }
                        if pair != {"U", "L"}:
                            tears.append((tuple(round(c, 4) for c in v.co), pair))
            print("CUT seam tears (coincident verts moving differently, not upper/lower rim pairs)", len(tears), tears[:10])
        moved = 0
        maxd = 0.0
        for v, dz in disp.items():
            v.co.z += dz
            moved += 1
            maxd = max(maxd, abs(dz))
        print("CUT opened: A0", args.open_amp, "verts moved", moved, "max dz", round(maxd, 5))

    bm.normal_update()
    bm.to_mesh(mesh.data)
    mesh.data.update()
    bm.free()
    save_out(args.out)


if __name__ == "__main__":
    main()
