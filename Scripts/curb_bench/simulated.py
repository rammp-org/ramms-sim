"""A robot's own controllers on its full model in MuJoCo, one crossing a core: everything between the rider's stick and the motors is
RAMMS's own code (mujoco/robot_host), and everything from the motors on is MuJoCo's.

A crossing goes as in the editor's curb runner. The robot stands before the curb, is asked to cross it, finds it by its own traces,
plans, and crosses with the stick held forward. What it sees can be off from what is there (edge_err, step_err), it does not know its
rider, and its ticks come sixteen a second.

The robot comes from a folder with scene.xml (Scripts/headless/export_scene.py) and robot.json (mujoco/robot_host/record_robot.py).
Needs mujoco and numpy, and a C++ compiler and CMake the first time.
"""

import copy
import json
import math
import os
import sys
import tempfile

import gen2
import processes

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
HOST = os.path.join(ROOT, "mujoco", "robot_host")

NAME = "simulated"
RANGES = {"step": (4.0, 20.0), "approach": (-30.0, 30.0), "load": (0.6, 1.4), "ahead": (-5.0, 5.0), "side": (-3.0, 3.0), "grip": (0.6, 1.0),
          "edge_err": (-1.5, 1.5), "step_err": (-1.0, 1.0)}
IGNORES = ("entry",)
# The settings most worth a search, and where to look: tuning fields (T.) of the curb controller.
SETTINGS = {"T.DriveSpeed": (25.0, 50.0), "T.LegSpeed": (20.0, 45.0), "T.Acceleration": (30.0, 90.0), "T.Deceleration": (30.0, 90.0),
            "T.SwingClearance": (1.5, 4.0), "T.FaceMargin": (2.0, 5.0), "T.LandingOverlap": (4.0, 9.0), "T.MinStabilityMargin": (2.0, 7.0)}

FRAME_S, STEPS_S = 0.0625, 0.063                  # a frame's ticks are told the first and its physics takes the second, as the editor's
SETTLE_S = 2.0                                    # standing, before it is asked
AFTER_S = 1.5                                     # after it says it is done: the legs handed back
TIMEOUT_S = 60.0
START_CM = 180.0                                  # from the robot's origin to the edge, along its way
TIPPED_DEG = 15.0                                 # over the surfaces' own slope
STRUCK_N = 20.0                                   # what is no wheel, on the ground harder than this
BOX = (3.0, 4.0, 0.5)                             # half a surface's box (m)

_robot = {}


def add_arguments(parser):
    parser.add_argument("--scene", help="simulated: the robot's folder (scene.xml and robot.json)")
    parser.add_argument("--start-cm", type=float, default=START_CM, help="simulated: from the robot's origin to the edge (default %(default)g)")
    parser.add_argument("--unreal", action="store_true", help="simulated, show: drawn in a running editor as it goes (in_unreal.py)")
    parser.add_argument("--speed", type=float, default=1.0, help="simulated, show --unreal: by the clock (default %(default)g)")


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
    sys.path.insert(0, HOST)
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
    names = ("low", "high") if s["step"] > 0 else ("high", "low")
    for name, plane, height, outward in ((names[0], near, 0.0, -out), (names[1], far, s["step"] / 100, out)):
        lay(m, name, *plane, height, outward, 0.4 if name == "low" else 0.0)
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


def stand(m, up, short):
    """The robot in the stance it starts in, straight ahead, on the near surface, this far (m) short of the edge."""
    import mujoco
    import numpy as np
    d, at = mujoco.MjData(m), m.jnt_qposadr[_robot["free"]]
    d.qpos[:] = _robot["qpos"]
    ahead = np.array([1.0, 0.0, 0.0]) - up[0] * up
    ahead /= np.linalg.norm(ahead)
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


def crossing(s, settings, start_cm=START_CM, lines=False, watch=None, settle=SETTLE_S):
    """One crossing: its row. watch(robot, model, data), where given, is called four times a frame, a sixtieth of a second apart or so."""
    m, up, beyond = world(s)
    d = stand(m, up, start_cm / 100)
    r = _robot["host"].Robot(_robot["library"], m, d, _robot["record"])
    try:
        return cross(r, m, d, s, settings, min(up[2], beyond[2]), lines, watch, settle)
    finally:
        r.free()


