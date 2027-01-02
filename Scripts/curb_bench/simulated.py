"""A robot's own controllers on its full model in MuJoCo, one crossing a core: everything between the rider's stick and the motors is
RAMMS's own code (mujoco/robot_host), and everything from the motors on is MuJoCo's.

A crossing goes as in the editor's curb runner. The robot stands before the curb, is asked to cross it, finds it by its own traces,
plans, and crosses with the stick held forward. What it sees can be off from what is there (edge_err, step_err), it does not know its
rider, and its ticks come sixteen a second (--fps).

What is told of a crossing is from the physics, of the ground as it is: what the robot made of it itself is told_margin, told_clearance.

The robot comes from a folder with scene.xml (Scripts/headless/export_scene.py) and robot.json (mujoco/robot_host/record_robot.py).
Needs mujoco and numpy, and a C++ compiler and CMake the first time.
"""

import atexit
import copy
import functools
import json
import math
import os
import shutil
import sys
import tempfile

import gen2
import processes
import rider

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
HOST = os.path.join(ROOT, "mujoco", "robot_host")
sys.path.insert(0, HOST)

NAME = "simulated"
RANGES = {"step": (4.0, 20.0), "approach": (-30.0, 30.0), "load": (0.6, 1.4), "ahead": (-5.0, 5.0), "side": (-3.0, 3.0), "grip": (0.6, 1.0),
          "edge_err": (-1.5, 1.5), "step_err": (-1.0, 1.0)}
IGNORES = ("entry", "stance")
OWN = ("scene", "start_cm", "fps")                # what add_arguments has that a run is of
# The settings most worth a search, and where to look: tuning fields (T.) of the curb controller.
SETTINGS = {"T.DriveSpeed": (25.0, 50.0), "T.LegSpeed": (20.0, 45.0), "T.Acceleration": (30.0, 90.0), "T.Deceleration": (30.0, 90.0),
            "T.SwingClearance": (1.5, 4.0), "T.FaceMargin": (2.0, 5.0), "T.LandingOverlap": (4.0, 9.0)}

FPS = 16.0                                        # the curb runner's
SETTLE_S = 2.0                                    # standing, before it is asked
AFTER_S = 1.5                                     # after it says it is done: the legs handed back
TIMEOUT_S = 60.0
START_CM = 180.0                                  # from the robot's origin to the edge, along its way
DEFAULTS = {"start_cm": START_CM, "fps": FPS}     # of OWN
TIPPED_DEG = 15.0                                 # over the surfaces' own slope
STRUCK_N = 20.0                                   # what is no wheel, on the ground harder than this
DROVE_ON_M = 0.3                                   # handed back to be driven with the stick pulled back
RIDE_S = 25.0                                     # ridden up to a curb, it has begun to cross it by then
STOOD_S = 3.0                                     # or has stood before it for so long, the stick held
UNLEVEL_DEG = 1.5                                 # off the far surface when it is over
# It came through, but not as it should: its center of mass outside its wheels for longer than this, its heading off by more, its rider
# pushed harder (about 2.2 is what a crossing has), a wheel run into the curb's face harder (N), or its base leaning further than its
# surfaces do and this (deg; a crossing has under 1.5). A wheel it carried that touched the ground is rough too.
ROUGH = {"rocked": 0.1, "turn": 2.0, "peak": 4.0, "face": 20.0}
LEANS_DEG = 3.0
BOX = (3.0, 4.0, 0.5)                             # half a surface's box (m)

_robot = {}


def add_arguments(parser):
    parser.add_argument("--scene", help="simulated: the robot's folder (scene.xml and robot.json)")
    parser.add_argument("--start-cm", type=float, help="simulated: from the robot's origin to the edge (default %g)" % START_CM)
    parser.add_argument("--fps", type=float, help="simulated: frames a second, each a tick of the controllers (default %g)" % FPS)
    parser.add_argument("--unreal", action="store_true", help="simulated, show: drawn in a running editor as it goes (in_unreal.py)")
    parser.add_argument("--speed", type=float, default=1.0, help="simulated, show --unreal: by the clock (default %(default)g)")


