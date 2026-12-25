#!/usr/bin/env python3
"""RAMMP Gen1 made light enough to train on: the same robot with 42 degrees of freedom instead of 170.

    python mujoco/training/training_model.py SCENE.xml OUT_DIR [--arm moving|stowed] [--chair moving|parked]

SCENE.xml is any MJCF with one RAMMP Gen1 in it: rammp_gen1/rammp_gen1_powered_front_scene.xml, or a RAMMS map as
export_scene.py writes it. What changes, everywhere else it is the model it was given (names, masses, actuators):

- The omni wheels. Each is 24 or 36 free rollers in the full model, most of its degrees of freedom. Here it is one
  sphere of the wheel's radius.
  - Powered: on a ball joint, its motor's torque about the axle whichever way the ball has turned (jointinparent). It
    drives and holds along the wheel, up to what friction allows, and rolls freely sideways. Its speed is its motor's
    (actuator_velocity, as old as mj_step leaves it) or build_rammp_gen1_mjcf.wheel_speed: a ball's qvel is in its own,
    turning frame.
  - Free: on its hub as before, with no more friction than it takes to push its rollers sideways: that turns the hub, and
    drags within 15% of what they do up to walking speed. Its two rows of rollers touch the ground side by side and scrub
    when the robot turns, so it keeps that much torsional friction. (A powered one turns freely sideways and about the
    vertical: no drag, no scrub.)
- A drive wheel is two thin discs, ellipsoids, one at each edge of its tread. MuJoCo Warp gives a cylinder on a box one
  contact, which jumps from side to side; the discs get one each, where MuJoCo puts the cylinder's.
- The linkages that only follow (the elevators', the front arm's and the rear actuator's) are fixed where they are. The
  rear's working chain, with its damper, is kept.
- Drawing-only geoms are gone, and convex pieces that are boxes are boxes.
- With --arm stowed the arm is part of the seat, folded as it is for driving: 27 degrees of freedom are left.
- With --chair parked the chair is fixed where its body stands and only the arm moves: 15 degrees of freedom are left.

Compared with the full model by compare.py.
"""
import argparse
import math
import os
import shutil
import sys

import mujoco
import numpy as np

DRIVE_WHEELS = ("drive_wheel_l", "drive_wheel_r")
OMNI_WHEELS = ("front_omni_l", "front_omni_r", "rear_omni_l", "rear_omni_r")
FOLLOWERS = ("elevator_act_l", "elevator_act_r", "front_aux", "front_link", "front_act", "rear_act")
DISC = 0.005           # half the thickness of the drive wheels' discs (m): they stand out that far past the tread
RIDER = "rider"        # the rider's marker geom, kept: what the crossing's measurements follow


def find_prefix(spec):
    """What RAMMS put before the robot's names ("" for the model as built), or None without a RAMMP Gen1."""
    found = [b.name[:-len("front_omni_l")] for b in spec.bodies if b.name.endswith("front_omni_l")]
    if len(found) > 1:
        raise ValueError("more than one RAMMP Gen1: %s" % found)
    return found[0] if found else None


def name_all(spec):
    """Names for the bodies, joints and meshes that have none: everything below goes by name."""
    for kind, things in (("body", spec.bodies[1:]), ("joint", spec.joints)):
        for i, x in enumerate(things):
            if not x.name:
                x.name = "unnamed_%s_%d" % (kind, i)
    for mesh in spec.meshes:
        if not mesh.name and mesh.file:
            mesh.name = os.path.splitext(os.path.basename(mesh.file))[0]


def subtree(body):
    out = [body]
    for b in body.bodies:
        out += subtree(b)
    return out


