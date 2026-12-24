#!/usr/bin/env python3
"""Does the training model behave as the full one? RAMMP Gen1 driven, taken over curbs and made to pick things up, both
ways.

    python mujoco/training/compare.py [--warp] [--only built|drive|edges|curb|grasp] [--csv out.csv]

Everything runs in MuJoCo on the processor; --warp adds the training model stepped by MuJoCo Warp, on the GPU if there
is one, with the same controllers, which read its state back at every step. Prints each measurement side by side, and PASS
or FAIL against the limits below; the exit code is the number of failures.
"""
import argparse
import csv
import math
import os
import sys
import warnings

import mujoco
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
GEN1 = os.path.join(os.path.dirname(HERE), "rammp_gen1")
sys.path[:0] = [HERE, GEN1]
import check_rammp_gen1  # noqa: E402
import curb_sequence  # noqa: E402
from training_model import training_model  # noqa: E402

SCENE = os.path.join(GEN1, "rammp_gen1_powered_front_scene.xml")
OUTDOOR = (-14.0, 9.0, 0.0)
CURBS = (("up", 0.15), ("down", 0.15), ("up", 0.08), ("down", 0.08))


class Warp:
    """MuJoCo Warp in place of mj_step. The state lives there; what the controllers and the measurements read (positions,
    speeds, contacts and their forces) is MuJoCo's, worked out at the state each step ends in."""
    def __init__(self):
        import warp as wp
        import mujoco_warp as mjw
        wp.config.log_level = wp.LOG_WARNING
        warnings.filterwarnings("ignore", message="MULTICCD")
        self.mjw, self.m = mjw, None

    def take(self, d):
        """The state, from d."""
        self.data = self.mjw.put_data(self.m, d, nworld=1, nconmax=64, njmax=400)

    def __call__(self, m, d):
        if m is not self.m:
            self.m, self.model = m, self.mjw.put_model(m)
            self.take(d)
        self.data.ctrl.assign(d.ctrl[None].astype(np.float32))
        self.mjw.step(self.model, self.data)
        d.qpos[:], d.qvel[:] = self.data.qpos.numpy()[0], self.data.qvel.numpy()[0]
        d.time += m.opt.timestep
        mujoco.mj_forward(m, d)


def on_the_floor(prepare):
    def f(spec):
        if prepare:
            prepare(spec)
        spec.delete(spec.geom("curb"))
    return f


def drive(prepare, advance):
    """Driven on its drive wheels at set wheel speeds, 2 s each and 1 s to stop, then on its front omni wheels alone; and
    given a push of 0.5 m/s ahead and to its left on its omni wheels, 3 s each."""
    s = check_rammp_gen1.Sim(SCENE, on_the_floor(prepare), advance)
    middle = lambda: (s.body("drive_wheel_l") + s.body("drive_wheel_r"))[:2] / 2  # noqa: E731
    out = {}
    s.run(seconds=2.0)
    for name, wheels in (("straight", (3, 3)), ("turn left", (-2, 2)), ("turn right", (2, -2)), ("arc", (1, 3)), ("back", (-3, -3))):
        p0, y0 = middle(), s.pitch_roll_yaw()[2]
        s.run(seconds=2.0, wheels=wheels)
        s.run(seconds=1.0, wheels=(0, 0))
        out[name + ", m"] = float(np.linalg.norm(middle() - p0))
        out[name + ", deg"] = (s.pitch_roll_yaw()[2] - y0 + 180) % 360 - 180
    s.run(goals={"elevator_l": math.radians(-15), "elevator_r": math.radians(-15)})
    p0 = s.body("chassis")
    s.run(seconds=2.0, front=(6, 6))
    s.run(seconds=1.0, front=(0, 0))
    out["on the front omni wheels, m"] = float(np.linalg.norm((s.body("chassis") - p0)[:2]))
    s.run(seconds=0.1, front="free")
    for name, axis in (("pushed ahead, m", 0), ("pushed sideways, m", 1)):
        way = s.d.body("chassis").xmat.reshape(3, 3)[:, axis].copy()
        p0 = s.body("chassis")
        push(s, 0.5 * way)
        s.run(seconds=3.0)
        out[name] = float((s.body("chassis") - p0) @ way)
    return out


def push(s, v):
    """The robot at v (m/s, world), whatever it was doing."""
    s.d.qvel[:] = 0
    s.d.qvel[0:3] = v
    if isinstance(s.advance, Warp):
        s.advance.take(s.d)


