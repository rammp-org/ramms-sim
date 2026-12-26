#!/usr/bin/env python3
"""Tries a curb planner on thousands of crossings at once, a crossing a core, and says where it holds and where it does not.

    python Scripts/curb_bench/curb_bench.py run --planner gen2 --robot gen2.planin --n 2000 --out Saved/CurbBench/now
    python Scripts/curb_bench/curb_bench.py run --planner gen2 --robot gen2.planin --n 2000 --out Saved/CurbBench/new --set T.LegSpeed=40
    python Scripts/curb_bench/curb_bench.py compare Saved/CurbBench/now Saved/CurbBench/new
    python Scripts/curb_bench/curb_bench.py hunt --planner gen1 --out Saved/CurbBench/hunt
    python Scripts/curb_bench/curb_bench.py tune --planner gen1 --settings CRAWL,LEAD_UP --out Saved/CurbBench/tune
    python Scripts/curb_bench/curb_bench.py show Saved/CurbBench/now 1234 [--unreal]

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
    return settings


def ranges_of(args, planner):
    ranges = dict(planner.RANGES) if not args.only else {}
    for key, text in pairs(args.range).items():
        ranges[key] = S.parse_range(text)
    if args.only and "step" not in ranges:
        ranges["step"] = planner.RANGES["step"]
    ignored = sorted(k for k in ranges if k in planner.IGNORES)
    if ignored:
        print("%s makes no difference of: %s" % (planner.NAME, ", ".join(ignored)))
    S.check(ranges, args.dirs)
    return planner.fit(ranges, args) if hasattr(planner, "fit") else ranges


def collect(planner, wanted, settings, args, said=""):
    """Every scenario's row, in order, telling how it goes. settings: one set for all, or a list of one for each."""
    each = settings if isinstance(settings, list) else [settings] * len(wanted)
    rows, began, last = [], time.time(), time.time()
    for row in planner.run(list(zip(wanted, each)), args.jobs, args):
        rows.append(row)
        if time.time() - last > 10:
            last = time.time()
            print("%s%d of %d, %.0f a minute" % (said, len(rows), len(wanted), 60 * len(rows) / (last - began)), flush=True)
    if len(rows) != len(wanted):
        raise SystemExit("%d rows of %d scenarios" % (len(rows), len(wanted)))
    return rows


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


def tell(rows):
    """What came of a run, in a few lines."""
    count = {v: sum(r["verdict"] == v for r in rows) for v in VERDICTS}
    crossed = [r for r in rows if r["verdict"] == "crossed"]
    tried = count["crossed"] + count["failed"]
    lines = ["%d crossings: %s" % (len(rows), ", ".join("%d %s" % (count[v], v) for v in VERDICTS if count[v]))]
    if tried:
        lines.append("of the %d it took on, it failed %.2f %% (with 95 %% confidence under %.2f %%, on crossings like these)"
                     % (tried, 100 * count["failed"] / tried, 100 * upper(count["failed"], tried)))
    if crossed:
        lines.append("crossed in %.1f s on average; least margin %.1f cm, least clearance %.1f cm"
                     % (mean(crossed, "seconds"), min(r["margin"] for r in crossed), min((r["clearance"] for r in crossed if r["clearance"] is not None), default=0.0)))
        rocked = [r["rocked"] for r in crossed if r.get("rocked")]
        if rocked:
            lines.append("rocked in %d of them, its center of mass outside the wheels it stood on: for %.2f s at most, %.1f deg at most"
                         % (len(rocked), max(rocked), max(r["tilt"] for r in crossed if r.get("rocked"))))
    for verdict in ("failed", "refused", "error"):
        for why, n in report.reasons(rows, verdict)[:4]:
            lines.append("  %-8s %5d  %s" % (verdict, n, why[:150]))
    return "\n".join(lines)


def save(folder, rows, meta):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "rows.jsonl"), "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    with open(os.path.join(folder, "run.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=1)


def read(folder):
    with open(os.path.join(folder, "run.json"), encoding="utf-8") as f:
        meta = json.load(f)
    with open(os.path.join(folder, "rows.jsonl"), encoding="utf-8") as f:
        return [json.loads(line) for line in f], meta


def meta_of(args, planner, settings, ranges, **more):
    own = {k: getattr(args, k) for k in ("robot", "stance", "scene", "start_cm") if getattr(args, k, None)}
    return dict({"planner": planner.NAME, "settings": settings, "ranges": ranges, "dirs": args.dirs, "own": own, "about": planner.about(args),
                 "when": time.strftime("%Y-%m-%d %H:%M")}, **more)