def cross(r, m, d, s, settings, upright, lines, watch, settle):
    import numpy as np
    r.set("Ramms.Curb.PlanInStep", 1)             # a plan is waited for: the same crossing is the same every time
    for name, value in settings.items():
        try:
            r.set("CurbNegotiation.Tuning." + name[2:] if name.startswith("T.") else name, value)
        except KeyError:                          # and so it would be for every crossing
            raise SystemExit("no setting %s, or not one that takes %s: T.<a field of the tuning>, Component.Property or a console variable" % (name, value))
    for name, value in _robot["controls"].items():
        r.hold(name, value)
    if s.get("edge_err") or s.get("step_err"):
        a = math.radians(s.get("approach", 0.0))
        r.seen((0.0, 0.0), (math.cos(a), math.sin(a)), s.get("edge_err", 0.0), 0.0, -s.get("step_err", 0.0))
    r.begin()
    row, over = dict(s), None
    steps, asked, ended = max(1, round(STEPS_S / m.opt.timestep)), None, None
    slope = math.degrees(math.acos(min(1.0, upright)))
    while over is None:
        r.tick(FRAME_S)
        now, state = d.time, r.state()
        if asked is None:
            if now >= settle:
                begun, why = r.negotiate()
                if not begun:
                    return dict(row, verdict="refused", why=why)
                asked = now
                r.meter()
        elif ended is None and state["phase"] in _robot["host"].OVER:
            ended = now, state["phase"], state["status"]
        if asked is not None:
            r.control("drive.forward", 1.0 if ended is None else None)
        if ended and now - ended[0] >= (AFTER_S if ended[1] == "Done" else 0.5):
            over = ended
        elif asked is not None and now - asked > TIMEOUT_S:
            over = now, "", "it never finished: " + state["status"]
        else:
            for k in range(4) if watch else ():
                r.step(steps * (k + 1) // 4 - steps * k // 4)
                watch(r, m, d)
            if not watch:
                r.step(steps)
            if not np.isfinite(d.qpos).all():
                over = now, "", "the simulation came apart"
    felt, told = r.measured(), r.crossing(lines)
    stats = told["stats"]
    row.update({k: felt[k] for k in ("margin", "rocked", "tilt", "peak", "shake", "effort", "at_limit", "seat_effort", "seat_at_limit")},
               seconds=round(over[0] - asked, 2), clearance=stats["MinSwingClearanceCm"], stops=stats["Stops"], plan_margin=stats["MinPlannedMarginCm"],
               told_margin=stats["MinMeasuredMarginCm"], holds=stats["Holds"], replans=stats["Replans"], drift=round(stats["LateralDriftCm"], 2), status=over[2])
    why = ""
    if over[1] == "Faulted" and stats["CrossingSeconds"] == 0 and "refused" in over[2]:
        return dict(row, verdict="refused", why=over[2])
    if over[1] != "Done":
        why = over[2]
    elif felt["tilt"] > slope + TIPPED_DEG:
        why = "it tipped %.0f deg" % felt["tilt"]
    elif felt["strike"] > STRUCK_N:
        why = "its %s struck the ground (%.0f N)" % (felt["strike_body"], felt["strike"])
    row.update(verdict="failed" if why else "crossed", why=why)
    if lines:
        row.update(log=told["log"], plan=told["plan"], felt=felt)
    return row


def one(job):
    s, settings, start_cm = job
    try:
        return crossing(s, settings, start_cm)
    except Exception as why:                      # what this one asks for cannot be: the others can
        return dict(s, verdict="error", why=repr(why))


def folder(args):
    if not args.scene or not all(os.path.exists(os.path.join(args.scene, f)) for f in ("scene.xml", "robot.json")):
        raise SystemExit("--scene is the robot's folder, with scene.xml and robot.json in it (README.md)")
    return os.path.abspath(args.scene)


def build():
    sys.path.insert(0, HOST)
    import robot
    return robot.build()


def run(work, cores, args):
    """A row for each (scenario, settings), in order, as they are done."""
    import mujoco
    robot, library = take(folder(args)), build()
    with tempfile.TemporaryDirectory() as there:  # compiled once, and small to load: a process of a hundred MB or two, not of a whole one
        model = os.path.join(there, "robot.mjb")
        mujoco.mj_saveModel(robot["m"], model)
        yield from processes.each(one, [(s, settings, args.start_cm) for s, settings in work], cores, begin, (dict(robot, m=model), library))


def show(scenario, settings, args):
    """One crossing in full: its plan, what the controller logged, and what was measured."""
    begin(take(folder(args)), build())
    window = None
    if args.unreal:
        import in_unreal
        window = in_unreal.Window(scenario, _robot["m"], _robot["prefix"], speed=args.speed)
    row = crossing(scenario, settings, args.start_cm, lines=True, watch=window)
    if window:
        window.close()
    out = ["%s: %s %s" % (scenario, row["verdict"], row["why"]), ""] + row.pop("plan", []) + [""] + row.pop("log", [])
    return "\n".join(out + ["", json.dumps(row)])


def about(args):
    """What was tried, for the report."""
    import mujoco
    return {"robot": os.path.basename(folder(args)), "mujoco": mujoco.__version__, "ramms-core": gen2.commit(gen2.CORE)}
