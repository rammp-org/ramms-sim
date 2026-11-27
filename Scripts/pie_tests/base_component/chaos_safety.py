"""The Chaos chair's emergency stop and simulated power loss, from speed and held afterwards.

Runs on Map_RampTest (make_ramp_map.py) and starts PIE itself. For each case the chair is
teleported, driven at drive.forward = speed through its control surface until it reaches the
case's release point, and the stop is fired through the surface's Safety group (safety.estop or
safety.power_loss) with the stick still held. The stick is held on for STICK_ON s more (the
surface must refuse it), a reset is asked for at once (it must be refused), and the chair is
watched for HOLD s. Then the undo is asked for again (safety.reset, or safety.power_restore),
the chair stands for AFTER s and is driven off for AWAY s.

Reported per case: the speed it was stopped from, the distance and time to rest, how far its
chassis pitched and rose, how far it moved and turned while stopped and after the undo, how far
its other joints moved, what each undo answered, and the speed it left at.

A case passes when the stop latched on the tick it was asked for, every stick command was refused
while it was latched, the early reset was refused and the later undo accepted, the chair moved no more
than MAX_HELD_CM while stopped and after the undo, none of its lifts' joints moved more than
MAX_JOINT_HELD while it stood stopped or stands more than MAX_JOINT_CYCLE from where it stood before
the stop once the stop is undone (a lift told a new target at the stop or the restore shows there),
and it drove off afterwards.

  python Scripts/editor_remote_exec.py --file Scripts/pie_tests/base_component/chaos_safety.py

unreal._ramms_safety_cases names the cases (all of CASES by default); unreal._ramms_safety_hold
the seconds watched while stopped (HOLD); unreal._ramms_safety_out the JSON written
(Saved/RammsTests/chaos_safety.json).

What this chair cannot show: its physics has no motor force to read back (the stop is seen by
what the chair does, not by a force of zero), no rated brake that slips (its wheels' brake is the
one it parks on), and its arm and gripper are not driven through the robot's motor table.
"""
import json
import math
import os
import sys

import unreal

sys.path.insert(0, os.path.dirname(__file__))
import importlib, cs_common; importlib.reload(cs_common)

MAP = "/Game/Maps/Map_RampTest"
LANE_B = {"y": 400.0, "rise": 40.0, "run": 320.0}   # 1:8, rises along +X from x = 0
FLAT_Y = -400.0
DRIVE_CM = 400.0
SETTLE = 1.5             # s after a teleport before driving
STICK_ON = 1.0           # s the stick is held on after the stop
HOLD = 60.0              # s watched while stopped
AFTER = 5.0              # s stood after the undo
AWAY = 2.0               # s driven off
RETRY_EVERY = 0.5        # s between the asks of a reset that was refused
RETRY_FOR = 15.0         # s it goes on asking
REST_CMS = 1.0
MAX_HELD_CM = 1.0        # the most the chair may move while stopped, and again after the undo
MAX_JOINT_HELD = 0.15    # the most any lift's joint may move while stopped (rad; cm on a translator), once at rest (measured: up to 0.07)
MAX_JOINT_CYCLE = 0.25   # the most any lift's joint may stand, after the undo, from where it stood before the stop (measured: up to 0.10)
MIN_AWAY_CMS = 10.0      # it must leave at least this fast
SRC = cs_common.SRC
CASES = {"estop_flat": ("flat", 1.0, "estop"), "power_flat": ("flat", 1.0, "power_loss"),
         "estop_down": ("down", 0.5, "estop"), "power_down": ("down", 0.5, "power_loss")}
UNDO = {"estop": "safety.reset", "power_loss": "safety.power_restore"}


def _gt(w):
    return unreal.GameplayStatics.get_time_seconds(w)


def _floor_x_range():
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for a in eas.get_all_level_actors():
        if a.get_actor_label() == "Floor":
            o, e = a.get_actor_bounds(False, False)
            return o.x - e.x, o.x + e.x
    return -1000.0, 1000.0


