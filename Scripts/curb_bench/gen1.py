"""RAMMP Gen1's rolling curb sequence on the full robot in MuJoCo, one crossing a core: mujoco/rammp_gen1/curb_sequence.py, the
reference of the Unreal Gen1 curb controller (URammsRammpGen1CurbController), run whole and unchanged.

The sequence is told the scenario's step and that the edge is square to it and where it should be. The world it runs in has the
scenario's errors, rider and grip. Needs mujoco and numpy.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))

NAME = "gen1"
RANGES = {"step": (4.0, 15.0), "approach": (-8.0, 8.0), "load": (0.6, 1.4), "ahead": (-5.0, 5.0), "side": (-3.0, 3.0), "grip": (0.6, 1.0),
          "edge_err": (-1.5, 1.5), "step_err": (-0.5, 0.5)}
IGNORES = ("near_rise", "near_side", "far_rise", "far_side", "entry")
# curb_sequence.py's own numbers (m, s), and where to look for better ones. The Unreal controller's FRammsRammpGen1CurbConfig has
# the same in cm: CrawlSpeedCmS, ApproachSpeedCmS, BlendNearCm, BlendAccelCmS2, BlendStopGain, BlendClearCm, BlendLeadUpCm,
# BlendLeadDownCm, LandMarginCm, ClearanceCm.
SETTINGS = {"CRAWL": (0.08, 0.30), "APPROACH": (0.15, 0.40), "APPROACH_NEAR": (0.10, 0.60), "ACCEL": (0.2, 1.0), "STOP_GAIN": (1.0, 4.0),
            "CLEAR": (0.005, 0.03), "LEAD_UP": (0.0, 0.35), "LEAD_DOWN": (0.0, 0.35), "LAND": (0.06, 0.16), "clearance": (0.015, 0.045)}
STANCES = {"reference": (0.0, 0.0, 0.0), "outdoor": (-14.0, 9.0, 0.0)}
CLEARANCE = 0.03                                  # curb_sequence.py's --clearance

_sequence = None


def add_arguments(parser):
    parser.add_argument("--stance", default="both", choices=["both", *STANCES], help="gen1: the stance it starts from (both: every other one)")


def load():
    """curb_sequence, once a process: with the rear's table, the slowest of what it sets up, worked out once too."""
    global _sequence
    if _sequence is None:
        sys.path.insert(0, os.path.join(ROOT, "mujoco", "rammp_gen1"))
        import curb_sequence
        table, make = [], curb_sequence.Crossing.rear_table

        def once(crossing):
            if not table:
                table.append(make(crossing))
            return table[0]
        curb_sequence.Crossing.rear_table = once
        _sequence = curb_sequence
    return _sequence


def world(cx, s):
    """The scenario's world, in a crossing made for its real step: the rider, the grip, and where the curb is."""
    import mujoco
    import numpy as np
    CS, m = _sequence, cx.m
    rider = m.geom_bodyid[m.geom("rider").id]
    if m.body(rider).name in ("chassis", "world"):
        raise RuntimeError("the rider is not a body of its own")
    load = s.get("load", 1.0)
    m.body_mass[rider] *= load
    m.body_inertia[rider] *= load
    m.body_ipos[rider][0] += s.get("ahead", 0.0) / 100
    m.body_ipos[rider][1] -= s.get("side", 0.0) / 100                           # MuJoCo's y is to the left
    m.body_sameframe[rider] = 0
    for g in range(m.ngeom):
        if m.geom_bodyid[g] in cx.support or g in cx.world:
            m.geom_friction[g][0] *= s.get("grip", 1.0)
    turn, edge = -math.radians(s.get("approach", 0.0)), CS.FACE + s.get("edge_err", 0.0) / 100
    quat = np.array([math.cos(turn / 2), 0.0, 0.0, math.sin(turn / 2)])
    for name in ("curb", "edge_probe"):                                          # about the point of the edge straight ahead
        g = m.geom(name).id
        back = m.geom_pos[g][0] - CS.FACE
        m.geom_pos[g][:2] = edge + back * math.cos(turn), back * math.sin(turn)
        was = m.geom_quat[g].copy()
        mujoco.mju_mulQuat(m.geom_quat[g], quat, was)
        m.geom_sameframe[g] = 0
    m.geom_size[m.geom("curb").id][1] = 4.0                                      # wide enough for the robot when it is turned
    g = m.geom("curb").id
    m.geom_rbound[g] = float(np.linalg.norm(m.geom_size[g]))
    m.geom_aabb[g][3:] = m.geom_size[g]
    # What MuJoCo sorts contacts out by in its middle phase is from the curb as it was compiled.
    m.opt.disableflags |= mujoco.mjtDisableBit.mjDSBL_MIDPHASE
    mujoco.mj_setConst(m, mujoco.MjData(m))
    cx.weight = m.body_subtreemass[m.body("chassis").id] * 9.81