def freeze_inertia(spec, m):
    """Writes out every body's compiled mass and inertia, which some of the geoms about to go give it."""
    for b in spec.bodies[1:]:
        i = m.body(b.name).id
        b.mass, b.ipos, b.iquat, b.inertia = float(m.body_mass[i]), m.body_ipos[i], m.body_iquat[i], m.body_inertia[i]
        b.fullinertia = [math.nan] * 6
        b.explicitinertial = True
    spec.compiler.inertiafromgeom = mujoco.mjtInertiaFromGeom.mjINERTIAFROMGEOM_AUTO


def fold(spec, m, d, top, into):
    """Makes top and all it carries, as posed in d, part of the body into: one mass and inertia."""
    ids = [m.body(b.name).id for b in subtree(top)]
    P = m.body(into.name).id
    R, x = d.xmat[P].reshape(3, 3), d.xpos[P]
    mass, first = float(into.mass), into.mass * np.asarray(into.ipos)
    parts = [(float(into.mass), np.array(into.ipos), into.iquat, np.array(into.inertia))]
    for i in ids:
        q = np.zeros(4)
        mujoco.mju_mat2Quat(q, (R.T @ d.ximat[i].reshape(3, 3)).ravel())
        c = R.T @ (d.xipos[i] - x)
        parts.append((float(m.body_mass[i]), c, q, m.body_inertia[i].copy()))
        mass, first = mass + m.body_mass[i], first + m.body_mass[i] * c
    com = first / mass
    I = np.zeros((3, 3))
    for k, c, q, diag in parts:
        A = np.zeros(9)
        mujoco.mju_quat2Mat(A, np.asarray(q, float))
        A, r = A.reshape(3, 3), c - com
        I += A @ np.diag(diag) @ A.T + k * (r @ r * np.eye(3) - np.outer(r, r))
    diag, vec, quat = np.zeros(3), np.zeros(9), np.zeros(4)
    mujoco.mju_eig3(diag, vec, quat, I.ravel())
    into.mass, into.ipos, into.iquat, into.inertia = mass, com, quat, diag
    drop(spec, top)


def drop(spec, top):
    """Deletes a body and all it carries, and what refers to it."""
    bodies = subtree(top)
    names = {b.name for b in bodies} - {""}
    joints = {j.name for b in bodies for j in b.joints} - {""}
    sites = {s.name for b in bodies for s in b.sites} - {""}
    for e in list(spec.equalities):
        if {e.name1, e.name2} & (joints if e.type == mujoco.mjtEq.mjEQ_JOINT else names | sites):
            spec.delete(e)
    cut = [t for t in spec.tendons if any(getattr(w.target, "name", None) in joints | sites for w in t.path)]
    tendons = {t.name for t in cut} - {""}
    for a in list(spec.actuators):
        if a.target in joints | tendons | sites:
            spec.delete(a)
    for t in cut:
        spec.delete(t)
    for x in list(spec.excludes):
        if {x.bodyname1, x.bodyname2} & names:
            spec.delete(x)
    for s in list(spec.sensors):
        if s.objname in names | joints | sites | tendons or s.refname in names | sites:
            spec.delete(s)
    spec.delete(top)


