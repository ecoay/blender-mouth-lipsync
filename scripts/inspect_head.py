"""Intake report for a character head .blend.

blender -b file.blend --python inspect_head.py -- --mesh Mesh0 --armature FaceRig --jaw Jaw --head Head
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import argparse
import bmesh
import bpy

from cli import parse


def object_mode(ob):
    if ob and ob.mode != "OBJECT":
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.mode_set(mode="OBJECT")


def islands(bm):
    seen = set()
    sizes = []
    bm.verts.ensure_lookup_table()
    for v in bm.verts:
        if v.index in seen:
            continue
        stack = [v]
        seen.add(v.index)
        n = 0
        while stack:
            x = stack.pop()
            n += 1
            for e in x.link_edges:
                o = e.other_vert(x)
                if o.index not in seen:
                    seen.add(o.index)
                    stack.append(o)
        sizes.append(n)
    sizes.sort(reverse=True)
    return sizes


def mesh_report(ob):
    me = ob.data
    object_mode(ob)
    print(
        f"MESH {ob.name} verts {len(me.vertices)} edges {len(me.edges)} faces {len(me.polygons)} "
        f"uv {[u.name for u in me.uv_layers]} vgroups {len(ob.vertex_groups)} "
        f"{[g.name for g in ob.vertex_groups][:40]}"
    )
    print(f"  dims {tuple(round(x, 4) for x in ob.dimensions)} mats {[s.name for s in me.materials]}")
    print(
        f"  loc {tuple(round(x, 4) for x in ob.location)} "
        f"scale {tuple(round(x, 4) for x in ob.scale)} "
        f"rot_mode {ob.rotation_mode} "
        f"rot {tuple(round(x, 4) for x in (ob.rotation_euler if ob.rotation_mode != 'QUATERNION' else ob.rotation_quaternion))}"
    )
    ident_scale = all(abs(s - 1.0) < 1e-5 for s in ob.scale)
    if ob.rotation_mode == "QUATERNION":
        ident_rot = abs(ob.rotation_quaternion.w - 1) < 1e-5 and all(abs(c) < 1e-5 for c in ob.rotation_quaternion.xyz)
    else:
        ident_rot = all(abs(c) < 1e-5 for c in ob.rotation_euler)
    if not ident_scale or not ident_rot:
        print("  WARN non-identity rotation/scale — apply before Charley3D (skill section 7)")
    if ob.parent:
        print(f"  parent {ob.parent.name} type {ob.parent_type} bone {ob.parent_bone or '-'}")
    for mod in ob.modifiers:
        extra = ""
        if getattr(mod, "object", None):
            extra += f" object={mod.object.name}"
        if hasattr(mod, "show_in_editmode"):
            extra += f" edit={mod.show_in_editmode} cage={getattr(mod, 'show_on_cage', None)}"
        print(f"  MOD {mod.name} {mod.type} viewport={mod.show_viewport} render={mod.show_render}{extra}")
    keys = [k.name for k in me.shape_keys.key_blocks] if me.shape_keys else []
    print(f"  shape keys ({len(keys)}) {keys}")
    bm = bmesh.new()
    bm.from_mesh(me)
    bnd = sum(1 for e in bm.edges if e.is_boundary)
    wire = sum(1 for e in bm.edges if e.is_wire)
    loose = sum(1 for v in bm.verts if not v.link_edges)
    nm = sum(1 for e in bm.edges if not e.is_manifold)
    degen = sum(1 for f in bm.faces if f.calc_area() < 1e-12)
    isl = islands(bm)
    print(
        f"  boundary {bnd} wire {wire} loosev {loose} nonmanifold {nm} degenerate {degen} "
        f"islands {len(isl)} largest {isl[:12]}"
    )
    if wire:
        print("  WARN wire edges present — a knife/rip may not have cut faces")
    bm.free()


def armature_report(ob, jaw_name, head_name):
    print(f"ARM {ob.name} scale {tuple(round(x, 4) for x in ob.scale)} rot_mode {ob.rotation_mode}")
    ident_scale = all(abs(s - 1.0) < 1e-5 for s in ob.scale)
    if not ident_scale:
        print("  WARN armature scale is not 1,1,1")
    for b in ob.data.bones:
        par = b.parent.name if b.parent else None
        print(
            f"  BONE {b.name} parent={par} deform={b.use_deform} "
            f"head={tuple(round(c, 4) for c in b.head_local)} tail={tuple(round(c, 4) for c in b.tail_local)}"
        )
    if ob.pose:
        for p in ob.pose.bones:
            loc = tuple(round(x, 4) for x in p.location)
            if p.rotation_mode == "QUATERNION":
                rot = tuple(round(x, 4) for x in p.rotation_quaternion)
            else:
                rot = tuple(round(x, 4) for x in p.rotation_euler)
            moved = any(abs(x) > 1e-5 for x in loc) or (
                (p.rotation_mode == "QUATERNION" and (abs(p.rotation_quaternion.w - 1) > 1e-5 or any(abs(c) > 1e-5 for c in p.rotation_quaternion.xyz)))
                or (p.rotation_mode != "QUATERNION" and any(abs(c) > 1e-5 for c in p.rotation_euler))
            )
            if moved or p.name in {jaw_name, head_name}:
                print(f"  POSE {p.name} loc={loc} rot={rot} mode={p.rotation_mode}")
    ad = ob.animation_data
    print(f"  anim action={ad.action if ad else None}")
    if jaw_name in ob.data.bones:
        j = ob.data.bones[jaw_name]
        print(f"  JAW PIVOT (bone head, armature local) {tuple(round(c, 4) for c in j.head_local)}")
        print("  (this is the hinge — it should sit near the anatomical jaw joint, in front of the ear)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mesh", default="", help="Head mesh object name (optional; all meshes are listed)")
    ap.add_argument("--armature", default="")
    ap.add_argument("--jaw", default="Jaw")
    ap.add_argument("--head", default="Head")
    args = parse(ap)

    print("FILE", bpy.data.filepath, "objects", len(bpy.data.objects))
    for o in bpy.data.objects:
        par = o.parent.name if o.parent else None
        print(
            f"OBJ {o.name} type={o.type} parent={par} hide_vp={o.hide_viewport} hide_render={o.hide_render} "
            f"loc={tuple(round(x, 3) for x in o.location)} scale={tuple(round(x, 3) for x in o.scale)}"
        )

    meshes = [args.mesh] if args.mesh else [o.name for o in bpy.data.objects if o.type == "MESH"]
    for name in meshes:
        if name not in bpy.data.objects:
            print("MISSING mesh", name)
            continue
        mesh_report(bpy.data.objects[name])

    arm_name = args.armature
    if not arm_name:
        arms = [o.name for o in bpy.data.objects if o.type == "ARMATURE"]
        arm_name = arms[0] if len(arms) == 1 else ""
        if not arm_name:
            print("ARM (none or ambiguous)", arms)
    if arm_name:
        if arm_name not in bpy.data.objects:
            print("MISSING armature", arm_name)
        else:
            armature_report(bpy.data.objects[arm_name], args.jaw, args.head)

    for im in bpy.data.images:
        print(f"IMG {im.name} size={im.size[:]} packed={bool(im.packed_file)} path={im.filepath}")
    sc = bpy.context.scene
    print("SCENE engine", sc.render.engine, "camera", sc.camera.name if sc.camera else None, "fps", sc.render.fps)


if __name__ == "__main__":
    main()
