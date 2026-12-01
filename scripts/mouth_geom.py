"""Shared mouth-path helpers for the lip-build scripts.

Convention (mesh-local): width along X, mouth faces -Y, height along Z.
A lip path is a JSON list of [x, z] points along the painted opening.
"""
import json
import math
import os

import bpy
from mathutils import Vector


def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def load_path(path_file):
    """Load a JSON list of [x, z] or {x, z} points in mesh-local space, sorted by x."""
    with open(path_file) as f:
        raw = json.load(f)
    pts = []
    for p in raw:
        if isinstance(p, dict):
            pts.append((float(p["x"]), float(p["z"])))
        else:
            if len(p) < 2:
                raise SystemExit("--path points must be [x, z]")
            pts.append((float(p[0]), float(p[1])))
    pts.sort(key=lambda p: p[0])
    if len(pts) < 2:
        raise SystemExit("--path needs at least two [x, z] points")
    return pts


def path_range(P):
    xs = [p[0] for p in P]
    zs = [p[1] for p in P]
    return min(xs), max(xs), min(zs), max(zs)


def zp_fn(P):
    xmin, xmax = P[0][0], P[-1][0]

    def zp(x):
        if xmin - 1e-6 <= x < xmin:
            x = xmin
        if xmax < x <= xmax + 1e-6:
            x = xmax
        for (a, za), (b, zb) in zip(P, P[1:]):
            if a <= x <= b:
                return za + (zb - za) * (x - a) / (b - a) if b != a else za
        if xmin <= x <= xmax:
            return P[-1][1]
        return None

    return zp


def zp_clamped(P):
    raw = zp_fn(P)
    xmin, xmax = P[0][0], P[-1][0]

    def zp(x):
        z = raw(x)
        if z is not None:
            return z
        return raw(min(max(x, xmin), xmax))

    return zp


def xcorner_fn(P):
    xmin, xmax = P[0][0], P[-1][0]

    def xcorner(x):
        return xmin if x < 0 else xmax

    return xcorner


def amp_fn(P, a0=0.005, power=0.8):
    xmin, xmax = P[0][0], P[-1][0]

    def amp(x, A0=None):
        A = a0 if A0 is None else A0
        xe = xmin if x < 0 else xmax
        if xe == 0:
            return A
        u = max(0.0, 1.0 - (x / xe) ** 2)
        return A * (u ** power)

    return amp


def zmid_fn(zp, amp, lower_frac=0.4):
    def zmid(x):
        return zp(x) - lower_frac * amp(x)

    return zmid


def outline_fns(zp, upper_h=0.0215, lower_h=0.034, upper_w=0.095, lower_w=0.097, upper_exp=0.6, lower_exp=0.75):
    """Painted lip outline, measured from the texture. Heights are starting values; scale to the head."""

    def ztop(x):
        w = upper_w if upper_w else 1e-6
        u = max(0.0, 1.0 - (x / w) ** 2)
        return zp(x) + upper_h * (u ** upper_exp)

    def zbot(x):
        w = lower_w if lower_w else 1e-6
        u = max(0.0, 1.0 - (x / w) ** 2)
        return zp(x) - lower_h * (u ** lower_exp)

    return ztop, zbot


def add_outline_args(ap):
    ap.add_argument("--outline-upper", type=float, default=0.0215, help="Painted upper-outline height above the path (scale to the head)")
    ap.add_argument("--outline-lower", type=float, default=0.034, help="Painted lower-outline height below the path (scale to the head)")
    ap.add_argument("--outline-upper-width", type=float, default=0.095)
    ap.add_argument("--outline-lower-width", type=float, default=0.097)


def add_mouth_args(ap, path_required=False, out_required=False):
    ap.add_argument("--mesh", required=True)
    ap.add_argument(
        "--path",
        required=path_required,
        default="",
        help="JSON list of [x, z] lip-line points in mesh-local space (mouth faces -Y)",
    )
    ap.add_argument("--front-max", type=float, default=0.0, help="Use verts with local Y below this (mouth faces -Y)")
    ap.add_argument("--head", default="Head", help="Head vertex group / bone name")
    ap.add_argument("--jaw", default="Jaw", help="Jaw vertex group / bone name")
    if out_required:
        ap.add_argument("--out", required=True)
    else:
        ap.add_argument("--out", default="")


def is_front(co, front_max):
    return co.y < front_max


def object_mode(*obs):
    for ob in obs:
        if ob is None:
            continue
        if ob.mode != "OBJECT":
            bpy.context.view_layer.objects.active = ob
            bpy.ops.object.mode_set(mode="OBJECT")


def save_out(path):
    if not path:
        return
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=path, compress=True)
    print("SAVED", path)


def require_object(name, typ=None):
    if name not in bpy.data.objects:
        raise SystemExit(f"missing object: {name}")
    ob = bpy.data.objects[name]
    if typ and ob.type != typ:
        raise SystemExit(f"{name} is type {ob.type}, expected {typ}")
    return ob


def group_index(ob, name, create=False):
    if name in ob.vertex_groups:
        return ob.vertex_groups[name].index
    if create:
        return ob.vertex_groups.new(name=name).index
    raise SystemExit(f"missing vertex group {name} on {ob.name}")


def mesh_to_local(from_ob, to_ob, co):
    """World vertex of from_ob into to_ob local space."""
    return to_ob.matrix_world.inverted() @ (from_ob.matrix_world @ Vector(co))


def half_width_of(P, default=0.10):
    if not P:
        return default
    xmin, xmax, _, _ = path_range(P)
    hw = max(abs(xmin), abs(xmax))
    return hw if hw > 1e-8 else default
