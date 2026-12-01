"""Add lip bones and weights, CC4 / ARKit shape keys, a TeethJaw driver, and a muted talk-test NLA track.

Jaw opening is baked into the keys that need it. Leave the Jaw bone at 0 while talking.
No drivers are written on the shape keys themselves. Bag flange verts are pushed back
behind the deformed skin for every key.

blender -b file.blend --python build_visemes.py -- \
  --mesh MESH --armature ARMATURE --path lip_path.json \
  --teeth-lower "Mouth lower" --out visemes.blend
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
import math
import bpy
import numpy as np
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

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
    zp_clamped,
    zmid_fn,
    half_width_of,
)
from viseme_names import CC4_JAW_DEG


def gweights(ob, name, n):
    w = np.zeros(n)
    vg = ob.vertex_groups.get(name)
    if vg is None:
        return w
    idx = vg.index
    for v in ob.data.vertices:
        for g in v.groups:
            if g.group == idx:
                w[v.index] = g.weight
    return w


def sm(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def main():
    ap = argparse.ArgumentParser()
    add_mouth_args(ap, path_required=True, out_required=True)
    add_outline_args(ap)
    ap.add_argument("--armature", required=True)
    ap.add_argument("--teeth-jaw", default="TeethJaw")
    ap.add_argument("--teeth-lower", default="", help="Reparent this object to TeethJaw, keeping the rest matrix")
    ap.add_argument("--half-width", type=float, default=0.10)
    ap.add_argument("--corner-mix", type=float, default=0.38, help="Target jaw influence near the corners")
    ap.add_argument("--key-scale", type=float, default=1.0, help="Scale all shape-key displacements (not jaw angles)")
    ap.add_argument("--sets", default="cc4,arkit", help="Comma-separated: cc4, arkit")
    ap.add_argument("--no-lip-bones", action="store_true")
    ap.add_argument("--no-nla", action="store_true")
    ap.add_argument("--nla-name", default="TalkTest_visemes")
    args = parse(ap)

    mesh = require_object(args.mesh, "MESH")
    rig = require_object(args.armature, "ARMATURE")
    object_mode(mesh, rig)
    P = load_path(args.path)
    zp = zp_clamped(P)
    xmin, xmax, zmin, zmax = path_range(P)
    amp = amp_fn(P)
    zmid = zmid_fn(zp, amp)
    ztop, zbot = outline_fns(
        zp, args.outline_upper, args.outline_lower, args.outline_upper_width, args.outline_lower_width
    )
    hw = args.half_width if args.half_width else half_width_of(P)
    sets = {s.strip().lower() for s in args.sets.split(",") if s.strip()}
    zc = zp(0.0)
    # Character faces -Y: +X is the character's left, -X is the right.
    left = max(P, key=lambda p: p[0])
    right = min(P, key=lambda p: p[0])
    xL, zL = left
    xR, zR = right

    to_arm = rig.matrix_world.inverted() @ mesh.matrix_world

    def arm_co(x, y, z):
        return to_arm @ Vector((x, y, z))

    # Representative mouth Y: front of the mesh in the lip band, or a mild default.
    lip_ys = [
        v.co.y
        for v in mesh.data.vertices
        if is_front(v.co, args.front_max) and xmin - 0.01 <= v.co.x <= xmax + 0.01 and abs(v.co.z - zc) < 0.04
    ]
    mouth_y = min(lip_ys) if lip_ys else args.front_max - 0.05
    bone_len = max(0.02, hw * 0.3)

    if args.jaw not in rig.data.bones or args.head not in rig.data.bones:
        raise SystemExit(f"armature needs bones {args.head!r} and {args.jaw!r}")

    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = rig.data.edit_bones

    def addbone(name, head, tail, parent, deform):
        b = eb.get(name) or eb.new(name)
        b.head = head
        b.tail = tail
        b.roll = 0
        b.parent = eb[parent]
        b.use_deform = deform
        b.use_connect = False
        return b

    j = eb[args.jaw]
    tj = addbone(args.teeth_jaw, j.head.copy(), j.tail.copy(), args.jaw, False)
    tj.roll = j.roll
    tj.use_relative_parent = j.use_relative_parent
    print("RIG Jaw relative parent", j.use_relative_parent)
    if not args.no_lip_bones:
        yu = mouth_y
        yt = yu - bone_len
        zu = ztop(0.0) if abs(ztop(0.0) - zc) > 1e-5 else zc + 0.012
        zl = zbot(0.0) if abs(zc - zbot(0.0)) > 1e-5 else zc - 0.017
        addbone("Lip.Upper", arm_co(0, yu, zu), arm_co(0, yt, zu), args.head, True)
        addbone("Lip.Lower", arm_co(0, yu, zl), arm_co(0, yt, zl), args.jaw, True)
        addbone("Lip.Corner.L", arm_co(xL, yu + 0.04 * hw, zL), arm_co(xL, yt + 0.04 * hw, zL), args.head, True)
        addbone("Lip.Corner.R", arm_co(xR, yu + 0.04 * hw, zR), arm_co(xR, yt + 0.04 * hw, zR), args.head, True)
    bpy.ops.object.mode_set(mode="OBJECT")
    for n in (args.teeth_jaw, "Lip.Upper", "Lip.Lower", "Lip.Corner.L", "Lip.Corner.R"):
        if n in rig.pose.bones:
            rig.pose.bones[n].rotation_mode = "XYZ"

    if args.teeth_lower:
        lo = require_object(args.teeth_lower)
        bpy.context.view_layer.update()
        mw = lo.matrix_world.copy()
        pinv = lo.matrix_parent_inverse.copy()
        lo.parent = rig
        lo.parent_type = "BONE"
        lo.parent_bone = args.teeth_jaw
        lo.matrix_parent_inverse = pinv
        bpy.context.view_layer.update()
        print("RIG lower teeth reparented; world delta", (lo.matrix_world.translation - mw.translation).length)

    me = mesh.data
    n = len(me.vertices)
    co = np.empty(n * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(n, 3)
    X, Y, Z = co[:, 0], co[:, 1], co[:, 2]
    gi = {g.name: g.index for g in mesh.vertex_groups}
    H = gweights(mesh, args.head, n)
    J = gweights(mesh, args.jaw, n)
    BO = gweights(mesh, "MouthBag_outer", n)
    BI = gweights(mesh, "MouthBag_inner", n)

    vzp = np.vectorize(zp)
    vzmid = np.vectorize(zmid)
    vtop = np.vectorize(ztop)
    vbot = np.vectorize(zbot)
    vamp = np.vectorize(amp)
    zm = vzmid(X)
    upper = Z >= zm
    front = Y < args.front_max
    ks = args.key_scale

    taper = sm((hw + 0.012 - np.abs(X)) / 0.03)
    mu = np.where(upper, np.where(Z <= vtop(X), 1.0, sm(1 - (Z - vtop(X)) / 0.02)), 0.0) * taper * front
    ml = np.where(~upper, np.where(Z >= vbot(X), 1.0, sm(1 - (vbot(X) - Z) / 0.025)), 0.0) * taper * front
    lip = np.maximum(mu, ml)

    def gauss(cx, cz, sx, sz):
        return np.exp(-(((X - cx) / sx) ** 2 + ((Z - cz) / sz) ** 2) / 2) * front

    sx, sz = max(0.01, hw * 0.22), max(0.01, hw * 0.20)
    cL = gauss(xL, zL, sx, sz)
    cR = gauss(xR, zR, sx, sz)
    chL = gauss(xL * 1.39 if xL else hw * 1.25, zc + 0.04, hw * 0.35, hw * 0.30)
    chR = gauss(xR * 1.39 if xR else -hw * 1.25, zc + 0.04, hw * 0.35, hw * 0.30)
    rx, rz = hw * 1.55, max(0.04, hw * 0.8)
    r = np.sqrt((X / rx) ** 2 + ((Z - zc) / rz) ** 2)
    mm = sm((1 - r) / 0.35) * front
    tube = BO >= 0.99
    df = np.where(tube, 0.7, 1.0)
    path_hw = max(abs(xmin), abs(xmax)) or hw
    xn = np.clip(X / path_hw, -1, 1)
    rw_l = sm(1 - (zm - Z) / 0.03)
    rw_u = sm(1 - (Z - zm) / 0.025)
    gap = 1.2 * vamp(X)
    sL = sm(0.5 + X / 0.03)
    sR = 1 - sL

    cen = sm((path_hw * 0.92 - np.abs(X)) / 0.03)
    wU = 0.75 * mu * cen * df
    wLo = 0.75 * ml * cen * df
    wCL = 0.65 * cL * df
    wCR = 0.65 * cR * df
    newsum = np.minimum(wU + wLo + wCL + wCR, 0.85)
    scale = np.where(H + J > 0, (1 - newsum) / np.maximum(H + J, 1e-9), 0)
    H2 = H * scale
    J2 = J * scale
    ccorn = np.clip(gauss(xL, zL, sx * 1.2, sz * 1.1) + gauss(xR, zR, sx * 1.2, sz * 1.1), 0, 1) * 0.9 * (Y < args.front_max - 0.0)
    # Slightly tighter front than the whole head so cheeks stay put.
    Jeff0 = J2 + wLo
    delta = (args.corner_mix - Jeff0) * ccorn
    delta = np.clip(delta, -J2, H2)
    J2 = J2 + delta
    H2 = H2 - delta

    if not args.no_lip_bones:
        for name, w in (("Lip.Upper", wU), ("Lip.Lower", wLo), ("Lip.Corner.L", wCL), ("Lip.Corner.R", wCR)):
            vg = mesh.vertex_groups.get(name) or mesh.vertex_groups.new(name=name)
            for i in np.nonzero(w > 1e-4)[0]:
                vg.add([int(i)], float(w[i]), "REPLACE")
        if args.head in mesh.vertex_groups and args.jaw in mesh.vertex_groups:
            vgH = mesh.vertex_groups[args.head]
            vgJ = mesh.vertex_groups[args.jaw]
            for i in np.nonzero(newsum > 1e-4)[0]:
                vgH.add([int(i)], float(H2[i]), "REPLACE")
                vgJ.add([int(i)], float(J2[i]), "REPLACE")
        print(
            "RIG lip bone weights: verts upper",
            int((wU > 1e-4).sum()),
            "lower",
            int((wLo > 1e-4).sum()),
            "corners",
            int((wCL > 1e-4).sum()),
            int((wCR > 1e-4).sum()),
        )

    Jeff = J2 + wLo
    Mr = rig.data.bones[args.jaw].matrix_local

    def jaw_disp(deg, w=None):
        T = Mr @ Matrix.Rotation(math.radians(deg), 4, "X") @ Mr.inverted()
        A = np.array(T.to_3x3())
        t = np.array(T.translation)
        rot = co @ A.T + t
        ww = Jeff if w is None else w
        return (rot - co) * ww[:, None]

    def V(dx=0, dy=0, dz=0, w=1.0):
        d = np.zeros((n, 3))
        d[:, 0] = dx
        d[:, 1] = dy
        d[:, 2] = dz
        ww = np.asarray(w)
        return d * (ww * df)[:, None] * ks if np.ndim(w) else d * df[:, None] * (w * ks)

    ctap = sm((path_hw * 0.96 - np.abs(X)) / 0.028)

    def lowerDown(a, side=1.0):
        return V(dz=-a, w=ml * side * ctap)

    def upperUp(a, side=1.0):
        return V(dz=a, w=mu * side * ctap)

    def wide(a):
        g = sm(np.abs(X) / 0.06) * np.sign(X)
        return V(dx=a * g, dy=0.4 * a * np.abs(g), w=mm)

    def pucker(a):
        w = (lip + 0.6 * (cL + cR)) * mm
        d = np.zeros((n, 3))
        d[:, 0] = -a * 0.14 * X * w
        d[:, 1] = -a * (0.010 * lip * (1 - xn ** 2) + 0.010 * (cL + cR)) * mm
        d[:, 2] = a * 0.0015 * (mu - ml) * (1 - xn ** 2)
        return d * df[:, None] * ks

    def smile(a, c, ch, sgn):
        d = np.zeros((n, 3))
        d[:, 0] = sgn * 0.006 * a * c
        d[:, 1] = 0.004 * a * c - 0.002 * a * ch
        d[:, 2] = 0.007 * a * c + 0.004 * a * ch
        return d * df[:, None] * ks

    def frown(a, c, sgn):
        return V(dx=sgn * 0.002 * a, dz=-0.006 * a, w=c)

    def stretch(a, c, sgn):
        return V(dx=sgn * 0.008 * a, dy=0.003 * a, dz=-0.003 * a, w=c)

    def dimple(a, c, sgn):
        return V(dx=sgn * 0.002 * a, dy=0.005 * a, w=c)

    def press(a, side=1.0):
        d = np.zeros((n, 3))
        d[:, 2] = a * ((0.8 * gap + 0.0008) * ml * rw_l - (0.2 * gap + 0.0008) * mu * rw_u) * side
        d[:, 1] = 0.002 * a * lip * side
        return d * df[:, None] * ks

    def rollLower(a):
        return V(dy=0.008 * a * ml, dz=0.003 * a * ml * rw_l)

    def rollUpper(a):
        return V(dy=0.008 * a * mu, dz=-0.003 * a * mu * rw_u)

    def FV(a):
        fc = sm((path_hw * 0.82 - np.abs(X)) / 0.03)
        return V(dy=(0.010 * a * ml * rw_l + 0.004 * a * ml) * fc, dz=0.004 * a * ml * rw_l * fc)

    def shrugLower(a):
        return V(dy=-0.003 * a, dz=0.004 * a, w=ml)

    def shrugUpper(a):
        return V(dy=-0.002 * a, dz=0.003 * a, w=mu)

    def shift(a):
        return V(dx=0.012 * a, w=np.maximum(lip, np.maximum(cL, cR)) * mm)

    KEYS = {}

    def K(name, jaw=0.0, *parts):
        d = jaw_disp(jaw) if jaw else np.zeros((n, 3))
        for p in parts:
            d = d + p
        KEYS[name] = (d, jaw)

    if "cc4" in sets:
        K("Open", CC4_JAW_DEG["Open"])
        K("AE", CC4_JAW_DEG["AE"], wide(0.004), upperUp(0.002))
        K("Ah", CC4_JAW_DEG["Ah"], lowerDown(0.003), upperUp(0.002), wide(0.002))
        K("B_M_P", CC4_JAW_DEG["B_M_P"], press(1.0), rollLower(0.3), rollUpper(0.3))
        K("Ch_J", CC4_JAW_DEG["Ch_J"], pucker(0.5), upperUp(0.002), lowerDown(0.002))
        K("EE", CC4_JAW_DEG["EE"], wide(0.012), upperUp(0.001), lowerDown(0.002))
        K("Er", CC4_JAW_DEG["Er"], pucker(0.45))
        K("F_V", CC4_JAW_DEG["F_V"], FV(1.0), upperUp(0.0015))
        K("Ih", CC4_JAW_DEG["Ih"], wide(0.006), lowerDown(0.002))
        K("K_G_H_NG", CC4_JAW_DEG["K_G_H_NG"], wide(0.003), lowerDown(0.001))
        K("Oh", CC4_JAW_DEG["Oh"], pucker(0.65), upperUp(0.001))
        K("R", CC4_JAW_DEG["R"], pucker(0.55), shrugLower(0.3))
        K("S_Z", CC4_JAW_DEG["S_Z"], wide(0.007), upperUp(0.0015), lowerDown(0.0025))
        K("T_L_D_N", CC4_JAW_DEG["T_L_D_N"], wide(0.004), upperUp(0.001))
        K("Th", CC4_JAW_DEG["Th"], lowerDown(0.0015))
        K("W_OO", CC4_JAW_DEG["W_OO"], pucker(1.0))
    if "arkit" in sets:
        K("jawOpen", CC4_JAW_DEG.get("jawOpen", 20))
        lw = ml * sm(1 - (zm - Z) / 0.05)
        K("mouthClose", 0, -jaw_disp(20, w=Jeff * lw), press(0.4))
        K("mouthFunnel", 3, pucker(0.6), upperUp(0.003), lowerDown(0.003))
        K("mouthPucker", 0, pucker(1.0), press(0.4))
        K("mouthSmile", 0, smile(1, cL, chL, 1), smile(1, cR, chR, -1))
        K("mouthSmileLeft", 0, smile(1, cL, chL, 1))
        K("mouthSmileRight", 0, smile(1, cR, chR, -1))
        K("mouthFrownLeft", 0, frown(1, cL, 1))
        K("mouthFrownRight", 0, frown(1, cR, -1))
        K("mouthStretchLeft", 0, stretch(1, cL, 1))
        K("mouthStretchRight", 0, stretch(1, cR, -1))
        K("mouthDimpleLeft", 0, dimple(1, cL, 1))
        K("mouthDimpleRight", 0, dimple(1, cR, -1))
        K("mouthRollLower", 0, rollLower(1))
        K("mouthRollUpper", 0, rollUpper(1))
        K("mouthShrugLower", 0, shrugLower(1))
        K("mouthShrugUpper", 0, shrugUpper(1))
        K("mouthPressLeft", 0, press(1, sL))
        K("mouthPressRight", 0, press(1, sR))
        K("mouthLowerDownLeft", 0, lowerDown(0.006, sL))
        K("mouthLowerDownRight", 0, lowerDown(0.006, sR))
        K("mouthUpperUpLeft", 0, upperUp(0.005, sL))
        K("mouthUpperUpRight", 0, upperUp(0.005, sR))
        K("mouthLeft", 0, shift(1))
        K("mouthRight", 0, shift(-1))

    # Keep the bag flange behind the skin for every key.
    ring = np.nonzero((BO > 0.25) & (BO < 0.75))[0]
    bagv = (BI > 0) | (BO > 0)
    polys = []
    for p in me.polygons:
        vs = p.vertices
        if bagv[list(vs)].any():
            continue
        c = co[list(vs)].mean(0)
        if abs(c[0]) < hw + 0.12 and (zc - 0.16) < c[2] < (zc + 0.14) and c[1] < args.front_max + 0.1:
            polys.append(list(vs))

    def skin_y(cc, idx):
        if not polys or len(idx) == 0:
            return np.full(len(idx), np.nan)
        bvh = BVHTree.FromPolygons([Vector(v) for v in cc], polys)
        out = np.full(len(idx), np.nan)
        start_y = float(np.min(cc[:, 1]) - 0.5)
        for k, i in enumerate(idx):
            loc = bvh.ray_cast(Vector((cc[i, 0], start_y, cc[i, 2])), Vector((0, 1, 0)))[0]
            if loc:
                out[k] = loc.y
        return out

    bagfaces = [
        np.array(p.vertices)
        for p in me.polygons
        if ((BO[list(p.vertices)] > 0.25) & (BO[list(p.vertices)] < 0.75)).any()
        and abs(co[list(p.vertices)].mean(0)[0]) < hw + 0.02
    ]
    if len(ring):
        ys0 = skin_y(co, ring)
        off = co[ring, 1] - ys0
        print("RIG bag ring verts", len(ring), "skin polys", len(polys), "rest offsets min/max", np.nanmin(off) if np.any(~np.isnan(off)) else None, np.nanmax(off) if np.any(~np.isnan(off)) else None)
        start_y = float(np.min(co[:, 1]) - 0.5)
        for name, (d, jaw) in KEYS.items():
            cc = co + d
            ys = skin_y(cc, ring)
            ok = ~np.isnan(ys) & ~np.isnan(off)
            newy = ys + off
            d[ring[ok], 1] = newy[ok] - co[ring[ok], 1]
            cc = co + d
            if not polys or not bagfaces:
                continue
            bvh = BVHTree.FromPolygons([Vector(v) for v in cc], polys)
            last_it = 0
            for it in range(6):
                last_it = it
                moved = 0
                for fv in bagfaces:
                    deficit = -1
                    for c in list(cc[fv]) + [cc[fv].mean(0)]:
                        loc = bvh.ray_cast(Vector((c[0], start_y, c[2])), Vector((0, 1, 0)))[0]
                        if loc is None:
                            continue
                        deficit = max(deficit, (loc.y + 0.0015) - c[1])
                    if deficit > 0:
                        for vi in fv:
                            if BO[vi] < 0.99:
                                d[vi, 1] += deficit + 0.0005
                                moved += 1
                        cc = co + d
                if not moved:
                    break
            if last_it:
                print("RIG pushback", name, last_it)

    if me.shape_keys is None:
        mesh.shape_key_add(name="Basis", from_mix=False)
    for name, (d, jaw) in KEYS.items():
        kb = me.shape_keys.key_blocks.get(name) or mesh.shape_key_add(name=name, from_mix=False)
        kb.data.foreach_set("co", (co + d).ravel())
        kb.slider_min = 0.0
        kb.slider_max = 1.0
        kb.value = 0.0
    print(
        "RIG shape keys",
        len(KEYS),
        "max disp",
        max((float(np.abs(d).max()) for d, _ in KEYS.values()), default=0),
        "nan",
        any(np.isnan(d).any() for d, _ in KEYS.values()) if KEYS else False,
    )
    me.shape_keys.use_relative = True

    if args.teeth_jaw in rig.pose.bones and KEYS:
        pb = rig.pose.bones[args.teeth_jaw]
        pb.driver_remove("rotation_euler", 0)
        fc = pb.driver_add("rotation_euler", 0)
        dr = fc.driver
        dr.type = "SCRIPTED"
        terms = []
        for i, (name, (_d, jaw)) in enumerate([kv for kv in KEYS.items() if kv[1][1]]):
            v = dr.variables.new()
            v.name = f"k{i}"
            v.type = "SINGLE_PROP"
            v.targets[0].id_type = "KEY"
            v.targets[0].id = me.shape_keys
            v.targets[0].data_path = f'key_blocks["{name}"].value'
            terms.append(f"k{i}*{math.radians(jaw):.5f}")
        dr.expression = "+".join(terms) if terms else "0"
        for mod in fc.modifiers:
            fc.modifiers.remove(mod)
        print("RIG TeethJaw driver terms", len(terms), "simple expr", dr.is_simple_expression)

    if not args.no_nla and me.shape_keys:
        key = me.shape_keys
        ad = key.animation_data_create()
        act = bpy.data.actions.get(args.nla_name) or bpy.data.actions.new(args.nla_name)
        ad.action = act
        seq = [n for n in ("Ah", "EE", "Oh", "W_OO", "B_M_P", "F_V", "AE", "Ih", "mouthSmile", "mouthPucker", "Ah") if n in key.key_blocks]
        for kb in key.key_blocks[1:]:
            kb.value = 0.0
        for i, name in enumerate(seq):
            kb = key.key_blocks[name]
            fc0 = 6 + i * 6.5
            for fr, val in ((fc0 - 4, 0.0), (fc0, 1.0), (fc0 + 4, 0.0)):
                kb.value = val
                kb.keyframe_insert("value", frame=round(fr))
        for kb in key.key_blocks[1:]:
            kb.value = 0.0
        slot = getattr(ad, "action_slot", None)
        ad.action = None
        tr = ad.nla_tracks.new()
        tr.name = "TalkTest (muted)"
        st = tr.strips.new(args.nla_name, 1, act)
        if slot is not None:
            try:
                st.action_slot = slot
            except Exception as e:
                print("RIG slot", e)
        tr.mute = True
        act.use_fake_user = True
        print("RIG test action frames", act.frame_range[:])

    bpy.context.view_layer.update()
    save_out(args.out)


if __name__ == "__main__":
    main()