def roller_wheel(spec, m, p, name):
    """One omni wheel: the sphere that stands in for its rollers."""
    body = spec.body(p + name)
    radius = float(m.numeric(p + name.split("_")[0] + "_omni_radius").data[0])
    i = m.body(p + name).id
    rollers = [b for b in body.bodies if b.name.startswith(p + name + "_roller")]
    ids = [m.body(b.name).id for b in rollers]
    rows = max(abs(float(m.body_pos[j][1])) for j in ids)              # the rows' distance from the wheel's middle
    mass = float(m.body_subtreemass[i])
    axle = float(m.body_inertia[i].max() + sum(m.body_mass[j] * (m.body_pos[j][0] ** 2 + m.body_pos[j][2] ** 2) for j in ids))
    g0 = next(g for g in range(m.ngeom) if m.geom_bodyid[g] == ids[0] and (m.geom_contype[g] or m.geom_conaffinity[g]))
    slide, twist, roll = m.geom_friction[g0]
    # Pushed sideways, a roller drags by its rolling friction, and by its twist on the ground as it leans with the wheel. (The
    # sum is close for the model as built. Its joint's damping, at speed another 1% of the load, is left out.)
    drag = (roll + twist * math.sin(math.pi / len(rollers))) / m.geom_size[g0].min()
    for b in rollers:
        spec.delete(b)
    body.mass, body.ipos, body.iquat, body.inertia = mass, [0, 0, 0], [1, 0, 0, 0], [axle] * 3
    ball = body.add_geom(name=p + name, type=mujoco.mjtGeom.mjGEOM_SPHERE, size=[radius, 0, 0], group=3, contype=int(m.geom_contype[g0]),
                         conaffinity=int(m.geom_conaffinity[g0]), priority=int(m.geom_priority[g0]), friction=m.geom_friction[g0],
                         solref=m.geom_solref[g0], solimp=m.geom_solimp[g0])
    joint = body.joints[0]
    motors = [a for a in spec.actuators if a.target == joint.name]
    if motors:
        joint.type = mujoco.mjtJoint.mjJNT_BALL
        for a in motors:
            a.trntype, a.gear = mujoco.mjtTrn.mjTRN_JOINTINPARENT, [0, a.gear[0], 0, 0, 0, 0]
    else:
        ball.condim, ball.friction = 4, [drag, slide * rows + twist, 1e-4]
        ball.priority = int(m.geom_priority.max()) + 1                 # its friction, whatever it stands on


def drive_wheel(spec, m, p, name):
    """One drive wheel: a disc at each edge of its tread for its cylinder."""
    body = spec.body(p + name)
    i = m.body(p + name).id
    for k, g in enumerate(list(body.geoms)):
        j = m.body_geomadr[i] + k
        if m.geom_type[j] != mujoco.mjtGeom.mjGEOM_CYLINDER or not (g.contype or g.conaffinity):
            continue
        radius, half = m.geom_size[j][:2]
        axis = np.zeros(3)
        mujoco.mju_rotVecQuat(axis, np.array([0.0, 0.0, 1.0]), m.geom_quat[j])
        for side, end in ((-1, "a"), (1, "b")):
            body.add_geom(name="%s_%s" % (g.name, end), type=mujoco.mjtGeom.mjGEOM_ELLIPSOID, size=[radius, radius, DISC],
                          pos=m.geom_pos[j] + side * half * axis, quat=m.geom_quat[j], group=int(m.geom_group[j]), contype=int(m.geom_contype[j]),
                          conaffinity=int(m.geom_conaffinity[j]), condim=int(m.geom_condim[j]), priority=int(m.geom_priority[j]),
                          friction=m.geom_friction[j], solref=m.geom_solref[j], solimp=m.geom_solimp[j])
        spec.delete(g)


def boxes(spec, m):
    """Convex pieces whose corners are a box's, as boxes."""
    at = {}
    for b in spec.bodies:
        i = m.body(b.name).id if b.name else 0
        at.update({(b.name, k): m.body_geomadr[i] + k for k in range(m.body_geomnum[i])})
    for b in spec.bodies:
        for k, g in enumerate(b.geoms):
            i = at[(b.name, k)]
            if g.type != mujoco.mjtGeom.mjGEOM_MESH or not (g.contype or g.conaffinity):
                continue
            mesh, size = m.geom_dataid[i], m.geom_size[i]
            v = m.mesh_vert[m.mesh_vertadr[mesh]:m.mesh_vertadr[mesh] + m.mesh_vertnum[mesh]]
            corner = np.abs(np.abs(v) - size).max(axis=1) < 1e-4 * max(1.0, size.max())
            if len(np.unique(np.sign(v[corner]), axis=0)) == 8:       # all eight corners of its bounds: its hull is the box
                g.type, g.meshname, g.size, g.pos, g.quat = mujoco.mjtGeom.mjGEOM_BOX, "", size, m.geom_pos[i], m.geom_quat[i]


