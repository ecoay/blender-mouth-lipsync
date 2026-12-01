"""Post-fix validation: NaNs, loose geo, packed textures, keys, drivers, teeth poke.

blender -b file.blend --python validate_head.py -- \
  --mesh Mesh0 --armature FaceRig --jaw Jaw --teeth-jaw TeethJaw \
  --teeth-upper "Mouth upper" --teeth-lower "Mouth lower"
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
import math
import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from cli import parse
from viseme_names import ARKIT, CC4


def mesh_stats(ob):
    me = ob.data
    bm = bmesh.new()
    bm.from_mesh(me)
    co = np.array([v.co[:] for v in me.vertices]) if len(me.vertices) else np.zeros((0, 3))
    nan = bool(np.isnan(co).any()) if len(co) else False
    uvnan = False
    for layer in me.uv_layers:
        arr = np.array([d.uv[:] for d in layer.data])
        if len(arr) and np.isnan(arr).any():
            uvnan = True
    stats = dict(
        verts=len(me.vertices),
        faces=len(me.polygons),
        wire=sum(1 for e in bm.edges if e.is_wire),
        loose=sum(1 for v in bm.verts if not v.link_edges),
        degen=sum(1 for f in bm.faces if f.calc_area() < 1e-12),
        nan=nan,
        uvlayers=len(me.uv_layers),
        uvnan=uvnan,
        keys=len(me.shape_keys.key_blocks) if me.shape_keys else 0,
    )
    bm.free()
    flags = []
    if stats["wire"]:
        flags.append("wire")
    if stats["loose"]:
        flags.append("loose")
    if stats["degen"]:
        flags.append("degenerate")
    if stats["nan"] or stats["uvnan"]:
        flags.append("NaN")
    print("VAL", ob.name, stats, "FAIL" if flags else "ok", *flags)
    return stats


def set_state(mesh, rig, jaw_name, jaw, key):
    if mesh.data.shape_keys:
        for kb in mesh.data.shape_keys.key_blocks:
            kb.value = 0.0
        if key:
            mesh.data.shape_keys.key_blocks[key].value = 1.0
    if rig and jaw_name in rig.pose.bones:
        pb = rig.pose.bones[jaw_name]
        if pb.rotation_mode == "QUATERNION":
            pb.rotation_mode = "XYZ"
        pb.rotation_euler.x = jaw
    bpy.context.view_layer.update()


def world_eval(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    em = ev.to_mesh()
    pts = [ob.matrix_world @ v.co for v in em.vertices]
    ev.to_mesh_clear()
    return pts


def teeth_poke(head, teeth_names, front="Y"):
    """Count tooth verts with no head skin in front of them (mouth faces -Y by default)."""
    head_pts = world_eval(head)
    head_faces = [list(p.vertices) for p in head.data.polygons]
    bvh = BVHTree.FromPolygons(head_pts, head_faces)
    axis = {"X": 0, "Y": 1, "Z": 2}[front]
    # Mouth typically faces -Y: look from farther in -Y toward +Y
    origin_dir = Vector((0, 0, 0))
    origin_dir[axis] = 1.0
    start_off = Vector((0, 0, 0))
    start_off[axis] = -1.0
    total = 0
    poking = 0
    for name in teeth_names:
        if not name or name not in bpy.data.objects:
            continue
        for p in world_eval(bpy.data.objects[name]):
            total += 1
            start = p + start_off * 0.5
            loc, nrm, idx, dist = bvh.ray_cast(start, origin_dir)
            if loc is None or loc[axis] > p[axis] + 1e-5:
                poking += 1
    return poking, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mesh", required=True)
    ap.add_argument("--armature", default="")
    ap.add_argument("--jaw", default="Jaw")
    ap.add_argument("--teeth-jaw", default="TeethJaw")
    ap.add_argument("--teeth-upper", default="")
    ap.add_argument("--teeth-lower", default="")
    ap.add_argument("--check-keys", default="Open,Ah,W_OO,mouthPucker,B_M_P")
    args = parse(ap)

    failed = []
    mesh = bpy.data.objects[args.mesh]
    rig = bpy.data.objects[args.armature] if args.armature else None
    if mesh.mode != "OBJECT":
        bpy.context.view_layer.objects.active = mesh
        bpy.ops.object.mode_set(mode="OBJECT")

    for o in bpy.data.objects:
        if o.type == "MESH":
            st = mesh_stats(o)
            if o is mesh and (st["nan"] or st["uvnan"] or st["wire"] or st["loose"] or st["degen"] or st["uvlayers"] == 0):
                failed.append(f"geo:{o.name}")

    unpacked = []
    for im in bpy.data.images:
        packed = bool(im.packed_file)
        print("IMG", im.name, im.size[:], "packed", packed, im.filepath)
        if im.size[0] and not packed and im.filepath:
            unpacked.append(im.name)
    if unpacked:
        print("WARN unpacked images", unpacked)

    names = [k.name for k in mesh.data.shape_keys.key_blocks] if mesh.data.shape_keys else []
    print("KEYS", names)
    missing_cc4 = [n for n in CC4 if n not in names]
    missing_arkit = [n for n in ARKIT if n not in names]
    if missing_cc4:
        print("FAIL missing CC4 keys", missing_cc4)
        failed.append("cc4")
    if missing_arkit:
        print("WARN missing ARKit keys", missing_arkit)

    if rig:
        print("BONES", [b.name for b in rig.data.bones])
        ident = all(abs(s - 1.0) < 1e-5 for s in list(rig.scale) + list(mesh.scale))
        print("SCALE identity", ident, "arm", tuple(round(x, 4) for x in rig.scale), "mesh", tuple(round(x, 4) for x in mesh.scale))
        if not ident:
            print("WARN scale not applied — Charley3D requires applied scale (section 7)")
        if args.teeth_jaw in rig.pose.bones and mesh.data.shape_keys:
            tj = rig.pose.bones[args.teeth_jaw]
            for k in ("Open", "Ah", "W_OO"):
                if k not in mesh.data.shape_keys.key_blocks:
                    continue
                set_state(mesh, rig, args.jaw, 0.0, k)
                deg = math.degrees(tj.rotation_euler.x)
                print("DRIVER", k, "TeethJaw deg", round(deg, 2))
                if k in ("Open", "Ah") and deg < 1:
                    print("FAIL driver did not rotate TeethJaw for", k)
                    failed.append("driver")
            set_state(mesh, rig, args.jaw, 0.0, None)
            print("REST TeethJaw", rig.pose.bones[args.teeth_jaw].rotation_euler.x, "Jaw", rig.pose.bones[args.jaw].rotation_euler.x)

        # evaluated NaNs at jaw 0 and a slightly open pose
        for jaw in (0.0, 0.2):
            set_state(mesh, rig, args.jaw, jaw, None)
            dg = bpy.context.evaluated_depsgraph_get()
            ev = mesh.evaluated_get(dg)
            em = ev.to_mesh()
            nan = any(math.isnan(c) for v in em.vertices for c in v.co)
            print("EVAL jaw", jaw, "verts", len(em.vertices), "nan", nan)
            ev.to_mesh_clear()
            if nan:
                failed.append("eval-nan")

    teeth = [n for n in (args.teeth_upper, args.teeth_lower) if n]
    if teeth:
        for label, jaw, key in (("rest", 0.0, None), ("open", 0.0, "Open" if "Open" in names else None), ("pucker", 0.0, "W_OO" if "W_OO" in names else None), ("Ah", 0.0, "Ah" if "Ah" in names else None)):
            if label != "rest" and not key:
                continue
            set_state(mesh, rig, args.jaw, jaw, key)
            poking, total = teeth_poke(mesh, teeth)
            print("POKE", label, poking, "of", total)
            if poking:
                failed.append(f"poke:{label}")
        set_state(mesh, rig, args.jaw, 0.0, None)

    if mesh.data.shape_keys and mesh.data.shape_keys.animation_data:
        ad = mesh.data.shape_keys.animation_data
        print("ANIM action", ad.action, [(t.name, t.mute, len(t.strips)) for t in ad.nla_tracks])

    if failed:
        print("VAL RESULT FAIL", failed)
        raise SystemExit(1)
    print("VAL RESULT ok")


if __name__ == "__main__":
    main()
