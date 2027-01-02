"""python -m unittest discover -s Scripts/curb_bench/tests"""

import argparse
import contextlib
import io
import itertools
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
import unittest.mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import curb_bench  # noqa: E402
import gen2  # noqa: E402
import processes  # noqa: E402
import report  # noqa: E402
import scenarios as S  # noqa: E402

try:
    import mujoco
    import numpy as np
except ImportError:                               # the planners with physics need them, the rest does not
    mujoco = None


def fake(limit=12.0, **more):
    """A planner that crosses up to a height, by a setting, and refuses what is far off square. more: what every row has besides."""
    planner = types.ModuleType("fake")
    planner.NAME, planner.IGNORES, planner.SETTINGS, planner.OWN = "fake", (), {"limit": (5.0, 20.0)}, ("robot",)
    planner.RANGES = {"step": (4.0, 16.0), "approach": (-20.0, 20.0)}
    planner.about = lambda args: {}

    def run(work, cores, args):
        for s, settings in work:
            most = settings.get("limit", limit)
            row = dict(s, seconds=10.0 + most / 10, margin=most - abs(s["step"]) + 0.5, clearance=3.0, tilt=0.0, **more)
            if settings.get("bad"):
                yield dict(s, verdict="error", why="no setting bad")
            elif abs(s["approach"]) > 18:
                yield dict(s, verdict="refused", why="it is %.1f deg off square" % s["approach"])
            elif abs(s["step"]) > most:
                yield dict(row, verdict="failed", why="too high by %.1f cm" % (abs(s["step"]) - most))
            else:
                yield dict(row, verdict="crossed", why="")
    planner.run = run
    planner.show = lambda s, settings, args: (next(run([(s, settings)], 1, args)), "in full, by %s" % args.robot)
    return planner


def arguments(**more):
    base = dict(planner="fake", n=400, seed="1", jobs=1, dirs="both", range=None, only=False, set=None, settings_file=None, grid=None, limit=None, settings=None, robot=None)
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

    def test_nor_does_a_new_key_or_a_planner_with_others(self):
        ranges = {"step": (4, 15), "approach": (-10, 10)}
        a = S.sample(ranges, "both", 200)
        with unittest.mock.patch.dict(S.KEYS, {k: S.KEYS[k] for k in reversed(S.KEYS)} | {"gutter": ("cm", 0.0, "")}):
            b = S.sample(dict(ranges, gutter=(0, 3)), "both", 200)
        self.assertEqual(a, [{k: x[k] for k in ("id", "step", "approach")} for x in b])

    def test_a_choice(self):
        some = S.sample({"step": (4, 15), "stance": ("a", "b")}, "both", 400)
        for up in (True, False):                                  # by the draw, not by the number of the crossing
            for even in (True, False):
                share = [x["stance"] == "a" for x in some if (x["step"] > 0) == up and (x["id"] % 2 == 0) == even]
                self.assertTrue(0.3 < sum(share) / len(share) < 0.7)
        self.assertEqual(S.near(some[0], {"step": (4, 15), "stance": ("a", "b")}, curb_bench.random.Random(1), 0.2, 9)["stance"], some[0]["stance"])
        self.assertEqual({x["stance"] for x in S.grid({"step": (5, 15), "stance": ("a", "b")}, "up", {"step": 2})}, {"a", "b"})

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
        for text in ("9:3", "a:b", "1:2:3", "nan", "0:inf", ""):
            with self.assertRaises(S.Wrong):
                S.parse_range(text)
        with self.assertRaisesRegex(S.Wrong, "in cm"):            # meters
            S.check({"step": S.parse_range("0.10:0.15")}, "up")
        with self.assertRaisesRegex(S.Wrong, "near_rise"):
            S.grid({"step": (4, 5)}, "up", {"near_rise": 3})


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
        row = dict(verdict="crossed", margin=-2.0, clearance=None, seconds=9.0, tilt=1.5, turn=-3.0, rough="it turned 3.0 deg")
        said = curb_bench.tell([row, dict(row, margin=3.0, turn=1.0, rough="")] + [dict(verdict="error", why="x")] * 3)
        self.assertIn("1 of them it crossed roughly", said)
        self.assertIn("turned 2.0 deg on average and 3.0 at most", said)
        self.assertIn("3 OF THEM ARE ERRORS", said)
        self.assertIn("under", said)
        self.assertNotIn("under", curb_bench.tell([row] * 9, {"grid": ["step=9"]}))        # no sample, no bound
        # What it refused is no crossing it came through: the bound is of the 59 it took on.
        self.assertIn("under 4.95 %", curb_bench.tell([row] * 59 + [dict(verdict="refused", why="x")] * 900))

    def test_what_failures_have_in_common(self):
        rows = [dict(verdict="failed" if e > 0.6 else "crossed", step_err=e, step=s) for e in (0.1, 0.4, 0.7, 0.9) for s in (5, 10, 15)]
        self.assertEqual(curb_bench.where(rows), ["step_err 0.7 to 0.9 (of 0.1 to 0.9)"])

    def test_no_setting_is_worth_a_fall(self):
        good = dict(verdict="crossed", margin=5.0, clearance=3.0, seconds=9.0, tilt=0.0)
        no, fell = dict(verdict="refused"), dict(good, verdict="failed")
        self.assertGreater(sum(map(curb_bench.cost, [good] * 90 + [fell])), sum(map(curb_bench.cost, [no] * 91)))
        self.assertGreater(curb_bench.cost(no), curb_bench.cost(good))
        for worse in (dict(margin=-40.0), dict(turn=-3.5), dict(rough="x"), dict(clearance=0.5), dict(peak=5.0)):
            self.assertGreater(curb_bench.cost(dict(good, margin=-1.0, **worse) if "margin" not in worse else dict(good, **worse)), curb_bench.cost(dict(good, margin=-1.0)))


