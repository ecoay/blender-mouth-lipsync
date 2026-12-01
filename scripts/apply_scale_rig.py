"""Apply rotation and scale on an armature + mesh without moving the world pose.

Charley3D requires applied scale and no object rotation. Verify by snapshotting
world-space verts before and after. Aborts if the max error exceeds --max-error.

blender -b file.blend --python apply_scale_rig.py -- \
  --armature FaceRig --mesh Mesh0 --out applied.blend \
  --states 0:,0.2:,0:Open,0:W_OO --snapshot Mesh0,"Mouth upper","Mouth lower"
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
import bpy
import numpy as np

from cli import parse


def zero_keys(ob):
    if ob.data.shape_keys:
        for kb in ob.data.shape_keys.key_blocks:
            kb.value = 0.0


def parse_states(s):
    # "jaw:key" — key may be empty. jaw is radians.
    out = []
    for part in s.split(","):
        jaw, _, key = part.partition(":")
        out.append((float(jaw), key or None))
    return out


def snap(rig, jaw_name, key_ob, meshes, states):
    kbs = key_ob.data.shape_keys.key_blocks if key_ob.data.shape_keys else None
    res = []
    for jaw, key in states:
        if kbs:
            for kb in kbs:
                kb.value = 0.0
            if key:
                kbs[key].value = 1.0
        rig.pose.bones[jaw_name].rotation_euler.x = jaw
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        for n in meshes:
            o = bpy.data.objects[n]
            ev = o.evaluated_get(dg)
            em = ev.to_mesh()
            res.append(np.array([(o.matrix_world @ v.co)[:] for v in em.vertices]))
            ev.to_mesh_clear()
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--armature", required=True)
    ap.add_argument("--mesh", required=True, help="Head mesh that holds shape keys")
    ap.add_argument("--jaw", default="Jaw")
    ap.add_argument("--snapshot", default="", help="Meshes to compare in world space (default: --mesh plus bone children that are meshes)")
    ap.add_argument("--states", default="0:", help="Comma-separated jaw_radians:KeyName snapshots")
    ap.add_argument("--restore-jaw", type=float, default=0.0, help="Jaw rotation (radians) written back after apply")
    ap.add_argument("--max-error", type=float, default=1e-4)
    ap.add_argument("--out", required=True)
    args = parse(ap)

    rig = bpy.data.objects[args.armature]
    mesh = bpy.data.objects[args.mesh]
    kids = [o for o in bpy.data.objects if o.parent == rig]
    if args.snapshot:
        snap_names = [n.strip() for n in args.snapshot.split(",") if n.strip()]
    else:
        snap_names = [args.mesh] + [o.name for o in kids if o.type == "MESH"]
    states = parse_states(args.states)

    # Pose bones used below expect Euler X on the jaw
    pb = rig.pose.bones[args.jaw]
    if pb.rotation_mode == "QUATERNION":
        pb.rotation_mode = "XYZ"

    before = snap(rig, args.jaw, mesh, snap_names, states)

    zero_keys(mesh)
    pb.rotation_euler.x = 0.0
    bpy.context.view_layer.update()

    hid = {o.name: o.hide_get() for o in (rig, mesh, *kids)}
    for o in (rig, mesh, *kids):
        o.hide_set(False)
    child_world = {o.name: o.matrix_world.copy() for o in kids}

    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    rig.select_set(True)
    mesh.select_set(True)
    bpy.context.view_layer.objects.active = rig
    r = bpy.ops.object.transform_apply(location=False, rotation=True, scale=True, properties=True)
    print("APPLY armature+mesh", r)
    bpy.context.view_layer.update()

    for o in kids:
        o.matrix_world = child_world[o.name]
    bpy.context.view_layer.update()

    if kids:
        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        for o in kids:
            o.select_set(True)
        bpy.context.view_layer.objects.active = kids[0]
        r = bpy.ops.object.transform_apply(location=False, rotation=False, scale=True, properties=True)
        print("APPLY children scale", r)
        bpy.context.view_layer.update()

    after = snap(rig, args.jaw, mesh, snap_names, states)
    for n, h in hid.items():
        bpy.data.objects[n].hide_set(h)

    err = max(float(np.abs(a - b).max()) for a, b in zip(before, after))
    print("APPLY max world error", err)
    for o in (rig, mesh, *kids):
        rot = (
            tuple(round(x, 4) for x in o.rotation_euler)
            if o.rotation_mode != "QUATERNION"
            else tuple(round(x, 4) for x in o.rotation_quaternion)
        )
        print("APPLY", o.name, "scale", tuple(round(x, 4) for x in o.scale), "rot", rot)

    zero_keys(mesh)
    pb.rotation_euler.x = args.restore_jaw
    if mesh.data.shape_keys:
        mesh.active_shape_key_index = 0
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    if err >= args.max_error:
        raise SystemExit(f"APPLY aborted: world error {err} >= {args.max_error}")
    bpy.ops.wm.save_as_mainfile(filepath=args.out, compress=True)
    print("SAVED", args.out)


if __name__ == "__main__":
    main()
