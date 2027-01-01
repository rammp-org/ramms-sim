"""run_curb.py --start assist (and --stance spawn, --start-yaw-deg) and --rider without an editor: runner_op.py's crossing session run against the
stand-in `unreal` module of test_course_session.py and a made-up robot whose curb assist starts a crossing once its
stick has been held forward with the switch on. Nothing is written outside a temporary folder.

    python -I Scripts/curb_runner/tests/test_assist_start.py
"""

import itertools
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
RUNNER = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, RUNNER)
import run_curb  # noqa: E402
import test_course_session as tcs  # noqa: E402

DT = 0.0625


class CurbRobot(object):
    """Stands still until driven; with curb.assist On and the stick held forward for `takes_s` it begins a crossing
    (ROLLING) that is DONE `crossing_s` later. `starts` False: the assist never finds the curb."""

    def __init__(self, takes_s=1.0, crossing_s=2.0, starts=True):
        self.t = 0.0
        self.x = 0.0
        self.fwd = 0.0
        self.assist = False
        self.held_s = 0.0
        self.begun_at = None
        self.takes_s, self.crossing_s, self.starts = takes_s, crossing_s, starts
        self.prepared = None
        self.negotiated = False
        self.pawn = types.SimpleNamespace(get_path_name=lambda: "/Game/Test.Robot")

    def step(self):
        self.t += DT
        self.x += 50.0 * self.fwd * DT
        if self.begun_at is None and self.assist and self.fwd > 0.5 and self.starts:
            self.held_s += DT
            if self.held_s >= self.takes_s:
                self.begun_at = self.t

    # the adapter's interface (runner_op.py's crossing session)
    def sim_time(self):
        return self.t

    def chassis(self):
        return {"xyz": [self.x, 0.0, 20.0], "pitch": 0.0, "yaw": 0.0, "roll": 0.0}

    def seat(self):
        return None

    def wheel_hubs(self):
        return [[self.x + 30.0, 0.0, 10.0], [self.x - 30.0, 0.0, 10.0]]

    def wheel_rates(self):
        return [self.fwd]

    def prepare(self, setup):
        self.prepared = dict(setup)
        return dict(setup)

    def negotiate(self):
        self.negotiated = True
        self.begun_at = self.t
        return True, "crossing"

    def abort(self):
        pass

    def phase(self):
        if self.begun_at is None:
            return "IDLE", "IDLE"
        if self.t - self.begun_at >= self.crossing_s:
            return "DONE", "DONE"
        return "ROLLING", "ROLLING"

    def status(self):
        return "Done" if self.phase()[0] == "DONE" else ("" if self.begun_at is not None else "no curb ahead")

    def step_found(self):
        return [10.0, 9.9]

    def stats(self):
        return {}

    def lifts(self):
        return {"front_arm": 0.0}

    def hold_stick(self, v):
        self.fwd = v

    def release_stick(self):
        self.fwd = 0.0

    def set_control(self, cid, value):
        if cid == "curb.assist":
            self.assist = value >= 0.5
            return True
        return False


class DrivenRobot(CurbRobot):
    """One whose hold_stick does nothing unless a crossing has it, as RAMMP Gen2's: that stick and drive's are two, each let
    go on its own."""

    def __init__(self, **kw):
        self.drove, self.driven, self.held = set(), 0.0, 0.0
        super(DrivenRobot, self).__init__(**kw)

    fwd = property(lambda self: self.held or self.driven, lambda self, value: None)

    def drive(self, forward, turn):
        self.drove.add((forward, turn))
        self.driven = forward

    def release_drive(self):
        self.driven = 0.0

    def hold_stick(self, v):
        if self.begun_at is not None:
            self.held = v

    def release_stick(self):
        self.held = 0.0


