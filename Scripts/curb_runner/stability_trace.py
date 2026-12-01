"""The curb controllers' stability trace against the physics.

    python -I Scripts/curb_runner/stability_trace.py <trace.jsonl> [...] [--crossing] [--windows FILE]

A curb controller (RammsCore's RAMMP Gen2 and RAMMP Gen1 controllers) writes one line of JSON a tick to the file the
console variable `Ramms.Curb.StabilityTrace` names (development builds; empty: off), with the view's debug layers on
or off: its model's centre of mass, the contacts it stands on and its margins -- exactly what its crossing decides by,
and what its debug view draws and graphs -- and, from the physics backend (MuJoCo), the whole robot's own centre of
mass, the points that bear at least 1% of its weight (over the last 50 ms) and the margins from them. RAMMP Gen2's rows
also carry the model's centre of mass with the seat at its zero pose (`model_seat0`); RAMMP Gen1's the mass model with
its fixed mass at the chassis origin's height (`model_flat`).

For each file and each controller in it (its robot and kind: every curb controller in PIE writes to the same file),
this prints, over its rows (`--crossing`: the crossing's own rows only; a partial last line, read while the editor
writes, is left out):
  - the model's centre of mass less the physics', in the chassis frame (cm: x fore, y right, z up): mean, largest, rms,
    for each centre of mass the row carries;
  - the standing and the braking-or-speeding-up margins, model less physics, where the two agree on which wheels bear,
    and how many rows they disagree on.
RAMMP Gen1's physics names every body that bears (each omni roller), so for it the margin compared is the
physics' centre of mass over the model's own contacts: the centre of mass's part of the error alone.
`--windows FILE`: a JSON list of [label, ..., t_from, t_to] rows (the last two numbers in each, simulated seconds); the
errors are given for the last second of each window too (a pose held by hand, say).

Only the standard library.
"""
import argparse
import json
import math

KEYS = ("model", "model_seat0", "model_flat")


def rows_of(path):
    """The file's rows. Its last line may be a partial one (read while the editor writes it): left out. A line that
    does not parse anywhere else is an error."""
    with open(path, encoding="utf-8") as f:
        lines = [line for line in f if line.strip()]
    rows = []
    for i, line in enumerate(lines):
        try:
            rows.append(json.loads(line))
        except ValueError:
            if i == len(lines) - 1:
                break
            raise
    return rows


def by_robot(rows):
    """The rows of each controller apart: (robot, kind) -> its rows, in the order they came. A trace holds a line a tick
    from every curb controller in PIE (each robot, and a robot with both kinds of controller)."""
    out = {}
    for r in rows:
        out.setdefault((r.get("robot", "?"), r.get("kind", "?")), []).append(r)
    return out


def to_chassis(row, w):
    f = row["frame"]
    d = [w[k] - f["o"][k] for k in range(3)]
    return [sum(d[k] * f[a][k] for k in range(3)) for a in ("x", "y", "z")]


def errors(rows):
    out = {}
    for r in rows:
        if "physics" not in r or "frame" not in r:
            continue
        p = to_chassis(r, r["physics"]["com"])
        for k in KEYS:
            if r.get(k) and r[k].get("com"):
                m = to_chassis(r, r[k]["com"])
                out.setdefault(k, []).append([m[i] - p[i] for i in range(3)])
    return out


def stats(v):
    n = len(v)
    mean = [sum(e[i] for e in v) / n for i in range(3)]
    big = [max(abs(e[i]) for e in v) for i in range(3)]
    rms = [math.sqrt(sum(e[i] ** 2 for e in v) / n) for i in range(3)]
    return n, mean, big, rms


def bearing_sets(r):
    """The wheels the model has on the ground and those the physics has bearing (RAMMP Gen2: indices, INDEX_NONE for
    another body). RAMMP Gen1's physics reports each body that bears -- an omni wheel's rollers each by itself -- so
    its rows have no sets to hold together."""
    model = {i for i, s in enumerate(r.get("support", [])) if s}
    # (Another body than a wheel bearing -- a chassis on a kerb's lip -- is never in the model's.)
    physics = {b[3] for b in r.get("bearing", [])}
    return model, physics


def margins(rows):
    agree, differ = {"static": [], "dynamic": []}, 0
    for r in rows:
        if "physics" not in r or not r.get("model"):
            continue
        if r.get("kind") == "gen1":
            # The centre of mass's part alone: the physics' centre of mass over the model's own contacts.
            a, b = r["model"].get("static"), r.get("physics_on_model_contacts")
            if a is not None and b is not None:
                agree["static"].append(a - b)
            continue
        sm, sp = bearing_sets(r)
        if sm != sp:
            differ += 1
            continue
        for k in agree:
            a, b = r["model"].get(k), r["physics"].get(k)
            if a is not None and b is not None:
                agree[k].append(a - b)
    return agree, differ


def fmt(v):
    return "(%s)" % ", ".join("%+.2f" % x for x in v)


def report(label, rows):
    print("%s: %d rows" % (label, len(rows)))
    for k, v in errors(rows).items():
        n, mean, big, rms = stats(v)
        print("  %-12s centre of mass less the physics' (x fore, y right, z up, cm): mean %s, largest %s, rms %s" % (k, fmt(mean), fmt(big), fmt(rms)))
    agree, differ = margins(rows)
    for k, v in agree.items():
        if v:
            what = "on the model's contacts (Gen1: the centre of mass's part)" if rows and rows[0].get("kind") == "gen1" else "where they agree on what bears"
            print("  %-8s margin, model less physics, %s (%d rows): mean %+.2f, largest %.2f cm" % (
                k, what, len(v), sum(v) / len(v), max(abs(x) for x in v)))
    if differ:
        print("  rows where they do not agree on what bears: %d" % differ)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("traces", nargs="+")
    ap.add_argument("--crossing", action="store_true", help="the crossing's own rows only")
    ap.add_argument("--windows", default=None, help="JSON rows [label, ..., t_from, t_to]")
    a = ap.parse_args()
    windows = None
    if a.windows:
        with open(a.windows, encoding="utf-8") as f:
            windows = json.load(f)
    for path in a.traces:
        rows = rows_of(path)
        if a.crossing:
            rows = [r for r in rows if r.get("crossing")]
        for (robot, kind), mine in sorted(by_robot(rows).items()):
            report("%s [%s, %s]" % (path, robot, kind), mine)
            for w in windows or []:
                t1 = w[-1]
                report("  %s (the last second)" % w[0], [r for r in mine if t1 - 1.0 <= r["t"] <= t1])


if __name__ == "__main__":
    main()