@functools.lru_cache(maxsize=1)                   # once a command
def take(folder):
    """The robot of a folder: its model, on two surfaces of its own instead of the map's, its record, and the stance it starts in."""
    import mujoco
    with open(os.path.join(folder, "robot.json"), encoding="utf-8") as f:
        record = f.read()
    pawn = json.loads(record)["pawns"][0]
    parts = {c["class"]: c["props"] for c in pawn["components"]}
    prefix = pawn["name"] + "_"
    spec = mujoco.MjSpec.from_file(os.path.join(folder, "scene.xml"))
    whole = spec.compile()
    # The stance it starts in: the map's own start, which is a keyframe of its model. (Read here: a spec that has lost a body compiles its
    # keyframes wrong.)
    qpos, controls = whole.qpos0.copy(), {}
    stance = parts.get("RammsMjSimControlComponent", {}).get("initial_keyframe")
    if stance:
        k = whole.key(prefix + stance).id
        qpos = whole.key_qpos[k].copy()
        controls = {whole.actuator(a).name[len(prefix):]: float(whole.key_ctrl[k][a]) for a in range(whole.nu)}
    # The arm's controller is not among those here: its joints are held where it holds them, stowed.
    arm = [n for n in controls if n.startswith("arm_joint_")]
    home = parts.get("RammsMjEndEffectorController", {}).get("home_arm_angles") or []
    for name, angle in zip(sorted(arm), home):
        controls[name] = angle
        qpos[whole.jnt_qposadr[whole.actuator_trnid[whole.actuator(prefix + name).id][0]]] = angle
    for key in list(spec.keys):
        spec.delete(key)
    ground = None
    for body in list(spec.worldbody.bodies):
        if not body.name.startswith(prefix):
            g = body.first_geom()
            if g is not None and ground is None:
                ground = {"friction": list(g.friction), "condim": g.condim, "solref": list(g.solref), "solimp": list(g.solimp)}
            spec.delete(body)
    for name in ("low", "high"):
        spec.worldbody.add_body(name=name).add_geom(name=name, type=mujoco.mjtGeom.mjGEOM_BOX, size=BOX, **(ground or {}))
    spec.compiler.discardvisual = True            # what is only seen is most of a model's size, and nothing to its physics
    return {"m": spec.compile(), "prefix": prefix, "record": record, "qpos": qpos, "controls": controls}


def begin(robot, library):
    """A robot (take(), its model as it is or the path of it saved) ready to cross, once a process."""
    import mujoco
    import robot as host
    m = robot["m"] if isinstance(robot["m"], mujoco.MjModel) else mujoco.MjModel.from_binary_path(robot["m"])
    _robot.update(robot, m=m, library=library, host=host, free=next(j for j in range(m.njnt) if m.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE))


def edge(s):
    """The edge's normal, toward the far side, and the way along it, in MuJoCo's axes (y to the left)."""
    import numpy as np
    a = math.radians(s.get("approach", 0.0))
    return np.array([math.cos(a), -math.sin(a)]), np.array([-math.sin(a), -math.cos(a)])


def surface(rise, side, s):
    """The normal of a surface through the edge, and the way the edge runs on it."""
    import numpy as np
    n, along = edge(s)
    slope = math.tan(math.radians(rise)) * n + math.tan(math.radians(side)) * along
    up = np.array([-slope[0], -slope[1], 1.0])
    way = np.array([along[0], along[1], slope @ along])
    return up / np.linalg.norm(up), way / np.linalg.norm(way)


def overlap(low, high, step):
    """How far (m) the lower surface may run on under the upper one and stay a centimeter and more under it, a meter to either side of
    the robot: sloped, it would come up through it further on."""
    import numpy as np
    n, along = low["way"], low["along"]
    fall = lambda up, v: -(up[0] * v[0] + up[1] * v[1]) / up[2]                    # how much a surface rises over a meter of v
    closing = fall(low["up"], n) - fall(high["up"], n)
    room = abs(step) / 100 - 0.01 - abs(fall(low["up"], along) - fall(high["up"], along))
    return float(np.clip(room / closing if closing > 0 else 0.4, 0.005, 0.4))