# --- what it does -----------------------------------------------------------------

def run(args):
    planner = planner_of(args.planner)
    settings, ranges = settings_of(args), ranges_of(args, planner)
    if args.grid:
        sizes = {k: int(v) for k, v in pairs(args.grid).items()}
        S.check({k: ranges.get(k, (0, 0)) for k in sizes} | {"step": ranges["step"]}, args.dirs)
        wanted = S.grid(ranges, args.dirs, sizes)
    else:
        wanted = S.sample(ranges, args.dirs, args.n, args.seed)
    began = time.time()
    rows = collect(planner, wanted, settings, args)
    meta = meta_of(args, planner, settings, ranges, seed=args.seed, grid=args.grid, seconds=round(time.time() - began, 1))
    save(args.out, rows, meta)
    report.write(os.path.join(args.out, "report.html"), rows, meta, tell(rows))
    print("%s\n%.0f s, %.0f a minute; %s" % (tell(rows), time.time() - began, 60 * len(rows) / (time.time() - began), os.path.join(args.out, "report.html")))


def compare(args):
    (was, before), (now, after) = read(args.before), read(args.after)
    a, b = {r["id"]: r for r in was}, {r["id"]: r for r in now}
    both = [i for i in a if i in b and all(a[i].get(k) == b[i].get(k) for k in S.KEYS)]
    if len(both) < len(a) or len(both) < len(b):
        print("%d crossings are the same in both (of %d and %d): only those are compared" % (len(both), len(a), len(b)))
    if not both:
        raise SystemExit("nothing to compare: run both with the same --seed, --range and --dirs")
    moved = {}
    for i in both:
        moved.setdefault((a[i]["verdict"], b[i]["verdict"]), []).append(i)
    worse = moved.get(("crossed", "failed"), []) + moved.get(("refused", "failed"), [])
    print("%-22s %s" % ("", "before -> after"))
    for (x, y), ids in sorted(moved.items()):
        print("%-22s %5d%s" % ("%s -> %s" % (x, y) if x != y else "%s both times" % x, len(ids),
                               "   " + ", ".join(map(str, ids[:12])) + (" ..." if len(ids) > 12 else "") if x != y else ""))
    kept = moved.get(("crossed", "crossed"), [])
    for key, unit in (("seconds", "s"), ("margin", "cm"), ("clearance", "cm"), ("tilt", "deg"), ("peak", "m/s^2"), ("shake", "m/s^2")):
        xs = [(a[i][key], b[i][key]) for i in kept if a[i].get(key) is not None and b[i].get(key) is not None]
        if xs:
            print("%-10s mean %7.2f -> %7.2f %-6s worst change %+.2f" % (key, sum(x for x, _ in xs) / len(xs), sum(y for _, y in xs) / len(xs), unit,
                                                                         (max if key in ("seconds", "tilt", "peak", "shake") else min)(y - x for x, y in xs)))
    out = os.path.join(args.after, "against.html")
    report.write(out, [dict(b[i], before=a[i]["verdict"]) for i in both], after, "Against %s (%s)" % (args.before, before.get("when", "")))
    print(out)
    for i in worse[:5]:
        print("newly failed: %s  %s" % (i, b[i]["why"][:140]))
    if args.gate and worse:
        raise SystemExit(1)


def slack(row):
    """How near a crossing came to failing: 0 or under failed, 1 and over nowhere near."""
    if row["verdict"] == "failed":
        return -1.0
    if row["verdict"] != "crossed":
        return 2.0                                # it said no, which is safe
    return max(0.0, min(row["margin"] / 6.0, (row["clearance"] if row["clearance"] is not None else 9.0) / 4.0, 60.0 / max(row["seconds"], 1.0) / 3.0))


