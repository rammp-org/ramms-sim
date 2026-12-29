"""robot_host with a robot small enough to read: two driven wheels and two casters, a motor table and three components.

    python -m unittest discover -s mujoco/robot_host/tests
"""

import json
import os
import sys
import unittest

import mujoco
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import robot  # noqa: E402

RADIUS, TRACK = 0.1, 0.5
CART = """
<mujoco>
  <option timestep="0.001"/>
  <worldbody>
    <geom name="ground" type="plane" size="20 20 0.1"/>
    <body name="Cart_base" pos="0 0 0.1">
      <freejoint name="Cart_free"/>
      <geom type="box" size="0.3 0.2 0.05" pos="0 0 0.05" mass="30"/>
      <geom type="sphere" size="0.05" pos="0.25 0 -0.05" friction="0.001" priority="1" mass="0.1"/>
      <geom type="sphere" size="0.05" pos="-0.25 0 -0.05" friction="0.001" priority="1" mass="0.1"/>
      <body name="Cart_left" pos="0 0.25 0"><joint name="Cart_wheel_left" axis="0 1 0" damping="0.01"/>
        <geom type="cylinder" size="0.1 0.02" euler="90 0 0" mass="1"/></body>
      <body name="Cart_right" pos="0 -0.25 0"><joint name="Cart_wheel_right" axis="0 1 0" damping="0.01"/>
        <geom type="cylinder" size="0.1 0.02" euler="90 0 0" mass="1"/></body>
      <body name="Cart_arm" pos="0 0 0.2"><joint name="Cart_arm" axis="0 0 1" damping="1"/><geom type="box" size="0.2 0.02 0.02" mass="0.5"/></body>
    </body>
  </worldbody>
  <actuator>
    <motor name="Cart_wheel_left" joint="Cart_wheel_left" ctrlrange="-50 50"/>
    <motor name="Cart_wheel_right" joint="Cart_wheel_right" ctrlrange="-50 50"/>
    <position name="Cart_arm" joint="Cart_arm" kp="20"/>
  </actuator>
</mujoco>
"""


def record():
    """What record_robot.py would write of it."""
    motors = [{"Name": name, "Id": name, "Type": "Torque", "ControlRange": {"X": -20, "Y": 20}, "Direction": 1,
               "VelocityGains": {"Kp": 5, "Ki": 10, "MaxIntegralTorque": 10}} for name in ("wheel_left", "wheel_right")]
    drive = {"left_motor_id": "wheel_left", "right_motor_id": "wheel_right", "wheel_radius": 100 * RADIUS, "track_width": 100 * TRACK,
             "max_velocity": 100.0, "input_dead_zone": 0.0, "max_turning_speed": 60.0, "control_mode": {"enum": "DriveControlMode", "name": "VELOCITY_CONTROL"},
             "pid_kp": 2.0, "pid_ki": 5.0, "pid_kd": 0.0, "pid_integral_max": 5.0, "NoLongerThere": 1.0}
    parts = (("Base", "RammsRobotBaseComponent", {"motor_table": {"table": "/Test/Motors"}}), ("Drive", "RammsDifferentialDriveController", drive),
             ("Surface", "RammsRobotControlSurfaceComponent", {}), ("Lidar", "SomethingElse", {}))
    return json.dumps({"pawns": [{"name": "Cart", "components": [dict(name=n, tick_interval=0.1 if n == "Surface" else 0.0, **{"class": c}, props=p) for n, c, p in parts]}],
                       "tables": {"/Test/Motors": motors}})


