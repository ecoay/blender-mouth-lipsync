"""Render a viseme or before/after stills (Workbench, textured).

blender -b file.blend --python render_views.py -- \
  --outdir ./renders --mesh Mesh0 --armature FaceRig \
  --keys rest,Open,Ah,B_M_P,EE,F_V,Oh,W_OO,mouthSmile --views front,34 \
  --local-target 0,-0.45,0.93
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
import os
import bpy
from mathutils import Vector

from cli import parse

VIEW_OFFSETS = {
    "front": (0.0, -0.33, 0.0),
    "34": (0.21, -0.26, 0.03),
    "far": (0.0, -1.1, 0.12),
    "low": (0.0, -0.30, -0.15),
}


def mouth_target(mesh, local, world):
    if world:
        return Vector(world)
    if local:
        return mesh.matrix_world @ Vector(local)
    # fallback: front-center of the world bounding box
    corners = [mesh.matrix_world @ Vector(c) for c in mesh.bound_box]
    xs, ys, zs = zip(*corners)
    return Vector(((min(xs) + max(xs)) / 2, min(ys), (min(zs) + max(zs)) * 0.5 + 0.25 * (max(zs) - min(zs))))


def parse_vec(s):
    if not s:
        return None
    parts = [float(x) for x in s.split(",")]
    if len(parts) != 3:
        raise SystemExit("vector needs x,y,z")
    return tuple(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--mesh", required=True)
    ap.add_argument("--armature", default="")
    ap.add_argument("--jaw", default="Jaw")
    ap.add_argument("--jaw-pose", type=float, default=0.0, help="Jaw rotation in radians (0 for talking / visemes)")
    ap.add_argument("--keys", default="rest", help="Comma-separated shape key names; use rest for all-zero")
    ap.add_argument("--views", default="front,34")
    ap.add_argument("--res", type=int, default=800)
    ap.add_argument("--lens", type=float, default=85)
    ap.add_argument("--local-target", default="", help="Mouth point in mesh local space")
    ap.add_argument("--target", default="", help="Mouth point in world space")
    args = parse(ap)

    os.makedirs(args.outdir, exist_ok=True)
    mesh = bpy.data.objects[args.mesh]
    if mesh.mode != "OBJECT":
        bpy.context.view_layer.objects.active = mesh
        bpy.ops.object.mode_set(mode="OBJECT")
    if args.armature:
        rig = bpy.data.objects[args.armature]
        pb = rig.pose.bones[args.jaw]
        if pb.rotation_mode == "QUATERNION":
            pb.rotation_mode = "XYZ"
        pb.rotation_euler.x = args.jaw_pose

    kbs = mesh.data.shape_keys.key_blocks if mesh.data.shape_keys else None
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sh = sc.display.shading
    sh.light = "STUDIO"
    sh.color_type = "TEXTURE"
    sh.show_cavity = False
    sc.render.resolution_x = args.res
    sc.render.resolution_y = args.res

    target = mouth_target(mesh, parse_vec(args.local_target), parse_vec(args.target))
    cams = {}
    for v in args.views.split(","):
        v = v.strip()
        cd = bpy.data.cameras.new("cam_" + v)
        c = bpy.data.objects.new("cam_" + v, cd)
        sc.collection.objects.link(c)
        cd.lens = args.lens
        cd.clip_start = 0.001
        c.location = target + Vector(VIEW_OFFSETS[v])
        c.rotation_euler = (target - c.location).to_track_quat("-Z", "Y").to_euler()
        cams[v] = c

    for k in args.keys.split(","):
        k = k.strip()
        if kbs:
            for kb in list(kbs)[1:]:
                kb.value = 0.0
            if k != "rest":
                kbs[k].value = 1.0
        bpy.context.view_layer.update()
        for v, cam in cams.items():
            sc.camera = cam
            sc.render.filepath = os.path.join(args.outdir, f"{k}__{v}.png")
            bpy.ops.render.render(write_still=True)
            print("RENDER", sc.render.filepath)


if __name__ == "__main__":
    main()
