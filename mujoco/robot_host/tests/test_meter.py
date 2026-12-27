"""What robot_host measures of a crossing (margin, tilt, turn, what struck the ground, what the rider felt), on a trolley whose answers are
known beforehand: four free wheels at the corners of a box, 60 cm long and 50 wide."""

import json
import math
import os
import sys
import unittest

import mujoco

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import robot  # noqa: E402

CORNERS = {"front_left": (0.3, 0.25), "front_right": (0.3, -0.25), "rear_left": (-0.3, 0.25), "rear_right": (-0.3, -0.25)}
TROLLEY = """
<mujoco>
  <option timestep="0.001" gravity="%(along)g 0 -9.81"/>
  <worldbody>
    <geom name="ground" type="plane" size="20 20 0.1" friction="%(grip)g"/>
    <body name="Trolley_base" pos="0 0 0.1">
      <freejoint name="Trolley_free"/>
      <geom type="box" size="0.05 0.05 0.05" pos="%(ahead)g 0 0.1" mass="40"/>%(more)s
      %(wheels)s
      <body name="Trolley_rider" pos="%(ahead)g 0 0.3"><geom type="sphere" size="0.05" mass="0.001"/></body>
    </body>
  </worldbody>
  <actuator>%(motors)s</actuator>
</mujoco>
"""


WHEELS = "".join('<body name="Trolley_%s" pos="%g %g 0"><joint name="Trolley_%s" axis="0 1 0"/><geom type="sphere" size="0.1" mass="0.001" friction="%%g" priority="1"/></body>'
                 % (n, x, y, n) for n, (x, y) in CORNERS.items())
MOTORS = "".join('<motor name="Trolley_%s" joint="Trolley_%s" ctrlrange="-1 1"/>' % (n, n) for n in CORNERS)


def trolley(ahead=0.0, along=0.0, grip=1.0, more="", curb=""):
    """Its mass this far forward of its middle (m), pulled forward (m/s^2)."""
    text = TROLLEY % dict(ahead=ahead, along=along, grip=grip, more=more, wheels=WHEELS % ((grip,) * 4), motors=MOTORS)
    return mujoco.MjModel.from_xml_string(text.replace('<geom name="ground"', curb + '<geom name="ground"'))


def record():
    motors = [{"Name": n, "Id": n, "Type": "Torque", "ControlRange": {"X": -1, "Y": 1}, "Direction": 1} for n in CORNERS]
    legs = [{"struct": "RammsCurbLeg", "text": '(Wheel=(Name="%s",MotorId="%s"),WheelRadiusCm=10.000000)' % (n, n)} for n in CORNERS]
    parts = (("Base", "RammsRobotBaseComponent", {"motor_table": {"table": "/Test/Motors"}}), ("Curb", "RammsCurbNegotiationController", {"legs": legs}))
    return json.dumps({"pawns": [{"name": "Trolley", "components": [dict(name=n, **{"class": c}, props=p) for n, c, p in parts]}], "tables": {"/Test/Motors": motors}})


class Meter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = robot.build()

    def measured(self, m, seconds=0.5, begin=None):
        d = mujoco.MjData(m)
        r = robot.Robot(self.library, m, d, record())
        try:
            r.begin()
            r.step(100)                                                 # at rest on its wheels
            if begin:
                begin(d)
            r.meter()
            for _ in range(round(seconds / 0.02)):
                r.tick(0.02)
                r.step(20)
            return r.measured()
        finally:
            r.free()

    def test_at_rest(self):
        felt = self.measured(trolley())
        self.assertAlmostEqual(felt["margin"], 25.0, delta=0.1)         # to its sides, which are nearer than its ends
        for key in ("rocked", "strike", "turn", "peak"):
            self.assertAlmostEqual(felt[key], 0.0, delta=0.05, msg=key)
        self.assertLess(felt["tilt"], 0.05)

    def test_the_margin_is_to_the_nearest_side(self):
        self.assertAlmostEqual(self.measured(trolley(ahead=0.2))["margin"], 10.0, delta=0.1)
        self.assertAlmostEqual(self.measured(trolley(ahead=-0.28))["margin"], 2.0, delta=0.1)

    def test_it_falls_over(self):
        felt = self.measured(trolley(ahead=0.35), seconds=0.4)          # 5 cm in front of its front wheels
        self.assertLess(felt["margin"], -4.9)
        self.assertGreater(felt["rocked"], 0.25)
        self.assertGreater(felt["tilt"], 10.0)

    def test_what_strikes_the_ground(self):
        foot = '<geom type="sphere" size="0.02" pos="0 0 -0.0815" mass="0.001"/>'                    # 1.5 mm into it: it takes some of the weight
        felt = self.measured(trolley(more=foot))
        self.assertGreater(felt["strike"], 20.0)
        self.assertEqual(felt["strike_body"], "base")

    def test_the_way_it_turns(self):
        def spin(d):
            d.qvel[5] = 0.5                                             # rad/s, to the left
        felt = self.measured(trolley(grip=1e-5), begin=spin)
        self.assertAlmostEqual(felt["turn"], -math.degrees(0.25), delta=0.3)
        self.assertAlmostEqual(felt["turned"], felt["turn"], delta=0.1)

    def test_what_the_rider_feels(self):
        self.assertAlmostEqual(self.measured(trolley(along=1.5, grip=1e-5), seconds=0.6)["peak"], 1.5, delta=0.1)

    def test_how_far_a_wheel_is_over_the_ground(self):
        """What the clearance is measured by: the rim, not the hub, against a curb that is nearer to it than the wheel is wide."""
        m = trolley(curb='<geom name="curb" type="box" size="1 2 0.05" pos="1.36 0 0.05"/>')
        d = mujoco.MjData(m)
        r = robot.Robot(self.library, m, d, record())
        try:
            r.begin()
            r.meter()
            d.qpos[2] = 0.23                                            # its hubs 23 cm up, 13 cm of air under its wheels
            mujoco.mj_forward(m, d)
            self.assertAlmostEqual(r.gap(2), 13.0, delta=0.01)          # a rear one, over the flat
            # A front one: the curb, 10 cm high, begins 6 cm in front of its hub, where its rim is 8 cm under that. (It is looked at every
            # 1.7 cm along the rim, and each step of the way.)
            self.assertGreaterEqual(r.gap(0), 5.0)
            self.assertLess(r.gap(0), 5.6)
            with self.assertRaises(RuntimeError):
                r.gap(4)
        finally:
            r.free()

    def test_one_with_no_legs_is_not_measured(self):
        m = trolley()
        r = robot.Robot(self.library, m, mujoco.MjData(m), record().replace("RammsCurbNegotiationController", "SomethingElse"))
        try:
            r.begin()
            with self.assertRaisesRegex(RuntimeError, "nothing to measure"):
                r.meter()
        finally:
            r.free()


if __name__ == "__main__":
    unittest.main()