def lay(m, name, up, way, height, outward, under):
    """A surface's box: its top through the edge at a height, its end on the edge or, for the lower one, some way under the other."""
    import mujoco
    import numpy as np
    b, size = m.body(name).id, m.geom_size[m.geom(name).id]
    x = np.cross(way, up)
    x *= math.copysign(1.0, x @ outward)
    m.body_pos[b] = np.array([0.0, 0.0, height]) + x * (size[0] - under) - up * size[2]
    mujoco.mju_mat2Quat(m.body_quat[b], np.stack([x, np.cross(up, x), up], axis=1).flatten())


def world(s):
    """The robot's model in the scenario's world, and the normals of the surfaces it starts and ends on."""
    import mujoco
    import numpy as np
    m, prefix = copy.copy(_robot["m"]), _robot["prefix"]
    out = np.append(edge(s)[0], 0.0)
    near = surface(s.get("near_rise", 0.0), s.get("near_side", 0.0), s)
    far = surface(s.get("far_rise", 0.0), s.get("far_side", 0.0), s)
    climbs = s["step"] > 0
    along, into = edge(s)[1], out if climbs else -out       # into: from the lower surface's own side, under the upper one
    under = overlap({"up": (near if climbs else far)[0], "way": into, "along": along}, {"up": (far if climbs else near)[0]}, s["step"])
    for name, plane, height, outward in (("low" if climbs else "high", near, 0.0, -out), ("high" if climbs else "low", far, s["step"] / 100, out)):
        lay(m, name, *plane, height, outward, under if name == "low" else 0.0)
    if {"load", "ahead", "side"} & set(s):
        rider = m.body(prefix + "rider").id
        m.body_mass[rider] *= s.get("load", 1.0)
        m.body_inertia[rider] *= s.get("load", 1.0)
        m.body_ipos[rider][0] += s.get("ahead", 0.0) / 100
        m.body_ipos[rider][1] -= s.get("side", 0.0) / 100
        m.body_sameframe[rider] = 0
    m.geom_friction[:, 0] *= s.get("grip", 1.0)
    mujoco.mj_setConst(m, mujoco.MjData(m))
    return m, near[0], far[0]


def stand(m, up, short, back=False):
    """The robot in the stance it starts in, straight ahead, or with its back to it, on the near surface, this far (m) short of the edge."""
    import mujoco
    import numpy as np
    d, at = mujoco.MjData(m), m.jnt_qposadr[_robot["free"]]
    d.qpos[:] = _robot["qpos"]
    ahead = np.array([1.0, 0.0, 0.0]) - up[0] * up
    ahead /= np.linalg.norm(ahead) * (-1.0 if back else 1.0)
    mujoco.mju_mat2Quat(d.qpos[at + 3:at + 7], np.stack([ahead, np.cross(up, ahead), up], axis=1).flatten())
    foot = np.array([-short, 0.0, up[0] * short / up[2]])
    boxes = [m.geom(name).id for name in ("low", "high")]

    def in_ground(height):
        d.qpos[at:at + 3] = foot + up * height
        mujoco.mj_forward(m, d)
        return any(c.dist < 0 and (c.geom1 in boxes or c.geom2 in boxes) for c in d.contact[:d.ncon])
    low, high = -0.5, 1.0
    for _ in range(24):
        middle = (low + high) / 2
        low, high = (middle, high) if in_ground(middle) else (low, middle)
    in_ground(high + 0.001)
    return d


def crossing(s, settings, start_cm=START_CM, lines=False, watch=None, settle=SETTLE_S, fps=FPS):
    """One crossing: its row. watch(robot, model, data), where given, is called some sixty times a second."""
    m, up, beyond = world(s)
    d = stand(m, up, (s.get("ride") or start_cm) / 100, back=bool(s.get("ride")) and s.get("stick", 1.0) < 0.0)
    r = _robot["host"].Robot(_robot["library"], m, d, _robot["record"])
    try:
        return cross(r, m, d, s, settings, up, beyond, lines, watch, settle, fps)
    finally:
        r.free()


