#!/usr/bin/env python3
"""Tries a curb planner on thousands of crossings at once, a crossing a core, and says where it holds and where it does not.

    python Scripts/curb_bench/curb_bench.py run --planner gen2 --robot gen2.planin --n 2000 --out Saved/CurbBench/now
    python Scripts/curb_bench/curb_bench.py run --planner gen2 --robot gen2.planin --n 2000 --out Saved/CurbBench/new --set T.LegSpeed=40
    python Scripts/curb_bench/curb_bench.py compare Saved/CurbBench/now Saved/CurbBench/new
    python Scripts/curb_bench/curb_bench.py hunt --planner gen1 --out Saved/CurbBench/hunt
    python Scripts/curb_bench/curb_bench.py tune --planner gen1 --settings CRAWL,LEAD_UP --out Saved/CurbBench/tune
    python Scripts/curb_bench/curb_bench.py show Saved/CurbBench/now 1234 [--unreal]
    python Scripts/curb_bench/curb_bench.py replay Saved/CurbBench/now --n 100 [--unreal]

README.md, beside this, says what each does.
"""

import argparse
import importlib
import json
import math
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import report  # noqa: E402
import scenarios as S  # noqa: E402

PLANNERS = ("gen1", "gen2", "simulated")
VERDICTS = ("crossed", "refused", "failed", "error")


def planner_of(name):
    return importlib.import_module(name)


def pairs(items):
    """['a=1', 'b=2'] -> {'a': '1', 'b': '2'}"""
    out = {}
    for item in items or ():
        key, eq, value = item.partition("=")
        if not eq:
            raise SystemExit("%r is not NAME=VALUE" % item)
        out[key] = value
    return out


def number(text):
    """'40' -> 40, '4.1' -> 4.1, and what is no number as it is."""
    for kind in (int, float):
        try:
            return kind(text)
        except ValueError:
            pass
    return text


def settings_of(args):
    settings = {}
    if args.settings_file:
        with open(args.settings_file, encoding="utf-8") as f:
            settings.update(json.load(f))
    settings.update({k: number(v) for k, v in pairs(args.set).items()})
    for key, value in settings.items():
        if isinstance(value, float) and not math.isfinite(value):
            raise SystemExit("%s=%s is no setting" % (key, value))
    return settings


def ranges_of(args, planner):
    ranges = dict(planner.RANGES) if not args.only else {}
    for key, text in pairs(args.range).items():
        ranges[key] = S.parse_range(text, key)
    if args.only and "step" not in ranges:
        ranges["step"] = planner.RANGES["step"]
    ignored = sorted(k for k in ranges if k in planner.IGNORES)
    if ignored:
        print("%s makes no difference of: %s" % (planner.NAME, ", ".join(ignored)))
    S.check(ranges, args.dirs)
    return planner.fit(ranges, args) if hasattr(planner, "fit") else ranges


def go(planner, wanted, settings, args, said=""):
    """Every scenario's row, in order, telling how it goes. settings: one set for all, or a list of one for each."""
    each = settings if isinstance(settings, list) else [settings] * len(wanted)
    done, errors, began, last = 0, 0, time.time(), time.time()
    for row in planner.run(list(zip(wanted, each)), args.jobs, args):
        done, errors = done + 1, errors + (row["verdict"] == "error")
        if errors == done == min(10, len(wanted)):                # not these crossings: what was asked for
            raise SystemExit("every crossing is an error: %s" % row["why"])
        yield row
        if time.time() - last > 10:
            last = time.time()
            print("%s%d of %d, %.0f a minute" % (said, done, len(wanted), 60 * done / (last - began)), flush=True)
    if done != len(wanted):
        raise SystemExit("%d rows of %d scenarios" % (done, len(wanted)))


def mine(file):
    """A run's rows are one process's to write, for as long as it has them open: an OSError where another has."""
    if os.name != "nt":
        import fcntl
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)