class Bench(unittest.TestCase):
    def setUp(self):
        sys.modules["fake"] = fake()
        self.folder = tempfile.mkdtemp()

    def do(self, what, **more):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            what(arguments(**more))
        return said.getvalue()

    def tearDown(self):
        shutil.rmtree(self.folder)

    def gate(self, before, after, **more):
        """What compare --gate says, and whether it stops."""
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            try:
                curb_bench.compare(argparse.Namespace(before=self.out(before), after=self.out(after), gate=True, **more))
            except SystemExit as stop:
                self.assertEqual(stop.code, 1)
                return True, said.getvalue()
        return False, said.getvalue()

    def rows(self, name, rows, **meta):
        """A run as its files have it."""
        os.makedirs(self.out(name))
        with open(os.path.join(self.out(name), "rows.jsonl"), "w") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)
        with open(os.path.join(self.out(name), "run.json"), "w") as f:
            json.dump(dict(dict(planner="fake", settings={}, own={}, about={}), **meta), f)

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
        stopped, said = self.gate("a", "b")
        self.assertTrue(stopped)
        self.assertIn("newly failed", said)
        self.assertIn("limit: its own -> 10", said)
        self.assertFalse(self.gate("b", "a")[0])                  # and the other way round nothing has

    def test_the_gate(self):
        good = [dict(id=k, step=5.0 + k, verdict="crossed", why="", seconds=9.0, margin=4.0, clearance=2.0, tilt=0.0) for k in range(20)]
        self.rows("good", good)
        same = [dict(r) for r in good]
        for name, rows, meta, says in (
                ("same", same, {}, None), ("longer", same + [dict(good[0], id=99, step=4.5)], {}, None),
                ("fell", [dict(good[0], verdict="failed")] + same[1:], {}, "1 newly failed"),
                ("no", [dict(good[0], verdict="refused")] + same[1:], {}, "1 newly refused"),
                ("broken", [dict(r, verdict="error") for r in good], {}, "20 newly an error"),
                ("short", same[:5], {}, "15 of the 20"), ("other", same[:19] + [dict(good[19], step=7.7)], {}, "1 of the 20"),
                ("rocks", [dict(good[0], margin=-30.0)] + same[1:], {}, "1 newly crossed roughly"),
                ("turns", [dict(good[0], rough="it turned")] + same[1:], {}, "1 newly crossed roughly"),
                ("other one", [dict(good[0], rough="it turned")] + same[1:], {}, "1 newly crossed roughly"),
                ("leans", [dict(r, tilt=1.0 + 0.1 * (r["id"] % 2)) for r in good], {}, "tilt is worse by 1.05 deg on average"),
                ("nearer", [dict(r, margin=3.4) for r in good], {}, "margin is worse by 0.60 cm on average"),
                ("chance", [dict(r, margin=4.0 + (3.0 if r["id"] % 2 else -4.0)) for r in good], {}, None),
                ("part", same, {"partial": "stopped by hand"}, "only a part"), ("planner", same, {"planner": "gen1"}, "not the same planner"),
                ("robot", same, {"own": {"robot": "b.planin"}}, "not the same robot")):
            self.rows(name, rows, **meta)
            stopped, said = self.gate("good", name)
            self.assertEqual(stopped, says is not None, (name, said))
            self.assertIn(says or "Nothing is worse", said)
        self.rows("one rough", same[:1] + [dict(good[1], rough="it turned")] + same[2:])
        self.assertIn("1 newly crossed roughly, or with its center of mass outside its wheels for a moment (1 no longer)", self.gate("one rough", "other one")[1])
        self.assertFalse(self.gate("good", "no", allow_refusals=True)[0])
        self.assertTrue(self.gate("good", "fell", allow_refusals=True)[0])
        self.assertTrue(self.gate("no", "fell")[0])
        self.rows("elsewhere", same, own={"robot": "/there/a.planin"})
        self.rows("here", same, own={"robot": "/here/a.planin"})
        self.assertFalse(self.gate("elsewhere", "here")[0])
        for name, about in (("made", {"its model": "1234"}), ("remade", {"its model": "5678"})):
            self.rows(name, same, own={"robot": "/here/a.planin"}, about=about)
        self.assertFalse(self.gate("here", "made")[0])                # (a run from before that was written down)
        self.assertIn("not the same model of the robot", self.gate("made", "remade")[1])
        self.rows("folder", same, own={"robot": "/here/a.planin/"})
        self.assertFalse(self.gate("here", "folder")[0])
        self.rows("none", same, own={})
        self.assertTrue(self.gate("here", "none")[0])
        self.rows("asked", same, own={"robot": "/here/a.planin", "fps": 16.0})
        self.rows("faster", same, own={"robot": "/here/a.planin", "fps": 60.0})
        with unittest.mock.patch.object(sys.modules["fake"], "DEFAULTS", {"fps": 16.0}, create=True):
            self.assertFalse(self.gate("here", "asked")[0])
            self.assertTrue(self.gate("here", "faster")[0])
        wrong = [dict(good[0], verdict="error")] + same[1:]
        self.rows("wrong", wrong)
        self.rows("wrong too", wrong)
        self.assertIn("1 crossings are errors, as before", self.gate("wrong", "wrong too")[1])
        self.assertTrue(self.gate("wrong", "wrong too")[0])

    def test_the_gate_and_what_newly_crosses(self):
        """One it refused before and crosses roughly now is a rough one more; one it fell from before is not."""
        row = dict(id=0, step=5.0, why="", seconds=9.0, margin=4.0, clearance=2.0, tilt=0.0)
        rough = dict(row, verdict="crossed", margin=-30.0, rough="its center of mass outside its wheels for 0.90 s")
        for was, now, stops in (("refused", rough, True), ("error", rough, True), ("failed", rough, False), ("refused", dict(row, verdict="crossed"), False), ("error", dict(row, verdict="failed"), True)):
            for name, rows in (("was", [dict(row, verdict=was)]), ("now", [now])):
                shutil.rmtree(self.out(name), ignore_errors=True)
                self.rows(name, rows)
            stopped, said = self.gate("was", "now")
            self.assertEqual(stopped, stops, (was, said))
            self.assertEqual("newly rough: 0 (its center" in said, now is rough and stops, said)

    def test_the_gate_and_what_goes_back(self):
        """Fewer that go back when they are asked to are worse, though they cross; more are not, nor are as many called off instead."""
        row = dict(step=5.0, verdict="crossed", why="", seconds=9.0, margin=4.0, clearance=2.0, tilt=0.0)
        went, off, stayed = (dict(row, sent_back=3.0, returned=True), dict(row, sent_back=None, returned=True), dict(row, sent_back=None, returned=False))
        for name, rows in (("both", [went, went, stayed]), ("one", [stayed, went, stayed]), ("off", [went, off, stayed])):
            self.rows(name, [dict(r, id=k) for k, r in enumerate(rows)])
        stopped, said = self.gate("both", "one")
        self.assertTrue(stopped)
        self.assertIn("1 went back when they were asked to, where 2 did (0)", said)
        self.assertFalse(self.gate("one", "both")[0])
        self.assertFalse(self.gate("both", "off")[0])

    def test_two_runs_into_one_folder(self):
        with contextlib.redirect_stdout(io.StringIO()):
            with curb_bench.Kept(self.out("one"), {"planner": "fake"}) as kept:
                kept.add(dict(id=0, step=5.0, verdict="refused", why=""))
                with self.assertRaisesRegex(SystemExit, "under way"):
                    curb_bench.Kept(self.out("one"), {"planner": "fake"})
            self.assertEqual(len(curb_bench.read(self.out("one"))[0]), 1)
            with curb_bench.Kept(self.out("one"), {"planner": "fake"}):                       # and one that is over makes room
                pass

    def test_a_mistake_ends_it_at_once(self):
        with self.assertRaisesRegex(SystemExit, "every crossing is an error: no setting bad"):
            self.do(curb_bench.run, out=self.out("e"), set=["bad=1"])
        with self.assertRaisesRegex(SystemExit, "no setting"):
            self.do(curb_bench.run, out=self.out("e"), set=["limit=nan"])
        with self.assertRaises(S.Wrong):
            self.do(curb_bench.run, out=self.out("e"), grid=["step=many"])

    def test_what_there_is_of_a_run_is_kept(self):
        planner, whole = sys.modules["fake"], sys.modules["fake"].run

        def ends(work, cores, args):
            for k, row in enumerate(whole(work, cores, args)):
                if k == 30:
                    raise how
                yield dict(row, shake=math.inf)
        planner.run = ends
        for how in (KeyboardInterrupt(), SystemExit("one of the processes ended"), RuntimeError("x")):
            with self.assertRaises((SystemExit, RuntimeError)):
                self.do(curb_bench.run, out=self.out("p"))
            rows, meta = curb_bench.read(self.out("p"))
            self.assertEqual(len(rows), 30)
            self.assertIsNone(rows[0]["shake"])
            self.assertTrue(meta["partial"])
            with open(os.path.join(self.out("p"), "report.html"), encoding="utf-8") as f:
                self.assertIn("Only a part of a run", f.read())
        planner.run = whole
        self.assertIn("takes the place of", self.do(curb_bench.run, out=self.out("p")))
        self.assertNotIn("partial", curb_bench.read(self.out("p"))[1])

    def test_grid_is_what_is_run(self):
        self.do(curb_bench.run, out=self.out("g"), grid=["step=3", "approach=5"])
        rows, _ = curb_bench.read(self.out("g"))
        self.assertEqual((len(rows), len({r["approach"] for r in rows})), (30, 5))

    def test_which_are_replayed(self):
        rows = [dict(id=k, verdict=v, margin=m, clearance=3.0, seconds=9.0) for k, (v, m) in enumerate((("crossed", 5.0), ("failed", -9.0), ("crossed", 1.0), ("refused", None), ("error", None)))]
        rows[0]["rough"] = "it turned"
        ask = lambda **more: [r["id"] for r in curb_bench.picked(rows, argparse.Namespace(**dict(dict(ids=None, which="all", worst=False, n=64, folder="x"), **more)))]
        self.assertEqual(ask(), [0, 1, 2, 3])
        self.assertEqual(ask(worst=True, n=2), [1, 2])
        self.assertEqual((ask(which="failed"), ask(which="rough"), ask(ids="3,0")), ([1], [0, 1], [3, 0]))
        with self.assertRaises(SystemExit):
            ask(ids="77")

    def test_show(self):
        self.do(curb_bench.run, out=self.out("s"), n=20, set=["limit=9"], robot="was.planin")
        said = self.do(curb_bench.show, folder=self.out("s"), id="7")
        self.assertIn("by was.planin", said)
        self.assertNotIn("NOT AS", said)                          # with the run's own settings
        self.assertIn("by here.planin", self.do(curb_bench.show, folder=self.out("s"), id="7", robot="here.planin"))
        sys.modules["fake"] = fake(more=1)
        sys.modules["fake"].show = lambda s, settings, args: (dict(verdict="failed", seconds=1.0, margin=0.0), "")
        self.assertIn("NOT AS IN THE RUN", self.do(curb_bench.show, folder=self.out("s"), id="7"))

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

    def test_tune_is_judged_on_crossings_it_has_not_seen(self):
        planner, tried = sys.modules["fake"], []
        whole = planner.run
        planner.run = lambda work, cores, args: (tried.append([s["step"] for s, _ in work]), whole(work, cores, args))[1]
        self.do(curb_bench.tune, out=self.out("t"), n=50, rounds=2, tries=4, each=10)
        self.assertEqual([len(t) for t in tried], [50, 50, 50, 50])        # two rounds of five settings on ten, then before and after
        self.assertEqual(tried[2], tried[3])
        self.assertFalse(set(tried[2]) & (set(tried[0]) | set(tried[1])))

    def test_tune_does_not_dare(self):
        """Refuses over its limit; over 12 cm it falls one time in ten. What it dares is not better."""
        planner = fake()

        def run(work, cores, args):
            for s, settings in work:
                h = abs(s["step"])
                row = dict(s, seconds=9.0, margin=4.0, clearance=3.0, tilt=0.0, why="")
                yield dict(s, verdict="refused", why="too high") if h > settings.get("limit", 12.0) else dict(row, verdict="failed" if h > 12 and int(h * 1000) % 10 == 0 else "crossed")
        planner.run = run
        sys.modules["fake"] = planner
        try:
            self.do(curb_bench.tune, out=self.out("t"), n=600, rounds=6, tries=20, each=40)
            dared = False
        except SystemExit as why:
            self.assertIn("do not use them", str(why))
            dared = True
        self.assertEqual(os.path.exists(os.path.join(self.out("t"), "settings.worse.json")), dared)
        self.assertEqual(os.path.exists(os.path.join(self.out("t"), "settings.json")), not dared)
        failed = [sum(r["verdict"] == "failed" for r in curb_bench.read(os.path.join(self.out("t"), k))[0]) for k in ("before", "after")]
        self.assertEqual(failed[1] > failed[0], dared)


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
        # A plan made on the way that finds no crossing ends it on the robot, whatever becomes of the dry run.
        again = gen2.judge(self.result(replan_refused="level plan refused: too high"))
        self.assertEqual((again["verdict"], again["why"]), ("failed", "the terrain looked at again cannot be crossed: level plan refused: too high"))
        no = gen2.judge({"class": "refused", "summary": "per-wheel plan refused: too steep (planned in 3.0 ms)"})
        self.assertEqual((no["verdict"], no["why"]), ("refused", "too steep"))
        self.assertEqual(gen2.judge({"error": "no key 'x'"})["verdict"], "error")

    def test_what_is_built_is_of_this_checkout(self):
        """A copied checkout comes with what the other one built, which is of the other one's sources."""
        with tempfile.TemporaryDirectory() as there:
            called, out = [], os.path.join(there, "Saved", "CurbBench", "build")

            def call(command):
                called.append("make" if "--build" in command else "configure")
                os.makedirs(out, exist_ok=True)
                open(os.path.join(out, "curb_bench"), "w").close()
            for core in ("one", "two"):
                os.makedirs(os.path.join(there, core, "Tools", "CurbBench"))
                with open(os.path.join(there, core, "Tools", "CurbBench", "a.cpp"), "w") as f:
                    f.write("int A;")
            with unittest.mock.patch.multiple(gen2, ROOT=there, _call=call, cmake=lambda: "cmake"):
                for core in ("one", "one", "two"):
                    gen2.build.__wrapped__(os.path.join(there, core))
                self.assertEqual(called, ["configure", "make", "make", "configure", "make"])

    def test_the_print_of_a_robot(self):
        with tempfile.TemporaryDirectory() as there:
            def has(**files):
                for name, text in files.items():
                    with open(os.path.join(there, name.replace("_", ".")), "w") as f:
                        f.write(text)
                return gen2.print_of(os.path.join(there, "scene.xml"))
            first = has(scene_xml='<mujoco><mesh file="a.obj"/></mujoco>', a_obj="1", b_obj="1", robot_json="1")
            self.assertEqual(has(b_obj="2", robot_json="2"), first)             # what the model does not take
            self.assertNotEqual(has(a_obj="2"), first)
            self.assertEqual(has(a_obj="1"), first)
            self.assertNotEqual(has(scene_xml='<mujoco> <mesh file="a.obj"/></mujoco>'), first)

    def test_case(self):
        line = gen2.case({"id": 3, "step": -12.5, "approach": 4.0, "step_err": 0.5, "grip": 0.7}, {"T.LegSpeed": 40.0, "Ramms.Curb.X": 1})
        # Down 12.5 cm with the far side half a centimeter higher than it is told: it is told 13.
        self.assertEqual(line, "id=3 step=-13 approach=4 true_far=0.5 T.LegSpeed=40.0")
        self.assertIn(' robot="', gen2.case({"id": 0, "step": 5.0}, {}, "Unreal Projects/a.planin"))
        self.assertEqual(gen2.cvars({"T.LegSpeed": 40.0, "Ramms.Curb.X": 1}), ("Ramms.Curb.X=1",))
        # Who plans it is each crossing's own too, not the whole program's.
        self.assertEqual(gen2.case({"id": 1, "step": 8.0}, {"planner": "steady"}), "id=1 step=8 planner=steady")
        self.assertEqual(gen2.cvars({"planner": "steady"}), ())


