"""Blender: build the UEFN files from assemble.py's .blend.

    blender -b <assembled.blend> -P build.py -- <out folder> [--curb-cm 15.2] [--up T0 T1] [--down T0 T1]

Writes, in centimetres and Unreal's axes (the scene's unit scale is 0.01, so Unreal imports it at 1:1):
  Kit_<LOD>_Body.fbx, Kit_<LOD>_<wheel>.fbx   static meshes: the body (rigid), and each wheel pivoted at its centre
  SK_<LOD>_RAMMP_Gen1.fbx                     skeletal mesh: one bone per moving body, rigidly skinned
  A_RAMMP_Gen1_CurbUp.fbx, ..._CurbDown.fbx   the crossings as animations of that skeleton, from rest
  curb_keyframes.json                         the crossings at 10 Hz for the kit: the body, and each wheel in it
  rammp_gen1_uefn.json                        sizes, pivots, clip lengths and where each clip ends
for LOD Game (about 25k triangles), Hi (about 100k) and Full (every part as modelled, for Nanite). The clips are found from the chassis's height: the climb
from setting off to reaching the curb's height, the descent from there back to the start's; --up / --down give
them by hand (seconds of the recording's clock).
"""
import bisect
import json
import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

argv = sys.argv[sys.argv.index("--") + 1:]
OUT = argv[0]
os.makedirs(OUT, exist_ok=True)


def opt(name, n, default):
    if name in argv:
        i = argv.index(name)
        return [float(v) for v in argv[i + 1:i + 1 + n]]
    return default


CURB_CM = opt("--curb-cm", 1, [15.2])[0]
FPS = 30
# Triangle budgets; Full keeps every part as modelled (for Nanite in UEFN) but the sensors, whose CAD is far too
# dense for what they show.
LODS = {"Game": 17500, "Hi": 100000, "Full": None}
SENSOR_TRIS = {"Game": 150, "Hi": 1500, "Full": 3000}
WHEELS = ["drive_wheel_l", "drive_wheel_r", "front_omni_l", "front_omni_r", "rear_omni_l", "rear_omni_r"]

sc = bpy.context.scene
rec = json.load(open(sc["uefn_recording"], encoding="utf-8"))
samples = rec["samples"]
times = [r[0] if r[0] >= 0 else r[1] for r in samples]
G = Matrix.Scale(100.0, 4) @ Matrix([list(sc["uefn_G"])[i:i + 4] for i in range(0, 16, 4)])
sc.unit_settings.system = "METRIC"
sc.unit_settings.scale_length = 0.01


def conv(xf):
    x, y, z, qx, qy, qz, qw, sx, sy, sz = xf
    return (Matrix.Translation(Vector((x, -y, z)) / 100.0) @ Quaternion((qw, -qx, qy, -qz)).to_matrix().to_4x4()
            @ Matrix.Diagonal((sx, sy, sz, 1.0)))


def group_of(body):
    """The bone a body's parts go on: the chassis carries the seat and the stowed arm; each wheel its rollers."""
    if not body or body == "chassis" or body.startswith("arm_"):
        return "chassis"
    for w in WHEELS:
        if body == w or body.startswith(w + "_roller"):
            return w
    return body


parts = {o["index"]: o for o in bpy.data.objects if "index" in o}
groups = {}
for i, o in parts.items():
    groups.setdefault(group_of(o["body"]), []).append(i)
# each group moves as its own body's first part (the chassis: its frame)
rep = {g: sorted(ix, key=lambda i: (parts[i]["body"] != g, "frame__chassis_metal" not in parts[i].data.name, i))[0]
       for g, ix in groups.items()}
W0inv = {g: conv(samples[0][2][rep[g]]).inverted() for g in groups}


def sample_at(t):
    j = bisect.bisect_left(times, t)
    return samples[min(range(max(0, j - 1), min(len(times), j + 1)), key=lambda k: abs(times[k] - t))]


def motion(g, row):
    """Group g's motion since the first sample, in the robot's frame at the start (cm)."""
    return G @ conv(row[2][rep[g]]) @ W0inv[g] @ G.inverted()