class Kept:
    """A run's folder, written as it goes: what is there of a run that was stopped is there, and says so."""

    def __init__(self, folder, meta, note=""):
        self.folder, self.meta, self.note, self.rows, self.began = folder, dict(meta, partial="it is under way"), note, [], time.time()
        os.makedirs(folder, exist_ok=True)
        there = [f for f in ("rows.jsonl", "run.json", "report.html", "against.html") if os.path.exists(os.path.join(folder, f))]
        try:
            if "rows.jsonl" in there:
                with open(os.path.join(folder, "rows.jsonl"), "a", encoding="utf-8") as f:
                    mine(f)
            for name in there:
                os.remove(os.path.join(folder, name))
        except OSError as why:                    # (what is open elsewhere, Windows does not remove)
            raise SystemExit("%s has a run that is under way, or files that are open (%s): stop it, or give this one another --out" % (folder, why)) from None
        if there:
            print("%s had a run, which this one takes the place of" % folder)
        self.file = open(os.path.join(folder, "rows.jsonl"), "w", encoding="utf-8")
        mine(self.file)
        self.about()

    def about(self):
        with open(os.path.join(self.folder, "run.json"), "w", encoding="utf-8") as f:
            json.dump(self.meta, f, indent=1)

    def add(self, row):
        row = {k: None if isinstance(v, float) and not math.isfinite(v) else v for k, v in row.items()}
        self.rows.append(row)
        self.file.write(json.dumps(row) + "\n")
        self.file.flush()

    def __enter__(self):
        return self

    def __exit__(self, kind, why, trace):
        self.file.close()
        self.meta["seconds"] = round(time.time() - self.began, 1)
        if kind is None:
            del self.meta["partial"]
        else:
            self.meta["partial"] = "stopped by hand" if kind is KeyboardInterrupt else str(why) or kind.__name__
        self.about()
        if self.rows:
            report.write(self.report(), self.rows, self.meta, self.told())
        if kind is not None:
            print("Stopped after %d crossings: what there is of them is in %s" % (len(self.rows), self.folder), flush=True)
        if kind is KeyboardInterrupt:
            raise SystemExit(1) from None

    def report(self):
        return os.path.join(self.folder, "report.html")

    def told(self):
        partial = "Only a part of a run (%s).\n" % self.meta["partial"] if "partial" in self.meta else ""
        return partial + tell(self.rows, self.meta) + self.note


def upper(failures, n, confidence=0.95):
    """The failure rate the planner is under, with this confidence, having failed so many of n: Clopper and Pearson's bound."""
    if n == 0 or failures >= n:
        return 1.0
    low, high = failures / n, 1.0
    for _ in range(60):                           # P(at most so many failures) falls as the rate rises
        rate = (low + high) / 2
        logs = [math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1) + k * math.log(rate) + (n - k) * math.log1p(-rate)
                for k in range(failures + 1)]
        top = max(logs)
        chance = math.exp(top) * sum(math.exp(v - top) for v in logs)
        low, high = (rate, high) if chance > 1 - confidence else (low, rate)
    return high


def mean(rows, key):
    values = [r[key] for r in rows if r.get(key) is not None]
    return sum(values) / len(values) if values else None


def where(rows):
    """What the failures have in common: the conditions they keep to a part of."""
    failed = [r for r in rows if r["verdict"] == "failed"]
    if len(failed) < 5 or len(failed) > 0.9 * len(rows):
        return []
    out = []
    for key in S.KEYS:
        every, some = [r[key] for r in rows if isinstance(r.get(key), (int, float))], [r[key] for r in failed if isinstance(r.get(key), (int, float))]
        if every and max(some) - min(some) < 0.6 * (max(every) - min(every)):
            out.append("%s %.3g to %.3g (of %.3g to %.3g)" % (key, min(some), max(some), min(every), max(every)))
    return out