def convert(full, qpos, qvel, train):
    """A state of the full model in the training model, joint by joint: (qpos, qvel)."""
    q, v = train.qpos0.copy(), np.zeros(train.nv)
    for j in range(train.njnt):
        i = full.joint(train.joint(j).name).id
        qa, qb, va, vb = train.jnt_qposadr[j], full.jnt_qposadr[i], train.jnt_dofadr[j], full.jnt_dofadr[i]
        if train.jnt_type[j] != full.jnt_type[i]:       # a wheel: the ball not turned, turning about the axle
            v[va:va + 3] = [0, qvel[vb], 0]
            continue
        nq, nv = {0: (7, 6), 1: (4, 3)}.get(int(train.jnt_type[j]), (1, 1))
        q[qa:qa + nq], v[va:va + nv] = qpos[qb:qb + nq], qvel[vb:vb + nv]
    return q, v


def take_keys(spec, full):
    """Takes the keyframes out: they do not outlive a joint or a motor that goes. give_keys puts them back. (One without
    a name is only room the scene asked for, and stays out.)"""
    keys = []
    for name in [k.name for k in spec.keys if k.name]:
        k = full.key(name).id
        keys.append((name, full.key_qpos[k].copy(), full.key_qvel[k].copy(), {full.actuator(a).name: full.key_ctrl[k][a] for a in range(full.nu)}))
    for k in list(spec.keys):
        spec.delete(k)
    spec.nkey = 0
    return keys


def give_keys(spec, full, keys):
    if keys:
        m = spec.copy().compile()
        for name, qpos, qvel, ctrl in keys:
            q, v = convert(full, qpos, qvel, m)
            spec.add_key(name=name, qpos=q, qvel=v, ctrl=[ctrl[m.actuator(a).name] for a in range(m.nu)])


def robots(spec):
    """The top-level bodies that are not things: the RAMMP Gen1, and what has a motor on one of its joints."""
    driven = {a.target for a in spec.actuators} - {""}
    p = find_prefix(spec)
    out = []
    for top in spec.worldbody.bodies:
        inside = subtree(top)
        if any(j.name in driven for b in inside for j in b.joints) or (p is not None and any(b.name == p + "front_omni_l" for b in inside)):
            out.append(top.name)
    return out


def props(spec, name):
    """The scene's things (not its robots) with name in their own or their mesh's name."""
    not_things = robots(spec)
    out = [b for b in spec.worldbody.bodies if b.name not in not_things
           and any(name.lower() in k.lower() for k in [b.name] + [g.meshname for g in b.geoms])]
    if not out:
        raise ValueError("no thing in the scene is called %s" % name)
    return out


def dress(spec, masses=None, fixed=(), dropped=()):
    """The scene's things made fit to train with, before training_model: real masses (kg, by name), what stays put (its
    free joint gone) and what is left out. RAMMS gives a thing the weight of its drawn mesh and its collision pieces
    together at 1000 kg/m^3, so a drinks can weighs 3 kg. Returns what each name was, for the reader to check."""
    name_all(spec)
    full = spec.copy().compile()
    keys = take_keys(spec, full)
    freeze_inertia(spec, full)
    said = []
    for name, kg in (masses or {}).items():
        for top in props(spec, name):
            whole = float(full.body_subtreemass[full.body(top.name).id])
            if whole <= 0 or kg <= 0:
                raise ValueError("%s weighs %g kg: it cannot be made %g" % (top.name, whole, kg))
            for b in subtree(top):
                b.mass, b.inertia = b.mass * kg / whole, np.asarray(b.inertia) * kg / whole
            said.append("%s: %g kg, was %.3g" % (top.name, kg, whole))
    for name in fixed:
        for b in props(spec, name):
            for j in [j for j in b.joints if j.type == mujoco.mjtJoint.mjJNT_FREE]:
                spec.delete(j)
            said.append("%s: fixed" % b.name)
    for name in dropped:
        for top in [b.name for b in props(spec, name)]:
            drop(spec, spec.body(top))
            said.append("%s: left out" % top)
    give_keys(spec, full, keys)
    return said