def find_clips():
    up, down = opt("--up", 2, None), opt("--down", 2, None)
    if up and down:   # both given by hand: nothing to find
        return {"CurbUp": tuple(up), "CurbDown": tuple(down)}
    rise = [(t, motion("chassis", r).translation) for t, r in zip(times, samples)]
    t_move = next((t for t, p in rise if math.hypot(p.x, p.y) > 1.0), times[0])
    t_up = next((t for t, p in rise if t > t_move and abs(p.z - CURB_CM) < 0.6), None)
    if t_up is None:
        raise SystemExit("UEFN: the chassis never reached the curb's height (--curb-cm %.1f); give --up/--down" % CURB_CM)
    t_up += 0.3
    t_down = next((t for t, p in rise if t > t_up + 2.0 and abs(p.z) < 0.6), times[-1] - 0.3) + 0.3
    return {"CurbUp": tuple(up or [max(times[0], t_move - 0.3), t_up]),
            "CurbDown": tuple(down or [t_up, min(t_down, times[-1])])}


CLIPS = find_clips()
print("UEFN clips", CLIPS)

def ntris(me):
    me.calc_loop_triangles(); return len(me.loop_triangles)
def drop_small_islands(me, size):
    bm = bmesh.new(); bm.from_mesh(me); bm.verts.ensure_lookup_table()
    seen = set(); kill = []
    for v in bm.verts:
        if v in seen: continue
        isl = []; stack = [v]; seen.add(v)
        while stack:
            a = stack.pop(); isl.append(a)
            for e in a.link_edges:
                b = e.other_vert(a)
                if b not in seen: seen.add(b); stack.append(b)
        lo = Vector((min(x.co.x for x in isl), min(x.co.y for x in isl), min(x.co.z for x in isl)))
        hi = Vector((max(x.co.x for x in isl), max(x.co.y for x in isl), max(x.co.z for x in isl)))
        if (hi - lo).length < size: kill.extend(isl)
    if kill and len(kill) < len(bm.verts): bmesh.ops.delete(bm, geom=kill, context="VERTS")
    bm.to_mesh(me); bm.free()
def hull(me):
    bm = bmesh.new()
    for v in me.vertices: bm.verts.new(v.co)
    res = bmesh.ops.convex_hull(bm, input=list(bm.verts))
    dead = list({g for g in res["geom_interior"] + res["geom_unused"] if isinstance(g, bmesh.types.BMVert)})
    if dead: bmesh.ops.delete(bm, geom=dead, context="VERTS")
    keep = me.materials[0] if len(me.materials) else None
    bm.to_mesh(me); bm.free()
    me.materials.clear()
    if keep: me.materials.append(keep)
def decimated_copy(me, target, lod="Game", sensor=False):
    m2 = me.copy()
    if sensor and lod == "Game":
        hull(m2)
    elif ntris(m2) > target: drop_small_islands(m2, 0.02 if lod == "Game" else 0.008)   # metres: the parts' own units
    for _ in range(4):
        polys = ntris(m2)
        if polys <= target * 1.15: break
        tmp = bpy.data.objects.new("tmp", m2); bpy.context.scene.collection.objects.link(tmp)
        mod = tmp.modifiers.new("d", "DECIMATE"); mod.ratio = max(target / polys, 0.002); mod.use_collapse_triangulate = True
        bpy.context.view_layer.objects.active = tmp; bpy.ops.object.modifier_apply(modifier="d")
        bpy.data.objects.remove(tmp, do_unlink=True)
    return m2

def build_lod(lod):
    budget = LODS[lod]
    uniq = {}
    for k, o in parts.items(): uniq.setdefault(o.data.name, [o.data, 0]); uniq[o.data.name][1] += 1
    sensors = {n for n in uniq if n.startswith("SM_")}
    rest = sum(ntris(me) * c for n, (me, c) in uniq.items() if n not in sensors)
    r = 1.0 if budget is None else (budget - sum(SENSOR_TRIS[lod] * c for n, (me, c) in uniq.items() if n in sensors)) / rest
    dec = {n: decimated_copy(me, SENSOR_TRIS[lod] if n in sensors else (12 if n.startswith('omni_') and lod == 'Game' else max(12, int(ntris(me) * r))), lod, n in sensors) for n, (me, c) in uniq.items()}
    objs = {}
    for g, ks in groups.items():
        bm = bmesh.new(); mats = []
        for k in ks:
            o = parts[k]; m = dec[o.data.name]; tmp = m.copy(); tmp.transform(Matrix.Scale(100.0, 4) @ o.matrix_world)
            remap = []
            for s in m.materials:
                if s not in mats: mats.append(s)
                remap.append(mats.index(s))
            for p in tmp.polygons: p.material_index = remap[p.material_index] if remap else 0
            bm.from_mesh(tmp); bpy.data.meshes.remove(tmp)
        me = bpy.data.meshes.new("%s_%s" % (g, lod)); bm.to_mesh(me); bm.free()
        for s in mats: me.materials.append(s)
        ob = bpy.data.objects.new(g, me); objs[g] = ob
    total = sum(ntris(o.data) for o in objs.values())
    print("UEFN %s: %d triangles" % (lod, total))
    return objs