def tell(rows, meta=None):
    """What came of a run, in a few lines."""
    count = {v: sum(r["verdict"] == v for r in rows) for v in VERDICTS}
    crossed = [r for r in rows if r["verdict"] == "crossed"]
    tried = count["crossed"] + count["failed"]
    lines = ["%d crossings: %s" % (len(rows), ", ".join("%d %s" % (count[v], v) for v in VERDICTS if count[v]))]
    if count["error"]:
        lines.append("%d OF THEM ARE ERRORS, and are in no share below: this run says nothing of those" % count["error"])
    if tried:
        drawn = not (meta or {}).get("grid") and not (meta or {}).get("hunt")          # the bound is of a random sample
        lines.append("of the %d it took on, it failed %.2f %%%s" % (tried, 100 * count["failed"] / tried, " (with 95 %% confidence under %.2f %%, on crossings like these)"
                                                                    % (100 * upper(count["failed"], tried)) if drawn else ""))
        lines += ["what failed keeps to %s" % ", ".join(where(rows))] if where(rows) else []
    if crossed:
        lines.append("crossed in %.1f s on average; least margin %.1f cm, least clearance %.1f cm"
                     % (mean(crossed, "seconds"), min((r["margin"] for r in crossed if r["margin"] is not None), default=0.0),
                        min((r["clearance"] for r in crossed if r["clearance"] is not None), default=0.0)))
        leaned = [r["tilt"] for r in crossed if r.get("tilt") is not None]
        if leaned:
            lines.append("its base leaned %.1f deg on average and %.1f at most" % (sum(leaned) / len(leaned), max(leaned)))
        turned = [abs(r["turn"]) for r in crossed if r.get("turn") is not None]
        if turned:
            lines.append("its heading turned %.1f deg on average and %.1f at most on the way" % (sum(turned) / len(turned), max(turned)))
        steered = [abs(r["steered"]) for r in crossed if r.get("open")]
        if steered:
            lines.append("steered out of %d of them, by %.0f deg on average and %.0f at most" % (len(steered), sum(steered) / len(steered), max(steered)))
        paused = [r["paused"] for r in crossed if r.get("paused") is not None]
        if paused:
            lines.append("paused on the way in %d of them; %d were over by then, or finished where they stood" % (sum(p > 0 for p in paused), paused.count(0)))
        asked = [r for r in crossed if r.get("returned") is not None]
        if asked:
            back = [r["returned"] for r in asked if r["sent_back"] is not None]
            lines.append("sent back in %d of them, %d all the way; called off in %d, before a wheel had begun to cross"
                         % (len(back), sum(back), sum(r["returned"] for r in asked) - sum(back)))
        for why, n in report.reasons([dict(r, why=r["no_way_back"]) for r in asked if r.get("no_way_back")], "crossed")[:4]:
            lines.append("  %-8s %5d  %s" % ("not back", n, why[:150]))
        rough = [r for r in crossed if r.get("rough")]
        if rough:
            lines.append("%d of them it crossed roughly:" % len(rough))
            lines += ["  %-8s %5d  %s" % ("rough", n, why[:150]) for why, n in report.reasons([dict(r, why=r["rough"]) for r in rough], "crossed")[:4]]
    for verdict in ("failed", "refused", "error"):
        for why, n in report.reasons(rows, verdict)[:4]:
            lines.append("  %-8s %5d  %s" % (verdict, n, why[:150]))
    return "\n".join(lines)


def read(folder):
    try:
        with open(os.path.join(folder, "run.json"), encoding="utf-8") as f:
            meta = json.load(f)
        with open(os.path.join(folder, "rows.jsonl"), encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.endswith("\n")], meta
    except FileNotFoundError as why:
        raise SystemExit("no run in %s (%s)" % (folder, why)) from None


def meta_of(args, planner, settings, ranges, **more):
    own = dict(getattr(planner, "DEFAULTS", {}), **{k: getattr(args, k) for k in getattr(planner, "OWN", ()) if getattr(args, k, None) is not None})
    return dict({"planner": planner.NAME, "settings": settings, "ranges": ranges, "dirs": args.dirs, "own": own, "about": planner.about(args),
                 "when": time.strftime("%Y-%m-%d %H:%M")}, **more)


# --- what it does -----------------------------------------------------------------

def run(args):
    planner = planner_of(args.planner)
    settings, ranges = settings_of(args), ranges_of(args, planner)
    if args.grid:
        sizes = {k: number(v) for k, v in pairs(args.grid).items()}
        if not all(isinstance(n, int) and n > 0 for n in sizes.values()):
            raise S.Wrong("--grid KEY=COUNT: how many values of it")
        wanted = S.grid(ranges, args.dirs, sizes)
        print("%d crossings, evenly over %s" % (len(wanted), ", ".join(pairs(args.grid))))
    else:
        wanted = S.sample(ranges, args.dirs, args.n, args.seed)
    with Kept(args.out, meta_of(args, planner, settings, ranges, seed=args.seed, grid=args.grid)) as kept:
        for row in go(planner, wanted, settings, args):
            kept.add(row)
    took = kept.meta["seconds"]
    print("%s\n%.0f s, %.0f a minute; %s" % (kept.told(), took, 60 * len(kept.rows) / max(took, 1e-3), kept.report()))
    if any(r["verdict"] == "error" for r in kept.rows):
        raise SystemExit(1)


