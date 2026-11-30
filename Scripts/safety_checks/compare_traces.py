"""compare_traces.py A B [--exact] [--tol T] [--ignore key,key] [--from-phase]

Are two per-frame traces of a frame-locked run the same run, sample for sample?

A and B are trace files (a JSON object with a list of per-frame samples under "samples" or "rows") or folders of
them (compared file by file, by name). Samples are matched by their simulated time ("t"), which a frame-locked run
steps alike every time; a recording may begin a frame or two earlier or later in the idle seconds before anything
happens, so only the times both hold are compared (and there must be many of them). Every number under a sample is
compared, at any depth; strings and booleans too. Left out by default, and whatever --ignore adds: what is not the
simulation's state (wall, real, fps, frame: wall-clock stamps and frame counters) and readings that are means of
contact forces over a window read between physics steps, which do not repeat from run to run even frame-locked
(gs, gf, ground, imu_t). Everything else -- poses, joint positions, rates, commands, torques, controller state --
repeats exactly on an unchanged build.

--exact: no difference at all is allowed (the default tolerance is 1e-9, absolute).
--from-phase: match from the first sample whose "phase" differs from the trace's first, by index, instead of by
              time (for recorders whose "t" is not the simulation's).

Prints one line per file and exits 1 if any differs. Used to show that a change which should not alter driving
does not: the same robot, course and commands before and after, frame-locked, must give identical traces.
"""
import argparse
import json
import math
import os
import sys

IGNORED = {"wall", "real", "fps", "frame", "imu_t", "gs", "gf", "ground"}


def samples_of(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    for key in ("samples", "rows"):
        if isinstance(data, dict) and isinstance(data.get(key), list):
            return [s for s in data[key] if isinstance(s, dict)]
    raise ValueError("no per-frame list under 'samples' or 'rows'")


def differences(a, b, ignored, tol, path=""):
    """Yield (path, |difference| or inf) for every leaf of a and b that differs."""
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(set(a) | set(b)):
            if key in ignored:
                continue
            if key not in a or key not in b:
                yield (path + "/" + key, math.inf)
                continue
            yield from differences(a[key], b[key], ignored, tol, path + "/" + key)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            yield (path + "[len]", math.inf)
            return
        for index, (x, y) in enumerate(zip(a, b)):
            yield from differences(x, y, ignored, tol, "%s[%d]" % (path, index))
    elif isinstance(a, bool) or isinstance(b, bool) or isinstance(a, str) or isinstance(b, str) or a is None or b is None:
        if a != b:
            yield (path, math.inf)
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if math.isnan(a) and math.isnan(b):
            return
        gap = abs(a - b)
        if gap > tol:
            yield (path, gap)
    elif a != b:
        yield (path, math.inf)


def compare(path_a, path_b, ignored, tol, from_phase, least=20):
    a, b = samples_of(path_a), samples_of(path_b)
    if from_phase:
        def start(samples):
            first = samples[0].get("phase") if samples else None
            return next((i for i, s in enumerate(samples) if s.get("phase") != first), 0)
        ia, ib = start(a), start(b)
        lead = min(ia, ib)
        pairs = list(zip(a[ia - lead:], b[ib - lead:]))
    else:
        by_time = {round(s["t"], 6): s for s in b if "t" in s}
        pairs = [(s, by_time[round(s["t"], 6)]) for s in a if "t" in s and round(s["t"], 6) in by_time]
    worst, where, differing = 0.0, "", 0
    for x, y in pairs:
        found = list(differences(x, y, ignored | ({"t"} if from_phase else set()), tol))
        if found:
            differing += 1
            path, gap = max(found, key=lambda item: item[1])
            if gap > worst:
                worst, where = gap, "%s at t=%s" % (path, x.get("t"))
    ok = differing == 0 and len(pairs) >= least
    return {"compared": len(pairs), "a": len(a), "b": len(b), "differing": differing, "worst": worst, "where": where, "ok": ok}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    parser.add_argument("a")
    parser.add_argument("b")
    parser.add_argument("--exact", action="store_true")
    parser.add_argument("--tol", type=float, default=1e-9)
    parser.add_argument("--ignore", default="")
    parser.add_argument("--from-phase", action="store_true")
    parser.add_argument("--least", type=int, default=20, help="fewer matched samples than this is a failure")
    args = parser.parse_args(argv)
    ignored = IGNORED | {k for k in args.ignore.split(",") if k}
    tol = 0.0 if args.exact else args.tol
    if os.path.isdir(args.a) and os.path.isdir(args.b):
        names = sorted(n for n in os.listdir(args.a) if n.endswith(".json") and os.path.isfile(os.path.join(args.b, n)))
        files = [(os.path.join(args.a, n), os.path.join(args.b, n), n) for n in names]
    else:
        files = [(args.a, args.b, os.path.basename(args.a))]
    failed = 0
    seen = 0
    for path_a, path_b, name in files:
        try:
            result = compare(path_a, path_b, ignored, tol, args.from_phase, args.least)
        except ValueError:
            continue  # not a trace (a summary, a run's settings)
        seen += 1
        verdict = "IDENTICAL" if result["ok"] else ("TOO FEW SAMPLES" if result["differing"] == 0 else "DIFFERENT")
        line = "%-60s %4d samples compared (%d / %d in all): %s" % (name, result["compared"], result["a"], result["b"], verdict)
        if result["differing"]:
            gap = "a value that is not a number" if math.isinf(result["worst"]) else "%.3g" % result["worst"]
            line += "; %d samples differ, most by %s (%s)" % (result["differing"], gap, result["where"])
        print(line)
        failed += 0 if result["ok"] else 1
    if seen == 0:
        print("no traces to compare")
        return 2
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