def built(prepare, advance):
    """What the model is, before anything moves: its weight, where it is, and the room its drive wheels take."""
    s = check_rammp_gen1.Sim(SCENE, on_the_floor(prepare), advance)
    m, d = s.m, s.d
    root = m.body("chassis").id
    out = {"weight, kg": float(m.body_subtreemass[root])}
    out.update({"centre of mass %s, cm" % a: float(d.subtree_com[root][i] * 100) for i, a in enumerate("xyz")})
    sides = []
    for w in ("drive_wheel_l", "drive_wheel_r"):
        for g in s.wheel_geoms[w]:
            if m.geom_contype[g]:
                sides += [d.geom_xpos[g][1] + side * reach(m, g, d.geom_xmat[g].reshape(3, 3).T[:, 1]) for side in (-1, 1)]
    out["width over the drive wheels, cm"] = float(max(sides) - min(sides)) * 100
    return out


def reach(m, g, axis):
    """How far geom g goes from its middle along axis, given in its own frame."""
    size, kind = m.geom_size[g], m.geom_type[g]
    if kind == mujoco.mjtGeom.mjGEOM_ELLIPSOID:
        return float(np.linalg.norm(size * axis))
    round_, straight = size[0], size[1] * abs(axis[2])
    return float(straight + (round_ if kind == mujoco.mjtGeom.mjGEOM_CAPSULE else round_ * math.hypot(axis[0], axis[1])))


def edges(prepare, advance):
    """Where a wheel's width counts: a gap 7 cm wider than the chair, the edge of a 15 cm platform with the left drive
    wheel 1.6 cm past it, which it follows for 3 s before it goes over and comes to rest on its frame, and a 5 cm step met
    at 55 degrees, which the chair does not climb."""
    def box(spec, name, pos, size, quat=(1, 0, 0, 0)):
        spec.worldbody.add_geom(name=name, type=mujoco.mjtGeom.mjGEOM_BOX, pos=pos, size=size, quat=quat, contype=1, conaffinity=1)

    def gap(spec):
        for y in (-1, 1):
            box(spec, "wall%d" % y, [1.0, y * (0.375 + 0.1), 0.5], [0.3, 0.1, 0.5])

    def ledge(spec):
        box(spec, "platform", [2.0, 0.25 - 2.0, 0.075], [6.0, 2.0, 0.075])
        b = spec.body("chassis")
        b.pos = np.array(b.pos) + [0, 0, 0.15]

    def step(spec):
        a = math.radians(55)
        box(spec, "step", [1.0 + 2 * math.cos(a), 2 * math.sin(a), 0.025], [2.0, 6.0, 0.025], [math.cos(a / 2), 0, 0, math.sin(a / 2)])
    out = {}
    for name, place, seconds in (("a 75 cm gap", gap, 6.0), ("along a ledge", ledge, 5.0), ("a step at 55 deg", step, 4.0)):
        def scene(spec, place=place):
            on_the_floor(prepare)(spec)
            place(spec)
        s = check_rammp_gen1.Sim(SCENE, scene, advance)
        s.run(seconds=1.0)
        p0 = s.body("chassis")
        s.run(seconds=seconds, wheels=(3, 3))
        out[name + ": driven, m"] = float(np.linalg.norm((s.body("chassis") - p0)[:2]))
        if place is not gap:
            out[name + ": roll, deg"] = s.pitch_roll_yaw()[1]
    return out


def curb(prepare, advance, direction, height):
    """One rolling crossing from the outdoor stance (curb_sequence.py --sequence blended), with its measurements."""
    cx = curb_sequence.Crossing("powered_front", direction, height, 0.03, OUTDOOR, prepare, advance)
    out = {}
    try:
        cx.climb_blended() if direction == "up" else cx.descend_blended()
        out["at the edge to stopped, s"] = cx.events["done"] - cx.events["front_at"]
    except RuntimeError as e:
        out["aborted: %s" % e] = 1.0
    out.update({"crossed": float("done" in cx.events), "frame hits": float(len(cx.strikes)), "worst pitch, deg": cx.worst[0],
                "stability margin, cm": float(np.percentile([r[7] for r in cx.meter.rows], 2)) * 100, "frame clearance, cm": cx.meter.min_clear[0] * 100})
    return out


