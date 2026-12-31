"""Whether a crossing passed, and met what it was expected to do: the same checks for every robot, plus the robot's own
(its profile's checks(row)). Only the standard library.

Expectations (a profile's expect(scenario, dir)):
  pass             it crosses: every check below passes
  refuse:<regex>   it refuses the crossing, in words the regex finds in the controller's reason
  explore          run and recorded, not scored (met is None)

The shared checks of a crossing that ran:
  done        it ended Done
  across      every wheel it stood on at the ask came down past the edge (measures: shared.across)
  step        the step the controller found is the map's, within STEP_TOL_CM of the range across its tracks
  level       its final pitch and roll (at Done) are within FINAL_LEVEL_DEG of how it stood at the ask, less what the
              two surfaces' slopes explain (measures: final_pitch_change_deg / final_roll_change_deg)
  landing     every wheel came down at least LANDING_MIN_R radii past the edge
  upright     its chassis never leaned past UPRIGHT_DEG

One that was ridden otherwise than straight across (run_curb.py --rider) is held to what the rider asked of it too, unless it
was over by then or finished where it stood ("in place"):
  paused      the controller had it paused
  back        pulled back, it went back, or said why it cannot. Not sent forward again, it ends so, every wheel short of the
              edge (in place of across and landing); called off before a wheel was lifted, it need not be Done
  steered     held to the side it turned that way, by STEERED_DEG or, held less than half way over, by its share of that; and
              no wheel is short of the edge at the end (across)
  level       turned or back where it was, it leans no more than FINAL_LEVEL_DEG over what the surface it is on slopes
"""

import re

STEP_TOL_CM = 1.5
FINAL_LEVEL_DEG = 1.5
LANDING_MIN_R = 0.3
UPRIGHT_DEG = 25.0
STEERED_DEG = 5.0
SEEN_S = 0.3  # let go for less, or as it ends, a pause may not be taken for one
PULLED_S = 3.0  # let go to be taken back, the stick is pulled back 1 s later, and a robot that can goes back within this


def shared_checks(row, step_range):
    o = row.get("outcome") or {}
    sh = row.get("shared") or {}
    att = sh.get("attitude") or {}
    failed = []
    if o.get("phase") != "DONE":
        failed.append("done")
    if not sh.get("across"):
        failed.append("across")
    found = (row.get("controller") or {}).get("step_found")
    if not found or step_range is None or not (min(step_range) - STEP_TOL_CM <= found[0] <= max(step_range) + STEP_TOL_CM):
        failed.append("step")
    fp, fr = att.get("final_pitch_change_deg"), att.get("final_roll_change_deg")
    if fp is None or fr is None or abs(fp) > FINAL_LEVEL_DEG or abs(fr) > FINAL_LEVEL_DEG:
        failed.append("level")
    lr = (sh.get("landing") or {}).get("min_r")
    if lr is None or lr < LANDING_MIN_R:
        failed.append("landing")
    if (att.get("max_chassis_incl_to_done_deg", att.get("max_chassis_incl_deg")) or 0.0) > UPRIGHT_DEG:
        failed.append("upright")
    if row.get("ridden"):
        failed = ridden_checks(row["ridden"], failed, "in place" in (o.get("status") or ""))
    return failed


def ridden_checks(ridden, failed, in_place):
    """What failed of a crossing that was ridden so, from what fails of one straight across."""
    plan, over = ridden["plan"], ridden.get("over_s") or 0.0
    level = (ridden.get("leans_deg") or 0.0) <= (ridden.get("ground_deg") or 0.0) + FINAL_LEVEL_DEG
    turned = plan.get("steer") and not in_place

    def instead(of, by):
        kept = [k for k in failed if k not in of]
        return kept + [k for k, wrong in by if wrong and k not in kept]
    if ridden.get("returned"):
        past = ridden.get("most_past_cm")
        failed = instead(("across", "landing", "level") + (("done",) if ridden.get("called_off") else ()),
                         (("back", past is None or past >= 0.0 or not plan.get("back")), ("level", not level)))
    elif turned:
        least, turn = ridden.get("least_past_cm"), (ridden.get("turned_deg") or 0.0) * (1.0 if plan["steer"] > 0 else -1.0)
        failed = instead(("level",), (("level", not level), ("across", least is None or least <= 0.0),
                                      ("steered", turn < STEERED_DEG * min(1.0, 2.0 * abs(plan["steer"])))))
    if plan.get("pause") and not in_place and over > plan["pause"] + SEEN_S and not ridden.get("paused_s") and plan.get("pause_for", 1.0) > SEEN_S:
        failed = failed + ["paused"]
    if plan.get("back") and not ridden.get("returned") and "back" not in failed:
        sent = ridden.get("sent_back_s") is not None
        if (not sent and not ridden.get("no_way_back") and not in_place and over > plan["back"] + PULLED_S) or (sent and not plan.get("again")):
            failed = failed + ["back"]
    return failed


def score(row, expect, step_range, robot_checks=None):
    """{"pass", "met", "failed"} for a row (run_curb.py's), its expectation and the map's step range."""
    o = row.get("outcome") or {}
    if expect.startswith("refuse:"):
        refused = o.get("phase") == "REFUSED"
        ok = refused and re.search(expect[len("refuse:"):], o.get("why") or "") is not None
        return {"pass": None, "met": bool(ok), "failed": [] if ok else (["refused otherwise"] if refused else ["not refused"])}
    if o.get("phase") == "REFUSED":
        return {"pass": False, "met": False if expect == "pass" else None, "failed": ["refused"]}
    failed = shared_checks(row, step_range)
    if robot_checks:
        failed += [c for c in robot_checks(row) if c not in failed]
    passed = not failed
    return {"pass": passed, "met": passed if expect == "pass" else None, "failed": failed}