@functools.lru_cache(maxsize=1)
def tuning():
    """Where the settings of the robot's curb controller are: Gen1's are its config."""
    parts = {c["class"]: c["name"] for c in json.loads(_robot["record"])["pawns"][0]["components"]}
    gen1 = parts.get("RammsRammpGen1CurbController")
    return gen1 + ".Config." if gen1 and "RammsCurbNegotiationController" not in parts else "CurbNegotiation.Tuning."


def ready(r, settings):
    """The robot as every crossing has it: a plan waited for, these settings, its arm held."""
    r.set("Ramms.Curb.PlanInStep", 1)             # a plan is there in the frame it is asked for
    for name, value in settings.items():
        try:
            r.set(tuning() + name[2:] if name.startswith("T.") else "CurbNegotiation.Planner" if name == "planner" else name, value)
        except KeyError:                          # and so it would be for every crossing
            if name == "planner":
                raise SystemExit("there is no planner of crossings '%s'" % value) from None
            raise SystemExit("no setting %s, or not one that takes %s: T.<a field of the tuning>, Component.Property or a console variable" % (name, value)) from None
    for name, value in _robot["controls"].items():
        r.hold(name, value)


def cross(r, m, d, s, settings, up, beyond, lines, watch, settle, fps):
    import mujoco
    import numpy as np
    ready(r, settings)
    if s.get("edge_err") or s.get("step_err"):
        a = math.radians(s.get("approach", 0.0))
        r.seen((0.0, 0.0), (math.cos(a), math.sin(a)), s.get("edge_err", 0.0), 0.0, -s.get("step_err", 0.0))
    r.begin()
    row, over = dict(s), None
    steps, asked, ended = max(1, math.floor(1.0 / fps / m.opt.timestep + 0.5)), None, None       # rounded as Unreal does it: 63 at 16
    looks = max(1, round(60.0 / fps))
    side, turnable, straight, sent = max(-1.0, min(1.0, s.get("steer") or 0.0)), 0, None, {}
    ride, push, hung, late, stood = s.get("ride") or 0.0, min(1.0, max(-1.0, s.get("stick", 1.0))), 0.0, 0.0, 0.0
    if s.get("think"):
        r.set("Ramms.Curb.PlanInStep", 0)
        r.think(s["think"])
    paused, held, left, body_id = 0, None, None, m.jnt_bodyid[_robot["free"]]
    stood_as, before = None, {}                   # how it stood when it was asked, which need not be level; and what it ran into on a ride there
    warned = mujoco.mjtWarning
    bad = {warned.mjWARN_BADQPOS: "came apart", warned.mjWARN_BADQVEL: "came apart", warned.mjWARN_BADQACC: "came apart",
           warned.mjWARN_BADCTRL: "had a motor sent what is no number", warned.mjWARN_CONTACTFULL: "had no room for all its contacts",
           warned.mjWARN_CNSTRFULL: "had no room for all its contacts"}
    slope = math.degrees(math.acos(min(1.0, up[2], beyond[2])))
    while over is None:
        r.tick(1.0 / fps + late)
        now, state, late = d.time, r.state(), 0.0
        if asked is None and ride:
            # Ridden up to it: what the stick is for is the robot's to say, and it begins by itself.
            if now >= settle and held is None:
                r.meter()
                stood_as = d.xmat[body_id].reshape(3, 3).copy()
                r.control("curb.assist", 1.0)
                held = push
                r.control("drive.forward", held)
            speed = np.linalg.norm(d.qvel[m.jnt_dofadr[_robot["free"]]:][:2])
            stood = stood + 1.0 / fps if held is not None and speed < 0.01 else 0.0
            if held is not None and state["phase"] not in _robot["host"].OVER:
                asked, before = now, r.measured()
                r.meter()                         # the crossing's own from here: how the drive mode sets off and steers is not
            elif now - settle > RIDE_S or stood > STOOD_S:
                felt = r.measured()
                wheels = [float(np.dot(w[:2], edge(s)[0])) for w in felt["wheels"]]
                past = sum(at > 0.0 for at in wheels)
                hurt = [say % felt[k] for k, say, most in (("face", "a wheel ran into the curb's face with %.0f N", ROUGH["face"]), ("strike", "it struck the ground with %.0f N", STRUCK_N),
                                                           ("tilt", "it tipped %.0f deg", slope + TIPPED_DEG)) if felt[k] > most]
                if past:
                    hurt.insert(0, "it drove %d of its wheels over the edge" % past)
                return dict(row, verdict="failed" if hurt else "refused", why="%s: %s" % (", ".join(hurt) or "it stopped short", state["line"]),
                            short=round(-100.0 * max(wheels), 1))         # its foremost wheel's center, of the edge
        elif asked is None:
            if now >= settle:
                begun, why = r.negotiate()
                if not begun:
                    return dict(row, verdict="refused", why=why)
                asked = now
                r.meter()
                stood_as = d.xmat[body_id].reshape(3, 3).copy()
        elif ended is None and state["phase"] in _robot["host"].OVER:
            ended = now, state["phase"], state["status"]
            left = d.xpos[body_id].copy()
        if asked is not None:
            # (Once it is over the drive mode has the robot, and the stick is let go; but one still pulled back would be driven by it --
            # as it is meant to be where he called it off on the way there, its legs as they were.)
            if ended is None and held == 0.0 and rider.pauses(s, now - asked) and state["status"].startswith("Paused"):
                paused += 1
            held = rider.ahead(s, now - asked, state, sent) if ended is None else held if held and held < 0.0 and "before any leg" not in ended[2] else None
            if side and ended is None and state.get("can_steer"):
                turnable += 1
                straight = r.measured()["turn"] if straight is None else straight      # how far off it was before it was asked to turn
            to_side = side if turnable and held == 1.0 else 0.0
            r.control("drive.forward", held if held is None else rider.stick(held, to_side) * (push if held > 0.0 else 1.0))
            r.control("drive.turn", to_side if ended is None else None)
        if ended and now - ended[0] >= (AFTER_S if ended[1] == "Done" else 0.5):
            over = ended
        elif asked is not None and now - asked > TIMEOUT_S:
            over = now, "", "it never finished: " + state["status"]
        else:
            for k in range(looks) if watch else ():
                r.step(steps * (k + 1) // looks - steps * k // looks)
                watch(r, m, d)
            if not watch:
                r.step(steps)
            if s.get("hitch") and not hung and asked is not None and now - asked >= s.get("hitch_at", 3.0):
                hung = late = s["hitch"]          # nothing ticks for so long, and the motors go on with what they were last told
                long = max(1, round(late / m.opt.timestep))
                seen = max(1, round(long * looks / steps)) if watch else 0                  # as often as before
                for k in range(seen):
                    r.step(long * (k + 1) // seen - long * k // seen)
                    watch(r, m, d)
                if not watch:
                    r.step(long)
            wrong = next((what for w, what in bad.items() if d.warning[w].number), None if np.isfinite(d.qpos).all() else "came apart")
            if wrong:                             # (MuJoCo starts afresh, or leaves the motors out for a step, and goes on by itself)
                return dict(row, verdict="failed", why="the simulation %s, %.1f s in" % (wrong, now - (asked or 0.0)))
    felt, told = r.measured(), r.crossing(lines)
    if before.get("strike", 0.0) > felt["strike"]:
        felt.update(strike=before["strike"], strike_body=before["strike_body"])
    felt["face"] = max(felt["face"], before.get("face", 0.0))
    stats = told["stats"]
    row.update({k: felt[k] for k in ("margin", "rocked", "clearance", "tilt", "turn", "peak", "shake", "strike", "face", "air_load", "early", "effort", "at_limit", "seat_effort", "seat_at_limit")},
               seconds=round(over[0] - asked, 2), margin_at=round((felt.get("margin_at") or asked) - asked, 2), turned=round(felt["turned"], 3), status=over[2])
    if "MinPlannedMarginCm" in stats:
        row.update(stops=stats["Stops"], plan_margin=stats["MinPlannedMarginCm"], told_margin=stats["MinMeasuredMarginCm"], told_clearance=stats["MinSwingClearanceCm"],
                   holds=stats["Holds"], replans=stats["Replans"], drift=round(stats["LateralDriftCm"], 2))
    else:                                         # RAMMP Gen1's: it plans no margin, and has one speed
        row.update(told_margin=stats["MinStabilityMarginCm"])
    if side:
        row.update(turn=felt["turn"] if straight is None else straight, steered=round(felt["turned"], 1), open=round(turnable / fps, 2))
    if s.get("pause"):
        row.update(paused=0.0 if "in place" in over[2] else round(paused / fps, 2))
    # (Pulled back before a wheel had begun to cross, the crossing is off, and the robot stays where it stands.)
    returned = bool(state.get("backed_out") or (s.get("back") and over[1] == "Aborted" and ("the rider" in over[2] or "stick held back" in over[2])))
    if s.get("back"):
        row.update(sent_back=round(sent["at"], 2) if "at" in sent else None, returned=returned)
        if "no way" in sent:
            row["no_way_back"] = sent["no way"]
        if "no way on" in sent:
            row["no_way_on"] = sent["no way on"]
    why = ""
    if over[1] == "Faulted" and stats.get("CrossingSeconds", 1) == 0 and "refused" in over[2] and felt["tilt"] < slope + UNLEVEL_DEG and felt["strike"] <= STRUCK_N \
            and felt["face"] <= ROUGH["face"]:        # (ridden into the curb first, it has not refused it)
        return dict(row, verdict="refused", why=over[2])
    out = np.append(edge(s)[0], 0.0)
    behind = [w for w in felt["wheels"] if (np.dot(w[:3], out) <= 0.0) != returned]
    body = d.xmat[body_id].reshape(3, 3)
    drove = float(np.linalg.norm((d.xpos[body_id] - left)[:2])) if held and left is not None else 0.0
    # (How the ground's normal lies in the robot, against how it did before: the first robot stands some 1.5 deg nose up.)
    off = math.degrees(math.acos(max(-1.0, min(1.0, float((body.T @ (up if returned else beyond)) @ (stood_as.T @ up))))))
    if over[1] != "Done" and not returned:
        why = over[2]
    elif felt["tilt"] > slope + TIPPED_DEG:
        why = "it tipped %.0f deg" % felt["tilt"]
    elif felt["strike"] > STRUCK_N:
        why = "its %s struck the ground (%.0f N)" % (felt["strike_body"], felt["strike"])
    elif behind:
        why = "it says it is %s, and %d of its wheels are %s the edge" % (("back", len(behind), "past") if returned else ("over", len(behind), "not past"))
    elif drove > DROVE_ON_M:
        why = "it was handed back with the stick pulled back, and went on by %.2f m" % drove
    elif off > slope + UNLEVEL_DEG:
        why = "it ended %.1f deg off the surface it is on" % off
    row.update(verdict="failed" if why else "crossed", why=why)
    rough = [say % abs(row[k]) for k, say in (("rocked", "its center of mass outside its wheels for %.2f s"), ("turn", "it turned %.1f deg"),
                                               ("peak", "its rider pushed at %.1f m/s^2"), ("face", "a wheel run into the curb's face with %.0f N")) if abs(row[k] or 0.0) > ROUGH[k]]
    if row["tilt"] > slope + LEANS_DEG:
        rough.append("it leaned %.1f deg on ground of %.1f" % (row["tilt"], slope))
    if row["clearance"] is not None and row["clearance"] <= 0.0:
        rough.append("a wheel it carried %.1f cm in the ground" % -row["clearance"])
    if rough and not why:
        row["rough"] = ", ".join(rough)
    if lines:
        row.update(log=told["log"], plan=told.get("plan", []), felt=felt)
    return row


def one(job):
    s, settings, start_cm, fps = job
    try:
        return crossing(s, settings, start_cm, fps=fps)
    except Exception as why:                      # what this one asks for cannot be: the others can
        return dict(s, verdict="error", why=repr(why))


def folder(args):
    if not args.scene or not all(os.path.exists(os.path.join(args.scene, f)) for f in ("scene.xml", "robot.json")):
        raise SystemExit("--scene is the robot's folder, with scene.xml and robot.json in it (README.md); there is none in %s" % args.scene)
    return os.path.abspath(args.scene)


@functools.lru_cache(maxsize=1)                   # once a command: all of a search is of the same code
def build():
    import robot
    library = robot.build()
    if os.name == "nt":                           # (one that is loaded cannot be written over there)
        return library
    # Another command that builds it afresh would change it under this one, which loads it anew in every process and round.
    own = tempfile.mkdtemp(prefix="robot_host_")
    atexit.register(shutil.rmtree, own, ignore_errors=True)
    return shutil.copy(library, own)


@functools.lru_cache(maxsize=1)
def notes(where):
    """What the robot's record has that the controllers built here do not take: a setting that is not the robot's any more."""
    begin(take(where), build())
    m = _robot["m"]
    import mujoco
    r = _robot["host"].Robot(_robot["library"], m, mujoco.MjData(m), _robot["record"])
    try:
        return tuple(r.notes())
    finally:
        r.free()


def ask(args):
    """The robot, and the settings it is given, looked at before thousands of crossings are."""
    left = notes(folder(args))
    lost = [n for n in left if n.startswith("CurbNegotiation.")]
    if lost:
        raise SystemExit("the robot's record has what the curb controller built here has not, so this would not be the robot's: %s\nMake its record "
                         "again (mujoco/robot_host/README.md)" % ", ".join(lost))
    if not any("own" in c for c in json.loads(take(folder(args))["record"])["pawns"][0]["components"]):
        print("The robot's record is an old one: it has every setting as it was when it was made, the C++'s own too. One that has been changed there is not tried.")
    return left


def run(work, cores, args):
    """A row for each (scenario, settings), in order, as they are done."""
    import mujoco
    ask(args)
    robot, library = take(folder(args)), build()
    given = START_CM if args.start_cm is None else args.start_cm, FPS if args.fps is None else args.fps
    trial = _robot["host"].Robot(library, _robot["m"], mujoco.MjData(_robot["m"]), _robot["record"])
    try:
        for settings in {json.dumps(x, sort_keys=True): x for _, x in work}.values():
            ready(trial, settings)
    finally:
        trial.free()
    with tempfile.TemporaryDirectory() as there:  # compiled once, and small to load: a process of a hundred MB or two, not of a whole one
        model = os.path.join(there, "robot.mjb")
        mujoco.mj_saveModel(robot["m"], model)
        yield from processes.each(one, [(s, settings, *given) for s, settings in work], cores, begin, (dict(robot, m=model), library))


LANE = (-2.6, 3.2, 1.2)                           # what is drawn of a crossing's ground: from, to, and to either side of the way (m)
COLORS = {"near": (0.035, 0.035, 0.04), "crossed": (0.03, 0.12, 0.05), "rough": (0.30, 0.14, 0.01), "failed": (0.28, 0.02, 0.015), "refused": (0.04, 0.07, 0.18), "error": (0.2, 0.2, 0.2)}


def drawn_ground(s, how):
    """A crossing's two surfaces as recording.py has them: the lane cut at the edge, each side at its height and slope."""
    import recording
    n = edge(s)[0]
    lane = [(LANE[0], -LANE[2]), (LANE[1], -LANE[2]), (LANE[1], LANE[2]), (LANE[0], LANE[2])]
    out = []
    for past, up, height, color in ((-1.0, surface(s.get("near_rise", 0.0), s.get("near_side", 0.0), s)[0], 0.0, "near"),
                                    (1.0, surface(s.get("far_rise", 0.0), s.get("far_side", 0.0), s)[0], s["step"] / 100, how)):
        side, corners = [past * (n[0] * x + n[1] * y) for x, y in lane], []
        for k, (x, y) in enumerate(lane):         # the lane's corners on this side of the edge, and where its sides cross it
            u, (x2, y2) = side[k - 1], lane[k - 1]
            if (u < 0) != (side[k] < 0):
                t = u / (u - side[k])
                corners.append((x2 + t * (x - x2), y2 + t * (y - y2)))
            if side[k] >= 0:
                corners.append((x, y))
        if len(corners) >= 3:
            top = [(x, y, height - (up[0] * x + up[1] * y) / up[2]) for x, y in corners]
            out.append(recording.ground(top, min(0.0, s["step"] / 100) - 0.35, COLORS[color]))
    return out


def one_filmed(job):
    """one(), and with it where the robot's bodies were from half a second before it was asked on."""
    import numpy as np
    import recording
    s, settings, start_cm, fps = job
    frames, times, bodies = [], [], recording.Bodies(_robot["m"], _robot["prefix"])

    def watch(robot, m, d):
        if d.time >= SETTLE_S - 0.5 and (not times or d.time - times[-1] > 0.024):      # every other look: some thirty a second
            frames.append(bodies.now(d))
            times.append(d.time)
    try:
        row = crossing(s, settings, start_cm, fps=fps, watch=watch)
    except Exception as why:
        return dict(s, verdict="error", why=repr(why)), None
    row.pop("rough", None) if row["verdict"] != "crossed" else None
    return row, dict(poses=np.array(frames), seconds=times[-1] - times[0], ground=drawn_ground(s, "rough" if row.get("rough") else row["verdict"])) if len(frames) > 1 else None


def film(work, cores, args):
    """(row, its poses and ground) for each (scenario, settings), in order, and the names of the bodies. The poses of all are brought to one rate."""
    import mujoco
    import numpy as np
    ask(args)
    robot, library = take(folder(args)), build()
    given = START_CM if args.start_cm is None else args.start_cm, FPS if args.fps is None else args.fps
    import recording
    names = recording.Bodies(robot["m"], robot["prefix"]).names
    with tempfile.TemporaryDirectory() as there:
        model = os.path.join(there, "robot.mjb")
        mujoco.mj_saveModel(robot["m"], model)
        got = list(processes.each(one_filmed, [(s, settings, *given) for s, settings in work], cores, begin, (dict(robot, m=model), library)))
    rate = [round((len(f["poses"]) - 1) / f["seconds"], 2) for _, f in got if f]
    if rate and max(rate) - min(rate) > 0.5:
        raise SystemExit("their frames are not of one rate: %s to %s" % (min(rate), max(rate)))
    return got, names, float(np.median(rate)) if rate else 0.0


def show(scenario, settings, args):
    """One crossing in full: its row, its plan, what the controller logged, and what was measured."""
    begin(take(folder(args)), build())
    window = None
    if args.unreal:
        import in_unreal
        window = in_unreal.Window(scenario, _robot["m"], _robot["prefix"], speed=args.speed)
    try:
        row = crossing(scenario, settings, START_CM if args.start_cm is None else args.start_cm, lines=True, watch=window, fps=FPS if args.fps is None else args.fps)
    finally:
        if window:
            window.close()
    out = ["%s: %s %s" % (scenario, row["verdict"], row["why"]), ""] + row.pop("plan", []) + [""] + row.pop("log", [])
    return row, "\n".join(out + ["", json.dumps(row)])


def about(args):
    """What was tried, for the report."""
    import mujoco
    plugins = {name: gen2.commit(os.path.join(ROOT, "Plugins", path), "Source") for name, path in (("ramms-mujoco-support", "RammsMujocoSupport"), ("ramms-control", "RammsControl"))}
    out = {"robot": os.path.basename(folder(args)), "its model": gen2.print_of(os.path.join(folder(args), "scene.xml")), "its record": gen2.print_of(os.path.join(folder(args), "robot.json")),
           "mujoco": mujoco.__version__, "ramms-core": gen2.commit(gen2.CORE, "Source", "Tools"), **plugins,
           "ramms-sim": gen2.commit(ROOT, "mujoco/robot_host", "Scripts/curb_bench")}
    left = ask(args)
    if left:
        out["not taken from its record"] = ", ".join(left)
    return out
