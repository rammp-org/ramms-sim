#!/usr/bin/env python3
"""RAMMP Gen1 made light enough to train on: the same robot with 40 degrees of freedom instead of 170.

    python mujoco/training/training_model.py SCENE.xml OUT_DIR [--arm moving|stowed]

SCENE.xml is any MJCF with one RAMMP Gen1 in it: rammp_gen1/rammp_gen1_powered_front_scene.xml, or a RAMMS map as
export_scene.py writes it. What changes, everywhere else it is the model it was given (names, masses, actuators):

- The omni wheels. Each is 24 or 36 free rollers in the full model, most of its degrees of freedom. Here it is one
  sphere of the wheel's radius.
  - Powered: on a ball joint, its motor's torque about the axle whichever way the ball has turned (jointinparent). It
    drives and holds along the wheel, up to what friction allows, and rolls freely sideways. Read its speed from the
    actuator (actuator_velocity), not the joint: a ball's qvel is in its own, turning frame.
  - Free: fixed to its arm and frictionless, which is what a wheel that rolls every way does. Its two rows of rollers
    touch the ground side by side and scrub when the robot turns, so it keeps that much torsional friction.
- The drive wheels are capsules of the same radius and width. MuJoCo Warp gives a cylinder on a box one contact, which
  jumps from side to side; a capsule gets one at each end, where the wheel's edges are.
- The linkages that only follow (the elevators', the front arm's and the rear actuator's) are fixed where they are. The
  rear's working chain, with its damper, is kept.
- Drawing-only geoms are gone, and convex pieces that are boxes are boxes.
- With --arm stowed the arm is part of the seat, folded as it is for driving: 25 degrees of freedom are left.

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
RIDER = "rider"        # the rider's marker geom, kept: what the crossing's measurements follow


def find_prefix(spec):
    """What RAMMS put before the robot's names ("" for the model as built), or None without a RAMMP Gen1."""
    found = [b.name[:-len("front_omni_l")] for b in spec.bodies if b.name.endswith("front_omni_l")]
    if len(found) > 1:
        raise ValueError("more than one RAMMP Gen1: %s" % found)
    return found[0] if found else None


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
    names = {b.name for b in bodies}
    joints = {j.name for b in bodies for j in b.joints}
    sites = {s.name for b in bodies for s in b.sites}
    for e in list(spec.equalities):
        if {e.name1, e.name2} & (joints if e.type == mujoco.mjtEq.mjEQ_JOINT else names | sites):
            spec.delete(e)
    tendons = set()
    for t in list(spec.tendons):
        if any(getattr(w.target, "name", None) in joints | sites for w in t.path):
            tendons.add(t.name)
    for a in list(spec.actuators):
        if a.target in joints | tendons | sites:
            spec.delete(a)
    for t in list(spec.tendons):
        if t.name in tendons:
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
    mass, axle = float(m.body_subtreemass[i]), float(m.body_inertia[i].max())
    rollers = [b for b in body.bodies if b.name.startswith(p + name + "_roller")]
    ids = [m.body(b.name).id for b in rollers]
    rows = max(abs(float(m.body_pos[j][1])) for j in ids)              # the rows' distance from the wheel's middle
    g0 = next(g for g in range(m.ngeom) if m.geom_bodyid[g] == ids[0] and (m.geom_contype[g] or m.geom_conaffinity[g]))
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
        spec.delete(joint)
        ball.condim, ball.friction = 4, [1e-4, float(m.geom_friction[g0][0]) * rows, 1e-4]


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
        if train.jnt_type[j] != full.jnt_type[i]:       # a wheel: the ball as it was, turning about the axle
            v[va:va + 3] = [0, qvel[vb], 0]
            continue
        nq, nv = {0: (7, 6), 1: (4, 3)}.get(int(train.jnt_type[j]), (1, 1))
        q[qa:qa + nq], v[va:va + nv] = qpos[qb:qb + nq], qvel[vb:vb + nv]
    return q, v


def take_keys(spec, full):
    """Takes the keyframes out: they do not outlive a joint or a motor that goes. give_keys puts them back."""
    keys = [(k.name, np.array(full.key(k.name).qpos), {full.actuator(a).name: full.key(k.name).ctrl[a] for a in range(full.nu)})
            for k in spec.keys if k.name]
    for k in list(spec.keys):
        spec.delete(k)
    spec.nkey = 0                          # room some scenes ask for, which would come back as empty ones
    return keys


