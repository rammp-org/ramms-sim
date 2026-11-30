"""stop_measures on made-up stops with known answers: a robot braked at a steady deceleration, one that overshoots
and rolls back, one that pitches, one that sits at its torque limit, one that never rests, one that creeps."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import stop_measures as sm  # noqa: E402


def run(decel, v0=60.0, dt=0.0625, heading=30.0, after=None, torque=None, pitch=None, t0=2.0, total=6.0):
    """A robot driven at v0 cm/s along `heading` until t0, then braked at `decel` cm/s^2 to rest; after(t_since_rest)
    gives a speed once it has stopped (0: it stays)."""
    samples, x, t, v = [], 0.0, 0.0, v0
    rested = None
    c, s = math.cos(math.radians(heading)), math.sin(math.radians(heading))
    while t <= total + 1e-9:
        samples.append({"t": t, "xy": [x * c, x * s], "yaw": heading, "pitch": pitch(t - t0) if pitch else 0.0,
                        "torque": torque(t - t0) if torque else [0.0, 0.0], "tread": [v, v], "others": 400.0})
        if t >= t0 - 1e-9:
            if rested is None:
                v = math.copysign(max(0.0, abs(v) - decel * dt), v)
                if v == 0.0:
                    rested = t + dt
            elif after:
                v = after(t + dt - rested)
        x += v * dt
        t += dt
    return samples


class StopMeasures(unittest.TestCase):
    def test_steady_braking(self):
        m = sm.measure(run(200.0), 2.0, window=3.0)
        self.assertAlmostEqual(m["v0"], 60.0, places=6)
        # v^2 / 2a = 9 cm, less half a frame's worth of the discrete ramp
        self.assertTrue(7.0 < m["distance"] < 9.5, m["distance"])
        self.assertLess(m["rolls_back"], 1e-9)
        self.assertTrue(0.25 <= m["t_rest"] <= 0.45, m["t_rest"])
        self.assertEqual(m["at_limit"], 0)
        self.assertEqual(m["lifted"], 0)
        self.assertLess(m["slip"], 1e-6)
        self.assertLess(m["drift"], 1e-9)

    def test_reverse_is_measured_along_its_own_way(self):
        m = sm.measure(run(200.0, v0=-60.0), 2.0, window=3.0)
        self.assertAlmostEqual(m["v0"], -60.0, places=6)
        self.assertTrue(7.0 < m["distance"] < 9.5, m["distance"])

    def test_roll_back(self):
        # stops, then runs back 16 cm over a second
        m = sm.measure(run(200.0, after=lambda t: -16.0 if t < 1.0 else 0.0), 2.0, window=3.5)
        self.assertTrue(7.0 < m["distance"] < 9.5, m["distance"])
        self.assertTrue(14.0 < m["rolls_back"] < 17.0, m["rolls_back"])
        self.assertTrue(m["t_rest"] > 1.2, m["t_rest"])

    def test_pitch_and_limit(self):
        m = sm.measure(run(200.0, pitch=lambda t: 2.0 * math.sin(4.0 * t) if 0.0 <= t <= math.pi / 4.0 else 0.0,
                           torque=lambda t: [60.0, -12.0] if 0.0 <= t < 0.2 else [5.0, 5.0]), 2.0, window=3.0, torque_limit=59.9)
        self.assertTrue(1.8 < m["pitch_swing"] <= 2.0, m["pitch_swing"])
        self.assertTrue(5.0 < m["pitch_rate"] <= 8.1, m["pitch_rate"])
        self.assertEqual(m["at_limit"], 4)
        self.assertEqual(m["peak_torque"], 60.0)

    def test_never_rests(self):
        m = sm.measure(run(200.0, after=lambda t: 6.0), 2.0, window=3.0)
        self.assertIsNone(m["t_rest"])
        self.assertIsNone(m["drift"])

    def test_slip_and_lift(self):
        samples = run(200.0)
        for s in samples:
            if 2.0 <= s["t"] < 2.2:
                s["tread"] = [0.0, 0.0]    # the wheels locked while the robot still moves
                s["others"] = 0.0
        m = sm.measure(samples, 2.0, window=3.0)
        self.assertGreater(m["slip"], 30.0)
        self.assertEqual(m["lifted"], 4)

    def test_creep(self):
        samples = run(200.0, after=lambda t: 0.05)     # 0.05 cm/s for good
        c = sm.creep(samples, 3.0, 6.0)
        self.assertAlmostEqual(c["moved"], 0.15, delta=0.01)
        self.assertAlmostEqual(c["trend"], 0.05, delta=0.005)
        still = sm.creep(run(200.0), 3.0, 6.0)
        self.assertLess(still["moved"], 1e-9)
        self.assertIsNone(sm.creep(samples, 10.0, 12.0))

    def test_from_drive_log(self):
        rows = [{"t": 0.1 * k, "ch": [10.0 * k, 0.0, 0.0, 0.5, 0.0, 0.0], "dd": {"L": [2.0, 0, 7.0], "R": [2.0, 0, 8.0]},
                 "f": {"L": 9.0, "R": None}, "gs": {"o": [["rear", 100.0], ["front", 50.0]]}, "rider": [1.5, 0.0]} for k in range(4)]
        s = sm.from_drive_log(rows, wheel_radius_cm=18.0)
        self.assertEqual(s[2]["xy"], [20.0, 0.0])
        self.assertEqual(s[2]["torque"], [9.0, 8.0])     # the actuator's force where it is read, else the drive's
        self.assertEqual(s[2]["tread"], [36.0, 36.0])
        self.assertEqual(s[2]["others"], 150.0)
        self.assertEqual(s[2]["pitch"], 1.5)


if __name__ == "__main__":
    unittest.main()
