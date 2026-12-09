"""Blender: assemble the robot from a recording at its first sample, welded and with one material per look.

    blender -b --factory-startup -P assemble.py -- <recording.json> <meshes folder> <out .blend>

The recording is Scripts/record_transforms.py's ("ramms-transform-recording/1"); the meshes folder holds each
recorded mesh as <name>.glb (ue/export_meshes.py). Every part becomes an object (sharing its mesh data with the
other instances), placed so the robot stands at the origin on the ground, facing +X. Each object keeps its index in
the recording ("index") and its simulated body ("body").

Blender axes from Unreal's: (x, -y, z) / 100, a mirror; a rotation (x, y, z, w) becomes (w, -x, y, -z).
"""
import json
import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

REC, MESHES, OUT = sys.argv[sys.argv.index("--") + 1:][:3]
rec = json.load(open(REC, encoding="utf-8"))
# Engine meshes are the simulator's hidden collision previews, never the robot's own.
keep = [i for i, c in enumerate(rec["components"]) if c["mesh"] and not c["mesh"].startswith("/Engine/")]
comps = [rec["components"][i] for i in keep]
first = [rec["samples"][0][2][i] for i in keep]


def conv(xf):
    x, y, z, qx, qy, qz, qw, sx, sy, sz = xf
    return (Matrix.Translation(Vector((x, -y, z)) / 100.0) @ Quaternion((qw, -qx, qy, -qz)).to_matrix().to_4x4()
            @ Matrix.Diagonal((sx, sy, sz, 1.0)))


def lin(c):
    return c ** 2.2


bpy.ops.wm.read_factory_settings(use_empty=True)
palette = {}


def material(name, rgba, metal=0.0, rough=0.6):
    if name not in palette:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = rgba
        b.inputs["Metallic"].default_value = metal
        b.inputs["Roughness"].default_value = rough
        palette[name] = m
    return palette[name]


# The base's colours, by material name, from its own skeletal mesh (export_meshes.py adds it).
before = set(bpy.data.materials)
bpy.ops.import_scene.gltf(filepath=os.path.join(MESHES, "rammp_gen1.glb"))
for o in list(bpy.context.selected_objects):
    bpy.data.objects.remove(o, do_unlink=True)
for m in set(bpy.data.materials) - before:
    palette[m.name] = m

# The arm and gripper, as their MJCF colours them (mujoco/gen3_2f85).
GRIPPER = {"arm_2f85_driver": ("2f85_gray", 0.4627), "arm_2f85_pad": ("2f85_metal", 0.58)}


def colour(mesh):
    """The material of a simulated part, which takes its colour at runtime."""
    if "__" in mesh:   # <bone>__<material>: the base, split per bone
        suffix = mesh.split("__")[-1]
        for k in (suffix, "ca" + suffix if suffix.startswith("ster_") else suffix):
            if k in palette:
                return palette[k]
        return palette.get("chassis_metal")
    if mesh.startswith("omni_"):
        return palette.get("caster_rubber") or palette.get("rubber")
    if mesh.startswith("arm_2f85"):
        n, c = GRIPPER.get(mesh, ("2f85_black", 0.149))
        return material(n, (lin(c), lin(c), lin(c), 1.0), 0.3, 0.5)
    if mesh.startswith("arm_"):
        return material("gen3_link", (lin(0.753), lin(0.753), lin(0.753), 1.0), 0.2, 0.45)
    return None


src = {}
for c in comps:
    name = c["mesh"].split(".")[-1]
    if name in src:
        continue
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(MESHES, name + ".glb"))
    new = list(set(bpy.data.objects) - before)
    meshes = [o for o in new if o.type == "MESH"]
    for o in meshes:
        o.data.transform(o.matrix_world)
    if len(meshes) > 1:
        bpy.ops.object.select_all(action="DESELECT")
        for o in meshes:
            o.select_set(True)
        bpy.context.view_layer.objects.active = meshes[0]
        bpy.ops.object.join()
    me = meshes[0].data
    for o in list(bpy.data.objects):
        if o.data is me or o in new:
            bpy.data.objects.remove(o, do_unlink=True)
    if c["mesh"].startswith("/Game/MuJoCoImports/"):
        m = colour(name)
        if m:
            me.materials.clear()
            me.materials.append(m)
    me.name = name
    src[name] = me

# Weld: glTF splits vertices at every hard edge, which also stops the decimation collapsing them.
for me in src.values():
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.00005)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = False

# Sensors are dark boxes at game detail: one material.
dark = material("sensor_dark", (0.02, 0.02, 0.02, 1.0), 0.0, 0.5)
for name, me in src.items():
    if name.startswith("SM_"):
        me.materials.clear()
        me.materials.append(dark)
        for p in me.polygons:
            p.material_index = 0


# One material per look (colour to 0.05, metallic to 0.5, roughness to 0.25), named M_Gen1_<first name>.
def look(m):
    b = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if m.use_nodes else None
    if b is None:
        return ("none",)
    c = b.inputs["Base Color"].default_value
    return tuple(round(v * 20) / 20 for v in c[:3]) + (round(b.inputs["Metallic"].default_value * 2) / 2,
                                                       round(b.inputs["Roughness"].default_value * 4) / 4)


used = sorted({s for me in src.values() for s in me.materials if s}, key=lambda m: m.name)
canon = {}
for m in used:
    canon.setdefault(look(m), m)
for me in src.values():
    slots = [canon[look(s)] if s else None for s in me.materials]
    uniq = []
    for s in slots:
        if s not in uniq:
            uniq.append(s)
    idx = [uniq.index(s) for s in slots]
    for p in me.polygons:
        p.material_index = idx[p.material_index] if idx else 0
    me.materials.clear()
    for s in uniq:
        me.materials.append(s)
for m in canon.values():
    m.name = "M_Gen1_" + m.name.split(".")[0]

# Place every part at the first sample; the robot's origin is on the ground under the chassis, facing +X.
chassis = next(i for i, c in enumerate(comps) if c["mesh"].split(".")[-1] == "frame__chassis_metal")
W0 = conv(first[chassis])
fwd = W0.to_3x3() @ Vector((1, 0, 0))
G = (Matrix.Translation(W0.translation) @ Matrix.Rotation(math.atan2(fwd.y, fwd.x), 4, "Z")).inverted()
coll = bpy.data.collections.new("parts")
bpy.context.scene.collection.children.link(coll)
objs = []
for i, c in enumerate(comps):
    o = bpy.data.objects.new("%03d_%s" % (i, c["mesh"].split(".")[-1]), src[c["mesh"].split(".")[-1]])
    coll.objects.link(o)
    o.matrix_world = G @ conv(first[i])
    o["index"] = keep[i]   # its column in the recording's samples
    o["body"] = c["grandparent"] or ""
    objs.append(o)
bpy.context.view_layer.update()
zmin = min((o.matrix_world @ v.co).z for o in objs for v in o.data.vertices)
G = Matrix.Translation((0, 0, -zmin)) @ G
for i, o in enumerate(objs):
    o.matrix_world = G @ conv(first[i])
bpy.context.scene["uefn_G"] = [v for row in G for v in row]
bpy.context.scene["uefn_recording"] = REC
print("UEFN assembled %d parts from %d meshes, %d materials" % (len(objs), len(src), len(canon)))
bpy.ops.wm.save_as_mainfile(filepath=OUT)
