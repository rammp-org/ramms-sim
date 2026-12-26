"""python -m unittest discover -s Scripts/curb_bench/tests"""

import argparse
import contextlib
import io
import os
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import curb_bench  # noqa: E402
import gen2  # noqa: E402
import processes  # noqa: E402
import report  # noqa: E402
import scenarios as S  # noqa: E402


def fake(limit=12.0):
    """A planner that crosses up to a height, by a setting, and refuses what is far off square."""
    planner = types.ModuleType("fake")
    planner.NAME, planner.IGNORES, planner.SETTINGS = "fake", (), {"limit": (5.0, 20.0)}
    planner.RANGES = {"step": (4.0, 16.0), "approach": (-20.0, 20.0)}
    planner.about = lambda args: {}

    def run(work, cores, args):
        for s, settings in work:
            most = settings.get("limit", limit)
            row = dict(s, seconds=10.0 + most / 10, margin=most - abs(s["step"]) + 0.5, clearance=3.0, tilt=0.0)
            if abs(s["approach"]) > 18:
                yield dict(s, verdict="refused", why="it is %.1f deg off square" % s["approach"])
            elif abs(s["step"]) > most:
                yield dict(row, verdict="failed", why="too high by %.1f cm" % (abs(s["step"]) - most))
            else:
                yield dict(row, verdict="crossed", why="")
    planner.run = run
    return planner


def arguments(**more):
    base = dict(planner="fake", n=400, seed="1", jobs=1, dirs="both", range=None, only=False, set=None, settings_file=None, grid=None, limit=None, settings=None)
    return argparse.Namespace(**dict(base, **more))


class Scenarios(unittest.TestCase):
    def test_a_longer_run_holds_the_shorter(self):
        ranges = {"step": (4, 15), "approach": (-10, 10)}
        self.assertEqual(S.sample(ranges, "both", 50)[:20], S.sample(ranges, "both", 20))
        self.assertNotEqual(S.sample(ranges, "both", 5, seed=2), S.sample(ranges, "both", 5))

    def test_another_condition_leaves_the_others_be(self):
        a = S.sample({"step": (4, 15), "approach": (-10, 10)}, "up", 20)
        b = S.sample({"step": (4, 15), "approach": (-10, 10), "load": (0.5, 1.5)}, "up", 20)
        self.assertEqual([(x["step"], x["approach"]) for x in a], [(x["step"], x["approach"]) for x in b])

    def test_in_range_and_the_way_asked(self):
        for s in S.sample({"step": (4, 15), "grip": (0.6, 1.0)}, "down", 200):
            self.assertTrue(-15 <= s["step"] <= -4 and 0.6 <= s["grip"] <= 1.0)

    def test_grid(self):
        got = S.grid({"step": (5, 15), "approach": (0, 10), "load": (0.8, 1.2)}, "both", {"step": 3, "approach": 2})
        self.assertEqual(len(got), 12)
        self.assertEqual({s["step"] for s in got}, {5, 10, 15, -5, -10, -15})
        self.assertEqual({s["load"] for s in got}, {1.0})

    def test_what_is_wrong_is_said(self):
        for ranges, dirs in (({"step": (4, 15), "hight": (0, 1)}, "both"), ({"step": (-4, 15)}, "both"), ({"approach": (0, 1)}, "up"), ({"step": (4, 5)}, "sideways")):
            with self.assertRaises(ValueError):
                S.check(ranges, dirs)
        with self.assertRaises(ValueError):
            S.parse_range("9:3")


class Bound(unittest.TestCase):
    def test_as_the_tables_have_it(self):
        self.assertAlmostEqual(curb_bench.upper(0, 4000), 1 - 0.05 ** (1 / 4000), places=9)
        self.assertAlmostEqual(curb_bench.upper(0, 59), 0.0495, places=3)
        self.assertAlmostEqual(curb_bench.upper(2, 3000), 0.002097, places=5)
        self.assertEqual(curb_bench.upper(5, 5), 1.0)


def third_ends(k):
    if k == 3:
        os._exit(1)
    return k


def nothing():
    pass


def no_robot():
    raise RuntimeError("no robot")


class Processes(unittest.TestCase):
    def test_in_order_and_one_that_ends_is_said(self):
        self.assertEqual(list(processes.each(abs, [-3, 1, -2], 2, nothing)), [3, 1, 2])
        got = []
        with self.assertRaisesRegex(SystemExit, "one of the processes ended"):
            for k in processes.each(third_ends, list(range(6)), 1, nothing):
                got.append(k)
        self.assertEqual(got, [0, 1, 2])

    def test_one_that_cannot_begin_is_said(self):
        with self.assertRaisesRegex(SystemExit, "one of the processes ended"), contextlib.redirect_stderr(io.StringIO()):
            list(processes.each(abs, [1, 2], 2, no_robot))