# --- picking things up: a table beside the chair's right front corner, the object on it, the same joint commands for all
TABLE_Z, SPOT = 0.70, (0.52, -0.30)
OBJECTS = {"box": dict(type=mujoco.mjtGeom.mjGEOM_BOX, size=[0.025, 0.025, 0.04], mass=0.3),
           "can": dict(type=mujoco.mjtGeom.mjGEOM_CYLINDER, size=[0.033, 0.055, 0], mass=0.35)}
OVER = (0.0, 0.3, 3.14159, -1.9, 0.0, -0.95, 1.5708)        # pointing down over the table: where the IK starts


def table(prepare, shape):
    def f(spec):
        on_the_floor(prepare)(spec)
        spec.worldbody.add_geom(name="table", type=mujoco.mjtGeom.mjGEOM_BOX, pos=[SPOT[0] + 0.1, SPOT[1], TABLE_Z - 0.02],
                                size=[0.3, 0.3, 0.02], contype=1, conaffinity=1)
        s = OBJECTS[shape]
        half = s["size"][1] if shape == "can" else s["size"][2]
        b = spec.worldbody.add_body(name="object", pos=[SPOT[0], SPOT[1], TABLE_Z + half])
        b.add_freejoint(name="object")
        b.add_geom(name="object", contype=1, conaffinity=1, **s)
        for k in list(spec.keys):
            spec.delete(k)
    return f


def arm_to(m, d, target, q):
    """The arm's joint angles that put the gripper's pinch point at target, pointing straight down, from q."""
    site, joints = m.site("arm_2f85_pinch").id, [m.joint("arm_joint_%d" % (i + 1)) for i in range(7)]
    qa, va = [j.qposadr[0] for j in joints], [j.dofadr[0] for j in joints]
    d.qpos[qa] = q
    down = np.diag([-1.0, 1.0, -1.0])
    J, Jr, quat, err = np.zeros((3, m.nv)), np.zeros((3, m.nv)), np.zeros(4), np.zeros(6)
    for _ in range(400):
        mujoco.mj_kinematics(m, d)
        mujoco.mj_comPos(m, d)
        err[:3] = target - d.site_xpos[site]
        mujoco.mju_mat2Quat(quat, (down @ d.site_xmat[site].reshape(3, 3).T).ravel())
        mujoco.mju_quat2Vel(err[3:], quat, 1.0)
        if np.abs(err).max() < 1e-5:
            break
        mujoco.mj_jacSite(m, d, J, Jr, site)
        A = np.vstack([J[:, va], Jr[:, va]])
        d.qpos[qa] += np.clip(A.T @ np.linalg.solve(A @ A.T + 1e-4 * np.eye(6), err), -0.1, 0.1)
    else:
        raise RuntimeError("the arm does not reach %s" % target)
    return d.qpos[qa].copy()


def grasp(prepare, advance, shape):
    """From stowed: over the object, down, close, 15 cm up, hold 5 s. What is measured is where the object ends in the
    gripper, against where it was when it left the table."""
    spec = mujoco.MjSpec.from_file(SCENE)
    table(prepare, shape)(spec)
    m = spec.compile()
    d = mujoco.MjData(m)
    check_rammp_gen1.B.hold_arm_stowed(m, d)
    dt = m.opt.timestep
    for _ in range(int(2.0 / dt)):                 # it settles on its wheels
        advance(m, d)
    plan = mujoco.MjData(m)
    plan.qpos[:] = d.qpos
    at = np.array([SPOT[0], SPOT[1], TABLE_Z + 0.045])
    over = arm_to(m, plan, at + [0, 0, 0.15], OVER)
    on = arm_to(m, plan, at, over)
    stowed = np.array(m.numeric("arm_stow").data)
    arm, fingers = [m.actuator("arm_joint_%d" % (i + 1)).id for i in range(7)], m.actuator("arm_2f85_fingers_actuator").id
    site, obj = m.site("arm_2f85_pinch").id, m.body("object").id

    def held():
        R = d.site_xmat[site].reshape(3, 3)
        return R.T @ (d.xpos[obj] - d.site_xpos[site]), R.T @ d.xmat[obj].reshape(3, 3)

    def move(a, b, seconds, grip0, grip1):
        n = int(seconds / dt)
        for i in range(n):
            k = (i + 1) / n
            k = k * k * (3 - 2 * k)
            d.ctrl[arm], d.ctrl[fingers] = a + k * (b - a), grip0 + k * (grip1 - grip0)
            advance(m, d)
    move(stowed, over, 4.0, 0, 0)
    move(over, on, 2.0, 0, 0)
    move(on, on, 1.0, 0, 255)
    move(on, over, 2.0, 255, 255)
    p0, R0 = held()
    z0 = d.xpos[obj][2]
    move(over, over, 5.0, 255, 255)
    p1, R1 = held()
    turned = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(R0.T @ R1) - 1) / 2))))
    return {"held": float(z0 > TABLE_Z + 0.12 and d.xpos[obj][2] > TABLE_Z + 0.12), "slip in 5 s, mm": float(np.linalg.norm(p1 - p0) * 1000),
            "turn in 5 s, deg": turned, "in the gripper, mm": float(np.linalg.norm(p1) * 1000)}