def give_keys(spec, full, keys):
    if keys:
        m = spec.copy().compile()
        for name, qpos, ctrl in keys:
            spec.add_key(name=name, qpos=convert(full, qpos, np.zeros(full.nv), m)[0], ctrl=[ctrl[m.actuator(a).name] for a in range(m.nu)])


def props(spec, names):
    """The scene's things, not the robot's, with one of names in their own or their mesh's name."""
    def called(b, name):
        return any(name.lower() in k.lower() for k in [b.name] + [g.meshname for g in b.geoms])
    things = list(spec.worldbody.bodies)
    for n in names:
        if not any(called(b, n) for b in things):
            raise ValueError("nothing in the scene is called %s" % n)
    return [b for b in things if any(called(b, n) for n in names)]


def dress(spec, masses=None, fixed=(), dropped=()):
    """The scene's things made fit to train with, before training_model: real masses (kg, by name), what stays put (its
    free joint gone) and what is left out. RAMMS gives a thing the weight of its drawn mesh and its collision pieces
    together at 1000 kg/m^3, so a drinks can weighs 3 kg."""
    full = spec.copy().compile()
    keys = take_keys(spec, full)
    freeze_inertia(spec, full)
    for name, kg in (masses or {}).items():
        for b in props(spec, [name]):
            b.inertia, b.mass = np.asarray(b.inertia) * kg / b.mass, kg
    for b in props(spec, dropped):
        drop(spec, b)
    for b in props(spec, fixed):
        for j in list(b.joints):
            spec.delete(j)
    give_keys(spec, full, keys)
    return spec


def training_model(spec, arm="moving"):
    """Turns spec (a scene with one RAMMP Gen1, or none) into its training model, in place, and returns it."""
    full = spec.copy().compile()
    p = find_prefix(spec)
    if arm == "stowed" and p is None:
        raise ValueError("no RAMMP Gen1 in the scene to stow the arm of")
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
            for g in spec.body(p + name).geoms:
                if g.type == mujoco.mjtGeom.mjGEOM_CYLINDER:
                    g.type = mujoco.mjtGeom.mjGEOM_CAPSULE
        for name in FOLLOWERS:
            b = spec.body(p + name)
            fold(spec, full, d, b, b.parent)
        if arm == "stowed":
            b = spec.body(p + "arm_base_link")
            fold(spec, full, d, b, b.parent)
            spec.delete(spec.numeric(p + "arm_stow"))
    for b in spec.bodies:
        for g in list(b.geoms):
            if not (g.contype or g.conaffinity) and not g.name.endswith(RIDER) and g.name != "edge_probe":
                spec.delete(g)
    used = {g.meshname for b in spec.bodies for g in b.geoms if g.type == mujoco.mjtGeom.mjGEOM_MESH}
    for mesh in list(spec.meshes):
        if mesh.name not in used:
            spec.delete(mesh)
    give_keys(spec, full, keys)
    return spec


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("scene")
    ap.add_argument("out")
    ap.add_argument("--arm", choices=("moving", "stowed"), default="moving")
    ap.add_argument("--mass", action="append", default=[], metavar="NAME=KG", help="what a thing in the scene weighs, by part of its or its mesh's name")
    ap.add_argument("--fix", action="append", default=[], metavar="NAME", help="a thing that is not to move, like the table")
    ap.add_argument("--drop", action="append", default=[], metavar="NAME", help="a thing to leave out")
    args = ap.parse_args()
    spec = mujoco.MjSpec.from_file(args.scene)
    full = spec.copy().compile()
    if args.mass or args.fix or args.drop:
        dress(spec, {k: float(v) for k, v in (a.rsplit("=", 1) for a in args.mass)}, args.fix, args.drop)
    training_model(spec, args.arm)
    m = spec.compile()
    os.makedirs(args.out, exist_ok=True)
    base = os.path.join(os.path.dirname(os.path.abspath(args.scene)), spec.meshdir or "")
    for mesh in spec.meshes:
        name = os.path.basename(mesh.file)
        shutil.copyfile(os.path.join(base, mesh.file), os.path.join(args.out, name))
        mesh.file = name
    spec.meshdir, spec.modelfiledir = "", args.out
    path = os.path.join(args.out, "scene.xml")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(spec.to_xml())
    mujoco.MjModel.from_xml_path(path)
    print("%s: %d degrees of freedom (%d), %d bodies (%d), %d geoms (%d), %.2f kg (%.2f)" % (
        path, m.nv, full.nv, m.nbody, full.nbody, m.ngeom, full.ngeom, m.body_mass.sum(), full.body_mass.sum()))


if __name__ == "__main__":
    sys.exit(main())
