"""recording.py: what is written is read back, and only what is whole.

    python -m unittest discover -s mujoco/robot_host/tests
"""

import os
import sys
import tempfile
import unittest

import mujoco
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import recording  # noqa: E402

TWO = """<mujoco><worldbody>
  <body name="A_base" pos="1 2 3"><freejoint/><geom size="0.1"/><body name="A_arm" pos="0 0 1"><joint type="hinge" axis="0 0 1"/><geom size="0.1"/></body></body>
  <body name="B_base" pos="9 9 9"><freejoint/><geom size="0.1"/></body>
</worldbody></mujoco>"""


class Recording(unittest.TestCase):
    def test_round(self):
        m = mujoco.MjModel.from_xml_string(TWO)
        d = mujoco.MjData(m)
        bodies, frames = recording.Bodies(m, "A_"), []
        for turn in (0.0, 0.5, 1.0):
            d.qpos[7] = turn
            mujoco.mj_forward(m, d)
            frames.append(bodies.now(d))
        with tempfile.TemporaryDirectory() as there:
            path = os.path.join(there, "x.rrpl")
            ground = recording.ground([(0, 0, 0), (1, 0, 0), (1, 1, 0)], -0.2, (1, 0, 0))
            recording.write(path, bodies.names, 30, [{"label": "12: +10 cm", "poses": np.array(frames), "ground": [ground]}, {"poses": np.array(frames[:1])}])
            names, fps, robots = recording.read(path)
            self.assertEqual((names, fps, len(robots)), (["base", "arm"], 30, 2))
            self.assertEqual((robots[0]["label"], robots[0]["ground"][0]["bottom"]), ("12: +10 cm", -0.2))
            np.testing.assert_array_equal(robots[0]["poses"], np.array(frames))
            np.testing.assert_allclose(robots[1]["poses"][0, 1], [1, 2, 4, 1, 0, 0, 0], atol=1e-6)
            with open(path, "rb") as f:
                data = f.read()
            with open(path, "wb") as f:
                f.write(data[:-28])
            with self.assertRaises(ValueError):
                recording.read(path)
            with self.assertRaises(ValueError):
                recording.write(path, bodies.names, 30, [{"poses": np.array(frames)[:, :1]}])
        with self.assertRaises(ValueError):
            recording.Bodies(m, "C_")


if __name__ == "__main__":
    unittest.main()
