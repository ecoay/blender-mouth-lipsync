# blender-mouth-lipsync

Helper scripts for building a talking mouth on a character head in Blender and baking lip sync. They run headless against a `.blend` you already have. This repository does not bundle the lip-sync add-on (GPL); install that separately.

Supported Blender versions: **4.4 to 5.3**.

## Convention

Mesh-local space: width along X, mouth facing −Y, height along Z. A lip path is a JSON list of `[x, z]` points along the painted opening, for example:

```json
[[-0.10, 0.94], [0.0, 0.93], [0.10, 0.94]]
```

Distances in the defaults are starting values in mesh-local units; scale them to the head.

## Headless usage

```bash
blender -b file.blend --python scripts/<name>.py -- <args>
```

`cli.py` reads arguments after Blender's `--`. `compose_sheet.py` and `viseme_names.py` are plain Python (no Blender). `mouth_geom.py` is a shared helper imported by the mouth-build scripts, not run on its own.

## Lip-sync add-on

These scripts do not include the add-on. Install [ecoay/lip-sync v2.3.3](https://github.com/ecoay/lip-sync/releases/tag/v2.3.3) (Windows, Linux, macOS) from Edit > Preferences > Get Extensions > Install from Disk. That fork covers Blender 4.4–5.3. Stock Charley3D 2.3.2 fails on Blender 5 (Python 3.13). Upstream is [Charley3d/lip-sync](https://github.com/Charley3d/lip-sync); the Python 3.13 wheels are also in [PR #77](https://github.com/Charley3d/lip-sync/pull/77). On Linux, install `libpcaudio0` or eSpeak / phonemizer will fail. The en-us Vosk model downloads on the first bake.

## Scripts

### Shared

- `cli.py` — parse arguments after Blender's `--`.
- `mouth_geom.py` — lip-path loader and shared mouth-space helpers.
- `viseme_names.py` — CC4 / iClone and ARKit key names, jaw-angle table, Charley3D OVR map, Rhubarb map, and the add-on module id. `python3 scripts/viseme_names.py` prints the lists.

### Inspect, clean, cut, and shape

- `inspect_head.py` — intake report: objects, scale, modifiers, bones, shape keys, UV and topology counts.
- `clean_loose.py` — delete wire edges, loose verts, and zero-area faces.
- `weld_pairs.py` — weld only coincident duplicate verts (never a global Merge by Distance); optional region and hole fill.
- `cut_lips.py` — cut a real seam along a lip path, reweight a narrow Head/Jaw band, and open the mouth with a soft falloff.
- `lip_density.py` — two local subdivision passes around the lips, including coincident UV-island twin edges; triangulate leftover n-gons.
- `shape_lips.py` — corner weights, a normal-only relax, volume/rounding, inner roll, and pull-in.
- `mouth_bag.py` — flange rings, a short tube, and a cap from the inner lip loop, with optional teeth clearance.
- `mirror_lower_teeth.py` — replace lower-teeth crowns with a mirrored, narrowed copy of the uppers.

### Rig, keys, bake, and export

- `apply_scale_rig.py` — apply rotation and scale on an armature + mesh without moving the world pose; abort if the error is too large.
- `build_visemes.py` — lip bones and weights, CC4 / ARKit shape keys, a TeethJaw driver, and a muted talk-test NLA track.
- `bake_lipsync.py` — bake Charley3D Lip Sync shape-key animation from a dry voice take.
- `export_fbx.py` — export armature + meshes to FBX at a neutral rest (jaw 0, keys 0).
- `validate_head.py` — check NaNs, leftover loose geometry, packed textures, key names, the TeethJaw driver, and teeth poke.

### Renders

- `render_views.py` — Workbench stills of visemes or before/after views.
- `render_anim.py` — talk-test PNG sequence with the jaw at rest (shape keys drive the mouth).
- `compose_sheet.py` — contact sheet from `render_views.py` PNGs (no Blender).

## Arguments

Common flags used by the mouth-build scripts: `--mesh`, `--path` (JSON lip line), `--front-max` (default `0`, verts with local Y below this), `--head` (default `Head`), `--jaw` (default `Jaw`), `--out`.

```bash
# Intake / cleanup
blender -b file.blend --python scripts/inspect_head.py -- --mesh MESH --armature ARMATURE --jaw Jaw --head Head
blender -b file.blend --python scripts/clean_loose.py -- --meshes MESH,"Mouth upper","Mouth lower" --out cleaned.blend
blender -b file.blend --python scripts/weld_pairs.py -- --mesh MESH --threshold 2e-5 --region xmin,xmax,ymin,ymax,zmin,zmax --fill-holes --out welded.blend

# Mouth build
blender -b file.blend --python scripts/cut_lips.py -- --mesh MESH --path lip_path.json --out cut.blend --path-tol 0.0006 --path-warn 0.002 --open-amp 0.005 --upper-scale 0.2 --falloff-below 0.03 --falloff-above 0.012
blender -b file.blend --python scripts/lip_density.py -- --mesh MESH --path lip_path.json --out dense.blend
blender -b file.blend --python scripts/shape_lips.py -- --mesh MESH --path lip_path.json --out shaped.blend --lip-volume 0.0042 --half-width 0.10 --pull-scale 0.985 --pull-depth 0.009 --roll 0.004 --smooth-iters 4 --smooth-weight 0.5
blender -b file.blend --python scripts/mouth_bag.py -- --mesh MESH --path lip_path.json --out bag.blend --teeth-upper "Mouth upper" --teeth-lower "Mouth lower" --rings 0.2,0.42,0.66,1.0 --skin-offset 0.003 --teeth-clearance 0.003
blender -b file.blend --python scripts/mirror_lower_teeth.py -- --upper "Mouth upper" --lower "Mouth lower" --bite-z 0.655 --z-offset 0.0015 --narrow 0.88 --y-scale 0.9 --y-setback 0.012 --luma 0.45 --out teeth.blend

# Keys, bake, export
blender -b file.blend --python scripts/apply_scale_rig.py -- --armature ARMATURE --mesh MESH --out applied.blend --max-error 1e-4
blender -b file.blend --python scripts/build_visemes.py -- --mesh MESH --armature ARMATURE --path lip_path.json --teeth-lower "Mouth lower" --out visemes.blend --sets cc4,arkit --corner-mix 0.38
blender -b file.blend --python scripts/bake_lipsync.py -- --mesh MESH --armature ARMATURE --audio dry.wav --out baked.blend --lang en-us --fps 24
blender -b file.blend --python scripts/export_fbx.py -- --out character.fbx --armature ARMATURE --objects MESH,"Mouth upper","Mouth lower"
blender -b file.blend --python scripts/validate_head.py -- --mesh MESH --armature ARMATURE --jaw Jaw --teeth-jaw TeethJaw --teeth-upper "Mouth upper" --teeth-lower "Mouth lower"

# Renders
blender -b file.blend --python scripts/render_views.py -- --outdir ./renders --mesh MESH --keys rest,Open,Ah,B_M_P,EE,F_V,Oh,W_OO,mouthSmile --views front,34
python3 scripts/compose_sheet.py ./renders visemes.png rest,Open,Ah,B_M_P,EE,F_V,Oh,W_OO,mouthSmile front,34 4 "Visemes"
blender -b file.blend --python scripts/render_anim.py -- --outdir ./frames --mesh MESH --frame-start 1 --frame-end 80 --unmute
```

`cut_lips.py` also accepts `--region`, `--region-margin`, `--normal-max`, `--open-power`, `--tear-threshold`, `--reweight-x`, `--no-reweight`, `--no-open`, and `--dump-path-edges`. `lip_density.py` accepts `--wide-margin-x/z`, `--tight-margin-x/z`, `--twin`, `--cuts`, and `--smooth` (leave at 0). `shape_lips.py` accepts `--outline-upper` / `--outline-lower` (and their widths), `--corner-taper`, `--outline-fade`, `--outside-fade`, `--pull-depth-center`, `--pull-corner-extra`, `--weld-inner`, the `--corner-inner` / `--corner-outer` blend widths, `--no-roll`, `--no-smooth`, and `--no-reweight`. `mouth_bag.py` accepts `--flange-width`, `--flange-upper`, `--flange-lower`, `--tube-depth`, `--tube-scale`, and `--material` (default `MouthInterior`). `build_visemes.py` accepts `--teeth-jaw`, `--key-scale`, `--no-lip-bones`, `--no-nla`, and `--nla-name`. `compose_sheet.py` takes positional args: `DIR OUT.png keys,csv views,csv COLS [title]`.

Run any script with `-h` after `--` for the full flag list, for example:

```bash
blender -b --python scripts/cut_lips.py -- -h
```