def run_session(tmp, robot, **cfg_kw):
    ed = tcs.Editor()
    ed.start.get_actor_forward_vector = lambda: tcs.Vec(1.0, 0.0, 0.0)
    ed.start.rot = types.SimpleNamespace(roll=0.0, pitch=0.0, yaw=0.0)
    ed.module.Rotator = lambda roll=0.0, pitch=0.0, yaw=0.0: types.SimpleNamespace(roll=roll, pitch=pitch, yaw=yaw)
    ns = ed.load_runner()
    ed.pending_world = types.SimpleNamespace(robot=robot)
    cfg = {"robot_id": tcs.ROBOT_ID, "adapter": os.path.join(HERE, "fake_robot_editor.py"), "wheels": [{"name": "f"}, {"name": "r"}],
           "rider_body": None, "scenario": "S4", "dir": "up", "start": "climb", "start_offset_cm": 20.0, "setup": {"style": 1},
           "setup_at_s": 1.0, "ask_sim_s": 5.0, "stick": 1.0, "max_fps": 16.0, "locked_frame_s": 0.0, "post_s": 2.0,
           "timeout_sim_s": 90.0, "timeout_wall_s": 900.0, "trace_path": os.path.join(tmp, "S4_up.trace.json"), "token": "t"}
    cfg.update(cfg_kw)
    ns["op_begin"](json.loads(json.dumps(cfg)))
    frames = 0
    while ed.callback is not None and frames < 4000:
        robot.step()
        ed.callback(DT)
        frames += 1
    with open(cfg["trace_path"], encoding="utf-8") as f:
        trace = json.load(f)
    trace["_start_yaw_set"] = ed.start.rot.yaw
    return trace