def _most(rows, a, b, ref=None):
    """The most the chair was from where it stood at time a, between a and b (cm), and how far it turned (deg)."""
    win = [r for r in rows if a <= r["t"] <= b]
    if len(win) < 2:
        return None, None
    x0, y0, yaw0 = ref or (win[0]["x"], win[0]["y"], win[0]["yaw"])
    most = max(math.hypot(r["x"] - x0, r["y"] - y0) for r in win)
    turn = max(abs(((r["yaw"] - yaw0 + 180.0) % 360.0) - 180.0) for r in win)
    return most, turn


def summarise(S):
    rows, name = S["rows"], S["name"]
    kind, speed, trigger = CASES[name]
    t0 = S["t_trig"]
    i0 = next(i for i, r in enumerate(rows) if r["t"] >= t0)
    v0 = rows[i0]["v"]
    rest = next((i for i in range(i0, len(rows)) if abs(rows[i]["v"]) < REST_CMS), None)
    pre = [r for r in rows[:i0] if t0 - r["t"] <= 0.3] or [rows[i0]]
    p_ref = sum(r["pitch"] for r in pre) / len(pre)
    z_ref = sum(r["z"] for r in pre) / len(pre)
    stopping = rows[i0:(rest or len(rows) - 1) + 1]
    dist = math.hypot(stopping[-1]["x"] - rows[i0]["x"], stopping[-1]["y"] - rows[i0]["y"])
    t_rest = rows[rest]["t"] if rest is not None else None
    held_from = (t_rest if t_rest is not None else t0) + 1.0
    held, held_turn = _most(rows, held_from, S["t_undo"])
    after, after_turn = _most(rows, S.get("t_clear", S["t_undo"]), S["t_away"])
    # Each motor's joint while stopped: how far it moved in all, and the most it travelled in any half second (as a
    # rate: what the reset's rest watch goes by).
    joints, travel = 0.0, {}
    for m in rows[i0]["mot"]:
        held_rows = [r for r in rows if held_from <= r["t"] <= S["t_undo"] and m in r["mot"]]
        vals = [r["mot"][m] for r in held_rows]
        if vals:
            joints = max(joints, max(vals) - min(vals))
            most, k0 = 0.0, 0
            for k, r in enumerate(held_rows):
                while held_rows[k0]["t"] < r["t"] - 0.5:
                    k0 += 1
                window = vals[k0:k + 1]
                most = max(most, max(window) - min(window))
            travel[m] = round(most / 0.5, 4)
    # ...and across the whole stop: where each lift's joint stands once the stop is undone (the last half second
    # before the chair is driven off), against where it stood over the 0.3 s before the stop was fired.
    cycle, cycle_by = 0.0, {}
    settled = [r for r in rows if S["t_away"] - 0.5 <= r["t"] < S["t_away"]]
    for m in rows[i0]["mot"]:
        if "motor" in m and "elevator" not in m and "translator" not in m:
            continue  # a wheel: its angle is its travel
        was = [r["mot"][m] for r in pre if m in r["mot"]]
        now = [r["mot"][m] for r in settled if m in r["mot"]]
        if was and now:
            cycle_by[m] = round(sum(now) / len(now) - sum(was) / len(was), 4)
            cycle = max(cycle, abs(cycle_by[m]))
    away = [r for r in rows if r["t"] >= S["t_away"]]
    r = {"case": name, "trigger": trigger, "v_trigger_cms": round(v0, 1), "stop_cm": round(dist, 1),
         "t_to_rest_s": round(t_rest - t0, 3) if t_rest is not None else None,
         "pitch_min_deg": round(min(x["pitch"] - p_ref for x in stopping), 2), "pitch_max_deg": round(max(x["pitch"] - p_ref for x in stopping), 2),
         "rise_cm": round(max(x["z"] for x in stopping) - z_ref, 2),
         "latched_next_tick": S["latched_next_tick"], "state_while_stopped": S["states"], "stop_brakes_closed": S["brakes_closed"],
         "stick_refused": S["stick_asked"] > 0 and S["stick_taken"] == 0, "stick_asked": S["stick_asked"], "stick_taken": S["stick_taken"],
         "early_reset": S["first_undo"], "undo": S["undo"], "undo_asks": S.get("undo_asks"), "undo_took_s": S.get("undo_took"),
         "held_s": round(S["t_undo"] - held_from, 1), "held_moved_cm": None if held is None else round(held, 3), "held_turned_deg": None if held_turn is None else round(held_turn, 3),
         "after_moved_cm": None if after is None else round(after, 3), "after_turned_deg": None if after_turn is None else round(after_turn, 3),
         "joints_moved": round(joints, 4), "joint_travel_rate": travel, "joints_over_stop": round(cycle, 4), "joint_over_stop": cycle_by, "parking_brake_after_undo": S.get("brake_after"), "stop_brakes_after_undo": S.get("stop_brakes_after"),
         "away_cms": round(max([abs(x["v"]) for x in away] or [0.0]), 1), "state_at_end": S["state_end"], "tick_hz": round((len(rows) - 1) / (rows[-1]["t"] - rows[0]["t"]), 1)}
    why = []
    if not r["latched_next_tick"]:
        why.append("the stop had not latched on the tick after it was asked for")
    if not r["stick_refused"]:
        why.append("%d of %d stick commands were taken while stopped" % (S["stick_taken"], S["stick_asked"]))
    if r["early_reset"][0]:
        why.append("a reset was accepted with the stick only just let go, or with no power")
    if not r["undo"][0] or r["state_at_end"] != 0:
        why.append("the undo was not accepted when it was asked for (%s); asked %d times, %s" % (
            r["undo"][1], r["undo_asks"], "left after %.1f s" % r["undo_took_s"] if r["undo_took_s"] is not None else "never left"))
    if t_rest is None:
        why.append("it never came to rest")
    for label, val in (("while stopped", held), ("after the undo", after)):
        if val is None or val > MAX_HELD_CM:
            why.append("it moved %s cm %s (max %.1f)" % ("?" if val is None else "%.2f" % val, label, MAX_HELD_CM))
    if joints > MAX_JOINT_HELD:
        why.append("a lift's joint moved %.3f while the chair stood stopped (max %.2f)" % (joints, MAX_JOINT_HELD))
    if cycle > MAX_JOINT_CYCLE:
        why.append("a lift's joint stands %.3f from where it stood before the stop (max %.2f): %s" % (cycle, MAX_JOINT_CYCLE, cycle_by))
    if r["away_cms"] < MIN_AWAY_CMS:
        why.append("it did not drive off (%.1f cm/s)" % r["away_cms"])
    r["ok"], r["why"] = not why, why
    return r


