"""gen_verse_data.py's maths and output (no editor, no Blender; writes only to a temporary folder).

    python -I Scripts/uefn_export/tests/test_gen_verse_data.py
"""

import json
import math
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import gen_verse_data as g  # noqa: E402


def quat(axis, deg):
    """Unreal quaternion (x, y, z, w) for a rotation about a unit axis."""
    h = math.radians(deg) / 2
    return tuple(a * math.sin(h) for a in axis) + (math.cos(h),)


class Rotator(unittest.TestCase):
    def check(self, q, yaw, pitch, roll):
        got = g.rotator(q)
        for a, b, what in zip(got, (yaw, pitch, roll), ("yaw", "pitch", "roll")):
            self.assertAlmostEqual(a, b, places=4, msg="%s of %s: %s" % (what, q, got))

    def test_identity(self):
        self.check((0, 0, 0, 1), 0, 0, 0)

    def test_yaw_is_about_z_to_the_right(self):
        # Unreal: +yaw turns +X toward +Y (right), a rotation about +Z
        self.check(quat((0, 0, 1), 90), 90, 0, 0)

    def test_pitch_up(self):
        # Unreal's FRotator pitch up is a rotation about -Y in its left-handed frame
        self.check(quat((0, -1, 0), 30), 0, 30, 0)

    def test_roll(self):
        self.check(quat((-1, 0, 0), 20), 0, 0, 20)

    def test_rotate_matches_the_rotator(self):
        # a yaw of 90 sends +X to +Y
        x, y, z = g.rotate(quat((0, 0, 1), 90), (1, 0, 0))
        self.assertAlmostEqual(x, 0, places=6)
        self.assertAlmostEqual(y, 1, places=6)


class Floats(unittest.TestCase):
    def test_verse_float_literals(self):
        # Verse needs a decimal point in a float literal, and no "-0"
        self.assertEqual(g.fl(1), "1.0")
        self.assertEqual(g.fl(-0.001), "0.0")
        self.assertEqual(g.fl(12.345), "12.35")
        self.assertEqual(g.fl(-3.5), "-3.5")


class Output(unittest.TestCase):
    def test_writes_every_key_with_the_stride(self):
        wheels = {w: {"pivot_cm": [0.0, 0.0, 10.0], "radius_cm": 10.0} for w in g.WHEELS}
        info = {"recording": {"curb_cm": 15.0}, "kit": wheels}

        def key(t, x, z):
            k = {"t": t, "loc_cm": [x, 0.0, z], "quat_xyzw": [0, 0, 0, 1]}
            return k

        # climb: the front omni wheel's hub is up on the curb at the third key, 100 cm ahead of the start
        up = {"chassis": [key(0.0, 0, 0), key(0.1, 50, 0), key(0.2, 100, 15)]}
        down = {"chassis": [key(0.0, 0, 0), key(0.1, 50, 0), key(0.2, 120, -15)]}
        for w in g.WHEELS:
            up[w] = [{"t": 0, "loc_cm": [0, 0, 10], "quat_xyzw": [0, 0, 0, 1]}] * 3
            down[w] = [{"t": 0, "loc_cm": [0, 0, 10], "quat_xyzw": [0, 0, 0, 1]}] * 3
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "curb_keyframes.json"), "w") as f:
                json.dump({"CurbUp": up, "CurbDown": down}, f)
            with open(os.path.join(d, "rammp_gen1_uefn.json"), "w") as f:
                json.dump(info, f)
            verse = os.path.join(d, "data.verse")
            sys.argv = ["gen_verse_data.py", d, verse]
            g.main()
            with open(verse) as f:
                text = f.read()
            with open(os.path.join(d, "rammp_gen1_uefn.json")) as f:
                back = json.load(f)
        self.assertIn("CurbKeyStride:int = 43", text)
        self.assertIn("CurbUpKeyCount:int = 3", text)
        rows = [l for l in text.splitlines() if l.startswith("    ")]
        self.assertEqual(len(rows), 6)
        self.assertTrue(all(len(r.rstrip(",").split(",")) == 43 for r in rows))  # each but the last ends in a comma
        # climb: the wheels (radius 10, under the 15 cm curb) stand on the road at the first two keys, the furthest
        # at x 50: the face is just beyond its reach
        self.assertEqual(back["face_distance_cm"]["CurbUp"], round(50 + 10 + g.FACE_CLEARANCE_CM, 1))
        self.assertEqual(back["face_distance_cm"]["CurbDown"], round(120 - 10.0, 1))


class FaceDistances(unittest.TestCase):
    INFO = {"recording": {"curb_cm": 15.0}, "kit": {w: {"radius_cm": 10.0} for w in g.WHEELS}}

    @staticmethod
    def clip(zs):
        """A clip whose wheels' hubs are at these heights, the body still."""
        body = [{"loc_cm": [0.0, 0.0, 0.0], "quat_xyzw": [0, 0, 0, 1]} for _ in zs]
        d = {"chassis": body}
        for w in g.WHEELS:
            d[w] = [{"loc_cm": [0.0, 0.0, z], "quat_xyzw": [0, 0, 0, 1]} for z in zs]
        return d

    def test_a_climb_with_no_wheel_on_the_road_says_so(self):
        kf = {"CurbUp": self.clip([30.0, 30.0]), "CurbDown": self.clip([10.0, 2.0])}
        with self.assertRaises(SystemExit) as e:
            g.face_distances(kf, self.INFO)
        self.assertIn("--up", str(e.exception))

    def test_a_descent_that_never_goes_down_says_so(self):
        kf = {"CurbUp": self.clip([10.0, 10.0]), "CurbDown": self.clip([10.0, 10.0])}
        with self.assertRaises(SystemExit) as e:
            g.face_distances(kf, self.INFO)
        self.assertIn("--down", str(e.exception))


if __name__ == "__main__":
    unittest.main()