def export_fbx(path, objs, anim=False):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs: o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.export_scene.fbx(filepath=path, use_selection=True, object_types={"ARMATURE", "MESH"}, add_leaf_bones=False,
        apply_unit_scale=True, apply_scale_options="FBX_SCALE_NONE", mesh_smooth_type="FACE", use_armature_deform_only=False,
        bake_anim=anim, bake_anim_use_all_actions=False, bake_anim_use_nla_strips=False, bake_anim_force_startend_keying=True,
        bake_anim_simplify_factor=0.0, armature_nodetype="NULL", primary_bone_axis="Y", secondary_bone_axis="X")

# Each group's centre (its bone's head; for a wheel its pivot) and size, from the full-detail parts: the same for
# every LOD, so one skeleton and one set of clips and keyframes fit them all.
CENTRES, PIVOTS = {}, {}
for g in groups:
    pts = [Matrix.Scale(100.0, 4) @ parts[i].matrix_world @ v.co for i in groups[g] for v in parts[i].data.vertices]
    lo = Vector([min(p[k] for p in pts) for k in range(3)])
    hi = Vector([max(p[k] for p in pts) for k in range(3)])
    CENTRES[g] = (lo + hi) / 2
    if g in WHEELS:
        PIVOTS[g] = (CENTRES[g], max(hi.x - lo.x, hi.z - lo.z) / 2)
