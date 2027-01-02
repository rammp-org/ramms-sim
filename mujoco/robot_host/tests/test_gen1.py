"""RAMMP Gen1's curb crossing in the robot host: its own controller, on its MuJoCo model (mujoco/rammp_gen1), up and down a
curb, whoever sits in it, and stopped on the way.

    python -m unittest discover -s mujoco/robot_host/tests -p "test_gen1.py"

A crossing takes some five seconds.
"""

import json
import math
import os
import re
import sys
import unittest

import mujoco
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import robot  # noqa: E402

GEN1 = os.path.join(HERE, "..", "..", "rammp_gen1")
MODEL = os.path.join(GEN1, "rammp_gen1_powered_front.xml")
DT, STEP = 1.0 / 60.0, 0.002


def record(style="Blended"):
    """The robot's record, from what is in this repository: the curb crossing's config and the model's motors."""
    with open(os.path.join(GEN1, "curb_config_powered_front.json"), encoding="utf-8") as f:
        config = json.load(f)["config"]
    with open(MODEL, encoding="utf-8") as f:
        text = f.read()
    joints = {j.group(1): j.group(0) for j in re.finditer(r'<joint name="([^"]+)"[^>]*>', text)}
    motors = []
    for kind, name, joint, low, high in re.findall(r'<(motor|position)\s+name="([^"]+)"\s+joint="([^"]+)"[^>]*?ctrlrange="([-\d.e]+)\s+([-\d.e]+)"', text):
        cm = 100.0 if 'type="slide"' in joints.get(joint, "") else 1.0
        motor = {"Name": name, "Id": name, "Type": "Torque" if kind == "motor" else "Position", "Direction": 1.0,
                 "ControlRange": {"X": cm * float(low), "Y": cm * float(high)}}
        if kind == "motor":
            drive = name.startswith("drive_")
            motor["Direction"] = -1.0 if 'axis="0 -1 0"' in joints.get(joint, "") else 1.0
            motor["VelocityGains"] = {"Kp": 15.0 if drive else 3.0, "Ki": 60.0 if drive else 10.0, "MaxIntegralTorque": 25.0 if drive else 10.0}
        motors.append(motor)
    drive = {"left_motor_id": "drive_l", "right_motor_id": "drive_r", "wheel_radius": config["drive_wheel_radius_cm"], "track_width": 60.8,
             "control_mode": {"enum": "DriveControlMode", "name": "VELOCITY_CONTROL"}, "max_velocity": 120.0, "max_turning_speed": 70.0,
             "pid_kp": 15.0, "pid_ki": 60.0, "pid_kd": 0.0, "pid_integral_max": 1.0, "brake_deceleration": 212.0}
    for side, name in (("left", "drive_l"), ("right", "drive_r")):
        most = next(m["ControlRange"]["Y"] for m in motors if m["Id"] == name)
        drive[side + "_motor_params"] = {"struct": "MotorParameters", "text": "(MaxRPM=300.0,MaxTorque=%.1f,TorqueAtMaxRPM=%.2f)" % (most, 0.3)}
    parts = (("RobotBase", "RammsRobotBaseComponent", {"motor_table": {"table": "/Test/Motors"}, "backend": {"enum": "RammsPhysicsBackend", "name": "MUJOCO"}}),
             ("DifferentialDrive", "RammsDifferentialDriveController", drive),
             ("CurbController", "RammsRammpGen1CurbController", {"config": config, "return_mode_id": "differential", "style": {"enum": "RammsRammpGen1CurbStyle", "name": style}}),
             ("DriveModeSelector", "RammsDriveModeSelector", {"initial_mode_id": "differential"}),
             ("ControlSurface", "RammsRobotControlSurfaceComponent", {}))
    return json.dumps({"pawns": [{"name": "G1", "components": [{"name": n, "class": c, "tick_interval": 0.0, "props": p} for n, c, p in parts]}],
                       "tables": {"/Test/Motors": motors}})


