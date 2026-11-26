"""pick_stop_default.py ROWS.json --before CM: which measured stop setting a robot's default should be, by the rule

    the setting closest to the robot's stopping distance BEFORE (CM, at full stick on level ground), among those with
    no frame at the motors' torque limit, no roll-back, and no wheel lifted -- on level ground and heading down the
    ramp, frame-locked and not.

ROWS.json is a list of {"setting": name, "where": "level" | "ramp", "locked": true | false, "distance": cm,
"rolls_back": cm, "at_limit": frames, "lifted": frames} (stop_measures.measure's fields; several rows a setting).
Prints each setting with why it is in or out, and the one chosen. --roll-back CM: how much coming back still counts
as none (default 1.0: a loop settling, not a roll-back).
"""
import argparse
import json
import sys


def judge(rows, before, roll_back=1.0):
    by = {}
    for r in rows:
        by.setdefault(r["setting"], []).append(r)
    out = []
    for setting, rs in by.items():
        why = []
        if any(r.get("at_limit", 0) > 0 for r in rs):
            why.append("%d of %d stops with frames at the torque limit" % (sum(1 for r in rs if r.get("at_limit", 0) > 0), len(rs)))
        if any(r.get("rolls_back", 0.0) > roll_back for r in rs):
            why.append("rolls back %.1f cm" % max(r.get("rolls_back", 0.0) for r in rs))
        if any(r.get("lifted", 0) > 0 for r in rs):
            why.append("a wheel off the ground")
        level = [r["distance"] for r in rs if r.get("where") == "level" and r.get("locked", True)]
        distance = sum(level) / len(level) if level else None
        out.append({"setting": setting, "distance": distance, "out": why, "stops": len(rs)})
    ok = [o for o in out if not o["out"] and o["distance"] is not None]
    chosen = min(ok, key=lambda o: abs(o["distance"] - before)) if ok else None
    return out, chosen


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("rows")
    parser.add_argument("--before", type=float, required=True)
    parser.add_argument("--roll-back", type=float, default=1.0)
    args = parser.parse_args(argv)
    with open(args.rows, encoding="utf-8") as handle:
        rows = json.load(handle)
    out, chosen = judge(rows, args.before, args.roll_back)
    for o in sorted(out, key=lambda o: (bool(o["out"]), o["distance"] or 0.0)):
        print("%-40s %s over %d stops: %s" % (o["setting"], ("%.1f cm" % o["distance"]) if o["distance"] is not None else "no level row", o["stops"],
                                                "in" if not o["out"] else "OUT: " + "; ".join(o["out"])))
    if chosen is None:
        print("no setting passes the rule")
        return 1
    print("chosen: %s (%.1f cm against %.1f before)" % (chosen["setting"], chosen["distance"], args.before))
    return 0


if __name__ == "__main__":
    sys.exit(main())
