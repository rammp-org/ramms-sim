"""The crossings a planner is tried on: the same for every planner, so that their rows can be laid side by side.

A scenario is a dict of the keys below, plus "id". Scenario k of a seed is the same however many are asked for, so a longer run
holds the shorter one, and what it has for one key does not change with the others there are. Only the standard library.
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
    "stance": ("", None, "gen1: the stance it starts from"),
    "steer": ("x", 0.0, "the rider's stick to the side, once the crossing can be steered out of: -1 all the way left, 1 right"),
    "pause": ("s", 0.0, "how long into it the rider lets go of the stick for a while, and then goes on; 0: never"),
    "pause_for": ("s", 2.0, "for how long he lets go of it then"),
    "back": ("s", 0.0, "how long into it the rider lets go of the stick, and a second later pulls it back to be taken back; 0: never"),
    "again": ("s", 0.0, "how long after it began to go back the rider pushes the stick forward again; 0: never"),
    "ride": ("cm", 0.0, "ridden up to the curb from so far off, curb assist on and the stick held, instead of asked to cross where it stands"),
    "stick": ("x", 1.0, "how far forward the rider holds the stick; below 0, on a ride: back, the robot with its back to the curb"),
    "think": ("s", 0.0, "how long a plan takes that is asked for ahead of time; 0: none"),
    "hitch": ("s", 0.0, "how long one frame on the way takes in which the physics goes on by itself; 0: there is none"),
    "hitch_at": ("s", 3.0, "how long into the crossing that is"),
}
CHOICES = ("stance",)                             # a range of these is the names to choose from
NEEDS = {"pause_for": "pause", "again": "back", "think": "ride", "hitch_at": "hitch"}    # and what there has to be a range of too, for these to be of any use
DIRS = ("up", "down", "both")
LEAST_STEP = 1.0                                  # cm: less is no curb, or a height in meters


class Wrong(ValueError):
    """What was asked for cannot be, and why."""


def parse_range(text, key=""):
    """'4:15' -> (4, 15); '10' -> (10, 10); and for a choice 'a,b' -> ('a', 'b')."""
    if key in CHOICES:
        return tuple(text.split(","))
    try:
        parts = [float(p) for p in text.split(":")]
    except ValueError:
        parts = []
    if not 1 <= len(parts) <= 2 or not all(-1e6 < p < 1e6 for p in parts) or parts[0] > parts[-1]:
        raise Wrong("%s%r is not LOW:HIGH" % (key + "=" if key else "", text))
    return parts[0], parts[-1]


def check(ranges, dirs):
    unknown = set(ranges) - set(KEYS)
    if unknown:
        raise Wrong("no scenario key %s (there are %s)" % (", ".join(sorted(unknown)), ", ".join(KEYS)))
    if "step" not in ranges or ranges["step"][0] < LEAST_STEP:
        raise Wrong("step's range is of heights in cm, from %g up (--dirs says which way)" % LEAST_STEP)
    for key, whose in NEEDS.items():
        if key in ranges and whose not in ranges:
            raise Wrong("%s is nothing without %s: --range %s=LOW:HIGH" % (key, whose, whose))
    early = sorted(key for key in ranges if KEYS[key][0] == "s" and ranges[key][0] < 0)
    if early:
        raise Wrong("%s's range is of seconds, from 0 up" % early[0])
    if dirs not in DIRS:
        raise Wrong("dirs is one of %s" % ", ".join(DIRS))


def drawn(seed, k, key):
    """A number from 0 to 1 for one key of one scenario, whatever other keys there are."""
    return random.Random("%s/%s/%s" % (seed, k, key)).random()


def one(ranges, dirs, seed, k):
    """Scenario k of a seed."""
    out = {"id": k}
    for key in KEYS:                              # in one order, whatever order the ranges come in
        if key in CHOICES and key in ranges:
            out[key] = ranges[key][int(drawn(seed, k, key) * len(ranges[key]))]
        elif key in ranges:
            low, high = ranges[key]
            out[key] = round(low + (high - low) * drawn(seed, k, key), 4)
    if dirs == "down" or (dirs == "both" and drawn(seed, k, "down") < 0.5):
        out["step"] = -out["step"]
    return out


def sample(ranges, dirs, n, seed=1):
    check(ranges, dirs)
    return [one(ranges, dirs, seed, k) for k in range(n)]


def grid(ranges, dirs, sizes):
    """Every combination: sizes[key] values evenly over ranges[key], keys without a size at the middle of theirs, and every choice."""
    check(ranges, dirs)
    lost = sorted(set(sizes) - set(ranges))
    if lost:
        raise Wrong("no range to go through for %s: --range %s=LOW:HIGH" % (", ".join(lost), lost[0]))
    values = []
    for key in KEYS:
        if key in CHOICES and key in ranges:
            values.append([(key, name) for name in ranges[key]])
        elif key in ranges:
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
    for key, given in ranges.items():
        if key in CHOICES:
            out[key] = scenario[key]
            continue
        (low, high), was = given, abs(scenario[key]) if key == "step" else scenario[key]
        out[key] = round(min(high, max(low, was + rng.gauss(0, reach) * (high - low))), 4)
    out["step"] *= -1 if scenario["step"] < 0 else 1
    return out


def told(scenario):
    """The step the robot is told of (cm, signed): the real one, less how much higher the far surface is than that."""
    return scenario["step"] - scenario.get("step_err", 0.0)