class Report(unittest.TestCase):
    def test_reasons_are_one_but_for_their_numbers(self):
        rows = [{"verdict": "failed", "why": w} for w in ("too high by 1.5 cm", "too high by 3 cm", "it fell")]
        self.assertEqual(report.reasons(rows, "failed"), [("too high by 1.5 cm", 2), ("it fell", 1)])

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_the_page_runs(self):
        """Its script, with the little of a browser it asks for: with rows, with nothing that varies, with no rows."""
        row = dict(id=1, step=5.0, approach=1.0, verdict="failed", why="<b>it's</b> </script>", seconds=1.0, margin=None, clearance=None, stance="a")
        for rows in ([row, dict(row, step=-6.0, verdict="crossed", margin=2.0, stance="b")], [row], []):
            with tempfile.TemporaryDirectory() as there:
                path = os.path.join(there, "r.html")
                report.write(path, rows, {"planner": "x"}, "said")
                with open(path, encoding="utf-8") as f:
                    page = f.read()
                self.assertEqual(page.count("</script>"), 1)
                script = re.search(r"<script>(.*)</script>", page, re.S).group(1)
                done = subprocess.run(["node", "-e", BROWSER + script + ";console.log('rows', $('table').children.length)"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                self.assertIn("rows %d" % (len(rows) + 1), done.stdout)


BROWSER = """
const made = {}, element = () => { const e = { children: [], style: {}, classList: { add() {}, remove() {} }, append(...c) { for (const x of c) { e.children.push(x); if (x.selected || e.value === undefined) e.value = x.value; } },
  setAttribute() {}, addEventListener() {}, querySelectorAll() { return []; }, replaceChildren(...c) { e.children = c; }, insertRow() { const r = element(); e.children.push(r); return r; }, insertCell() { return e.insertRow(); } }; return e; };
const document = { getElementById: id => made[id] ??= element(), createElement: element, createElementNS: element };
"""


@unittest.skipIf(mujoco is None, "no mujoco")
class Worlds(unittest.TestCase):
    """The ground a robot of the simulated planner is given is the scenario's: looked at with rays, not with what laid it."""

    ROBOT = """<mujoco><worldbody><geom name="_" type="sphere" size="0.01" pos="0 0 9"/>
      <body name="low"><geom name="low" type="box" size="3 4 0.5"/></body><body name="high"><geom name="high" type="box" size="3 4 0.5"/></body>
      <body name="R_base" pos="0 0 2"><freejoint name="R_free"/><geom name="g" size="0.1" mass="50"/>
        <body name="R_rider" pos="0 0 0.5"><geom size="0.1" mass="80"/></body></body></worldbody></mujoco>"""

    def setUp(self):
        import simulated
        self.planner = simulated
        simulated._robot.update(m=mujoco.MjModel.from_xml_string(self.ROBOT), prefix="R_")

    def height(self, m, d, x, y):
        geom = np.zeros(1, np.int32)
        m.geom_group[:] = 5
        m.geom_group[[m.geom("low").id, m.geom("high").id]] = 0
        group = np.array([1, 0, 0, 0, 0, 0], np.uint8)
        far = mujoco.mj_ray(m, d, np.array([x, y, 3.0]), np.array([0, 0, -1.0]), group, 1, -1, geom)
        return 100 * (3.0 - far)

    def test_the_ground_is_the_scenarios(self):
        for s in ({"step": 15.0}, {"step": -15.0, "approach": 20.0}, {"step": 5.0, "near_rise": 5.0, "far_rise": -4.0}, {"step": -5.0, "near_rise": 4.0, "far_rise": -5.0},
                  {"step": 4.5, "near_rise": 5.0, "far_rise": -5.0, "approach": -25.0}, {"step": 8.0, "near_side": 3.0, "far_side": -2.0}):
            m = self.planner.world(s)[0]
            d = mujoco.MjData(m)
            mujoco.mj_forward(m, d)
            a = math.radians(s.get("approach", 0.0))
            n, along = np.array([math.cos(a), -math.sin(a)]), np.array([-math.sin(a), -math.cos(a)])        # MuJoCo's y is to the left
            tan = {k: math.tan(math.radians(s.get(k, 0.0))) for k in ("near_rise", "near_side", "far_rise", "far_side")}
            for past in (-1.5, -0.6, -0.39, -0.2, -0.05, 0.05, 0.2, 0.39, 0.6, 1.5):
                for beside in (-0.8, 0.0, 0.8):
                    x, y = n * past + along * beside
                    side = "near" if past < 0 else "far"
                    is_at = (0.0 if past < 0 else s["step"]) + 100 * (tan[side + "_rise"] * past + tan[side + "_side"] * beside)
                    self.assertAlmostEqual(self.height(m, d, x, y), is_at, delta=0.05, msg="%s, %g past the edge, %g beside" % (s, past, beside))

    def test_what_is_drawn_is_where_it_is(self):
        """The two pieces of ground of a recording are the world's surfaces, and between them all of the lane."""
        for s in ({"step": 15.0}, {"step": -12.0, "approach": 28.0, "near_side": 2.0}, {"step": 9.0, "approach": -28.0, "far_rise": 4.0}):
            m = self.planner.world(s)[0]
            d = mujoco.MjData(m)
            mujoco.mj_forward(m, d)
            pieces, area = self.planner.drawn_ground(s, "crossed"), 0.0
            for piece, side in zip(pieces, (-1, 1)):
                top = np.array(piece["top"])
                x, y = top[:, 0], top[:, 1]
                part = 0.5 * float(np.sum(x * np.roll(y, -1) - y * np.roll(x, -1)))
                self.assertGreater(part, 0.0)                     # counterclockwise
                area += part
                middle = top.mean(axis=0)
                self.assertAlmostEqual(self.height(m, d, middle[0], middle[1]), 100 * middle[2], delta=0.05)
                self.assertLess(piece["bottom"], top[:, 2].min())
            low, high, wide = self.planner.LANE
            self.assertAlmostEqual(area, (high - low) * 2 * wide, places=4)

    def test_the_rider(self):
        m = self.planner.world({"step": 10.0, "load": 1.5, "ahead": 4.0, "side": 3.0, "grip": 0.5})[0]
        rider = m.body("R_rider")
        self.assertAlmostEqual(float(rider.mass[0]), 120.0)
        np.testing.assert_allclose(rider.ipos, [0.04, -0.03, 0.0], atol=1e-9)        # to the right
        self.assertAlmostEqual(float(m.geom("low").friction[0]), 0.5)
        self.assertAlmostEqual(float(self.planner._robot["m"].body("R_rider").mass[0]), 80.0)

    def cross(self, s, measured=None, phases=("Cross", "Done"), said="climbed", during=None, sticks=None, back=None, at=20, later=None, ticks=None):
        """The simulated planner's crossing of a robot that does as told: its row, and what its traces were made to see. said may be by the tick; later is
        what else is measured from tick at on."""
        planner, seen = self.planner, []
        m, up, beyond = planner.world(s)
        d = mujoco.MjData(m)
        d.qpos[:3] = 0.6, 0.0, max(0.0, s["step"] / 100) + 0.7
        mujoco.mj_forward(m, d)
        felt = dict({"margin": 5.0, "rocked": 0.0, "clearance": 2.0, "tilt": 0.5, "turn": 0.3, "turned": 0.1, "peak": 2.0, "shake": 0.5, "strike": 0.0, "strike_body": "frame", "face": 0.0,
                     "air_load": 0.0, "early": 0.0, "effort": 0.5, "at_limit": 0.0, "seat_effort": 0.5, "seat_at_limit": 0.0, "wheels": [[0.2, 0.0, 0.3], [0.9, 0.0, 0.3]]}, **measured or {})

        class Robot:
            ticks = 0
            set = hold = lambda self, *a: True
            begin = meter = think = lambda self, *a: None
            negotiate = lambda self: (True, "")
            measured = lambda self: felt

            def seen(self, *a):
                seen.append(a)

            def control(self, name, value):
                if sticks is not None:
                    sticks.setdefault(name, {})[self.ticks] = value

            def tick(self, seconds):
                self.ticks += 1
                if ticks is not None:
                    ticks.append(seconds)
                felt.update(later if later and self.ticks >= at else {})

            def step(self, n):
                d.time += n * m.opt.timestep
                if during and self.ticks == at:
                    during(d)
                    mujoco.mj_forward(m, d)

            def state(self):
                over = 200 if back or s.get("pause") else 40
                words = said(self.ticks) if callable(said) else said
                state = {"phase": phases[0] if self.ticks < over else phases[1], "status": words, "line": "Said: " + words, "can_steer": 30 <= self.ticks < 40}
                return dict(state, backing_out=back[0] <= self.ticks < min(back[1], over), backed_out=back[1] > over and self.ticks >= over) if back else state

            def crossing(self, lines):
                return {"stats": dict(dict.fromkeys(("Stops", "MinPlannedMarginCm", "MinMeasuredMarginCm", "MinSwingClearanceCm", "Holds", "Replans", "LateralDriftCm"), 0.0),
                                      CrossingSeconds=0.0 if phases[0] == "Plan" else 3.0)}
        planner._robot.update(controls={}, free=0, host=types.SimpleNamespace(OVER=("Idle", "Done", "Aborted", "Faulted")))
        return planner.cross(Robot(), m, d, s, {}, up, beyond, False, None, 0.1, 16.0), seen

    def test_what_a_crossing_came_to(self):
        up = {"step": 15.0}
        self.assertEqual(self.cross(up)[0]["verdict"], "crossed")
        self.assertNotIn("rough", self.cross(up)[0])
        for measured, why in (({"tilt": 30.0}, "tipped"), ({"strike": 50.0}, "frame struck"), ({"wheels": [[-0.2, 0.0, 0.3], [0.9, 0.0, 0.3]]}, "1 of its wheels are not past")):
            row, _ = self.cross(up, measured)
            self.assertEqual(row["verdict"], "failed")
            self.assertIn(why, row["why"])
        for measured, how in (({"rocked": 0.4}, "0.40 s"), ({"turn": -3.0}, "turned 3.0"), ({"peak": 5.0}, "5.0 m/s^2"), ({"clearance": -0.41}, "0.4 cm in the ground"),
                              ({"face": 300.0}, "face with 300 N"), ({"tilt": 4.0}, "leaned 4.0 deg on ground of 0.0")):
            self.assertIn(how, self.cross(up, measured)[0]["rough"])
        self.assertEqual(self.cross(up, phases=("Cross", "Faulted"), said="the heading turned")[0]["verdict"], "failed")
        self.assertEqual(self.cross(up, phases=("Plan", "Faulted"), said="refused at rest: too steep")[0]["verdict"], "refused")
        row = self.cross(up, {"face": 9000.0}, phases=("Plan", "Faulted"), said="refused at rest: too steep")[0]
        self.assertEqual(row["verdict"], "failed", "it had run into the curb first")

    def test_the_stick_to_the_side(self):
        """steer: forward alone until the crossing can be steered out of; then to the side too, until it is over."""
        sticks = {}
        row, _ = self.cross({"step": 15.0, "steer": -0.6}, {"turned": -40.0}, sticks=sticks)
        forward, turn = sticks["drive.forward"], sticks["drive.turn"]
        self.assertEqual({turn[k] for k in turn if k < 30}, {0.0})
        self.assertEqual({(forward[k], turn[k]) for k in turn if 30 <= k < 40}, {(0.8, -0.6)})
        self.assertEqual({(forward[k], turn[k]) for k in turn if k >= 40}, {(None, None)})
        self.assertEqual((row["verdict"], row["steered"], row["turn"]), ("crossed", -40.0, 0.3))       # (what it was asked for is not rough)
        self.assertAlmostEqual(row["open"], 10 / 16, delta=0.02)
        self.assertNotIn("rough", row)
        self.assertIn("turned 3.0", self.cross({"step": 15.0, "steer": -0.6}, {"turn": 3.0})[0]["rough"])       # what it turned before it was asked to is
        self.assertEqual(self.cross({"step": 15.0, "steer": -0.6}, later={"turn": 9.0}, at=35)[0]["turn"], 0.3)
        self.assertEqual(self.cross({"step": 15.0}, later={"turn": 9.0}, at=35)[0]["turn"], 9.0)
        sticks.clear()
        self.cross({"step": 15.0, "steer": -5.0}, sticks=sticks)
        self.assertEqual({v for v in sticks["drive.turn"].values() if v}, {-1.0})
        some = {"verdict": "crossed", "why": "", "seconds": 9.0, "margin": 5.0, "clearance": 2.0}
        self.assertIn("steered out of 1 of them, by 40 deg", curb_bench.tell([dict(some, steered=-40.0, open=1.5), dict(some, steered=0.1, open=0.0), some]))
        sticks.clear()
        self.assertNotIn("steered", self.cross({"step": 15.0}, sticks=sticks)[0])
        self.assertEqual({v for v in sticks["drive.turn"].values() if v is not None}, {0.0})

    def test_a_ride_up_to_it(self):
        """ride: curb assist on, the stick held as far as it says, and the crossing begins by itself -- or the robot stands before the curb, or drives at it."""
        sticks = {}
        row, _ = self.cross({"step": 15.0, "ride": 300.0, "stick": 0.6, "think": 0.2}, sticks=sticks)
        self.assertEqual(row["verdict"], "crossed")
        self.assertEqual({v for v in sticks["drive.forward"].values() if v is not None}, {0.6})
        self.assertEqual(set(sticks["curb.assist"].values()), {1.0})
        row, _ = self.cross({"step": 15.0, "ride": 300.0}, {"wheels": [[-0.2, 0.0, 0.3], [-0.9, 0.0, 0.3]]}, phases=("Idle", "Idle"), said="too steep")
        self.assertEqual((row["verdict"], row["why"], row["short"]), ("refused", "it stopped short: Said: too steep", 20.0))
        row, _ = self.cross({"step": 15.0, "ride": 300.0}, phases=("Idle", "Idle"), said="nothing ahead")
        self.assertEqual((row["verdict"], row["why"], row["short"]), ("failed", "it drove 2 of its wheels over the edge: Said: nothing ahead", -90.0))
        # Backed up to it: held back all the while, and its back to it as it begins.
        sticks.clear()
        row, _ = self.cross({"step": 15.0, "ride": 300.0, "stick": -0.6}, {"wheels": [[-0.2, 0.0, 0.3], [-0.9, 0.0, 0.3]]}, phases=("Idle", "Idle"), said="not back", sticks=sticks)
        self.assertEqual((row["verdict"], row["why"], row["short"]), ("refused", "it stopped short: Said: not back", 20.0))
        self.assertEqual({v for v in sticks["drive.forward"].values() if v is not None}, {-0.6})
        m, up, _ = self.planner.world({"step": 15.0, "near_rise": 3.0})
        self.planner._robot.update(qpos=mujoco.MjData(m).qpos.copy(), free=0)
        to, fro = self.planner.stand(m, up, 3.0), self.planner.stand(m, up, 3.0, back=True)
        at = m.jnt_bodyid[0]
        np.testing.assert_allclose(fro.xmat[at].reshape(3, 3) @ np.diag([-1.0, -1.0, 1.0]), to.xmat[at].reshape(3, 3), atol=1e-6)        # turned round, as upright
        self.assertAlmostEqual(float(to.xpos[at][0]), float(fro.xpos[at][0]), places=6)
        # Ridden into it, or over, it has not refused it.
        short = {"wheels": [[-0.2, 0.0, 0.3], [-0.9, 0.0, 0.3]]}
        for measured, why in (({"face": 9000.0}, "a wheel ran into the curb's face with 9000 N"), ({"tilt": 160.0}, "it tipped 160 deg")):
            row, _ = self.cross({"step": 15.0, "ride": 300.0}, dict(short, **measured), phases=("Idle", "Idle"), said="too high")
            self.assertEqual((row["verdict"], row["why"]), ("failed", why + ": Said: too high"))

    def test_one_that_stands_nose_up_by_itself(self):
        """The first robot stands 1.4 deg nose up before it begins and 1.6 after: it is where it was, not off the surface it is on."""
        def lean(by):
            half = math.radians(by) / 2
            return lambda d: d.qpos.__setitem__(slice(3, 7), (math.cos(half), 0.0, -math.sin(half), 0.0))
        self.assertEqual(self.cross({"step": 15.0}, during=lean(1.6), at=0)[0]["verdict"], "crossed")
        self.assertEqual(self.cross({"step": 15.0}, during=lean(1.6), at=30)[0]["verdict"], "failed")

    def test_one_that_never_ends(self):
        with unittest.mock.patch.object(self.planner, "TIMEOUT_S", 1.0):
            row, _ = self.cross({"step": 15.0, "back": 0.2}, back=(999, 999), said="waiting")
        self.assertEqual((row["verdict"], row["why"]), ("failed", "it never finished: waiting"))

    def test_a_long_frame(self):
        """hitch: the physics goes on for so long with nothing ticked, once, and the next tick is told of all of it."""
        for s, longest in (({"step": 15.0}, 1 / 16), ({"step": 15.0, "hitch": 0.3, "hitch_at": 1.0}, 1 / 16 + 0.3)):
            ticks = []
            self.assertEqual(self.cross(s, ticks=ticks)[0]["verdict"], "crossed")
            self.assertAlmostEqual(max(ticks), longest)
            self.assertEqual(sum(t > 0.07 for t in ticks), 1 if "hitch" in s else 0)

    def test_a_pause(self):
        """pause: forward, let go for two seconds or for pause_for, and forward again until it is over."""
        said = lambda k: "Paused: push the stick forward to go on" if 12 <= k < 40 else "crossing"
        for asked, seconds, paused in (({}, 2.0, 28 / 16), ({"pause_for": 0.5}, 0.5, 5 / 16), ({"pause_for": 3.0}, 3.0, 28 / 16)):
            sticks = {}
            row, _ = self.cross({"step": 15.0, "pause": 0.5, **asked}, sticks=sticks, said=said)
            held = [(v, len(list(some)) / 16) for v, some in itertools.groupby(sticks["drive.forward"].values()) if v is not None]
            self.assertEqual([v for v, _ in held], [1.0, 0.0, 1.0])
            self.assertAlmostEqual(held[0][1], 0.5, delta=0.1)
            self.assertAlmostEqual(held[1][1], seconds, delta=0.1)
            self.assertEqual(row["verdict"], "crossed")
            self.assertAlmostEqual(row["paused"], paused, delta=0.13)                   # (as the controller has it, which may take a moment)
            self.assertNotIn("sent_back", row)
        self.assertNotIn("paused", self.cross({"step": 15.0})[0])
        self.assertEqual(self.cross({"step": 15.0, "pause": 0.5})[0]["paused"], 0.0)
        in_place = lambda k: "Paused: let go, the crossing finishes where the robot stands" if 12 <= k < 20 else "climbed, finished in place"
        self.assertEqual(self.cross({"step": 15.0, "pause": 0.5}, said=in_place)[0]["paused"], 0.0)
        some = {"verdict": "crossed", "why": "", "seconds": 9.0, "margin": 5.0, "clearance": 2.0}
        self.assertIn("paused on the way in 2 of them; 1 were over by then", curb_bench.tell([dict(some, paused=2.0), dict(some, paused=0.1), dict(some, paused=0.0), some]))

    def test_a_pause_and_then_back(self):
        """pause and back: each when it is asked for, and that it began to go back is noted though it did as he let go for a while."""
        near, sticks = {"wheels": [[-0.9, 0.0, 0.3], [-0.2, 0.0, 0.3]]}, {}
        row, _ = self.cross({"step": 15.0, "pause": 0.5, "pause_for": 0.5, "back": 2.0}, near, sticks=sticks, back=(60, 999))
        self.assertEqual([v for v, _ in itertools.groupby(sticks["drive.forward"].values()) if v is not None], [1.0, 0.0, 1.0, 0.0, -1.0])
        self.assertEqual(row["returned"], True)
        sticks.clear()
        row, _ = self.cross({"step": 15.0, "pause": 3.3, "pause_for": 1.0, "back": 2.0}, near, sticks=sticks, back=(60, 999))
        self.assertEqual([v for v, _ in itertools.groupby(sticks["drive.forward"].values()) if v is not None], [1.0, 0.0, -1.0, 0.0, -1.0])
        self.assertAlmostEqual(row["sent_back"], 58 / 16, delta=0.1)

    def test_what_each_planner_has_no_use_for(self):
        """What the rider does on the way is for the whole robot alone, and every condition there is is one of a scenario."""
        import gen1
        for planner in (gen1, gen2):
            self.assertLessEqual({"steer", "pause", "pause_for", "back", "again"}, set(planner.IGNORES))
        for planner in (gen1, gen2, self.planner):
            self.assertLessEqual(set(planner.IGNORES) | set(planner.RANGES), set(S.KEYS))
            self.assertFalse(set(planner.IGNORES) & set(planner.RANGES))
        both = {"step": (5.0, 9.0), "pause": (0.0, 2.0), "pause_for": (0.0, 2.0), "back": (0.0, 2.0), "again": (0.0, 2.0)}
        S.check(both, "up")
        for key in ("pause", "pause_for", "back", "again"):
            with self.assertRaisesRegex(S.Wrong, "%s's range is of seconds, from 0 up" % key):
                S.check(dict(both, **{key: (-1.0, 2.0)}), "up")
        for key, whose in (("pause_for", "pause"), ("again", "back")):
            with self.assertRaisesRegex(S.Wrong, "%s is nothing without %s" % (key, whose)):
                S.check({k: v for k, v in both.items() if k != whose}, "up")

    def test_the_stick_pulled_back(self):
        """back: forward, let go for a second, and back until it is over; again: forward again; and forward again too where the robot does not go."""
        def held(sticks):
            """The stick: each place it was held at, and for how many ticks."""
            return [(v, len(list(some))) for v, some in itertools.groupby(sticks["drive.forward"].values()) if v is not None]
        up, near = {"step": 15.0, "back": 2.0}, {"wheels": [[-0.9, 0.0, 0.3], [-0.2, 0.0, 0.3]]}
        sticks = {}
        row, _ = self.cross(up, near, sticks=sticks, back=(60, 999))
        self.assertEqual([v for v, _ in held(sticks)], [1.0, 0.0, -1.0])
        self.assertAlmostEqual(held(sticks)[0][1] / 16, 2.0, delta=0.1)
        self.assertAlmostEqual(held(sticks)[1][1] / 16, 1.0, delta=0.1)
        self.assertEqual((row["verdict"], row["returned"]), ("crossed", True))
        self.assertAlmostEqual(row["sent_back"], 58 / 16, delta=0.1)
        self.assertIn("2 of its wheels are past the edge", self.cross(up, back=(60, 999))[0]["why"])      # (it says it is back, and stands on the far side)
        sticks.clear()
        row, _ = self.cross(dict(up, again=1.5), sticks=sticks, back=(60, 90))
        self.assertEqual([v for v, _ in held(sticks)], [1.0, 0.0, -1.0, 1.0])
        self.assertEqual((row["verdict"], row["returned"]), ("crossed", False))
        self.assertIsNotNone(row["sent_back"])
        self.assertIn("not past the edge", self.cross(dict(up, again=1.5), near, back=(60, 90))[0]["why"])
        sticks.clear()
        row, _ = self.cross(up, sticks=sticks, back=(999, 0))
        self.assertEqual([v for v, _ in held(sticks)], [1.0, 0.0, -1.0, 1.0])
        self.assertEqual((row["verdict"], row["sent_back"], row["returned"]), ("crossed", None, False))
        self.assertNotIn("returned", self.cross({"step": 15.0})[0])
        sticks.clear()
        self.cross(dict(up, again=3.0), near, said="Finished -- release the stick to drive", sticks=sticks, back=(60, 999))
        self.assertEqual(held(sticks)[-1][0], 0.0)                                                      # (told that it is over, he lets go)
        sticks.clear()
        self.cross(up, near, said=lambda k: "Cancelled -- release the stick to drive" if k >= 100 else "going back", sticks=sticks, back=(60, 999))
        self.assertEqual([v for v, _ in held(sticks)], [1.0, 0.0, -1.0, 0.0])
        self.assertAlmostEqual(min(k for k, v in sticks["drive.forward"].items() if k > 100 and v == 0.0), 116, delta=1)     # (a second later)
        sticks.clear()
        self.cross(dict(up, steer=0.6), near, sticks=sticks, back=(60, 999))                            # to the side only where he holds it forward
        self.assertEqual({sticks["drive.turn"][k] for k, v in sticks["drive.forward"].items() if v in (0.0, -1.0) and k < 200}, {0.0})
        sticks.clear()
        row, _ = self.cross(up, sticks=sticks, said="Paused: it cannot go back from here (too high)", back=(999, 0))
        self.assertIn("too high", row["no_way_back"])
        # Where it cannot go on again either, he has it take him back after all.
        sticks.clear()
        row, _ = self.cross(dict(up, again=1.5), near, sticks=sticks, said=lambda k: "Paused: it cannot go on from here (by the edge)" if 85 <= k < 130 else "going", back=(60, 999))
        self.assertEqual([v for v, _ in held(sticks)], [1.0, 0.0, -1.0, 1.0, 0.0, -1.0])
        self.assertEqual((row["verdict"], row["returned"]), ("crossed", True))
        self.assertIn("by the edge", row["no_way_on"])

    def test_what_went_back_is_judged_as_the_rest(self):
        up, near = {"step": 15.0, "back": 2.0}, {"wheels": [[-0.9, 0.0, 0.3], [-0.2, 0.0, 0.3]]}
        for measured, why in (({"tilt": 30.0}, "tipped"), ({"strike": 50.0}, "frame struck")):
            row, _ = self.cross(up, dict(near, **measured), back=(60, 999))
            self.assertEqual((row["verdict"], row["returned"]), ("failed", True))
            self.assertIn(why, row["why"])
        row, _ = self.cross(up, near, phases=("Cross", "Faulted"), said="stalled", back=(60, 0))
        self.assertEqual((row["verdict"], row["returned"], row["why"]), ("failed", False, "stalled"))
        row, _ = self.cross(up, near, phases=("Cross", "Aborted"), said="the heading turned", back=(60, 0))
        self.assertEqual((row["verdict"], row["returned"]), ("failed", False))
        # As it stood on the surface it is back on, or with that.
        def nose_down(by):
            half = math.radians(by) / 2
            return lambda d: d.qpos.__setitem__(slice(3, 7), (math.cos(half), 0.0, math.sin(half), 0.0))
        self.assertEqual(self.cross(dict(up, near_rise=3.0), near, during=nose_down(6.0), at=60, back=(60, 999))[0]["verdict"], "failed")
        self.assertEqual(self.cross(dict(up, near_rise=-3.0), near, during=nose_down(3.0), at=60, back=(60, 999))[0]["verdict"], "crossed")
        # Handed back with the stick still pulled back, and driven on by it.
        def drive_on(d):
            d.qpos[0] -= 0.5
        self.assertIn("went on by 0.50 m", self.cross(up, near, during=drive_on, at=210, back=(60, 999))[0]["why"])
        # (But one he backs away from the curb with, no leg moved for it yet, is his to drive.)
        for said, last in (("cancelled: the rider pulled the stick back before any leg moved", None), ("cancelled: the rider held the stick back with no wheel lifted", -1.0)):
            sticks = {}
            self.cross(up, near, phases=("Prepare", "Aborted"), said=said, sticks=sticks, back=(60, 999))
            self.assertEqual(sticks["drive.forward"][max(sticks["drive.forward"])], last)
        some = {"verdict": "crossed", "why": "", "seconds": 9.0, "margin": 5.0, "clearance": 2.0}
        said = curb_bench.tell([dict(some, sent_back=3.0, returned=True), dict(some, sent_back=4.0, returned=False), dict(some, sent_back=None, returned=True),
                                dict(some, sent_back=None, returned=True), dict(some, sent_back=None, returned=True), dict(some, sent_back=None, returned=False, no_way_back="Paused: it cannot go back from here (too high)"), some])
        self.assertIn("sent back in 2 of them, 1 all the way; called off in 3,", said)
        self.assertRegex(said, "not back +1 .*too high")
        row, _ = self.cross(up, near, phases=("Prepare", "Aborted"), said="cancelled: the rider held the stick back")                   # before a wheel had begun to cross
        self.assertEqual((row["verdict"], row["sent_back"], row["returned"]), ("crossed", None, True))
        self.assertEqual(self.cross({"step": 15.0}, near, phases=("Prepare", "Aborted"), said="cancelled: the rider held the stick back")[0]["verdict"], "failed")

    def test_a_simulation_that_is_none(self):
        def warned(which):
            def do(d):
                d.warning[which].number += 1
            return do

        def lost(d):
            d.qpos[0] = math.nan
        for during, why in ((lost, "came apart"), (warned(mujoco.mjtWarning.mjWARN_BADQACC), "came apart"), (warned(mujoco.mjtWarning.mjWARN_BADCTRL), "no number"),
                            (warned(mujoco.mjtWarning.mjWARN_CONTACTFULL), "contacts"), (warned(mujoco.mjtWarning.mjWARN_CNSTRFULL), "contacts")):
            row, _ = self.cross({"step": 15.0}, during=during)
            self.assertEqual(row["verdict"], "failed")
            self.assertIn(why, row["why"])

    def test_a_library_of_its_own(self):
        """Another command's build changes the one that is there, and not the one a run has."""
        import robot
        with tempfile.TemporaryDirectory() as there:
            made = os.path.join(there, "librobot_host.so")
            with open(made, "w") as f:
                f.write("one")
            with unittest.mock.patch.object(robot, "build", lambda: made):
                has = self.planner.build.__wrapped__()
            if os.name == "nt":
                self.assertEqual(has, made)       # Windows lets nobody write over one that is loaded
                return
            with open(made, "w") as f:
                f.write("two")
            with open(has) as f:
                self.assertEqual(f.read(), "one")

    def test_what_it_is_made_to_see(self):
        """step_err: the far surface seen that much lower than it is; edge_err: the edge seen that much nearer."""
        _, seen = self.cross({"step": 15.0, "approach": 30.0, "edge_err": 1.2, "step_err": 0.7})
        (at, normal, nearer, near, far), = seen
        self.assertEqual((at, nearer, near, far), ((0.0, 0.0), 1.2, 0.0, -0.7))
        np.testing.assert_allclose(normal, (math.cos(math.pi / 6), math.sin(math.pi / 6)))             # in Unreal's axes: y to the right

    def test_gen1_strikes_and_tips(self):
        import gen1
        meter = types.SimpleNamespace(t0=1.0, t1=9.0, min_margin=[0.04], min_clear=[0.02], max_pitch=1.0, max_roll=0.5, stops=0, peak={"mag": 0.3}, sum_a2=1.0, n_a=100)
        cx = types.SimpleNamespace(climb_blended=lambda: None, descend_blended=lambda: None, meter=meter, strikes={}, d=types.SimpleNamespace(time=9.0), label="")
        self.assertEqual(gen1.cross(cx, {"step": 10.0})["verdict"], "crossed")
        self.assertEqual(gen1.cross(types.SimpleNamespace(**dict(vars(cx), strikes={"frame": 1})), {"step": 10.0})["why"], "it struck: frame")
        meter.min_margin = [-0.01]
        self.assertEqual(gen1.cross(cx, {"step": 10.0})["verdict"], "failed")

    def test_what_is_said_of_the_robot_itself_is_not_what_is_measured(self):
        """step_err: told less than there is. gen1 climbs the real curb, by the height it is told."""
        import gen1
        try:
            sequence = gen1.load()
        except Exception as why:
            self.skipTest("no Gen1 model here: %r" % why)
        gen1._defaults()
        cx = gen1.crossing({"id": 0, "step": 10.0, "step_err": 0.5, "side": 2.0, "stance": "outdoor"}, {})
        curb = cx.m.geom("curb")
        self.assertAlmostEqual(float(curb.pos[2] + curb.size[2]), 0.10, places=6)
        self.assertAlmostEqual(cx.h, 0.095)
        self.assertLess(cx.m.body_ipos[cx.m.geom_bodyid[cx.m.geom("rider").id]][1], 0.0)
        no = gen1.one(({"id": 0, "step": 30.0}, {}))
        self.assertEqual(no["verdict"], "refused", no)
        self.assertEqual(gen1.one(({"id": 0, "step": 10.0, "stance": "none such"}, {}))["verdict"], "error")
        self.assertTrue(sequence)


if __name__ == "__main__":
    unittest.main()
