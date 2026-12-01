"""Render a talk-test PNG sequence with the jaw at rest (keys drive the mouth).

blender -b file.blend --python render_anim.py -- \
  --outdir ./frames --mesh Mesh0 --armature FaceRig --frame-start 1 --frame-end 80 --unmute
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
import os
import bpy
from mathutils import Vector

from cli import parse


def mouth_target(mesh, local, world):
    if world:
        return Vector(world)
    if local:
        return mesh.matrix_world @ Vector(local)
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
    ap.add_argument("--frame-start", type=int, default=0)
    ap.add_argument("--frame-end", type=int, default=0)
    ap.add_argument("--res", type=int, default=800)
    ap.add_argument("--lens", type=float, default=80)
    ap.add_argument("--unmute", action="store_true", help="Unmute shape-key NLA tracks (talk-test strip)")
    ap.add_argument("--local-target", default="")
    ap.add_argument("--target", default="")
    ap.add_argument("--offset", default="0.07,-0.55,0.03", help="Camera offset from the mouth target")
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
        pb.rotation_euler.x = 0.0
    if args.unmute and mesh.data.shape_keys and mesh.data.shape_keys.animation_data:
        for t in mesh.data.shape_keys.animation_data.nla_tracks:
            t.mute = False

    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sh = sc.display.shading
    sh.light = "STUDIO"
    sh.color_type = "TEXTURE"
    sc.render.resolution_x = args.res
    sc.render.resolution_y = args.res
    if args.frame_start:
        sc.frame_start = args.frame_start
    if args.frame_end:
        sc.frame_end = args.frame_end
    sc.render.image_settings.file_format = "PNG"
    sc.render.filepath = os.path.join(args.outdir, "f_")

    target = mouth_target(mesh, parse_vec(args.local_target), parse_vec(args.target))
    cd = bpy.data.cameras.new("talkcam")
    cam = bpy.data.objects.new("talkcam", cd)
    sc.collection.objects.link(cam)
    cd.lens = args.lens
    cd.clip_start = 0.001
    cam.location = target + Vector(parse_vec(args.offset))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    sc.camera = cam
    bpy.ops.render.render(animation=True)
    print("ANIM", sc.frame_start, sc.frame_end, "->", sc.render.filepath)


if __name__ == "__main__":
    main()