def times(a, b):
    out = np.zeros(4)
    mujoco.mju_mulQuat(out, np.array(a, float), np.array(b, float))
    return out


def curb(step_cm, rider_kg=None, approach_deg=0.0, uphill_deg=0.0, across_deg=0.0):
    """The robot before a curb (cm, up positive), its front omni wheels some 70 cm from it; its rider of a weight; all of it on
    a road that goes uphill the way the robot does, and falls across it."""
    spec, body = mujoco.MjSpec(), mujoco.MjSpec.from_file(MODEL)
    spec.option.timestep = STEP
    spec.option.integrator = mujoco.mjtIntegrator.mjINT_IMPLICITFAST
    spec.option.cone, spec.option.impratio = mujoco.mjtCone.mjCONE_ELLIPTIC, 100
    up, side = math.radians(uphill_deg) / 2, math.radians(across_deg) / 2
    lie = times([math.cos(up), 0, -math.sin(up), 0], [math.cos(side), math.sin(side), 0, 0])

    def on_road(at):
        out = np.zeros(3)
        mujoco.mju_rotVecQuat(out, np.array(at, float), lie)
        return out

    spec.worldbody.add_geom(name="road", type=mujoco.mjtGeom.mjGEOM_PLANE, size=[20, 20, 0.1], quat=lie)
    a, long, face, high = math.radians(approach_deg), 8.0, 1.5, 0.01 * abs(step_cm)
    at = face + long * math.cos(a) if step_cm > 0 else face - long * math.cos(a)
    side = math.copysign(long * math.sin(a), step_cm)
    spec.worldbody.add_geom(name="curb", type=mujoco.mjtGeom.mjGEOM_BOX, pos=on_road([at, side, 0.5 * high]),
                            quat=times(lie, [math.cos(a / 2), 0, 0, math.sin(a / 2)]), size=[long, 8, 0.5 * high])
    spec.attach(body, prefix="G1_", frame=spec.worldbody.add_frame())
    model = spec.compile()
    data = mujoco.MjData(model)
    if model.nkey:
        mujoco.mj_resetDataKeyframe(model, data, 0)
    if rider_kg:
        rider = next(b for b in range(model.nbody) if model.body(b).name.endswith("rider"))
        share = rider_kg / model.body_mass[rider]
        model.body_mass[rider] *= share
        model.body_inertia[rider] *= share
        mujoco.mj_setConst(model, mujoco.MjData(model))
    if step_cm < 0:
        data.qpos[2] += high
    data.qpos[:3], data.qpos[3:7] = on_road(data.qpos[:3]), times(lie, data.qpos[3:7])
    mujoco.mj_forward(model, data)
    return model, data