summary = {"units": "cm, Unreal axes (X forward, Y right, Z up)", "origin": "ground under the chassis at the start pose, facing +X", "clips": {}, "lods": {}}
for lod in LODS:
    objs = build_lod(lod)
    coll = bpy.data.collections.new(lod); bpy.context.scene.collection.children.link(coll)
    for o in objs.values(): coll.objects.link(o)
    # ---- rigid kit: Body (everything but the six wheels, at rest) + wheels pivoted at their centres
    body_parts = [o for g, o in objs.items() if g not in WHEELS]
    bm = bmesh.new(); mats = []
    for o in body_parts:
        remap = []
        for s in o.data.materials:
            if s not in mats: mats.append(s)
            remap.append(mats.index(s))
        tmp = o.data.copy()
        for p in tmp.polygons: p.material_index = remap[p.material_index]
        bm.from_mesh(tmp); bpy.data.meshes.remove(tmp)
    bme = bpy.data.meshes.new("RAMMP_Gen1_Body_" + lod); bm.to_mesh(bme); bm.free()
    for s in mats: bme.materials.append(s)
    body = bpy.data.objects.new("RAMMP_Gen1_Body", bme); coll.objects.link(body)
    kit = {"Body": {"pivot_cm": [0, 0, 0]}}
    export_fbx(os.path.join(OUT, "Kit_%s_Body.fbx" % lod), [body])
    for w in WHEELS:
        o = objs[w]; c, radius = PIVOTS[w]
        wm = o.data.copy(); wm.transform(Matrix.Translation(-c))
        wo = bpy.data.objects.new("RAMMP_Gen1_" + w, wm); coll.objects.link(wo)
        export_fbx(os.path.join(OUT, "Kit_%s_%s.fbx" % (lod, w)), [wo])
        kit[w] = {"pivot_cm": [round(c.x, 2), round(-c.y, 2), round(c.z, 2)], "radius_cm": round(radius, 2)}
    summary["kit"] = kit
    # ---- skeletal: one bone per group, rigid weights, under a static root
    arm = bpy.data.armatures.new("Armature"); ao = bpy.data.objects.new("Armature", arm); coll.objects.link(ao)
    bpy.context.view_layer.objects.active = ao; bpy.ops.object.mode_set(mode="EDIT")
    rb = arm.edit_bones.new("root"); rb.head = (0, 0, 0); rb.tail = (0, 10, 0)
    for g, o in objs.items():
        c = CENTRES[g]
        eb = arm.edit_bones.new(g); eb.head = c; eb.tail = c + Vector((0, 10, 0)); eb.parent = rb
    bpy.ops.object.mode_set(mode="OBJECT")
    bm = bmesh.new(); mats = []; spans = []
    for g, o in objs.items():
        remap = []
        for s in o.data.materials:
            if s not in mats: mats.append(s)
            remap.append(mats.index(s))
        tmp = o.data.copy()
        for p in tmp.polygons: p.material_index = remap[p.material_index]
        n0 = len(bm.verts); bm.from_mesh(tmp); spans.append((g, n0, len(bm.verts))); bpy.data.meshes.remove(tmp)
    sme = bpy.data.meshes.new("RAMMP_Gen1_" + lod); bm.to_mesh(sme); bm.free()
    for s in mats: sme.materials.append(s)
    so = bpy.data.objects.new("RAMMP_Gen1", sme); coll.objects.link(so); so.parent = ao
    for g, a, b in spans: so.vertex_groups.new(name=g).add(list(range(a, b)), 1.0, "REPLACE")
    so.modifiers.new("Armature", "ARMATURE").object = ao
    export_fbx(os.path.join(OUT, "SK_%s_RAMMP_Gen1.fbx" % lod), [ao, so])
    summary["lods"][lod] = {"tris": ntris(sme), "verts": len(sme.vertices), "materials": len(mats)}
    if lod != "Game": continue
    # ---- clips (only once; the skeleton is the same in every LOD)
    B = {pb.name: pb.bone.matrix_local.copy() for pb in ao.pose.bones}
    for pb in ao.pose.bones: pb.rotation_mode = "QUATERNION"
    keyframes = {}
    for clip, (t0, t1) in CLIPS.items():
        act = bpy.data.actions.new(clip); act.use_fake_user = True; ao.animation_data_create(); ao.animation_data.action = act
        C0inv = motion("chassis", sample_at(t0)).inverted()
        n = int(round((t1 - t0) * FPS)); prevq = {}
        kf = {g: [] for g in ["chassis"] + WHEELS}
        for i in range(n + 1):
            f = sample_at(t0 + i / FPS)
            for g in objs:
                P = C0inv @ motion(g, f)
                basis = B[g].inverted() @ P @ B[g]
                loc, q, _ = basis.decompose()
                if g in prevq and prevq[g].dot(q) < 0: q.negate()
                prevq[g] = q.copy()
                pb = ao.pose.bones[g]; pb.location = loc; pb.rotation_quaternion = q
                pb.keyframe_insert("location", frame=i); pb.keyframe_insert("rotation_quaternion", frame=i)
            if i % 3 == 0:   # 10 Hz keyframes for the rigid kit: chassis in the start frame, wheels in the chassis frame
                Pc = C0inv @ motion("chassis", f)
                for g in kf:
                    M = Pc if g == "chassis" else Pc.inverted() @ (C0inv @ motion(g, f))
                    if g != "chassis":
                        piv = PIVOTS[g][0].copy()
                        M = M @ Matrix.Translation(piv)   # where the wheel's pivot goes
                        loc = M.translation; q = M.to_quaternion()
                    else:
                        loc, q, _ = M.decompose()
                    kf[g].append({"t": round(i / FPS, 3), "loc_cm": [round(loc.x, 2), round(-loc.y, 2), round(loc.z, 2)],
                                  "quat_xyzw": [round(-q.x, 5), round(q.y, 5), round(-q.z, 5), round(q.w, 5)]})
        act.frame_range = (0, n)
        bpy.context.scene.frame_start, bpy.context.scene.frame_end = 0, n; bpy.context.scene.render.fps = FPS
        export_fbx(os.path.join(OUT, "A_RAMMP_Gen1_%s.fbx" % clip), [ao, so], anim=True)
        end = C0inv @ motion("chassis", sample_at(t1))
        summary["clips"][clip] = {"seconds": round(n / FPS, 2), "frames": n + 1, "fps": FPS,
                                  "end_offset_cm": [round(end.translation.x, 2), round(-end.translation.y, 2), round(end.translation.z, 2)],
                                  "end_yaw_deg": round(-math.degrees(end.to_euler().z), 2)}
        keyframes[clip] = kf
    json.dump(keyframes, open(os.path.join(OUT, "curb_keyframes.json"), "w"))
    ao.animation_data.action = None
summary["recording"] = {"map": rec.get("map"), "actor_class": rec.get("actor_class"), "curb_cm": CURB_CM,
                        "clips_s": {k: [round(v, 3) for v in t] for k, t in CLIPS.items()}}
json.dump(summary, open(os.path.join(OUT, "rammp_gen1_uefn.json"), "w"), indent=1)
print("UEFN built", json.dumps(summary["lods"]), json.dumps(summary["clips"]))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "built.blend"))