BETTER = {"seconds": -1, "margin": 1, "clearance": 1, "tilt": -1, "turn": -1, "rocked": -1, "peak": -1, "shake": -1}    # +1: more is better
UNITS = {"seconds": "s", "margin": "cm", "clearance": "cm", "tilt": "deg", "turn": "deg", "rocked": "s", "peak": "m/s^2", "shake": "m/s^2"}


# What is measured may not get worse by more than this on average, and by more than chance has it (three times the average's own error).
MEANS = {"margin": 0.3, "clearance": 0.1, "tilt": 0.1, "turn": 0.1, "peak": 0.1, "shake": 0.03}


def shifted(pairs, way, most):
    """How much worse the second of each pair is than the first on average, where that is more than most and no chance; else None."""
    n = len(pairs)
    if n < 10:
        return None
    worse = [(x - y) * way for x, y in pairs]
    average = sum(worse) / n
    error = math.sqrt(sum((w - average) ** 2 for w in worse) / (n - 1) / n)
    return average if average > most and average > 3 * error else None


def roughly(row):
    """Whether it crossed, but not as it should, or with its center of mass outside its wheels for a moment."""
    return row["verdict"] == "crossed" and (bool(row.get("rough")) or (row.get("margin") or 0) < 0)


def compare(args):
    """Two runs of the same crossings; what of it should stop a change, which --gate ends on."""
    (was, before), (now, after) = read(args.before), read(args.after)
    a, b = {r["id"]: r for r in was}, {r["id"]: r for r in now}
    both = [i for i in a if i in b and all(a[i].get(k) == b[i].get(k) for k in S.KEYS)]
    if not both:
        raise SystemExit("nothing to compare: run both with the same --seed, --range and --dirs")
    stops = []
    if len(both) < len(a):
        stops.append("%d of the %d crossings before are not in the run after" % (len(a) - len(both), len(a)))
    elif len(both) < len(b):
        print("%d crossings are in both (of %d after): only those are compared" % (len(both), len(b)))
    for name, meta in ((args.before, before), (args.after, after)):
        if "partial" in meta:
            stops.append("%s is only a part of a run (%s)" % (name, meta["partial"]))
    model = [meta["about"].get("its model") for meta in (before, after)]
    own = [dict(meta["own"]) for meta in (before, after)]
    if set(own[0]) != set(own[1]):                # (a run from before a choice was written down had the usual one)
        own = [dict(getattr(planner_of(meta["planner"]), "DEFAULTS", {}), **o) for meta, o in zip((before, after), own)]
    for what, x, y in ([("planner", before["planner"], after["planner"])] + ([("model of the robot", *model)] if all(model) else [])
                       + [(k, own[0].get(k), own[1].get(k)) for k in sorted(set(own[0]) | set(own[1]))]):
        if os.path.basename(os.path.normpath(str(x))) != os.path.basename(os.path.normpath(str(y))):                # (a robot may be in another place)
            stops.append("not the same %s: %s, then %s" % (what, x, y))
    for k in sorted(set(before["settings"]) | set(after["settings"])):
        if before["settings"].get(k) != after["settings"].get(k):
            print("%s: %s -> %s" % (k, before["settings"].get(k, "its own"), after["settings"].get(k, "its own")))
    for k in sorted(set(before["about"]) | set(after["about"])):
        if before["about"].get(k) != after["about"].get(k):
            print("%s: %s -> %s" % (k, before["about"].get(k), after["about"].get(k)))
    moved = {}
    for i in both:
        moved.setdefault((a[i]["verdict"], b[i]["verdict"]), []).append(i)
    print("%-22s %s" % ("", "before -> after"))
    for (x, y), ids in sorted(moved.items()):
        print("%-22s %5d%s" % ("%s -> %s" % (x, y) if x != y else "%s both times" % x, len(ids),
                               "   " + ", ".join(map(str, ids[:12])) + (" ..." if len(ids) > 12 else "") if x != y else ""))
    kept = moved.get(("crossed", "crossed"), [])
    for key, way in BETTER.items():
        xs = [(a[i][key], b[i][key]) for i in kept if a[i].get(key) is not None and b[i].get(key) is not None]
        xs = [(abs(x), abs(y)) for x, y in xs] if key == "turn" else xs
        if xs:
            most = min if way > 0 else max
            print("%-10s mean %7.2f -> %7.2f   worst %7.2f -> %7.2f %-6s worst change %+.2f" % (key, sum(x for x, _ in xs) / len(xs), sum(y for _, y in xs) / len(xs),
                                                                                       most(x for x, _ in xs), most(y for _, y in xs), UNITS[key], most(y - x for x, y in xs)))
            by = shifted(xs, way, MEANS[key]) if key in MEANS else None
            if by is not None:
                stops.append("%s is worse by %.2f %s on average" % (key, by, UNITS[key]))
    out = os.path.join(args.after, "against.html")
    report.write(out, [dict(b[i], before=a[i]["verdict"]) for i in both], after, "Against %s (%s)" % (args.before, before.get("when", "")))
    print(out)
    order = VERDICTS if not getattr(args, "allow_refusals", False) else ("crossed", "failed", "error")
    place = {v: order.index(v) if v in order else 0 for v in VERDICTS}
    worse = {}
    for (x, y), ids in moved.items():
        if place[y] > place[x] or (x, y) == ("error", "failed"):        # (an error said nothing of the crossing)
            worse.setdefault(y, []).extend(ids)
    for verdict, ids in worse.items():
        stops.append("%d newly %s" % (len(ids), verdict if verdict != "error" else "an error"))
        for i in ids[:5]:
            print("newly %s: %s  %s" % (verdict, i, b[i]["why"][:140]))
    # (Of those that newly cross, the ones it said no to before: what it fell from before, it does better to cross roughly.)
    calm = kept + [i for x in ("refused", "error") for i in moved.get((x, "crossed"), [])]
    newly, no_more = [i for i in calm if roughly(b[i]) and not roughly(a[i])], [i for i in calm if roughly(a[i]) and not roughly(b[i])]
    if newly:
        print("newly rough: %s" % ", ".join("%s (%s)" % (i, b[i].get("rough") or "margin %.1f cm" % b[i]["margin"]) for i in newly[:5]) + (" and %d more" % (len(newly) - 5) if len(newly) > 5 else ""))
    back = [[i for i in both if rows[i].get("sent_back") is not None or rows[i].get("returned")] for rows in (a, b)]
    if len(back[1]) < len(back[0]):
        stops.append("%d went back when they were asked to, where %d did (%s)" % (len(back[1]), len(back[0]), ", ".join(map(str, sorted(set(back[0]) - set(back[1]))[:5]))))
    errors = sum(r["verdict"] == "error" for r in now)
    if errors and "error" not in worse:
        stops.append("%d crossings are errors, as before: nothing is said of those" % errors)
    if newly:
        stops.append("%d newly crossed roughly, or with its center of mass outside its wheels for a moment (%d no longer)" % (len(newly), len(no_more)))
    print("Worse: %s" % "; ".join(stops) if stops else "Nothing is worse.")
    if args.gate and stops:
        raise SystemExit(1)
    return stops


