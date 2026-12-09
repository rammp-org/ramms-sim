"""showcase_course.py's layout (no editor; nothing written).

    python -I Scripts/curb_showcase/tests/test_showcase_course.py
"""

import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import showcase_course as sc  # noqa: E402

ct = sc.ct


class Stations(unittest.TestCase):
    def test_ids_and_order(self):
        ids = [s.id for s in sc.STATIONS]
        self.assertEqual(len(ids), len(set(ids)), "a station id twice")
        self.assertEqual([s.order for s in sc.STATIONS], list(range(1, len(sc.STATIONS) + 1)))
        for s in sc.STATIONS:
            self.assertTrue(s.title and s.caption, s.id)
            # The sign's words and the HUD's labels are plain text: no characters a font might lack.
            for text in (s.title, s.caption):
                self.assertTrue(all(ord(ch) < 128 for ch in text), "%s: non-ASCII in %r" % (s.id, text))

    def test_what_the_showcase_shows(self):
        # The user's choices: curb heights, angled approaches, a curb ramp, level assist.
        terrains = {s.terrain for s in sc.STATIONS}
        for t in ("S0", "S4", "S8", "A15", "A30", "TRANSITIONS"):
            self.assertIn(t, terrains)
        self.assertEqual({s.kind for s in sc.STATIONS}, {"curb", "cut", "level"})

    def test_no_pads_overlap(self):
        self.assertEqual(sc.overlaps(), [])

    def test_ground_under_everything(self):
        (cx, cy, cz), (sx, sy, sz) = sc.ground()
        self.assertAlmostEqual(cz + 0.5 * sz, sc.FLOOR_TOP_Z)
        for s in sc.STATIONS:
            x0, y0, x1, y1 = s.footprint()
            self.assertTrue(cx - sx / 2 < x0 and x1 < cx + sx / 2 and cy - sy / 2 < y0 and y1 < cy + sy / 2, s.id)

    def test_pads_stand_on_the_ground(self):
        # Every pad's top clears the grass (no grass through a road), as the test maps' do over their floor.
        for s in sc.STATIONS:
            for label, x, y, z in s.probes():
                self.assertGreaterEqual(z, sc.FLOOR_TOP_Z + 0.99, "%s %s" % (s.id, label))


class Frames(unittest.TestCase):
    def test_a_station_is_its_terrain_moved(self):
        for s in sc.STATIONS:
            if s.kind != "curb":
                continue
            L = ct.layout(s.terrain)
            loc, x_axis, z_axis = s.start()
            want, wx, wz = L.start_pose()
            self.assertAlmostEqual(loc[0], want[0] + s.offset[0], places=6)
            self.assertAlmostEqual(loc[1], want[1] + s.offset[1], places=6)
            self.assertAlmostEqual(loc[2], want[2], places=6, msg="heights are the terrain's own")
            # A point of the pad: the station's surface there is the terrain's at the same local point.
            for lx, ly in ((ct.START[0], ct.START[1]), (ct.E0[0] + 100.0, ct.E0[1]), (L.e1[0] + 60.0, ct.E0[1])):
                self.assertAlmostEqual(s.surface_z(lx + s.offset[0], ly + s.offset[1]), L.surface_z(lx, ly), places=6)

    def test_progress_runs_along_the_heading(self):
        for s in sc.STATIONS:
            loc, _, _ = s.start()
            self.assertAlmostEqual(s.progress(loc[0], loc[1]), 0.0, places=6)
            p = s.path_point(250.0)
            self.assertAlmostEqual(s.progress(p[0], p[1]), 250.0, places=6)
            q = s.path_point(250.0, 80.0)
            self.assertAlmostEqual(s.progress(q[0], q[1]), 250.0, places=6, msg="lateral counts nothing")

    def test_edges_are_where_the_surface_steps(self):
        for s in sc.STATIONS:
            if s.kind != "curb":
                continue
            near, far = s.edges()
            up = s.path_point(near + 5.0)[2] - s.path_point(near - 5.0)[2]
            down = s.path_point(far + 5.0)[2] - s.path_point(far - 5.0)[2]
            L = s.layout
            self.assertAlmostEqual(up, L.s.step_up, delta=2.0, msg="%s near edge" % s.id)
            self.assertAlmostEqual(down, L.s.step_down, delta=2.0, msg="%s far edge" % s.id)
            self.assertLess(far, s.run_length(), s.id)