class AssistStart(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.saved = sys.modules.get("unreal")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        if self.saved is None:
            sys.modules.pop("unreal", None)
        else:
            sys.modules["unreal"] = self.saved

    def test_the_assist_starts_the_crossing_while_the_stick_is_held(self):
        robot = CurbRobot()
        trace = run_session(self.tmp, robot, assist=True, assist_wait_s=30.0)
        self.assertFalse(robot.negotiated, "the crossing is the assist's, never asked for")
        self.assertTrue(trace["ask"]["accepted"])
        self.assertEqual(trace["ask"]["words"], "curb assist on")
        self.assertAlmostEqual(trace["ask"]["t"], 5.0, delta=DT)
        # The stick held from the ask: the robot drove before the crossing began, which the assist began a second on.
        self.assertAlmostEqual(trace["begun"] - trace["ask"]["t"], 1.0, delta=2 * DT)
        self.assertEqual(trace["end"]["phase"], "DONE")
        self.assertAlmostEqual(trace["end"]["t"] - trace["begun"], 2.0, delta=2 * DT)
        self.assertEqual(robot.fwd, 0.0, "let go once it ended")
        moving = [s for s in trace["samples"] if s["t"] > trace["ask"]["t"] + DT and s["phase"] == "IDLE"]
        self.assertTrue(moving and moving[-1]["chassis"]["xyz"][0] > moving[0]["chassis"]["xyz"][0], "it drove at the curb")

    def test_it_is_driven_by_the_drive_modes_own_stick_until_then(self):
        """An adapter's hold_stick may hold it in the curb mode only: what drives the robot there is drive()."""
        for starts in (True, False):
            robot = DrivenRobot(starts=starts)
            trace = run_session(self.tmp, robot, assist=True, assist_wait_s=3.0, stick=0.8)
            self.assertEqual(trace["end"]["phase"], "DONE" if starts else "NOT_STARTED")
            self.assertEqual(robot.drove, {(0.8, 0.0)})
            self.assertEqual((robot.driven, robot.held), (0.0, 0.0), "both let go once it is over")
            at = [s["chassis"]["xyz"][0] for s in trace["samples"] if s["phase"] == "IDLE"]
            self.assertGreater(max(at), 30.0, "it drove at the curb")

    def test_no_crossing_begun_ends_the_run(self):
        trace = run_session(self.tmp, CurbRobot(starts=False), assist=True, assist_wait_s=3.0)
        self.assertIsNone(trace.get("begun"))
        self.assertEqual(trace["end"]["phase"], "NOT_STARTED")
        self.assertEqual(trace["end"]["status"], "no curb ahead")
        self.assertAlmostEqual(trace["end"]["t"] - trace["ask"]["t"], 3.0, delta=2 * DT)

    def test_the_ask_is_unchanged_without_it(self):
        robot = CurbRobot()
        trace = run_session(self.tmp, robot)
        self.assertTrue(robot.negotiated)
        self.assertFalse(robot.assist)
        self.assertEqual(trace["end"]["phase"], "DONE")

    def test_a_climb_can_start_off_square(self):
        trace = run_session(self.tmp, CurbRobot(), start_yaw_deg=4.0)
        self.assertEqual(trace["start_placed"]["yaw_deg"], 4.0)
        self.assertEqual(trace["_start_yaw_set"], 4.0)
        self.assertEqual(run_session(self.tmp, CurbRobot())["_start_yaw_set"], 0.0, "square unless asked")

    def test_spawn_stance_keeps_the_rest_of_the_setup(self):
        prof = {"setup": {"style": 1, "stance": {"lift.front_caster_swing_arm": -14.0}, "stick": 1.0}}
        self.assertEqual(run_curb.run_setup(prof, "spawn"), {"style": 1, "stick": 1.0})
        self.assertEqual(run_curb.run_setup(prof, "standard"), prof["setup"])
        self.assertIsNot(run_curb.run_setup(prof, "standard"), prof["setup"])


class RiddenRobot(CurbRobot):
    """Asked to cross, it says Paused with the stick let go, goes back a second after it is pulled back and forward again when it
    is pushed so, steers from half way, and is over with the crossing's seconds ridden forward -- or back where it began."""

    def __init__(self, crossing_s=4.0):
        super(RiddenRobot, self).__init__(crossing_s=crossing_s)
        self.way, self.back, self.done, self.pulled_s, self.side, self.sides = 0.0, False, False, 0.0, 0.0, []
        self.curb = types.SimpleNamespace(is_backing_out=lambda: self.back, did_back_out=lambda: self.done and self.back,
                                          can_steer=lambda: not self.back and self.way >= 0.5 * self.crossing_s)

    def step(self):
        super(RiddenRobot, self).step()
        if self.begun_at is None or self.done:
            return
        self.pulled_s = self.pulled_s + DT if self.fwd < 0.0 else 0.0
        self.back = (self.back or self.pulled_s >= 1.0) and self.fwd <= 0.0
        self.way += DT * (-1.0 if self.back else 1.0) if self.fwd else 0.0
        self.done = self.way <= 0.0 if self.back else self.way >= self.crossing_s
        self.sides.append(self.side)

    def phase(self):
        return ("IDLE",) * 2 if self.begun_at is None else ("DONE",) * 2 if self.done else ("CROSS",) * 2

    def status(self):
        return "Paused: push the stick forward to go on" if self.begun_at is not None and not self.done and self.fwd == 0.0 else "crossing"

    def set_control(self, cid, value):
        if cid == "drive.turn":
            self.side = value
            return True
        return super(RiddenRobot, self).set_control(cid, value)

    def hold_stick(self, v):
        self.fwd, self.side = v, 0.0


class Rider(unittest.TestCase):
    """--rider: what the rider does on the way beside holding the stick forward."""
    setUp, tearDown = AssistStart.setUp, AssistStart.tearDown

    def ride(self, plan):
        robot = RiddenRobot()
        trace = run_session(self.tmp, robot, rider=plan)
        self.assertEqual(trace["end"]["phase"], "DONE")
        held = [s["rider"] for s in trace["samples"] if s.get("rider")]
        return robot, trace, held

    def test_a_pause(self):
        _, trace, held = self.ride({"pause": 1.0, "pause_for": 0.5})
        self.assertEqual([k for k, _ in itertools.groupby(h[0] for h in held)], [1.0, 0.0, 1.0])
        self.assertAlmostEqual(sum(h[0] == 0.0 for h in held) * DT, 0.5, delta=DT)
        self.assertAlmostEqual(trace["ridden"]["paused_to"] - trace["ridden"]["paused_from"], 0.5, delta=2.5 * DT)
        self.assertFalse(trace["ridden"]["returned"])

    def test_back_and_again(self):
        _, trace, held = self.ride({"back": 1.0})
        self.assertEqual([k for k, _ in itertools.groupby(h[0] for h in held)], [1.0, 0.0, -1.0])
        self.assertTrue(trace["ridden"]["returned"])
        self.assertAlmostEqual(trace["ridden"]["at"], 3.0, delta=3 * DT)                 # let go a second, pulled back a second
        _, trace, held = self.ride({"back": 1.5, "again": 0.5})
        self.assertEqual([k for k, _ in itertools.groupby(h[0] for h in held)], [1.0, 0.0, -1.0, 1.0])
        self.assertFalse(trace["ridden"]["returned"])

    def test_to_the_side_once_it_steers(self):
        robot, trace, held = self.ride({"steer": -0.6})
        self.assertEqual({h[1] for h in held if h[3] == 0}, {0.0})
        self.assertEqual({(h[0], h[1]) for h in held if h[3]}, {(0.8, -0.6)})
        self.assertAlmostEqual(trace["ridden"]["can_steer"], 2.0, delta=2 * DT)
        self.assertEqual(set(robot.sides), {0.0, -0.6})

    def test_without_one_the_stick_is_held_forward(self):
        robot = RiddenRobot()
        trace = run_session(self.tmp, robot)
        self.assertFalse(any("rider" in s for s in trace["samples"]))
        self.assertIsNone(trace["ridden"])

    def test_its_words(self):
        self.assertEqual(run_curb.rider_plan("pause=5.5, pause_for=0.7"), {"pause": 5.5, "pause_for": 0.7})
        self.assertEqual(run_curb.rider_plan("steer=-0.6"), {"steer": -0.6})
        self.assertEqual(run_curb.rider_plan(None), {})
        for text in ("wave=1", "pause=-1", "pause_for=1", "again=2", "pause=now", "steer", "steer=7", "steer=nan", "back=inf"):
            with self.assertRaisesRegex(ValueError, "--rider"):
                run_curb.rider_plan(text)

    def test_what_is_kept_on_the_stick(self):
        """The profile's share of it, and nothing to the side but as it is held forward."""
        robot = RiddenRobot()
        held = []
        robot.hold_stick = lambda v, was=robot.hold_stick: (held.append(v), was(1.0 if v > 0.0 else v))
        run_session(self.tmp, robot, rider={"pause": 1.0, "pause_for": 0.5}, stick=0.5)
        self.assertEqual(set(held), {0.5, 0.0})
        robot, _, held = self.ride({"steer": 0.5, "back": 2.5, "again": 0.25})
        self.assertEqual({h[1] for h in held if h[0] <= 0.0}, {0.0})
        self.assertIn(0.5, {h[1] for h in held})

    def test_with_the_assist_from_when_it_began(self):
        trace = run_session(self.tmp, RiddenRobot(), rider={"pause": 1.0, "pause_for": 0.5}, assist=True, assist_wait_s=30.0)
        let_go = next(s["t"] for s in trace["samples"] if s.get("rider") and s["rider"][0] == 0.0)
        self.assertAlmostEqual(let_go - trace["begun"], 1.0, delta=2 * DT)

    def test_the_rider_is_read_anew(self):
        robot, asked = RiddenRobot(), []
        real = open
        with unittest.mock.patch("builtins.open", lambda p, *a, **k: (asked.append(str(p)), real(p, *a, **k))[1]):
            run_session(self.tmp, robot, rider={"pause": 1.0})
        self.assertEqual([os.path.normpath(p) for p in asked if p.endswith("rider.py")], [os.path.normpath(os.path.join(RUNNER, "..", "curb_bench", "rider.py"))])

    def test_the_option_reaches_the_session(self):
        """run_curb.py's own way: the words to the session, and what the session wrote to the row."""
        prof = dict(run_curb.robots.find("rammp_gen1"), wheels=[{"name": "f", "radius_cm": 10.0}, {"name": "r", "radius_cm": 10.0}])
        sent = {}

        def op(words, timeout=0, tries=0):
            if words.startswith("begin "):
                cfg = json.loads(words[len("begin "):])
                sent.update(cfg)
                self.assertFalse(os.path.exists(cfg["trace_path"]))
                trace = crossing(cfg["rider"], token=cfg["token"], wheels=cfg["wheels"])
                with open(cfg["trace_path"], "w", encoding="utf-8") as f:
                    json.dump(trace, f)
            return {"finished": True}
        args = types.SimpleNamespace(repeat=1, locked_frame_s=0.0, start="ask", stance="standard", start_offset_cm=None, start_yaw_deg=0.0,
                                     ride=run_curb.rider_plan("steer=-0.6"))
        rows = []
        with unittest.mock.patch.object(run_curb, "op", op), unittest.mock.patch.object(run_curb.time, "sleep", lambda s: None):
            run_curb.run_all(args, prof, ["S4"], ["up"], 16.0, self.tmp, rows)
        self.assertEqual(sent["rider"], {"steer": -0.6})
        self.assertEqual(rows[0]["start"], "ridden")
        self.assertEqual(rows[0]["ridden"]["plan"], {"steer": -0.6})


def crossing(plan, yaw=(0.0, 0.0), ends_at=600.0, wheel_base=60.0, pitch=0.0, ridden=None, phase="DONE", status="Done", over_s=9.0, token="t", wheels=None):
    """A trace of S4's climb (its edge at x 450): a robot that goes from the near road to where it ends, turning so, and what the
    session kept of its rider."""
    samples = []
    for k in range(int((over_s + 2.0) / DT) + 1):
        part = min(1.0, k * DT / over_s)
        x, z = 300.0 + part * (ends_at - 300.0), lambda x: -200.0 + (10.16 if x >= 450.0 else 0.0) + 10.0 + (15.0 if 430.0 < x < 456.0 else 0.0)
        at = [x + 0.5 * wheel_base, x - 0.5 * wheel_base]
        samples.append({"t": 5.0 + k * DT, "wall": 0.0, "phase": "CROSS" if part < 1.0 else phase, "raw": "", "rider": [1.0, 0.0, 0, 0],
                        "chassis": {"xyz": [x, 700.0, -170.0], "pitch": pitch if part == 1.0 else 0.0, "roll": 0.0, "yaw": yaw[0] + part * (yaw[1] - yaw[0])},
                        "wheels": [[w, 700.0, z(w)] for w in at]})
    return {"cfg": {"robot_id": "rammp_gen1", "rider": plan, "token": token, "stick": 1.0, "wheels": wheels or [{"name": "f", "radius_cm": 10.0}, {"name": "r", "radius_cm": 10.0}]},
            "ask": {"t": 5.0, "accepted": True, "steady": {"steady": True}, "lifts": {}}, "samples": samples, "imu": [], "ridden": ridden or {},
            "end": {"t": 5.0 + over_s, "phase": phase, "status": status, "stats": {}, "step_found": [10.16, 10.16], "lifts": {}}}


class RiddenRows(unittest.TestCase):
    """What a row of a ridden crossing has, and what it is held to."""

    def row(self, plan, **trace):
        prof = {"robot_id": "rammp_gen1", "history_robot": "gen1", "name": "RAMMP Gen1", "setup": {}, "wheels": []}
        return run_curb.row_of(prof, "S4", "up", crossing(plan, **trace), "pass", "climb", "2026-12-30T00:00:00Z")

    def failed(self, plan, **trace):
        return self.row(plan, **trace)["outcome"]["failed"]

    def test_a_pause_has_to_be_one(self):
        paused = {"paused_from": 3.0, "paused_to": 3.6}
        self.assertEqual(self.failed({"pause": 3.0}, ridden=paused), [])
        self.assertEqual(self.row({"pause": 3.0}, ridden=paused)["ridden"]["paused_s"], 0.6)
        self.assertEqual(self.failed({"pause": 3.0}), ["paused"])
        self.assertEqual(self.failed({"pause": 9.5}), [], "over by then")
        self.assertEqual(self.failed({"pause": 3.0}, status="climbed, finished in place"), [])
        self.assertEqual(self.failed({"pause": 3.0, "pause_for": 0.1}), [], "too short to be taken for one")
        self.assertIn("across", self.failed({"pause": 3.0}, ridden=paused, ends_at=460.0))

    def test_back_has_to_go_back(self):
        went = {"at": 4.5, "returned": True}
        row = self.row({"back": 3.0}, ridden=went, ends_at=400.0)
        self.assertEqual((row["outcome"]["failed"], row["ridden"]["returned"], row["ridden"]["most_past_cm"], row["ridden"]["least_past_cm"]), ([], True, -20.0, -80.0))
        self.assertEqual(self.failed({"back": 3.0}, ridden=went, ends_at=430.0), ["back"], "a wheel past the edge")
        self.assertEqual(self.failed({"back": 3.0}, ridden=went, ends_at=400.0, pitch=5.0), ["level"])
        self.assertIn("done", self.failed({"back": 3.0}, ridden=went, ends_at=400.0, phase="FAULTED"))
        self.assertEqual(self.failed({"back": 3.0}), ["back"], "it never went")
        self.assertEqual(self.failed({"back": 3.0}, ridden={"at": 4.5}), ["back"], "it went, and is not there")
        self.assertEqual(self.failed({"back": 3.0}, ridden={"no way": "Paused: it cannot go back from here"}), [])
        self.assertEqual(self.failed({"back": 8.0}), [], "over by then")
        self.assertEqual(self.failed({"back": 3.0, "again": 1.0}, ridden={"at": 4.5}), [])
        off = self.row({"back": 1.0}, ends_at=400.0, phase="ABORTED", status="cancelled: the rider pulled the stick back before any leg moved")
        self.assertEqual((off["outcome"]["failed"], off["ridden"]["called_off"], off["ridden"]["returned"]), ([], True, True))
        self.assertIn("done", self.failed({"pause": 9.5}, ends_at=400.0, phase="ABORTED", status="cancelled: the rider ..."))

    def test_steered_has_to_have_turned(self):
        row = self.row({"steer": -0.6}, yaw=(0.0, -30.0), ridden={"can_steer": 6.0})
        self.assertEqual((row["outcome"]["failed"], row["ridden"]["turned_deg"], row["ridden"]["steers_from_s"]), ([], -30.0, 6.0))
        self.assertEqual(self.row({"steer": 0.6}, yaw=(170.0, 200.0))["ridden"]["turned_deg"], 30.0)
        self.assertEqual(self.row({"steer": 0.6}, yaw=(170.0, -160.0))["ridden"]["turned_deg"], 30.0)
        self.assertEqual(self.failed({"steer": 0.6}, yaw=(0.0, -30.0)), ["steered"])
        self.assertEqual(self.failed({"steer": 0.6}, yaw=(0.0, 4.0)), ["steered"])
        self.assertEqual(self.failed({"steer": 0.2}, yaw=(0.0, 4.0)), [], "a little to the side")
        self.assertEqual(self.failed({"steer": 0.6}, yaw=(0.0, 30.0), pitch=5.0), ["level"])
        self.assertIn("across", self.failed({"steer": 0.6}, yaw=(0.0, 30.0), ends_at=475.0))
        self.assertEqual(self.failed({"steer": 0.6}, status="climbed, finished in place"), [])

    def test_no_standard_run(self):
        self.assertEqual(self.row({"pause": 9.5})["start"], "ridden")
        gen1 = run_curb.robots.find("rammp_gen1")
        self.assertFalse(gen1["standard"](self.row({"pause": 9.5})))


if __name__ == "__main__":
    unittest.main()
