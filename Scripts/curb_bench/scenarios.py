"""The crossings a planner is tried on: the same for every planner, so that their rows can be laid side by side.

A scenario is a dict of the keys below, plus "id". Scenario k of a seed is the same however many are asked for, so a longer run
holds the shorter one. Only the standard library.
"""

import itertools
import random

# key: (unit, what a planner takes it for when it is left out, what it is)
KEYS = {
    "step": ("cm", None, "the curb's height, + to climb, - to go down"),
    "approach": ("deg", 0.0, "the edge off square to the way the robot goes"),
    "near_rise": ("deg", 0.0, "the near surface's slope towards the edge, + rising"),
    "near_side": ("deg", 0.0, "the near surface's slope along the edge"),
    "far_rise": ("deg", 0.0, "the far surface's slope away from the edge, + rising"),
    "far_side": ("deg", 0.0, "the far surface's slope along the edge"),
    "entry": ("cm/s", 0.0, "the speed it comes in at"),
    "load": ("x", 1.0, "the rider's mass, by the standard one"),
    "ahead": ("cm", 0.0, "how far ahead of the standard place the rider sits"),
    "side": ("cm", 0.0, "how far to the right"),
    "grip": ("x", 1.0, "the wheels' friction, by the standard one"),
    "edge_err": ("cm", 0.0, "how much further away the edge is than the robot is told"),
    "step_err": ("cm", 0.0, "how much higher the far surface is than it is told"),
}
DIRS = ("up", "down", "both")


def parse_range(text):
    """'4:15' -> (4, 15); '10' -> (10, 10)."""
    parts = [float(p) for p in text.split(":")]
    if len(parts) > 2 or parts[0] > parts[-1]:
        raise ValueError("%r is not LOW:HIGH" % text)
    return parts[0], parts[-1]


def check(ranges, dirs):
    unknown = set(ranges) - set(KEYS)
    if unknown:
        raise ValueError("no scenario key %s (there are %s)" % (", ".join(sorted(unknown)), ", ".join(KEYS)))
    if "step" not in ranges or ranges["step"][0] <= 0:
        raise ValueError("step's range is of heights: over 0, and --dirs says which way")
    if dirs not in DIRS:
        raise ValueError("dirs is one of %s" % ", ".join(DIRS))


def one(ranges, dirs, seed, k):
    """Scenario k of a seed."""
    rng = random.Random("%s/%d" % (seed, k))
    out = {"id": k}
    for key in KEYS:                              # in one order, whatever order the ranges come in
        u = rng.random()                          # drawn for a key left out too, so that adding one leaves the others be
        if key in ranges:
            low, high = ranges[key]
            out[key] = round(low + (high - low) * u, 4)
    down = rng.random() < 0.5
    if dirs == "down" or (dirs == "both" and down):
        out["step"] = -out["step"]
    return out


def sample(ranges, dirs, n, seed=1):
    check(ranges, dirs)
    return [one(ranges, dirs, seed, k) for k in range(n)]


def grid(ranges, dirs, sizes):
    """Every combination: sizes[key] values evenly over ranges[key], keys without a size at the middle of theirs."""
    check(ranges, dirs)
    values = []
    for key in KEYS:
        if key not in ranges:
            continue
        low, high = ranges[key]
        n = sizes.get(key, 1)
        values.append([(key, round(low + (high - low) * (i / (n - 1) if n > 1 else 0.5), 4)) for i in range(n)])
    out = []
    for sign in {"up": (1,), "down": (-1,), "both": (1, -1)}[dirs]:
        for combination in itertools.product(*values):
            scenario = dict(combination, id=len(out))
            scenario["step"] *= sign
            out.append(scenario)
    return out


def near(scenario, ranges, rng, reach, k):
    """One much like it: every key moved by a share (reach) of its range or so, kept in it."""
    out = {"id": k}
    for key, (low, high) in ranges.items():
        was = abs(scenario[key]) if key == "step" else scenario[key]
        out[key] = round(min(high, max(low, was + rng.gauss(0, reach) * (high - low))), 4)
    out["step"] *= -1 if scenario["step"] < 0 else 1
    return out