# How far the training model may be from the full one: what is measured, by the end of its name. The stability margin is the
# least but for 2% of the crossing: its very least is one instant's, as a wheel lets go, and differs by centimetres from
# one machine to another. Pushed sideways, the training model's powered wheels do not drag, so it goes further than the
# full one, but not as far as without drag (1.4 m).
LIMITS = (("weight, kg", 0.01), ("centre of mass x, cm", 0.2), ("centre of mass y, cm", 0.2), ("centre of mass z, cm", 0.2),
          ("drive wheels, cm", 1.5), (": driven, m", 0.25), (": roll, deg", 2.0),
          ("ahead, m", 0.4), ("sideways, m", 0.5),
          ("crossed", 0), ("held", 0), ("frame hits", 0), ("straight, m", 0.03), ("back, m", 0.03), ("arc, m", 0.05), (", m", 0.08), ("straight, deg", 3), ("back, deg", 3),
          ("stopped, s", 1.0), ("pitch, deg", 0.5), ("margin, cm", 1.5), ("clearance, cm", 0.5), ("slip in 5 s, mm", 3.0), ("turn in 5 s, deg", 2.0), ("gripper, mm", 5.0), (", deg", 12))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--warp", action="store_true", help="also step the training model with MuJoCo Warp")
    ap.add_argument("--only", choices=("built", "drive", "edges", "curb", "grasp"))
    ap.add_argument("--csv", help="write the table to this file")
    args = ap.parse_args()
    if args.warp:
        Warp()                                      # not after minutes of the rest, if it is not installed
    if args.csv:
        open(args.csv, "w").close()
    stowed = lambda spec: training_model(spec, "stowed")  # noqa: E731
    step = mujoco.mj_step
    tests = []
    if args.only in (None, "built"):
        tests.append(("the model", built, (), stowed))
    if args.only in (None, "drive"):
        tests.append(("driving", drive, (), stowed))
    if args.only in (None, "edges"):
        tests.append(("gaps, ledges and steps", edges, (), stowed))
    if args.only in (None, "curb"):
        tests += [("curb %s, %.0f cm" % (way, h * 100), curb, (way, h), stowed) for way, h in CURBS]
    if args.only in (None, "grasp"):
        tests += [("picking up a %s" % s, grasp, (s,), training_model) for s in OBJECTS]
    rows, fails = [], 0
    for title, test, extra, prepare in tests:
        got = {"full": test(None, step, *extra), "training": test(prepare, step, *extra)}
        if args.warp:
            got["warp"] = test(prepare, Warp(), *extra)
        print("== %s" % title)
        print("   %-34s %9s %9s %9s" % ("", "full", "training", "on Warp" if args.warp else ""))
        for k in dict.fromkeys(k for g in got.values() for k in g):
            limit = next((v for end, v in LIMITS if k.endswith(end)), 0)
            bad = [c for c in ("training", "warp") if c in got and not abs(got[c].get(k, math.nan) - got["full"].get(k, math.nan)) <= limit]
            if k in ("crossed", "held"):            # both failing alike is no agreement
                bad = [c for c in got if got[c][k] != 1.0]
            fails += len(bad)
            cells = ["%9.2f" % got[c][k] if c in got and k in got[c] else "%9s" % "" for c in ("full", "training", "warp")]
            print("   %-34s %s  %s" % (k, " ".join(cells), "FAIL (%s; within %g)" % (", ".join(bad), limit) if bad else "PASS"), flush=True)
            rows.append([title, k] + [got[c].get(k) if c in got else None for c in ("full", "training", "warp")] + [limit, not bad])
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows([["test", "measure", "full", "training", "training_on_warp", "limit", "pass"]] + rows)
    print("%d outside the limits" % fails if fails else "the training model agrees with the full one")
    return fails


if __name__ == "__main__":
    sys.exit(main())