class Gen1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = robot.build()
        cls.record, cls.stepped = record(), record("Stepped")

    def tearDown(self):
        self.gone()

    def gone(self):
        if getattr(self, "r", None):
            self.r.free()    # one at a time in a process
        self.r = None

    def stand(self, *of, stepped=False, turned=False, **has):
        self.gone()
        self.m, self.d = curb(*of, **has)
        if turned:                                       # its back to the curb
            at = self.m.jnt_qposadr[next(j for j in range(self.m.njnt) if self.m.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE)]
            self.d.qpos[at + 3:at + 7] = 0.0, 0.0, 0.0, 1.0
            mujoco.mj_forward(self.m, self.d)
        self.r = robot.Robot(self.library, self.m, self.d, self.stepped if stepped else self.record)
        self.r.begin()
        self.steps, self.push = 0.0, 0.0
        self.run_for(2.0)

    def run_for(self, seconds, until=None):
        """Frames, the physics between them; until: stop where it says so of the robot's state."""
        end = self.d.time + seconds
        while self.d.time < end - 1e-9:
            self.r.control("drive.forward", self.push)
            self.r.tick(DT)
            self.steps += DT
            n = int(self.steps / STEP + 1e-9)
            self.steps -= n * STEP
            self.r.step(n)
            if until and until(self.r.state()):
                return True
        return False

    def cross(self):
        self.push = 1.0
        begun, why = self.r.negotiate()
        self.assertTrue(begun, why)
        self.run_for(1.0)
        self.run_for(70.0, until=lambda s: s["mode"] == "differential")
        self.push = 0.0
        return self.r.state()["status"]

    def pitch(self):
        return math.degrees(math.asin(max(-1.0, min(1.0, self.d.body("G1_chassis").xmat.reshape(3, 3)[2, 0]))))

    def test_crosses_whoever_sits_in_it(self):
        # A heavy rider's load has the lifts sag: the rear omni wheels, lifted by what it takes unloaded, stayed short of clear of
        # the edge, and the robot astride it.
        for step, kg in ((15.0, 75.0), (15.0, 115.0), (5.0, 115.0), (-8.0, 130.0)):
            with self.subTest(step=step, kg=kg):
                self.stand(step, rider_kg=kg)
                self.assertIn("crossed", self.cross())
                self.assertGreater(self.r.crossing()["stats"]["MinStabilityMarginCm"], 5.0)

    def test_refuses_what_it_cannot(self):
        self.stand(5.0, approach_deg=8.5)
        begun, why = self.r.negotiate()
        self.assertFalse(begun)
        self.assertIn("off square", why)

    def test_refuses_ground_that_falls_across_its_path(self):
        # With its drive wheels up it stands on omni wheels: at 4 degrees it slid 3 m sideways.
        for across in (3.0, -3.0):
            with self.subTest(across=across):
                self.stand(12.0, across_deg=across)
                begun, why = self.r.negotiate()
                self.assertFalse(begun)
                self.assertIn("across the robot's path", why)

    def test_climbs_a_curb_on_a_grade_and_stays_where_the_stick_is_let_go(self):
        # The lifts that carry it sag further there: the drive wheels stopped short of clear of the curb, and the crossing
        # faulted. And let go with little load on the drive wheels, it rolled off down the grade.
        self.stand(15.0, uphill_deg=4.0)
        self.push = 1.0
        begun, why = self.r.negotiate()
        self.assertTrue(begun, why)
        self.assertTrue(self.run_for(40.0, until=lambda s: s["phase"] == "Recentre"))
        self.run_for(1.0)
        self.push = 0.0
        self.run_for(1.0)
        before = self.d.body("G1_chassis").xpos[0]
        self.run_for(4.0)
        self.assertLess(abs(self.d.body("G1_chassis").xpos[0] - before), 0.05)
        self.push = 1.0
        self.run_for(40.0, until=lambda s: s["mode"] == "differential")
        self.assertIn("crossed", self.r.state()["status"])

    def test_let_go_while_its_translators_go_back_on_a_grade(self):
        # The stepped style: its front hubs hold the chassis while the drive wheels roll under it. After a pause they were let
        # go for good, and it rolled off down the grade.
        self.stand(5.0, uphill_deg=4.0, stepped=True)
        self.push = 1.0
        self.assertTrue(self.r.negotiate()[0])
        self.assertTrue(self.run_for(60.0, until=lambda s: s["phase"] == "Recentre"))
        before = self.d.body("G1_chassis").xpos[0]
        self.run_for(0.4)
        self.push = 0.0
        self.run_for(0.5)
        self.push = 1.0
        self.run_for(20.0, until=lambda s: s["phase"] != "Recentre" and not s["status"].startswith("Paused"))
        self.assertLess(abs(self.d.body("G1_chassis").xpos[0] - before), 0.10)
        self.run_for(30.0, until=lambda s: s["mode"] == "differential")
        self.assertIn("crossed", self.r.state()["status"])

    def test_ground_a_little_off_from_where_it_was_measured(self):
        # Its wheels stood on ground 1 cm higher than it was told, by the numbers still 1 cm above it: the lift went on, and the
        # crossing faulted with its drive wheels up.
        for step, higher in ((12.0, 1.0), (-12.0, 1.0), (12.0, -1.0), (-12.0, -1.0)):
            with self.subTest(step=step, higher=higher):
                self.stand(step)
                self.r.seen((0.0, 0.0), (1.0, 0.0), 0.0, 0.0, -higher)
                self.r.meter()
                self.assertIn("crossed", self.cross())
                self.assertLess(self.r.measured()["tilt"], 5.0)

    def test_let_go_as_its_front_wheels_go_down_off_the_edge(self):
        # They were let straight down where it stood then, their arm onto the edge.
        self.stand(-14.0, rider_kg=100.0)
        self.push = 1.0
        self.assertTrue(self.r.negotiate()[0])
        self.assertTrue(self.run_for(40.0, until=lambda s: s["phase"] == "FrontDown"))
        self.r.meter()
        self.run_for(0.4)
        self.push = 0.0
        self.run_for(1.0)
        self.push = 1.0
        self.run_for(40.0, until=lambda s: s["mode"] == "differential")
        self.assertIn("crossed", self.r.state()["status"])
        self.assertLess(self.r.measured()["strike"], 100.0)

    def test_another_crossing_after_an_emergency_stop_as_its_front_wheels_went_down(self):
        # What the stopped crossing was lowering was still waited for: begun afresh in the stepped style, the new one never got
        # its chassis to the crossing height.
        self.stand(-8.0, uphill_deg=2.0)
        self.push = 1.0
        self.assertTrue(self.r.negotiate()[0])
        self.assertTrue(self.run_for(40.0, until=lambda s: s["phase"] == "FrontDown"))
        self.run_for(0.1)
        self.assertTrue(self.r.press("safety.estop"))
        self.run_for(1.5)
        self.push = 0.0
        self.run_for(0.5)
        self.assertTrue(self.r.press("safety.reset"))
        self.d.qpos[0] -= 0.75
        self.d.qpos[2] += 0.02 - 0.75 * math.tan(math.radians(2.0))
        self.d.qvel[:] = 0.0
        mujoco.mj_forward(self.m, self.d)
        self.run_for(2.0)
        self.r.set("CurbController.Style", "Stepped")
        self.assertIn("crossed", self.cross())

    def hubs_short(self, approach_deg=0.0):
        """How far its foremost wheel's center is short of the edge, cm."""
        a = math.radians(approach_deg)
        return 100.0 * min((1.5 - self.d.body("G1_front_omni_" + side).xpos[0]) * math.cos(a) - self.d.body("G1_front_omni_" + side).xpos[1] * math.sin(a) for side in "lr")

    def wheels_short(self, approach_deg):
        """How far (cm) the wheel nearest to it is short of the curb's line, by its center."""
        a = math.radians(approach_deg)
        return 100.0 * min((1.5 - p[0]) * math.cos(a) - p[1] * math.sin(a) for p in (self.d.body("G1_" + w).xpos for w in (
            "front_omni_l", "front_omni_r", "drive_wheel_l", "drive_wheel_r", "rear_omni_l", "rear_omni_r")))

    def assisted(self, *of, **has):
        self.stand(*of, **has)
        self.r.control("curb.assist", 1.0)
        self.push = 1.0

    def test_curb_assist_stops_it_short_of_a_curb_it_does_not_cross(self):
        for step in (24.0, -24.0):
            with self.subTest(step=step):
                self.assisted(step)
                self.run_for(6.0)
                short = self.hubs_short()
                self.assertTrue(20.0 < short < 45.0, short)
                self.assertRegex(self.r.state()["line"], "^Stopped short of a 24 cm step (up|down): the step ahead is .*more than 17")
                self.run_for(3.0)                    # held as long as it may be
                self.assertLess(abs(self.hubs_short() - short), 0.5)
                self.push = 0.0
                self.run_for(0.1)                    # dropped out, not let go
                self.push = 1.0
                self.run_for(3.0)
                self.assertLess(abs(self.hubs_short() - short), 0.5)
                self.push = 0.0
                self.run_for(0.5)
                self.push = 1.0
                self.run_for(0.7)                    # too short a push
                self.push = 0.0
                self.run_for(2.0)
                self.assertLess(abs(self.hubs_short() - short), 0.5)
                self.push = 1.0
                self.run_for(3.0)                    # and on, at the rider's word
                self.assertLess(self.hubs_short(), 10.0 if step > 0 else -10.0)

    def test_curb_assist_stops_it_and_the_rider_turns_to_face_the_curb(self):
        self.assisted(8.0, approach_deg=15.0)
        self.run_for(6.0)
        self.assertGreater(self.hubs_short(15.0), 18.0)
        self.assertIn("off square", self.r.state()["line"])
        self.push = 0.0
        self.run_for(0.3)
        self.r.control("drive.turn", -0.4)           # (the curb's far end is the nearer one)
        self.assertTrue(self.run_for(10.0, until=lambda s: math.degrees(math.atan2(*self.d.body("G1_chassis").xmat.reshape(3, 3)[1::-1, 0])) > 12.0))
        self.r.control("drive.turn", None)
        self.run_for(0.5)
        self.push = 1.0
        self.assertTrue(self.run_for(1.0, until=lambda s: s["mode"] == "curb"), self.r.state()["line"])
        self.run_for(60.0, until=lambda s: s["mode"] == "differential")
        self.assertIn("crossed", self.r.state()["status"])

    def test_curb_assist_does_not_stop_it_as_a_crossing_ends_for_an_edge_that_is_still_far_off(self):
        self.assisted(8.0)
        curb, half = self.m.geom("curb").id, 2.0             # (its far end some 2 m ahead of the robot as it ends)
        self.m.geom_pos[curb][0] += half - self.m.geom_size[curb][0]
        self.m.geom_size[curb][0] = half
        self.assertTrue(self.run_for(10.0, until=lambda s: s["mode"] == "curb"), self.r.state()["line"])
        self.r.set("CurbController.Config.MaxStepCm", 5.0)   # (no crossing down from it again)
        self.assertTrue(self.run_for(60.0, until=lambda s: s["mode"] == "differential"))
        self.assertIn("crossed", self.r.state()["status"])
        self.assertFalse(self.run_for(0.5, until=lambda s: s["line"].startswith("Stopped")), self.r.state()["line"])
        self.assertTrue(self.run_for(10.0, until=lambda s: s["line"].startswith("Stopped short of a 8 cm step down")), self.r.state()["line"])

    def test_curb_assist_lets_no_wheel_be_turned_over_an_edge(self):
        for turn in (-0.5, 0.5):
            with self.subTest(turn=turn):
                self.assisted(-20.0, approach_deg=60.0)
                self.assertTrue(self.run_for(10.0, until=lambda s: s["line"].startswith("Stopped short")), self.r.state()["line"])
                self.run_for(1.0)
                self.push = 0.0
                self.run_for(0.5)
                self.r.control("drive.turn", turn)
                least = [1.0e3]
                self.run_for(8.0, until=lambda s: least.append(self.wheels_short(60.0)) or False)
                self.r.control("drive.turn", None)
                self.assertGreater(min(least), 0.0)

    def test_curb_assist_stops_it_short_of_what_it_backs_to(self):
        for step, says in ((-24.0, "a 24 cm step down"), (8.0, "an? 8 cm step up")):         # (one that it crosses going forward)
            with self.subTest(step=step):
                self.assisted(step, turned=True)
                self.push = -1.0
                self.run_for(8.0)
                short = self.wheels_short(0.0)
                self.assertTrue(20.0 < short < 45.0, short)
                self.assertRegex(self.r.state()["line"], "^Stopped short of %s behind: curbs are crossed going forward only" % says)
                self.push = 0.0
                self.run_for(0.1)                        # dropped out, not let go
                self.push = -1.0
                self.run_for(3.0)
                self.assertLess(abs(self.wheels_short(0.0) - short), 0.5)
                self.push = 1.0                          # forward is the way out
                self.run_for(1.0)
                self.assertGreater(self.wheels_short(0.0), short + 25.0)
                self.push = -1.0
                self.run_for(8.0)
                self.assertTrue(20.0 < self.wheels_short(0.0) < 45.0, self.wheels_short(0.0))
                self.push = 0.0
                self.run_for(0.5)
                self.push = -1.0
                self.run_for(3.0)                        # and on, at the rider's word
                self.assertLess(self.wheels_short(0.0), 12.0 if step > 0 else -10.0)

    def test_a_stop_for_what_is_behind_is_over_once_it_has_been_driven_away_from(self):
        for hold, word in ((0.0, False), (1.5, False), (1.5, True)):
            with self.subTest(hold=hold, word=word):                # (forward at once, as in a turn in three moves; or from a stand)
                self.assisted(-24.0, turned=True)
                self.push = -1.0
                self.assertTrue(self.run_for(8.0, until=lambda s: s["line"].startswith("Stopped short")), self.r.state()["line"])
                self.run_for(hold)
                if word:
                    self.push = 0.0
                    self.run_for(0.5)
                    self.push = -1.0
                    self.run_for(1.1)
                    self.assertRegex(self.r.state()["line"], "^Backing on over a 24 cm step down, as asked")
                self.push = 1.0
                self.run_for(2.0)
                self.assertGreater(self.wheels_short(0.0), 80.0)
                self.assertRegex(self.r.state()["line"], "^Ready")
                self.push = 0.0
                self.run_for(0.5)
                self.push = -1.0                                    # no word of it is left: it is stopped for again
                self.run_for(8.0)
                self.assertTrue(20.0 < self.wheels_short(0.0) < 45.0, self.wheels_short(0.0))

    def test_curb_assist_leaves_a_sill_and_a_wall_to_the_rider(self):
        for step in (2.0, 60.0):
            with self.subTest(step=step):
                self.assisted(step)
                self.assertFalse(self.run_for(6.0, until=lambda s: s["line"].startswith("Stopped")))
                self.assertLess(self.hubs_short(), 10.0)

    def test_curb_assist_does_not_stop_it_where_that_is_switched_off(self):
        self.stand(-24.0)
        self.r.set("CurbController.Assist.StopAtRefused", 0)
        self.r.control("curb.assist", 1.0)
        self.push = 1.0
        self.run_for(6.0)
        self.assertLess(self.hubs_short(), -10.0)
        self.assisted(-24.0, turned=True)
        self.r.set("CurbController.Assist.StopBehind", 0)
        self.push = -1.0
        self.run_for(6.0)
        self.assertLess(self.wheels_short(0.0), -10.0)

    def test_held_when_another_mode_takes_it_with_its_drive_wheels_up(self):
        self.stand(15.0)
        self.push = 1.0
        self.assertTrue(self.r.negotiate()[0])
        self.assertTrue(self.run_for(40.0, until=lambda s: s["phase"] == "DriveOver" or "Drive wheels up" in s["status"]))
        self.run_for(0.4)
        self.push = 0.0
        slope = math.radians(2.0)
        self.m.opt.gravity[:] = [-9.81 * math.sin(slope), 0.0, -9.81 * math.cos(slope)]
        for mode in (0.0, 1.0):
            if self.r.state()["mode"] == "curb":
                self.r.control("drive.mode", mode)
        before = self.d.body("G1_chassis").xpos[0]
        self.run_for(4.0)
        self.assertNotEqual(self.r.state()["mode"], "curb")
        self.assertLess(abs(self.d.body("G1_chassis").xpos[0] - before), 0.06)
        self.assertLess(abs(self.pitch()), 3.0)


if __name__ == "__main__":
    unittest.main()