def run(cases=None, out=None, hold=None, on_done=None):
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    ues = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
    cases = (cases or getattr(unreal, "_ramms_safety_cases", "") or " ".join(CASES)).split()
    hold = float(hold or getattr(unreal, "_ramms_safety_hold", 0) or HOLD)
    tests_dir = os.path.join(os.path.abspath(unreal.Paths.project_saved_dir()), "RammsTests")
    out = out or getattr(unreal, "_ramms_safety_out", "") or "chaos_safety.json"
    out = os.path.abspath(out) if os.path.dirname(out) else os.path.join(tests_dir, out)
    map_name = MAP.rsplit("/", 1)[1]
    pie = ues.get_game_world()
    if pie is not None and unreal.GameplayStatics.get_current_level_name(pie) != map_name:
        raise RuntimeError("[safety] PIE is running %s, not %s: end it first" % (unreal.GameplayStatics.get_current_level_name(pie), map_name))
    if pie is None and unreal.EditorLevelLibrary.get_editor_world().get_path_name() != MAP + "." + map_name:
        les.load_level(MAP)
    x_min, _ = _floor_x_range()
    S = {"i": 0, "phase": "pie", "h": None, "results": [], "t_wall": 0.0}

    def after_pie(_dt):
        if ues.get_game_world() is not None:
            return
        unreal.unregister_slate_post_tick_callback(S["h_after"])
        if on_done:
            on_done(S["results"])

    def finish():
        unreal.unregister_slate_post_tick_callback(S["h"])
        os.makedirs(os.path.dirname(out), exist_ok=True)
        json.dump({"hold_s": hold, "results": S["results"]}, open(out, "w"), indent=1)
        bad = [r for r in S["results"] if not r.get("ok")]
        for r in S["results"]:
            unreal.log("[safety] %s" % json.dumps(r))
        unreal.log("[safety] === chaos_safety: %s (%d of %d cases)" % ("FAIL" if bad or not S["results"] else "PASS", len(S["results"]) - len(bad), len(cases)))
        les.editor_request_end_play()
        S["h_after"] = unreal.register_slate_post_tick_callback(after_pie)

    def state(cs):
        return int(round(cs.get_control_value("safety.state")))

    def begin_case(w):
        name = cases[S["i"]]
        S["w"], p = cs_common.find_chaos_pawn()
        kind, speed, _trigger = CASES[name]
        cs = cs_common.surface_of(p)
        base = p.get_component_by_class(unreal.RammsRobotBaseComponent)
        if base is None or '"safety.estop"' not in str(cs.get_control_surface_json()):
            raise RuntimeError("the chair has no robot base with a Safety group on its control surface")
        cs_common.quiet_local_input(p)
        cs_common.release(cs, "drive.forward", "drive.turn")
        z = S["z_rest"]
        if kind == "flat":
            start = unreal.Vector(x_min + 200.0, FLAT_Y, z + 2.0)
            p.teleport_robot(unreal.Transform(start, unreal.Rotator(roll=0.0, pitch=0.0, yaw=0.0)), True)
            S["release_at"] = (start.x + DRIVE_CM, 1.0)
        else:   # from lane B's landing, facing down the ramp, stopped halfway down
            p.teleport_robot(unreal.Transform(unreal.Vector(LANE_B["run"] + 150.0, LANE_B["y"], z + LANE_B["rise"] + 2.0),
                                              unreal.Rotator(roll=0.0, pitch=0.0, yaw=180.0)), True)
            S["release_at"] = (0.5 * LANE_B["run"], -1.0)
        S.update({"name": name, "kind": kind, "speed": speed, "cs": cs, "p": p, "base": base, "dd": p.get_component_by_class(unreal.RammsDifferentialDriveController),
                  "motors": [str(n) for n in base.get_motor_ids()], "phase": "settle", "t0": _gt(w), "rows": [], "states": [], "brakes_closed": True,
                  "stick_asked": 0, "stick_taken": 0, "latched_next_tick": None, "first_undo": None, "undo": None})

    def tick(dt):
        try:
            w = ues.get_game_world()
            if S["phase"] == "pie":
                if w is None:
                    if S["t_wall"] == 0.0:
                        les.editor_request_begin_play()
                    S["t_wall"] += dt
                    if S["t_wall"] > 60.0:
                        raise RuntimeError("PIE did not start")
                    return
                if _gt(w) < 3.0:
                    return
                if unreal.GameplayStatics.get_current_level_name(w) != map_name:
                    raise RuntimeError("PIE started on %s, not %s" % (unreal.GameplayStatics.get_current_level_name(w), map_name))
                _w, p = cs_common.find_chaos_pawn()
                S["z_rest"] = p.get_actor_location().z
                begin_case(w)
                return
            if w is None:
                S["results"].append({"case": S.get("name"), "ok": False, "error": "PIE ended"})
                return finish()
            p, cs, base, t = S["p"], S["cs"], S["base"], _gt(w) - S["t0"]
            loc, rot = p.get_actor_location(), p.get_actor_rotation()
            fwd, vel = p.get_actor_forward_vector(), p.get_velocity()
            n = math.hypot(fwd.x, fwd.y) or 1.0
            v = (vel.x * fwd.x + vel.y * fwd.y) / n
            trigger = CASES[S["name"]][2]
            if S["phase"] == "settle":
                if t >= SETTLE:
                    if state(cs) != 0:
                        raise RuntimeError("%s: the chair is still stopped (state %d) from the case before" % (S["name"], state(cs)))
                    cs_common.set_control(cs, "drive.forward", S["speed"])
                    S["phase"] = "drive"; S["t_drive"] = t
                return
            S["rows"].append({"t": t, "x": loc.x, "y": loc.y, "z": loc.z, "yaw": rot.yaw, "pitch": rot.pitch, "v": v,
                              "mot": {m: float(base.get_motor_value(m)) for m in S["motors"]}})
            if S["phase"] == "drive":
                x_rel, sgn = S["release_at"]
                if sgn * (loc.x - x_rel) >= 0.0:
                    took = bool(cs.trigger_control("safety." + trigger, SRC))
                    if not took:
                        raise RuntimeError("%s: safety.%s was refused" % (S["name"], trigger))
                    S["t_trig"] = t; S["phase"] = "stick"
                elif t - S["t_drive"] > 20.0:
                    raise RuntimeError("%s: never reached x=%.0f (at %.0f)" % (S["name"], x_rel, loc.x))
                return
            if S["phase"] in ("stick", "hold"):
                st = state(cs)
                if S["latched_next_tick"] is None:
                    S["latched_next_tick"] = st != 0 and bool(base.are_stop_brakes_closed())
                if st not in S["states"]:
                    S["states"].append(st)
                S["brakes_closed"] = S["brakes_closed"] and bool(base.are_stop_brakes_closed())
            if S["phase"] == "stick":
                # The stick held on: every command must be refused.
                S["stick_asked"] += 1
                S["stick_taken"] += 1 if cs.set_control("drive.forward", float(S["speed"]), SRC) else 0
                if t - S["t_trig"] >= STICK_ON:
                    cs_common.release(cs, "drive.forward")
                    # A reset at once: refused (the stick was only just let go; with no power there is nothing a
                    # reset can do). A restore is not asked for here: it would wait and then go through.
                    ok = bool(cs.trigger_control("safety.reset", SRC))
                    S["first_undo"] = [ok and state(cs) == 0, str(cs.get_control_text("safety.status"))]
                    S["phase"] = "hold"
            elif S["phase"] == "hold" and t - S["t_trig"] >= STICK_ON + hold:
                ok = bool(cs.trigger_control(UNDO[trigger], SRC))
                S["undo"] = [ok, str(cs.get_control_text("safety.status"))]
                S["t_undo"] = t; S["phase"] = "after"; S["undo_asks"] = 1; S["next_ask"] = t + RETRY_EVERY
            elif S["phase"] == "after":
                if state(cs) == 0 and "undo_took" not in S:
                    S["undo_took"] = round(t - S["t_undo"], 3); S["t_clear"] = t
                elif state(cs) != 0 and trigger == "estop" and t >= S["next_ask"] and t - S["t_undo"] < RETRY_FOR:
                    # Refused: asked again, as its rider would (the case fails all the same, and the next can run).
                    cs.trigger_control(UNDO[trigger], SRC)
                    S["undo_asks"] += 1; S["next_ask"] = t + RETRY_EVERY
                if ("t_clear" in S and t - S["t_clear"] >= AFTER) or t - S["t_undo"] >= RETRY_FOR + AFTER:
                    S["brake_after"] = bool(S["dd"].is_parking_brake_engaged()) if S["dd"] else None
                    S["stop_brakes_after"] = bool(base.are_stop_brakes_closed())
                    S["state_end"] = state(cs)
                    S["t_away"] = t; S["phase"] = "away"
                    if S["state_end"] == 0:
                        cs.set_control("drive.forward", float(S["speed"]), SRC)
            elif S["phase"] == "away" and t - S["t_away"] >= AWAY:
                cs_common.release(cs, "drive.forward")
                r = summarise(S)
                S.pop("undo_took", None); S.pop("t_clear", None)
                S["results"].append(r)
                unreal.log("[safety] %s %s" % ("ok  " if r["ok"] else "FAIL", json.dumps(r)))
                S["i"] += 1
                if S["i"] >= len(cases):
                    return finish()
                begin_case(w)
        except Exception as exc:  # noqa: BLE001
            S["results"].append({"case": S.get("name"), "ok": False, "error": str(exc)})
            unreal.log_warning("[safety] %s" % exc)
            finish()

    S["h"] = unreal.register_slate_post_tick_callback(tick)
    unreal.log("[safety] cases %s, held %.0f s -> %s" % (cases, hold, out))


if __name__ == "__main__":
    run()