class CurbCut(unittest.TestCase):
    def setUp(self):
        self.cut = sc.BY_ID["CUT"]
        self.L = self.cut.layout

    def test_ramps_at_one_in_twelve(self):
        a, b, c, d = self.L.edges
        self.assertAlmostEqual(b - a, sc.CUT_RISE * 12.0, delta=0.1)
        self.assertAlmostEqual(d - c, sc.CUT_RISE * 12.0, delta=0.1)
        y = ct.E0[1]
        self.assertAlmostEqual(self.L.surface_z(b + 1.0, y) - self.L.surface_z(a - 1.0, y), sc.CUT_RISE, delta=0.2)

    def test_no_faces(self):
        # Step-free: along the path, no two points 2 cm apart differ by more than the ramp's own rise over them.
        y = ct.E0[1]
        a, b, c, d = self.L.edges
        x = ct.START[0]
        worst = 0.0
        while x < d + 200.0:
            dz = abs(self.L.surface_z(x + 2.0, y) - self.L.surface_z(x, y))
            worst = max(worst, dz)
            x += 2.0
        self.assertLess(worst, 2.0 * math.tan(math.radians(sc.CUT_SLOPE)) + 0.01)

    def test_starts_on_the_road(self):
        loc, _, _ = self.L.start_pose()
        self.assertAlmostEqual(loc[2], sc.FLOOR_TOP_Z + 1.0 + ct.START_ABOVE_SURFACE)
        self.assertLess(loc[0], self.L.edges[0])


class Cameras(unittest.TestCase):
    def test_every_station_has_auto_cameras_and_a_dolly(self):
        for s in sc.STATIONS:
            cams = s.cameras()
            labels = [c["label"] for c in cams]
            self.assertIn("Dolly", labels, s.id)
            self.assertEqual(len(labels), len(set(labels)), s.id)
            auto = [c for c in cams if c["active_to"] >= c["active_from"]]
            self.assertGreaterEqual(len(auto), 2, s.id)
            # Auto covers the whole run, from behind the start to its end.
            for p in range(0, int(s.run_length()), 20):
                self.assertTrue(any(c["active_from"] <= p <= c["active_to"] for c in auto), "%s: no camera at %d" % (s.id, p))

    def test_cameras_off_the_pads(self):
        # A camera never stands in a robot's way: off the path, over the ground.
        for s in sc.STATIONS:
            for c in s.cameras():
                x, y, z = c["location"]
                if c["label"] == "Dolly":
                    continue
                self.assertGreater(z, s.surface_z(x, y) + 40.0, "%s %s" % (s.id, c["label"]))
                loc, _, _ = s.start()
                h = s.heading()
                lateral = -(x - loc[0]) * h[1] + (y - loc[1]) * h[0]
                self.assertGreater(abs(lateral), 250.0, "%s %s" % (s.id, c["label"]))

    def test_sign_off_the_pads(self):
        for s in sc.STATIONS:
            (x, y, z), yaw, text = s.sign()
            x0, y0, x1, y1 = s.footprint()
            inside = x0 <= x <= x1 and y0 <= y <= y1
            self.assertFalse(inside and s.surface_z(x, y) > sc.FLOOR_TOP_Z, "%s: the sign stands on a pad" % s.id)
            self.assertTrue(text.startswith(str(s.order)))


if __name__ == "__main__":
    unittest.main()