class Words(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual([repr(curb_bench.number(t)) for t in ("1", "40.0", "PerAxle", "-3")], ["1", "40.0", "'PerAxle'", "-3"])

    def test_nearest_to_failing(self):
        row = dict(verdict="crossed", margin=-20.0, clearance=2.0, seconds=9.0)
        self.assertEqual(curb_bench.slack(row), 0.0)              # it rocked, and came through: not as bad as one that did not
        self.assertLess(curb_bench.slack(dict(row, verdict="failed")), curb_bench.slack(row))

    def test_what_is_told_of_a_run(self):
        row = dict(verdict="crossed", margin=-2.0, clearance=None, seconds=9.0, tilt=1.5, rocked=0.25)
        self.assertIn("rocked in 1 of them", curb_bench.tell([row, dict(row, margin=3.0, rocked=0)]))


class Bench(unittest.TestCase):
    def setUp(self):
        sys.modules["fake"] = fake()
        self.folder = tempfile.mkdtemp()

    def do(self, what, **more):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            what(arguments(**more))
        return said.getvalue()

    def out(self, name):
        return os.path.join(self.folder, name)

    def test_run_and_compare(self):
        self.do(curb_bench.run, out=self.out("a"))
        said = self.do(curb_bench.run, out=self.out("b"), set=["limit=10"])
        rows, meta = curb_bench.read(self.out("b"))
        self.assertEqual((len(rows), meta["settings"]), (400, {"limit": 10.0}))
        failed = sum(r["verdict"] == "failed" for r in rows)
        self.assertIn("%d failed" % failed, said)
        with open(os.path.join(self.out("b"), "report.html"), encoding="utf-8") as f:
            page = f.read()
        self.assertIn("too high by", page)
        self.assertNotIn("{{", page)
        both = argparse.Namespace(before=self.out("a"), after=self.out("b"), gate=True)
        with self.assertRaises(SystemExit) as stop, contextlib.redirect_stdout(io.StringIO()) as said:
            curb_bench.compare(both)
        self.assertEqual(stop.exception.code, 1)
        self.assertIn("newly failed", said.getvalue())
        with contextlib.redirect_stdout(io.StringIO()):           # and the other way round nothing has
            curb_bench.compare(argparse.Namespace(before=self.out("b"), after=self.out("a"), gate=True))

    def test_hunt_closes_in(self):
        sys.modules["fake"] = fake(limit=15.6)                     # one in thirty fails
        self.do(curb_bench.hunt, out=self.out("h"), n=100, rounds=5)
        rows, _ = curb_bench.read(self.out("h"))
        share = [sum(r["verdict"] == "failed" for r in rows if r["round"] == k) for k in (1, 5)]
        self.assertGreater(share[1], 5 * max(1, share[0]))
        self.assertTrue(all(4 <= abs(r["step"]) <= 16 for r in rows))
        self.assertEqual(len({r["id"] for r in rows}), 500)

    def test_tune_finds_it_and_tries_it_on_others(self):
        said = self.do(curb_bench.tune, out=self.out("t"), n=200, rounds=6, tries=20, each=20)
        with open(os.path.join(self.out("t"), "settings.json"), encoding="utf-8") as f:
            self.assertGreater(curb_bench.json.load(f)["limit"], 15.0)
        self.assertIn("On crossings it has not seen", said)
        self.assertIn("failed -> crossed", said)


class Gen2(unittest.TestCase):
    ARGS = argparse.Namespace(robot=None, exe="none")

    def result(self, **run):
        good = dict(done=True, seconds=8.0, margin=4.0, clearance=2.0, stops=0, holds=0, faulted=False, why="", keep_off=0, into_terrain=0, max_hold=0.0)
        return {"class": "level", "summary": "", "tilt": 0.0, "margin": 3.0, "plan_ms": 1.0, "exec": dict(good, **run)}

    def test_judge(self):
        self.assertEqual(gen2.judge(self.result())["verdict"], "crossed")
        for bad in (dict(faulted=True, why="x"), dict(done=False, last="s 1 cm  v 2.0  hold: x"), dict(keep_off=1), dict(margin=-0.1), dict(max_hold=9.0)):
            self.assertEqual(gen2.judge(self.result(**bad))["verdict"], "failed", bad)
        self.assertEqual(gen2.judge(self.result(done=False, last="s  109.0 cm  v   1.7  hold: braked"))["why"], "it never finished: hold: braked")
        no = gen2.judge({"class": "refused", "summary": "per-wheel plan refused: too steep (planned in 3.0 ms)"})
        self.assertEqual((no["verdict"], no["why"]), ("refused", "too steep"))
        self.assertEqual(gen2.judge({"error": "no key 'x'"})["verdict"], "error")

    def test_case(self):
        line = gen2.case({"id": 3, "step": -12.5, "approach": 4.0, "step_err": 0.5, "grip": 0.7}, {"T.LegSpeed": 40.0, "Ramms.Curb.X": 1})
        self.assertEqual(line, "id=3 step=-12.5 approach=4 true_far=0.5 T.LegSpeed=40.0")
        self.assertEqual(gen2.cvars({"T.LegSpeed": 40.0, "Ramms.Curb.X": 1}), ("Ramms.Curb.X=1",))


class Report(unittest.TestCase):
    def test_reasons_are_one_but_for_their_numbers(self):
        rows = [{"verdict": "failed", "why": w} for w in ("too high by 1.5 cm", "too high by 3 cm", "it fell")]
        self.assertEqual(report.reasons(rows, "failed"), [("too high by 1.5 cm", 2), ("it fell", 1)])


if __name__ == "__main__":
    unittest.main()