def slack(row):
    """How near a crossing came to failing: 0 or under failed, 1 and over nowhere near."""
    if row["verdict"] == "failed":
        return -1.0
    if row["verdict"] != "crossed":
        return 2.0                                # it said no, which is safe (or it is an error, which says nothing)
    near = [row[k] / most for k, most in (("margin", 6.0), ("clearance", 4.0)) if row.get(k) is not None]
    return max(0.0, min(near + [60.0 / max(row["seconds"], 1.0) / 3.0]))


def hunt(args):
    """Looks for the crossings a planner fails: random ones first, then ones like those that came nearest to it."""
    planner = planner_of(args.planner)
    settings, ranges = settings_of(args), ranges_of(args, planner)
    rng = random.Random(args.seed)
    note = "\n(Looked for on purpose: the share that failed says nothing of how often it would.)"
    with Kept(args.out, meta_of(args, planner, settings, ranges, seed=args.seed, rounds=args.rounds, hunt=True), note) as kept:
        for r in range(args.rounds):
            if r == 0:
                wanted = S.sample(ranges, args.dirs, args.n, args.seed)
            else:
                worst = sorted(kept.rows, key=lambda row: (slack(row), -row["round"]))[:max(4, args.n // 10)]        # of as many, the newest
                reach = 0.25 * 0.7 ** (r - 1)
                wanted = [S.near(rng.choice(worst), ranges, rng, reach, len(kept.rows) + k) for k in range(args.n)]
            for row in go(planner, wanted, settings, args, "round %d: " % (r + 1)):
                kept.add(dict(row, round=r + 1))
            got = kept.rows[-args.n:]
            failed = sum(x["verdict"] == "failed" for x in got)
            print("round %d: %d of %d failed; the nearest to it that did not: %.2f" % (r + 1, failed, len(got), min([slack(x) for x in got if slack(x) >= 0] or [0])), flush=True)
    print(kept.told() + "\n" + kept.report())


def cost(row):
    """What a crossing is worth to a search for settings: its seconds, and what it gave up for them. One that fails costs as much as a
    hundred refused: no setting is better for daring what it then falls from."""
    if row["verdict"] in ("failed", "error"):
        return 6000.0
    if row["verdict"] == "refused":
        return 60.0
    short = 0.0 if row.get("clearance") is None else max(0.0, 2.0 - row["clearance"])
    margin = 3.0 if row.get("margin") is None else row["margin"]
    return (row["seconds"] + 2.0 * max(0.0, 3.0 - margin) + 4.0 * short + 2.0 * max(0.0, row["tilt"] - 3.0) + 4.0 * max(0.0, abs(row.get("turn") or 0.0) - 1.0)
            + (30.0 if row.get("rough") else 0.0) + 4.0 * max(0.0, (row.get("peak") or 0.0) - 0.5) + 20.0 * max(0.0, (row.get("shake") or 0.0) - 0.15))


def tune(args):
    """Searches for settings (the cross-entropy method): tries many at once, each on the same crossings, half of them hard, and
    goes on from the best. Then tries the ones it has, and the ones it began with, on crossings it has not seen."""
    planner = planner_of(args.planner)
    base, ranges = settings_of(args), ranges_of(args, planner)
    names = args.settings.split(",") if args.settings else list(planner.SETTINGS)
    limits = {n: planner.SETTINGS[n] for n in names if n in planner.SETTINGS}
    limits.update({n: S.parse_range(t) for n, t in pairs(args.limit).items()})
    lost = [n for n in names if n not in limits]
    if lost:
        raise SystemExit("say where to look for %s: --limit %s=LOW:HIGH (known: %s)" % (", ".join(lost), lost[0], ", ".join(planner.SETTINGS)))
    names = list(limits)
    hard = dict(ranges, step=(ranges["step"][0] + 0.75 * (ranges["step"][1] - ranges["step"][0]), ranges["step"][1]))
    rng = random.Random(args.seed)
    middle = {n: sum(limits[n]) / 2 for n in names}
    spread = {n: 0.25 * (limits[n][1] - limits[n][0]) for n in names}
    os.makedirs(args.out, exist_ok=True)
    for name in ("settings.json", "settings.worse.json"):
        if os.path.exists(os.path.join(args.out, name)):
            os.remove(os.path.join(args.out, name))
    with open(os.path.join(args.out, "search.jsonl"), "w", encoding="utf-8") as told:
        for r in range(args.rounds):
            seed = "%s/%d" % (args.seed, r)
            wanted = [S.one(hard if k % 2 else ranges, args.dirs, seed, k) for k in range(args.each)]
            tries = [base] + [dict(base, **{n: min(limits[n][1], max(limits[n][0], rng.gauss(middle[n], spread[n]))) for n in names}) for _ in range(args.tries)]
            rows = list(go(planner, wanted * len(tries), [t for t in tries for _ in wanted], args))
            sets = [rows[i * len(wanted):(i + 1) * len(wanted)] for i in range(len(tries))]
            costs = [sum(map(cost, some)) / len(wanted) for some in sets]
            for t, c, some in zip(tries, costs, sets):
                told.write(json.dumps({"round": r + 1, "settings": t, "cost": c, "failed": sum(x["verdict"] == "failed" for x in some)}) + "\n")
            told.flush()
            best = sorted(range(1, len(tries)), key=lambda i: costs[i])[:max(3, args.tries // 5)]
            for n in names:
                top = [tries[i][n] for i in best]
                at = sum(top) / len(top)
                middle[n] = 0.3 * middle[n] + 0.7 * at
                spread[n] = 0.3 * spread[n] + 0.7 * math.sqrt(sum((v - at) ** 2 for v in top) / len(top)) + 0.01 * (limits[n][1] - limits[n][0])
            print("round %d: %.2f as they were, %.2f the best; now about %s"
                  % (r + 1, costs[0], min(costs[1:]), ", ".join("%s=%.4g" % (n, middle[n]) for n in names)), flush=True)
    found = dict(base, **{n: float("%.4g" % middle[n]) for n in names})
    print("Found: %s\nOn crossings it has not seen:" % ", ".join("%s=%s" % x for x in found.items()))
    unseen, failed = S.sample(ranges, args.dirs, args.n, "%s/unseen" % args.seed), []
    for folder, settings in (("before", base), ("after", found)):
        with Kept(os.path.join(args.out, folder), meta_of(args, planner, settings, ranges, seed="%s/unseen" % args.seed)) as kept:
            for row in go(planner, unseen, settings, args):
                kept.add(row)
        print("--- %s\n%s" % (folder, kept.told()))
        failed.append(sum(r["verdict"] in ("failed", "error") for r in kept.rows))
    print("--- before and after")
    stops = compare(argparse.Namespace(before=os.path.join(args.out, "before"), after=os.path.join(args.out, "after"), gate=False))
    worse = failed[1] > failed[0]
    path = os.path.join(args.out, "settings.worse.json" if worse else "settings.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(found, f, indent=1)
    if worse:
        raise SystemExit("They fail %d of the %d it has not seen, where those before failed %d: do not use them (%s)" % (failed[1], len(unseen), failed[0], path))
    if stops:
        print("They are faster, or it would not have come to them; but look at what is worse first: %s" % "; ".join(stops))
    print(path)


def show(args):
    rows, meta = read(args.folder)
    row = next((r for r in rows if str(r["id"]) == args.id), None)
    if row is None:
        raise SystemExit("no crossing %s in %s" % (args.id, args.folder))
    planner = planner_of(meta["planner"])
    for key, value in meta["own"].items():
        if getattr(args, key, None) is None:      # what is given now goes first: the robot may be in another place here
            setattr(args, key, value)
    now, said = planner.show({k: row[k] for k in ("id", *S.KEYS) if k in row}, meta["settings"], args)
    print(said)
    apart = [k for k in ("verdict", "seconds", "margin") if now.get(k) != row.get(k) and not (isinstance(row.get(k), float) and abs((now.get(k) or 0.0) - row[k]) < 1e-3)]
    if apart:
        print("\nNOT AS IN THE RUN: %s. The code, the robot, or MuJoCo is another now." % ", ".join("%s was %s and is %s" % (k, row.get(k), now.get(k)) for k in apart))


def picked(rows, args):
    """The crossings of a run to replay: the ones named, or those that did as is asked, the worst first or as they come."""
    if args.ids:
        asked = args.ids.split(",")
        found = {str(r["id"]): r for r in rows}
        lost = [i for i in asked if i not in found]
        if lost:
            raise SystemExit("no crossing %s in %s" % (", ".join(lost), args.folder))
        return [found[i] for i in asked]
    kinds = {"all": lambda r: r["verdict"] != "error", "failed": lambda r: r["verdict"] == "failed", "rough": lambda r: bool(r.get("rough")) or r["verdict"] == "failed",
             "crossed": lambda r: r["verdict"] == "crossed", "refused": lambda r: r["verdict"] == "refused"}
    some = [r for r in rows if kinds[args.which](r)]
    return (sorted(some, key=slack) if args.worst else some)[:args.n]


def replay(args):
    """Crossings of a run done again, their robots' motion kept in one file, and all of them played at once in Unreal."""
    rows, meta = read(args.folder)
    planner = planner_of(meta["planner"])
    if not hasattr(planner, "film"):
        raise SystemExit("%s has no robot to film: a run of --planner simulated has" % planner.NAME)
    for key, value in meta["own"].items():
        if getattr(args, key, None) is None:
            setattr(args, key, value)
    some = picked(rows, args)
    if not some:
        raise SystemExit("no such crossings in %s" % args.folder)
    print("%d crossings of %s, done again" % (len(some), args.folder), flush=True)
    got, bodies, rate = planner.film([({k: r[k] for k in ("id", *S.KEYS) if k in r}, meta["settings"]) for r in some], args.jobs, args)
    import recording
    robots, other = [], 0
    for was, (row, film) in zip(some, got):
        other += row["verdict"] != was["verdict"] or row.get("seconds") != was.get("seconds")
        if film:
            robots.append(dict(poses=film["poses"], ground=film["ground"], label="%s: %s%.1f cm%s" % (row["id"], "+" if row["step"] > 0 else "", row["step"], "" if row["verdict"] == "crossed" else ", " + row["verdict"])))
    out = os.path.abspath(args.out or os.path.join(args.folder, "crossings.rrpl"))
    try:
        recording.write(out, bodies, rate, robots)
    except ValueError as why:
        raise SystemExit("%s (--n)" % why) from None
    print("%s: %d robots, %.0f MB" % (out, len(robots), os.path.getsize(out) / 1e6))
    if other:
        print("%d of them NOT AS IN THE RUN: the code, the robot, or MuJoCo is another now" % other)
    if args.unreal:
        import in_unreal
        in_unreal.play(out, args.speed)
    else:
        print('To see it, in a level that plays with this robot:  ramms.RobotReplay "%s"' % out.replace("\\", "/"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    does = parser.add_subparsers(dest="does", required=True)

    def common(name, what, n):
        p = does.add_parser(name, help=what)
        p.add_argument("--planner", required=True, choices=PLANNERS)
        p.add_argument("--out", required=True, help="a folder for what comes of it")
        p.add_argument("--n", type=int, default=n, help="how many crossings (default %(default)s)")
        p.add_argument("--seed", default="1")
        p.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
        p.add_argument("--dirs", default="both", choices=S.DIRS)
        p.add_argument("--range", action="append", metavar="KEY=LOW:HIGH", help="what the crossings are like: " + ", ".join(S.KEYS))
        p.add_argument("--only", action="store_true", help="vary only what --range says (default: that, and the planner's own)")
        p.add_argument("--set", action="append", metavar="NAME=VALUE", help="a setting of the planner's other than it is")
        p.add_argument("--settings-file", help="a JSON file of them (tune writes one)")
        for planner in PLANNERS:
            planner_of(planner).add_arguments(p)
        return p

    p = common("run", "many crossings, and a report", 1000)
    p.add_argument("--grid", action="append", metavar="KEY=COUNT", help="evenly over the ranges, so many values of each, instead of --n at random")
    p = common("hunt", "look for the crossings it fails", 400)
    p.add_argument("--rounds", type=int, default=6)
    p = common("tune", "look for better settings", 1000)
    p.add_argument("--settings", help="which, by commas (default: the planner's list)")
    p.add_argument("--limit", action="append", metavar="NAME=LOW:HIGH", help="where to look, for one the planner's list has not or has otherwise")
    p.add_argument("--rounds", type=int, default=10)
    p.add_argument("--tries", type=int, default=30, help="settings a round")
    p.add_argument("--each", type=int, default=40, help="crossings each is tried on")
    p = does.add_parser("compare", help="two runs of the same crossings")
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("--gate", action="store_true", help="end with an error if anything of it is worse")
    p.add_argument("--allow-refusals", action="store_true", help="a crossing newly refused is not worse")
    p = does.add_parser("show", help="one crossing of a run, in full")
    p.add_argument("folder")
    p.add_argument("id")
    for planner in PLANNERS:
        planner_of(planner).add_arguments(p)
    p = does.add_parser("replay", help="many crossings of a run at once, in Unreal")
    p.add_argument("folder")
    p.add_argument("--which", default="all", choices=("all", "crossed", "rough", "failed", "refused"))
    p.add_argument("--worst", action="store_true", help="those nearest to failing first")
    p.add_argument("--n", type=int, default=64, help="at most so many (default %(default)s)")
    p.add_argument("--ids", help="these, by commas")
    p.add_argument("--out", help="the file (default: crossings.rrpl in the run's folder)")
    p.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    for planner in PLANNERS:
        planner_of(planner).add_arguments(p)
    args = parser.parse_args()
    try:
        {"run": run, "compare": compare, "hunt": hunt, "tune": tune, "show": show, "replay": replay}[args.does](args)
    except S.Wrong as why:
        raise SystemExit(str(why)) from None


if __name__ == "__main__":
    main()