class RobotHost(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = robot.build()

    def drive(self, frames, controls, settings=()):
        m = mujoco.MjModel.from_xml_string(CART)
        d = mujoco.MjData(m)
        d.ctrl[m.actuator("Cart_arm").id] = 0.5
        r = robot.Robot(self.library, m, d, record())
        try:
            for name, value in settings:
                r.set(name, value)
            r.begin()
            for _ in range(frames):
                for name, value in controls.items():
                    r.control(name, value)
                r.tick(0.02)
                r.step(20)
            return d.qpos.copy(), d.qvel.copy(), r.notes()
        finally:
            r.free()

    def test_drives_as_asked(self):
        q, v, _ = self.drive(150, {"drive.forward": 0.5})
        self.assertAlmostEqual(v[0], 0.5, delta=0.01)
        self.assertGreater(q[0], 0.8)
        self.assertLess(abs(q[1]), 0.02)

    def test_stands_with_no_control(self):
        q, _, _ = self.drive(100, {})
        self.assertLess(np.hypot(q[0], q[1]), 0.01)

    def test_what_no_motor_commands_stays_as_it_was(self):
        """An arm, whose controller is not here: at data.ctrl as it was given."""
        q, _, _ = self.drive(150, {})
        self.assertAlmostEqual(q[-1], 0.5, delta=0.01)

    def test_one_that_is_freed_says_so(self):
        m = mujoco.MjModel.from_xml_string(CART)
        r = robot.Robot(self.library, m, mujoco.MjData(m), record())
        r.free()
        r.free()
        with self.assertRaisesRegex(RuntimeError, "freed"):
            r.tick(0.02)

    def test_a_setting_is_taken(self):
        _, v, _ = self.drive(150, {"drive.forward": 0.5}, [("Drive.MaxVelocity", 60)])
        self.assertAlmostEqual(v[0], 0.3, delta=0.01)

    def test_what_is_not_there_is_said(self):
        with self.assertRaises(KeyError):
            self.drive(1, {}, [("Drive.NoSuchThing", 1)])
        with self.assertRaises(RuntimeError):
            m = mujoco.MjModel.from_xml_string(CART.replace("Cart_", "Other_"))
            robot.Robot(self.library, m, mujoco.MjData(m), record())
        _, _, notes = self.drive(1, {})
        self.assertTrue(any("nolongerthere" in n.lower() for n in notes), notes)
        self.assertTrue(any("Surface ticks every 0.1" in n for n in notes), notes)

    def test_what_is_no_number_is_refused(self):
        for name, value in (("Drive.MaxVelocity", "6O"), ("Drive.HoldWhenIdle", "perhaps"), ("Ramms.Curb.PlanInStep", "yes")):
            with self.assertRaises(KeyError):
                self.drive(1, {}, [(name, value)])
        self.drive(1, {}, [("Drive.HoldWhenIdle", 0), ("Drive.HoldWhenIdle", "true"), ("Ramms.Curb.PlanInStep", 1.0), ("Curb.PlanInStep", 0)])

    def test_a_planner_there_is_none_of_is_refused(self):
        """Its name is one there is, in any case of letters, or None: the search."""
        told = json.loads(record())
        told["pawns"][0]["components"].append({"name": "CurbNegotiation", "class": "RammsCurbNegotiationController", "tick_interval": 0.0, "props": {}})
        m = mujoco.MjModel.from_xml_string(CART)
        r = robot.Robot(self.library, m, mujoco.MjData(m), json.dumps(told))
        try:
            for name in ("steady", "per-wheel", "Steady", "None"):
                r.set("CurbNegotiation.Planner", name)
            with self.assertRaises(KeyError):
                r.set("CurbNegotiation.Planner", "no-such-one")
        finally:
            r.free()

    def test_a_record_cut_short_is_refused(self):
        m = mujoco.MjModel.from_xml_string(CART)
        with self.assertRaisesRegex(RuntimeError, "not JSON"):
            robot.Robot(self.library, m, mujoco.MjData(m), record()[:-40])

    def test_the_same_twice(self):
        once, again = (self.drive(100, {"drive.forward": 0.7, "drive.turn": 0.3})[0] for _ in range(2))
        np.testing.assert_array_equal(once, again)


if __name__ == "__main__":
    unittest.main()
