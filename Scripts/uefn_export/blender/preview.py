"""Blender: preview images of build.py's results, to check them by eye.

    blender -b <out>/built.blend -P preview.py -- <out folder>

Run it after the verse step, which adds where each clip meets the curb. Writes <out>/preview_<LOD>.png (the skeletal mesh at rest, front three-quarter) and <out>/preview_<clip>.png
(six moments of each crossing from the side, against a box the curb's height).
"""
import json
import os
import sys

import bpy
from mathutils import Vector

OUT = sys.argv[sys.argv.index("--") + 1]
info = json.load(open(os.path.join(OUT, "rammp_gen1_uefn.json")))
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"
sc.display.shading.color_type = "MATERIAL"
sc.display.shading.light = "STUDIO"
sc.render.film_transparent = False
sc.world = sc.world or bpy.data.worlds.new("w")
sc.world.color = (0.8, 0.82, 0.85)


def show_only(coll_name):
    for c in bpy.data.collections:
        c.hide_render = c.name != coll_name
    for o in bpy.data.collections[coll_name].objects:
        o.hide_render = o.name.split(".")[0] not in ("RAMMP_Gen1", "Armature")


def camera(loc, look, ortho=None):
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    cam.location = loc
    cam.rotation_euler = (Vector(look) - cam.location).to_track_quat("-Z", "Y").to_euler()
    if ortho:
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = ortho
    sc.camera = cam
    return cam


def sheet(files, path, cols=3):
    imgs = [bpy.data.images.load(f) for f in files]
    w, h = imgs[0].size
    rows = (len(imgs) + cols - 1) // cols
    px = [1.0] * (w * cols * h * rows * 4)
    for i, im in enumerate(imgs):
        src = list(im.pixels)
        cx, cy = i % cols, rows - 1 - i // cols
        for y in range(h):
            o = ((cy * h + y) * w * cols + cx * w) * 4
            px[o:o + w * 4] = src[y * w * 4:(y + 1) * w * 4]
    out = bpy.data.images.new("sheet", w * cols, h * rows)
    out.pixels = px
    out.filepath_raw = path
    out.file_format = "PNG"
    out.save()
    for f in files:
        os.remove(f)


for lod in ("Game", "Hi", "Full"):
    show_only(lod)
    arm = next(o for o in bpy.data.collections[lod].objects if o.type == "ARMATURE")
    if arm.animation_data:
        arm.animation_data.action = None
    sc.render.resolution_x, sc.render.resolution_y = 900, 900
    camera((230, 200, 130), (-25, 0, 55))
    sc.render.filepath = os.path.join(OUT, "preview_%s.png" % lod)
    bpy.ops.render.render(write_still=True)

show_only("Game")
arm = next(o for o in bpy.data.collections["Game"].objects if o.type == "ARMATURE")
curb = info["recording"]["curb_cm"]
for clip in ("CurbUp", "CurbDown"):
    if clip not in bpy.data.actions:
        continue
    arm.animation_data.action = bpy.data.actions[clip]
    up = clip == "CurbUp"
    face = info.get("face_distance_cm", {}).get(clip)   # written by the verse step
    box = None
    if face is None:
        print("UEFN preview: no face_distance_cm for %s (run the verse step first); drawing no curb" % clip)
    else:
        # the sidewalk: ahead of the face on a climb, from the road; behind it on a descent, at the start's height
        bpy.ops.mesh.primitive_cube_add(size=1)
        box = bpy.context.active_object
        box.scale = (400, 200, curb)
        box.location = (face + 200, 0, curb / 2) if up else (face - 200, 0, -curb / 2)
        mat = bpy.data.materials.new("curb")
        mat.diffuse_color = (0.55, 0.55, 0.5, 1)
        box.data.materials.append(mat)
    sc.render.resolution_x, sc.render.resolution_y = 800, 450
    camera((170, -700, 70), (170, 0, 70), ortho=560)
    n = int(bpy.data.actions[clip].frame_range[1])
    files = []
    for i, f in enumerate([0, n // 5, 2 * n // 5, 3 * n // 5, 4 * n // 5, n]):
        sc.frame_set(f)
        sc.render.filepath = os.path.join(OUT, "_%s_%d.png" % (clip, i))
        bpy.ops.render.render(write_still=True)
        files.append(sc.render.filepath)
    sheet(files, os.path.join(OUT, "preview_%s.png" % clip))
    if box:
        bpy.data.objects.remove(box, do_unlink=True)
print("UEFN previews in", OUT)