def park(spec, p):
    """Fixes the chair where its body stands, whatever the keyframes say, its lifts at their zero: only its arm is left to
    move. What drives, ties and measures the chair's own joints goes with them; what ties one to something else is an error."""
    arm = spec.body(p + "arm_base_link")
    if arm is None:
        raise ValueError("no RAMMP Gen1 with an arm in the scene, to park it")
    moves = {b.name for b in subtree(arm)}
    held = {j.name for b in subtree(spec.body(p + "chassis")) if b.name not in moves for j in b.joints}
    own = {b.name for b in subtree(spec.body(p + "chassis"))} - moves
    joint, body, motor = mujoco.mjtObj.mjOBJ_JOINT, mujoco.mjtObj.mjOBJ_BODY, mujoco.mjtObj.mjOBJ_ACTUATOR
    for t in spec.tendons:
        if any(getattr(w.target, "name", "") in held for w in t.path if w.type == mujoco.mjtWrap.mjWRAP_JOINT):
            raise ValueError("the tendon %s is on one of the chair's joints, which parking it takes away" % t.name)
    for e in list(spec.equalities):
        ends = {e.name1, e.name2} - {""}
        if e.type == mujoco.mjtEq.mjEQ_JOINT and ends & held:
            if ends - held:
                raise ValueError("%s are tied together, and parking the chair takes one of them away" % " and ".join(sorted(ends)))
            spec.delete(e)
        elif e.objtype == body and ends <= own:
            spec.delete(e)
    gone = set()
    for a in list(spec.actuators):
        if a.target in held and a.trntype in (mujoco.mjtTrn.mjTRN_JOINT, mujoco.mjtTrn.mjTRN_JOINTINPARENT):
            gone.add(a.name)
            spec.delete(a)
    for s in list(spec.sensors):
        if (s.objtype == joint and s.objname in held) or (s.objtype == motor and s.objname in gone):
            spec.delete(s)
    for name in held:
        spec.delete(spec.joint(name))


def training_model(spec, arm="moving", chair="moving"):
    """Turns spec (a scene with one RAMMP Gen1, or none) into its training model, in place, and returns it."""
    name_all(spec)
    full = spec.copy().compile()
    p = find_prefix(spec)
    if p is not None and not any(b.name.startswith(p + "front_omni_l_roller") for b in spec.bodies):
        raise ValueError("the RAMMP Gen1 in this scene has no rollers: it is a training model already")
    if arm == "stowed" and (p is None or spec.numeric(p + "arm_stow") is None):
        raise ValueError("no RAMMP Gen1 with an arm in the scene, to stow it")
    keys = take_keys(spec, full)
    freeze_inertia(spec, full)
    boxes(spec, full)
    if p is not None:
        d = mujoco.MjData(full)
        if arm == "stowed":
            for n, q in enumerate(full.numeric(p + "arm_stow").data):
                d.joint(p + "arm_joint_%d" % (n + 1)).qpos[0] = q
        mujoco.mj_kinematics(full, d)
        mujoco.mj_comPos(full, d)
        for name in OMNI_WHEELS:
            roller_wheel(spec, full, p, name)
        for name in DRIVE_WHEELS:
            drive_wheel(spec, full, p, name)
        for name in FOLLOWERS:
            b = spec.body(p + name)
            fold(spec, full, d, b, b.parent)
        if arm == "stowed":
            b = spec.body(p + "arm_base_link")
            fold(spec, full, d, b, b.parent)
            spec.delete(spec.numeric(p + "arm_stow"))
    if chair == "parked":
        if p is None or arm == "stowed":
            raise ValueError("--chair parked is for a RAMMP Gen1 with its arm moving")
        park(spec, p)
    keep = {x.objname for x in spec.sensors} | {x.refname for x in spec.sensors} | {n for x in spec.pairs for n in (x.geomname1, x.geomname2)}
    keep = (keep | {getattr(w.target, "name", "") for t in spec.tendons for w in t.path}) - {""}
    for b in spec.bodies:
        for g in list(b.geoms):
            if not (g.contype or g.conaffinity or g.name in keep or g.name.endswith(RIDER)):
                spec.delete(g)
    used = {g.meshname for b in spec.bodies for g in b.geoms if g.type == mujoco.mjtGeom.mjGEOM_MESH}
    for mesh in list(spec.meshes):
        if mesh.name not in used:
            spec.delete(mesh)
    give_keys(spec, full, keys)
    return spec


