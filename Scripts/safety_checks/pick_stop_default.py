"""pick_stop_default.py ROWS.json --before CM: which measured stop setting a robot's default should be, by the rule

    the setting closest to the robot's stopping distance BEFORE (CM, at full stick on level ground), among those with
    no frame at the motors' torque limit, no roll-back, and no wheel lifted on level ground, frame-locked and not.

The rule is for level ground (the owner's decision, 2026-11-29): heading down a ramp the pitch limit decides how
hard a stop may brake, and a stop there with the motors at their torque limit is accepted. Ramp rows are reported
(what they would rule out) but do not count, unless --with-ramp.

ROWS.json is a list of {"setting": name, "where": "level" | "ramp", "locked": true | false, "distance": cm,
"rolls_back": cm, "at_limit": frames, "lifted": frames} (stop_measures.measure's fields; several rows a setting).
Prints each setting with why it is in or out, and the one chosen. --roll-back CM: how much coming back still counts
as none (default 1.0: a loop settling, not a roll-back). --self-test: the rule checked on made-up rows.
"""
import argparse
import json
import sys


def judge(rows, before, roll_back=1.0, with_ramp=False):
    by = {}
    for r in rows:
        by.setdefault(r["setting"], []).append(r)
    out = []
    for setting, every in by.items():
        rs = every if with_ramp else [r for r in every if r.get("where", "level") == "level"]
        ramp = [] if with_ramp else [r for r in every if r.get("where", "level") != "level"]
        why = []
        if any(r.get("at_limit", 0) > 0 for r in rs):
            why.append("%d of %d stops with frames at the torque limit" % (sum(1 for r in rs if r.get("at_limit", 0) > 0), len(rs)))
        if any(r.get("rolls_back", 0.0) > roll_back for r in rs):
            why.append("rolls back %.1f cm" % max(r.get("rolls_back", 0.0) for r in rs))
        if any(r.get("lifted", 0) > 0 for r in rs):
            why.append("a wheel off the ground")
        # (A row with no "where" is level ground, for its distance as for the rule.)
        level = [r["distance"] for r in rs if r.get("where", "level") == "level" and r.get("locked", True)]
        distance = sum(level) / len(level) if level else None
        note = []
        if any(r.get("at_limit", 0) > 0 for r in ramp):
            note.append("on the ramp %d of %d stops at the torque limit (accepted)" % (sum(1 for r in ramp if r.get("at_limit", 0) > 0), len(ramp)))
        out.append({"setting": setting, "distance": distance, "out": why, "stops": len(rs), "note": note})
    ok = [o for o in out if not o["out"] and o["distance"] is not None]
    chosen = min(ok, key=lambda o: abs(o["distance"] - before)) if ok else None
    return out, chosen


def self_test():
    """The rule as it should pick: rows with no "where" are level ground, for the distance too; a ramp row does not
    rule a setting out; a setting at the torque limit on level ground is out."""
    rows = [
        {"setting": "no_where", "distance": 50.0, "locked": True},
        {"setting": "no_where", "where": "ramp", "distance": 90.0, "locked": True, "at_limit": 3},
        {"setting": "level", "where": "level", "distance": 70.0, "locked": True},
        {"setting": "limit", "where": "level", "distance": 49.0, "locked": True, "at_limit": 1},
    ]
    cases = []
    out, chosen = judge(rows, 50.0)
    by = {o["setting"]: o for o in out}
    cases.append(("a row with no where has its distance", by["no_where"]["distance"] == 50.0))
    cases.append(("...and is chosen, closest to the distance before", chosen is not None and chosen["setting"] == "no_where"))
    cases.append(("a ramp row at the torque limit does not rule it out", not by["no_where"]["out"]))
    cases.append(("a level row at the torque limit rules its setting out", bool(by["limit"]["out"])))
    _out, chosen_ramp = judge(rows, 50.0, with_ramp=True)
    cases.append(("--with-ramp: the ramp row counts and rules it out", chosen_ramp is not None and chosen_ramp["setting"] == "level"))
    failed = 0
    for what, ok in cases:
        failed += 0 if ok else 1
        print("%s  %s" % ("ok  " if ok else "FAIL", what))
    return 1 if failed else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("rows")
    parser.add_argument("--before", type=float, required=True)
    parser.add_argument("--roll-back", type=float, default=1.0)
    parser.add_argument("--with-ramp", action="store_true", help="count the ramp rows too (the rule before 2026-11-29)")
    if "--self-test" in (sys.argv[1:] if argv is None else argv):
        return self_test()
    args = parser.parse_args(argv)
    with open(args.rows, encoding="utf-8") as handle:
        rows = json.load(handle)
    out, chosen = judge(rows, args.before, args.roll_back, args.with_ramp)
    for o in sorted(out, key=lambda o: (bool(o["out"]), o["distance"] or 0.0)):
        print("%-40s %s over %d stops: %s" % (o["setting"], ("%.1f cm" % o["distance"]) if o["distance"] is not None else "no level row", o["stops"],
                                                ("in" if not o["out"] else "OUT: " + "; ".join(o["out"])) + "".join("; " + n for n in o.get("note", []))))
    if chosen is None:
        print("no setting passes the rule")
        return 1
    print("chosen: %s (%.1f cm against %.1f before)" % (chosen["setting"], chosen["distance"], args.before))
    return 0


if __name__ == "__main__":
    sys.exit(main())
