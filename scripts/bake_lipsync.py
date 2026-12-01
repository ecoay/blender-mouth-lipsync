"""Bake Charley3D Lip Sync shape-key animation from a dry voice take.

Requires the ecoay/lip-sync v2.3.3 build on Blender 5.x (stock 2.3.2 fails on
Python 3.13). On Linux, install libpcaudio0 first. Leave the Jaw bone at 0.
Bake on unprocessed audio; swap in a reverbed or pitched clip only for playback.

blender -b file.blend --python bake_lipsync.py -- \
  --mesh Mesh0 --armature FaceRig --audio dry.wav --out baked.blend
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
import os
import time
import addon_utils
import bpy

from cli import parse
from viseme_names import CHARLEY_ADDON_MODULE, CHARLEY_OVR_TO_KEY


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mesh", required=True)
    ap.add_argument("--armature", default="")
    ap.add_argument("--jaw", default="Jaw")
    ap.add_argument("--audio", required=True, help="Dry (unprocessed) voice file")
    ap.add_argument("--out", required=True)
    ap.add_argument("--lang", default="en-us")
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--addon", default=CHARLEY_ADDON_MODULE)
    args = parse(ap)

    if not os.path.isfile(args.audio):
        raise SystemExit(f"audio not found: {args.audio}")

    enabled = addon_utils.check(args.addon)
    print("ADDON", args.addon, "enabled", enabled)
    if not enabled[1]:
        addon_utils.enable(args.addon, default_set=True)

    from bl_ext.user_default.iocgpoly_lip_sync.Core.LIPSYNC2D_VoskHelper import LIPSYNC2D_VoskHelper as VH

    try:
        VH.cache_online_langs_list()
        print("LANGS cached")
    except Exception as e:
        print("LANGS list error", e)
    prefs = bpy.context.preferences.addons[args.addon].preferences
    prefs.current_lang = args.lang
    t0 = time.time()
    while VH.worker_proc and VH.worker_proc.poll() is None and time.time() - t0 < 600:
        time.sleep(2)
    print("MODEL ready after", round(time.time() - t0, 1), "s")

    mesh = bpy.data.objects[args.mesh]
    if args.armature and args.jaw:
        rig = bpy.data.objects[args.armature]
        if args.jaw in rig.pose.bones:
            pb = rig.pose.bones[args.jaw]
            if pb.rotation_mode == "QUATERNION":
                pb.rotation_mode = "XYZ"
            pb.rotation_euler.x = 0.0
            print("JAW set to 0 (opening comes from shape keys)")

    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    mesh.hide_set(False)
    mesh.select_set(True)
    bpy.context.view_layer.objects.active = mesh

    sc = bpy.context.scene
    if not sc.sequence_editor:
        sc.sequence_editor_create()
    strip = sc.sequence_editor.strips.new_sound("voice", args.audio, channel=1, frame_start=1)
    sc.render.fps = args.fps
    sc.frame_start = 1
    sc.frame_end = int(strip.frame_final_end)
    print("SOUND frames", strip.frame_final_start, strip.frame_final_end)

    with bpy.context.temp_override(active_object=mesh, object=mesh, selected_objects=[mesh]):
        print("SETPROPS", bpy.ops.object.set_lipsync_custom_properties())
    props = mesh.lipsync2d_props
    props.lip_sync_2d_lips_type = "SHAPEKEYS"
    with bpy.context.temp_override(active_object=mesh, object=mesh):
        for vis, key in CHARLEY_OVR_TO_KEY.items():
            setattr(props, f"lip_sync_2d_viseme_shape_keys_{vis}", key)
        print("MAP", {v: getattr(props, f"lip_sync_2d_viseme_shape_keys_{v}") for v in CHARLEY_OVR_TO_KEY})
        t0 = time.time()
        try:
            r = bpy.ops.sound.cgp_analyze_audio()
            print("ANALYZE", r, round(time.time() - t0, 1), "s")
        except Exception:
            import traceback
            traceback.print_exc()
            raise SystemExit("analyze failed")

    ad = mesh.data.shape_keys.animation_data if mesh.data.shape_keys else None
    act = ad.action if ad else None
    print("ACTION", act.name if act else None)
    if act:
        n = 0
        names = set()
        for layer in act.layers:
            for st in layer.strips:
                for cb in st.channelbags:
                    for fc in cb.fcurves:
                        n += len(fc.keyframe_points)
                        names.add(fc.data_path)
        print("KEYFRAMES", n, sorted(names))
    bpy.ops.wm.save_as_mainfile(filepath=args.out, compress=True)
    print("SAVED", args.out)


if __name__ == "__main__":
    main()
