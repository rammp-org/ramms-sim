"""RAMMP Gen1's rolling curb sequence on the full robot in MuJoCo, one crossing a core: mujoco/rammp_gen1/curb_sequence.py, the
reference of the Unreal Gen1 curb controller (URammsRammpGen1CurbController), run whole and unchanged.

The sequence is told the scenario's step and that the edge is square to it and where it should be. The world it runs in has the
scenario's errors, rider and grip. Needs mujoco and numpy.
"""

import math
import os
import sys

import processes
import scenarios as S
from gen2 import commit

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))

NAME = "gen1"
RANGES = {"step": (4.0, 15.0), "approach": (-8.0, 8.0), "load": (0.6, 1.4), "ahead": (-5.0, 5.0), "side": (-3.0, 3.0), "grip": (0.6, 1.0),
          "edge_err": (-1.5, 1.5), "step_err": (-0.5, 0.5), "stance": ("reference", "outdoor")}
IGNORES = ("near_rise", "near_side", "far_rise", "far_side", "entry", "steer", "pause", "pause_for", "back", "again", "ride", "stick", "think", "hitch", "hitch_at")
# curb_sequence.py's own numbers (m, s), and where to look for better ones. The Unreal controller's FRammsRammpGen1CurbConfig has
# the same in cm: CrawlSpeedCmS, ApproachSpeedCmS, BlendNearCm, BlendAccelCmS2, BlendStopGain, BlendClearCm, BlendLeadUpCm,
# BlendLeadDownCm, LandMarginCm, ClearanceCm.
SETTINGS = {"CRAWL": (0.08, 0.30), "APPROACH": (0.15, 0.40), "APPROACH_NEAR": (0.10, 0.60), "ACCEL": (0.2, 1.0), "STOP_GAIN": (1.0, 4.0),
            "CLEAR": (0.005, 0.03), "LEAD_UP": (0.0, 0.35), "LEAD_DOWN": (0.0, 0.35), "LAND": (0.06, 0.16), "clearance": (0.015, 0.045)}
STANCES = {"reference": (0.0, 0.0, 0.0), "outdoor": (-14.0, 9.0, 0.0)}
CLEARANCE = 0.03                                  # curb_sequence.py's --clearance

_sequence = None


def add_arguments(parser):
    pass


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


def crossing(s, settings):
    """The scenario's crossing, ready to go."""
    CS = load()
    for name in SETTINGS:
        if hasattr(CS, name):                     # what the last one changed is put back
            setattr(CS, name, settings.get(name, _defaults()[name]))
    cx = CS.Crossing("powered_front", "up" if s["step"] > 0 else "down", abs(s["step"]) / 100, settings.get("clearance", CLEARANCE),
                     STANCES[s.get("stance", "reference")])
    cx.h = abs(S.told(s)) / 100
    world(cx, s)
    return cx


_were = {}


def _defaults():
    if not _were:
        _were.update({n: getattr(_sequence, n) for n in SETTINGS if hasattr(_sequence, n)})
    return _were


def one(job, seen=None):
    """A crossing's row. seen, where given, gets the crossing itself."""
    s, settings = job
    try:
        load(), _defaults()
        cx = crossing(s, settings)
        if seen is not None:
            seen.append(cx)
        return cross(cx, s)
    except Exception as why:                      # what this one asks for cannot be: the others can
        return dict(s, verdict="error", why=repr(why))


def cross(cx, s):
    row, why = dict(s), ""
    try:
        cx.climb_blended() if s["step"] > 0 else cx.descend_blended()
    except RuntimeError as stopped:
        if cx.d.time == getattr(cx.meter, "t0", cx.d.time):       # it says so before it moves
            return dict(row, verdict="refused", why=str(stopped))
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


def run(work, cores, args):
    """A row for each (scenario, settings), in order, as they are done."""
    unknown = {name for _, settings in work for name in settings} - set(SETTINGS)
    if unknown:
        raise SystemExit("gen1 has no setting %s (there are %s)" % (", ".join(sorted(unknown)), ", ".join(SETTINGS)))
    words = {"%s=%s" % (k, v) for _, settings in work for k, v in settings.items() if isinstance(v, str)}
    if words:
        raise SystemExit("not a number: %s" % ", ".join(sorted(words)))
    yield from processes.each(one, work, cores, load)


def fit(ranges, args):
    unknown = set(ranges.get("stance", ())) - set(STANCES)
    if unknown:
        raise SystemExit("gen1 has no stance %s (there are %s)" % (", ".join(sorted(unknown)), ", ".join(STANCES)))
    return ranges


def show(scenario, settings, args):
    """One crossing in full: its row, and what it logged and was measured."""
    seen = []
    row = one((scenario, settings), seen)
    out = ["%s: %s %s" % (scenario, row["verdict"], row["why"]), ""]
    for cx in seen:
        out += [str(line) for line in cx.log] + (cx.meter.summary() if row["verdict"] in ("crossed", "failed") else [])
    return row, "\n".join(out)


def about(args):
    import mujoco
    return {"mujoco": mujoco.__version__, "ramms-sim": commit(ROOT, "mujoco/rammp_gen1", "Scripts/curb_bench")}