def hunt(args):
    """Looks for the crossings a planner fails: random ones first, then ones like those that came nearest to it."""
    planner = planner_of(args.planner)
    settings, ranges = settings_of(args), ranges_of(args, planner)
    rng, rows = random.Random(args.seed), []
    for r in range(args.rounds):
        if r == 0:
            wanted = S.sample(ranges, args.dirs, args.n, args.seed)
        else:
            worst = sorted(rows, key=slack)[:max(4, args.n // 10)]
            reach = 0.25 * 0.7 ** (r - 1)
            wanted = [S.near(rng.choice(worst), ranges, rng, reach, len(rows) + k) for k in range(args.n)]
        got = collect(planner, wanted, settings, args, "round %d: " % (r + 1))
        for row in got:
            row["round"] = r + 1
        rows += got
        failed = sum(x["verdict"] == "failed" for x in got)
        print("round %d: %d of %d failed; the nearest to it that did not: %.2f" % (r + 1, failed, len(got), min([slack(x) for x in got if slack(x) >= 0] or [0])), flush=True)
    meta = meta_of(args, planner, settings, ranges, seed=args.seed, rounds=args.rounds, hunt=True)
    save(args.out, rows, meta)
    said = tell(rows) + "\n(Looked for on purpose: the share that failed says nothing of how often it would.)"
    report.write(os.path.join(args.out, "report.html"), rows, meta, said)
    print(said + "\n" + os.path.join(args.out, "report.html"))


def cost(row):
    """What a crossing is worth to a search for settings: its seconds, and what it gave up for them."""
    if row["verdict"] in ("failed", "error"):
        return 300.0
    if row["verdict"] == "refused":
        return 60.0
    short = 0.0 if row["clearance"] is None else max(0.0, 2.0 - row["clearance"])
    return (row["seconds"] + 2.0 * min(4.0, max(0.0, 3.0 - row["margin"])) + 4.0 * short + 2.0 * max(0.0, row["tilt"] - 3.0)
            + 4.0 * max(0.0, row.get("peak", 0.0) - 0.5) + 20.0 * max(0.0, row.get("shake", 0.0) - 0.15))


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

    for r in range(args.rounds):
        seed = "%s/%d" % (args.seed, r)
        wanted = [S.one(hard if k % 2 else ranges, args.dirs, seed, k) for k in range(args.each)]
        tries = [base] + [dict(base, **{n: min(limits[n][1], max(limits[n][0], rng.gauss(middle[n], spread[n]))) for n in names}) for _ in range(args.tries)]
        rows = collect(planner, wanted * len(tries), [t for t in tries for _ in wanted], args)
        costs = [sum(map(cost, rows[i * len(wanted):(i + 1) * len(wanted)])) / len(wanted) for i in range(len(tries))]
        best = sorted(range(1, len(tries)), key=lambda i: costs[i])[:max(3, args.tries // 5)]
        for n in names:
            top = [tries[i][n] for i in best]
            at = sum(top) / len(top)
            middle[n] = 0.3 * middle[n] + 0.7 * at
            spread[n] = 0.3 * spread[n] + 0.7 * math.sqrt(sum((v - at) ** 2 for v in top) / len(top)) + 0.01 * (limits[n][1] - limits[n][0])
        print("round %d: %.2f as they were, %.2f the best; now about %s"
              % (r + 1, costs[0], min(costs[1:]), ", ".join("%s=%.4g" % (n, middle[n]) for n in names)), flush=True)
    found = dict(base, **{n: float("%.4g" % middle[n]) for n in names})
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "settings.json"), "w", encoding="utf-8") as f:
        json.dump(found, f, indent=1)
    print("%s\nOn crossings it has not seen:" % os.path.join(args.out, "settings.json"))
    unseen = S.sample(ranges, args.dirs, args.n, "%s/unseen" % args.seed)
    for folder, settings in (("before", base), ("after", found)):
        rows = collect(planner, unseen, settings, args)
        meta = meta_of(args, planner, settings, ranges, seed="%s/unseen" % args.seed)
        save(os.path.join(args.out, folder), rows, meta)
        report.write(os.path.join(args.out, folder, "report.html"), rows, meta, tell(rows))
    compare(argparse.Namespace(before=os.path.join(args.out, "before"), after=os.path.join(args.out, "after"), gate=False))


def show(args):
    rows, meta = read(args.folder)
    row = next((r for r in rows if str(r["id"]) == args.id), None)
    if row is None:
        raise SystemExit("no crossing %s in %s" % (args.id, args.folder))
    planner = planner_of(meta["planner"])
    for key, value in meta["own"].items():
        setattr(args, key, value)
    scenario = {k: row[k] for k in ("id", *S.KEYS) if k in row}
    print(planner.show(scenario, meta["settings"], args))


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
    p.add_argument("--grid", action="append", metavar="KEY=COUNT", help="evenly over the ranges, so many values of each, instead of at random")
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
    p.add_argument("--gate", action="store_true", help="end with an error if any crossing has newly failed")
    p = does.add_parser("show", help="one crossing of a run, in full")
    p.add_argument("folder")
    p.add_argument("id")
    for planner in PLANNERS:
        planner_of(planner).add_arguments(p)
    args = parser.parse_args()
    {"run": run, "compare": compare, "hunt": hunt, "tune": tune, "show": show}[args.does](args)


if __name__ == "__main__":
    main()
