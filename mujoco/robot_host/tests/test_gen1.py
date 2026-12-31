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

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import robot  # noqa: E402

GEN1 = os.path.join(HERE, "..", "..", "rammp_gen1")
MODEL = os.path.join(GEN1, "rammp_gen1_powered_front.xml")
DT, STEP = 1.0 / 60.0, 0.002


def record():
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
    parts = (("RobotBase", "RammsRobotBaseComponent", {"motor_table": {"table": "/Test/Motors"}, "backend": {"enum": "RammsPhysicsBackend", "name": "MUJOCO"}}),
             ("DifferentialDrive", "RammsDifferentialDriveController", drive),
             ("CurbController", "RammsRammpGen1CurbController", {"config": config, "return_mode_id": "differential", "style": {"enum": "RammsRammpGen1CurbStyle", "name": "Blended"}}),
             ("DriveModeSelector", "RammsDriveModeSelector", {"initial_mode_id": "differential"}),
             ("ControlSurface", "RammsRobotControlSurfaceComponent", {}))
    return json.dumps({"pawns": [{"name": "G1", "components": [{"name": n, "class": c, "tick_interval": 0.0, "props": p} for n, c, p in parts]}],
                       "tables": {"/Test/Motors": motors}})


def curb(step_cm, rider_kg=None, approach_deg=0.0):
    """The robot before a curb (cm, up positive), its front omni wheels some 70 cm from it; its rider of a weight."""
    spec, body = mujoco.MjSpec(), mujoco.MjSpec.from_file(MODEL)
    spec.option.timestep = STEP
    spec.option.integrator = mujoco.mjtIntegrator.mjINT_IMPLICITFAST
    spec.option.cone, spec.option.impratio = mujoco.mjtCone.mjCONE_ELLIPTIC, 100
    spec.worldbody.add_geom(name="road", type=mujoco.mjtGeom.mjGEOM_PLANE, size=[20, 20, 0.1])
    a, long, face, high = math.radians(approach_deg), 8.0, 1.5, 0.01 * abs(step_cm)
    at = face + long * math.cos(a) if step_cm > 0 else face - long * math.cos(a)
    side = math.copysign(long * math.sin(a), step_cm)
    spec.worldbody.add_geom(name="curb", type=mujoco.mjtGeom.mjGEOM_BOX, pos=[at, side, 0.5 * high], quat=[math.cos(a / 2), 0, 0, math.sin(a / 2)], size=[long, 8, 0.5 * high])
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
    mujoco.mj_forward(model, data)
    return model, data


class Gen1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = robot.build()
        cls.record = record()

    def tearDown(self):
        self.gone()

    def gone(self):
        if getattr(self, "r", None):
            self.r.free()    # one at a time in a process
        self.r = None

    def stand(self, *of, **has):
        self.gone()
        self.m, self.d = curb(*of, **has)
        self.r = robot.Robot(self.library, self.m, self.d, self.record)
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