def crossing(s, settings, stance):
    """The scenario's crossing, ready to go."""
    CS = load()
    for name in SETTINGS:
        if hasattr(CS, name):                     # what the last one changed is put back
            setattr(CS, name, settings.get(name, _defaults()[name]))
    told = abs(s["step"]) / 100
    up = s["step"] > 0
    real = told + (1 if up else -1) * s.get("step_err", 0.0) / 100
    cx = CS.Crossing("powered_front", "up" if up else "down", real, settings.get("clearance", CLEARANCE), STANCES[stance])
    cx.h = told
    world(cx, s)
    return cx


_were = {}


def _defaults():
    if not _were:
        _were.update({n: getattr(_sequence, n) for n in SETTINGS if hasattr(_sequence, n)})
    return _were


def one(job):
    s, settings, stance = job
    row = dict(s, stance=stance)
    load(), _defaults()
    try:
        cx = crossing(s, settings, stance)
    except RuntimeError as why:                   # it says so before it moves
        return dict(row, verdict="refused", why=str(why))
    except Exception as why:
        return dict(row, verdict="error", why=repr(why))
    why = ""
    try:
        cx.climb_blended() if s["step"] > 0 else cx.descend_blended()
    except RuntimeError as stopped:
        why = "%s: %s" % (cx.label, stopped)
    M = cx.meter
    began = getattr(M, "t0", cx.d.time)
    row.update(seconds=getattr(M, "t1", cx.d.time) - began, sim_seconds=cx.d.time, margin=M.min_margin[0] * 100, clearance=M.min_clear[0] * 100,
               tilt=max(M.max_pitch, M.max_roll), stops=M.stops, peak=M.peak["mag"], shake=math.sqrt(M.sum_a2 / M.n_a) if M.n_a else 0.0)
    if not why and cx.strikes:
        why = "it struck: " + ", ".join(sorted(map(str, cx.strikes))[:3])
    if not why and row["margin"] <= 0:
        why = "its center of mass left its wheels"
    return dict(row, verdict="failed" if why else "crossed", why=why)


def stance_of(s, args):
    return args.stance if args.stance != "both" else ("reference", "outdoor")[s["id"] % 2 if isinstance(s["id"], int) else 0]


def run(work, cores, args):
    """A row for each (scenario, settings), in order, as they are done."""
    from multiprocessing import get_context
    unknown = {name for _, settings in work for name in settings} - set(SETTINGS)
    if unknown:
        raise SystemExit("gen1 has no setting %s (there are %s)" % (", ".join(sorted(unknown)), ", ".join(SETTINGS)))
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):    # a process a core is all of them
        os.environ.setdefault(name, "1")
    with get_context("spawn").Pool(min(cores, len(work)), load) as pool:
        yield from pool.imap(one, [(s, settings, stance_of(s, args)) for s, settings in work])


def show(scenario, settings, args):
    """One crossing in full: what it logged, and what was measured."""
    stance = stance_of(scenario, args)
    load(), _defaults()
    row = one((scenario, settings, stance))
    out = ["%s, from the %s stance: %s %s" % (scenario, stance, row["verdict"], row["why"]), ""]
    try:
        cx = crossing(scenario, settings, stance)
        cx.climb_blended() if scenario["step"] > 0 else cx.descend_blended()
    except RuntimeError as why:
        out.append(str(why))
    return "\n".join(out + [str(line) for line in cx.log] + cx.meter.summary())


def about(args):
    import mujoco
    return {"stance": args.stance, "mujoco": mujoco.__version__}
