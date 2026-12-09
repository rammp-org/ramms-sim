"""run_curb.py --start assist (and --stance spawn, --start-yaw-deg) without an editor: runner_op.py's crossing session run against the
stand-in `unreal` module of test_course_session.py and a made-up robot whose curb assist starts a crossing once its
stick has been held forward with the switch on. Nothing is written outside a temporary folder.

    python -I Scripts/curb_runner/tests/test_assist_start.py
"""

import json
import os
import shutil
import sys
import tempfile
import types
import unittest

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


if __name__ == "__main__":
    unittest.main()