def save(spec, source, out):
    """Writes spec, which came from the file source, into the folder out as scene.xml with the files it needs."""
    here = os.path.dirname(os.path.abspath(source))
    if os.path.abspath(out) == here:
        raise ValueError("%s is the folder the scene is in: give another, or its scene.xml and meshes are lost" % out)
    os.makedirs(out, exist_ok=True)
    taken = {}

    def bring(folder, file):
        path = os.path.normpath(os.path.join(here, folder or "", file))
        stem, ext = os.path.splitext(os.path.basename(path))
        name, n = stem + ext, 1
        while taken.setdefault(name.lower(), path) != path:             # two files of one name, from two folders
            n += 1
            name = "%s_%d%s" % (stem, n, ext)
        shutil.copyfile(path, os.path.join(out, name))
        return name
    for x in list(spec.meshes) + list(spec.hfields):
        if x.file:
            x.file = bring(spec.meshdir, x.file)
    for x in spec.textures:
        if x.file:
            x.file = bring(spec.texturedir, x.file)
        x.cubefiles = [bring(spec.texturedir, f) if f else "" for f in x.cubefiles]
    spec.meshdir, spec.texturedir, spec.modelfiledir = "", "", out
    path = os.path.join(out, "scene.xml")
    text = spec.to_xml()
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("scene")
    ap.add_argument("out", help="a folder for the training scene, not the one the scene is in")
    ap.add_argument("--arm", choices=("moving", "stowed"), default="moving")
    ap.add_argument("--chair", choices=("moving", "parked"), default="moving", help="parked: it stands where it is, and only the arm moves")
    ap.add_argument("--mass", action="append", default=[], metavar="NAME=KG", help="what a thing in the scene weighs, by part of its or its mesh's name")
    ap.add_argument("--fix", action="append", default=[], metavar="NAME", help="a thing that is not to move, like the table")
    ap.add_argument("--drop", action="append", default=[], metavar="NAME", help="a thing to leave out")
    args = ap.parse_args()
    try:
        masses = {name: float(kg) for name, kg in (a.rsplit("=", 1) for a in args.mass)}
    except ValueError:
        ap.error("--mass wants NAME=KG, such as soda_can=0.35")
    spec = mujoco.MjSpec.from_file(args.scene)
    full = spec.copy().compile()
    try:
        for line in dress(spec, masses, args.fix, args.drop) if masses or args.fix or args.drop else ():
            print(line)
        training_model(spec, args.arm, args.chair)
        path = save(spec, args.scene, args.out)
    except ValueError as e:
        ap.error(e)
    m = mujoco.MjModel.from_xml_path(path)
    print("%s: %d degrees of freedom (%d), %d bodies (%d), %d geoms (%d), %.2f kg (%.2f)" % (
        path, m.nv, full.nv, m.nbody, full.nbody, m.ngeom, full.ngeom, m.body_mass.sum(), full.body_mass.sum()))


if __name__ == "__main__":
    sys.exit(main())
