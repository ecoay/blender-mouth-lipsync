"""Export armature + meshes to FBX for iClone / Character Creator.

Exports a neutral rest (jaw 0, shape keys 0). Drivers do not carry over —
re-import to verify names, then map CC4 keys in the app's facial profile.

blender -b file.blend --python export_fbx.py -- --out character.fbx --armature FaceRig --objects Mesh0,"Mouth upper","Mouth lower"
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
import bpy

from cli import parse


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--armature", required=True)
    ap.add_argument("--objects", required=True, help="Comma-separated meshes to export with the armature")
    ap.add_argument("--jaw", default="Jaw")
    args = parse(ap)

    rig = bpy.data.objects[args.armature]
    names = [n.strip() for n in args.objects.split(",") if n.strip()]
    if args.jaw in rig.pose.bones:
        pb = rig.pose.bones[args.jaw]
        if pb.rotation_mode == "QUATERNION":
            pb.rotation_mode = "XYZ"
        pb.rotation_euler.x = 0.0
    for n in names:
        ob = bpy.data.objects[n]
        if ob.data.shape_keys:
            for kb in ob.data.shape_keys.key_blocks:
                kb.value = 0.0
    bpy.context.view_layer.update()

    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    rig.hide_set(False)
    rig.hide_viewport = False
    rig.select_set(True)
    for n in names:
        o = bpy.data.objects[n]
        o.hide_set(False)
        o.hide_viewport = False
        o.select_set(True)
    bpy.context.view_layer.objects.active = rig

    r = bpy.ops.export_scene.fbx(
        filepath=args.out,
        use_selection=True,
        object_types={"ARMATURE", "MESH"},
        use_mesh_modifiers=False,
        add_leaf_bones=False,
        primary_bone_axis="Y",
        secondary_bone_axis="X",
        armature_nodetype="NULL",
        bake_anim=False,
        path_mode="COPY",
        embed_textures=True,
        axis_forward="-Z",
        axis_up="Y",
        apply_scale_options="FBX_SCALE_ALL",
        mesh_smooth_type="FACE",
    )
    print("FBX", r, args.out)


if __name__ == "__main__":
    main()
