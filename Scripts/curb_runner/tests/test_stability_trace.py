"""stability_trace.py (no editor; nothing written outside a temporary folder).

    python -I Scripts/curb_runner/tests/test_stability_trace.py
"""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import stability_trace as st  # noqa: E402

FRAME = {"o": [0.0, 0.0, 0.0], "x": [1.0, 0.0, 0.0], "y": [0.0, 1.0, 0.0], "z": [0.0, 0.0, 1.0]}


def row(robot, kind, t, model_x, physics_x):
    """A row whose model's centre of mass is model_x - physics_x cm ahead of the physics'."""
    r = {"robot": robot, "kind": kind, "t": t, "crossing": False, "frame": FRAME,
         "model": {"com": [model_x, 0.0, 50.0], "h": 50.0, "static": 10.0, "dynamic": 8.0, "n": 4},
         "physics": {"com": [physics_x, 0.0, 50.0], "h": 50.0, "static": 10.0, "dynamic": 8.0, "n": 4}}
    if kind == "gen2":
        r["support"] = [1, 1, 1, 1]
        r["bearing"] = [[0.0, 0.0, 0.0, i] for i in range(4)]
    else:
        r["physics_on_model_contacts"] = 10.0
    return r


class Trace(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, rows, tail=""):
        p = os.path.join(self.dir, "trace.jsonl")
        with open(p, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
            f.write(tail)
        return p

    def test_each_controller_apart(self):
        # Two robots in one PIE session, each writing every tick: one model 1 cm ahead of its physics, the other 3 cm
        # behind. Pooled they would read -1 cm.
        rows = []
        for k in range(10):
            rows.append(row("BP_A_C_0", "gen2", 0.1 * k, 101.0, 100.0))
            rows.append(row("BP_B_C_0", "gen1", 0.1 * k, 197.0, 200.0))
        groups = st.by_robot(st.rows_of(self.write(rows)))
        self.assertEqual(sorted(groups), [("BP_A_C_0", "gen2"), ("BP_B_C_0", "gen1")])
        for (robot, kind), want in ((("BP_A_C_0", "gen2"), 1.0), (("BP_B_C_0", "gen1"), -3.0)):
            n, mean, _, _ = st.stats(st.errors(groups[(robot, kind)])["model"])
            self.assertEqual(n, 10)
            self.assertAlmostEqual(mean[0], want)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            sys.argv = ["stability_trace.py", os.path.join(self.dir, "trace.jsonl")]
            st.main()
        text = out.getvalue()
        self.assertIn("[BP_A_C_0, gen2]: 10 rows", text)
        self.assertIn("[BP_B_C_0, gen1]: 10 rows", text)
        self.assertIn("mean (+1.00, +0.00, +0.00)", text)
        self.assertIn("mean (-3.00, +0.00, +0.00)", text)

    def test_a_partial_last_line(self):
        # Read while the editor writes: the last line cut short is left out; one cut short anywhere else is an error.
        rows = [row("BP_A_C_0", "gen2", 0.1 * k, 101.0, 100.0) for k in range(3)]
        p = self.write(rows, tail='{"robot":"BP_A_C_0","kind":"gen2","t":0.3,"fra')
        self.assertEqual(len(st.rows_of(p)), 3)
        with open(p, "w", encoding="utf-8") as f:
            f.write(json.dumps(rows[0]) + "\n" + '{"robot":"BP_A' + "\n" + json.dumps(rows[1]) + "\n")
        with self.assertRaises(ValueError):
            st.rows_of(p)


if __name__ == "__main__":
    unittest.main()
